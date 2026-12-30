"""
LoL Buddy - extras fuera de la seleccion de campeon
  - resumen al terminar cada partida (KDA, subditos, dano y vision contra tus medias)
  - estadisticas de tus partidas y seguimiento de LP (progreso.json, junto a config.json)
  - ayuda en partida con la API oficial de Riot (Live Client Data, solo lectura: avisa, no juega)
  - notificaciones del sistema al encontrar partida
  - campeones parecidos a tus mains para ampliar tu lista
"""
import json
import math
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.request

import estilos as E
from i18n import LANG

MAC = sys.platform == "darwin"
RIFT_QUEUES = {400, 420, 430, 440, 480, 490}
RANKED_QUEUES = {420: "RANKED_SOLO_5x5", 440: "RANKED_FLEX_SR"}
TIERS = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER"]
DIVS = ["IV", "III", "II", "I"]
LIVE_URL = os.environ.get("LOLAUTO_LIVE_URL", "https://127.0.0.1:2999/liveclientdata/allgamedata")


def T(es, en):
    return en if LANG["code"] == "en" else es


def mmss(secs):
    secs = int(max(0, secs))
    return f"{secs // 60}:{secs % 60:02d}"


# ---------------------------------------------------------------- partidas del historial
def game_lane(me):
    """Linea en la que jugaste esa partida (segun el cliente)."""
    if 11 in (me.get("spell1Id"), me.get("spell2Id")):
        return "JUNGLE"   # con Aplastar eres la jungla aunque el cliente diga otra cosa
    tl = me.get("timeline") or {}
    lane, role = (tl.get("lane") or "").upper(), (tl.get("role") or "").upper()
    if lane == "TOP":
        return "TOP"
    if lane == "JUNGLE":
        return "JUNGLE"
    if lane in ("MIDDLE", "MID"):
        return "MID"
    if lane in ("BOTTOM", "BOT"):
        return "SUPPORT" if "SUPPORT" in role else "ADC"
    return None


def game_stats(me):
    st = me.get("stats") or {}
    return {"k": st.get("kills", 0), "d": st.get("deaths", 0), "a": st.get("assists", 0),
            "cs": st.get("totalMinionsKilled", 0) + st.get("neutralMinionsKilled", 0),
            "dmg": st.get("totalDamageDealtToChampions", 0), "vis": st.get("visionScore", 0),
            "gold": st.get("goldEarned", 0), "lane": game_lane(me)}


def kda(k, d, a):
    return (k + a) / max(1, d)


def per_min(g, key):
    return g.get(key, 0) / max(1.0, g["secs"] / 60)


def avg(values):
    values = list(values)
    return sum(values) / len(values) if values else None


def game_summary(bot, g):
    """Resumen de una partida: tus numeros contra tus medias y un consejo para mejorar."""
    if "k" not in g or (g["queue"] not in RIFT_QUEUES and g["queue"] != 450):
        return None
    mins = g["secs"] / 60
    rift = g["queue"] in RIFT_QUEUES
    others = [x for x in bot.history if x["id"] != g["id"] and "k" in x
              and ((x["queue"] in RIFT_QUEUES) == rift) and (rift or x["queue"] == 450)]
    same = [x for x in others if x["champ"] == g["champ"]]
    if len(same) >= 3:
        base, basis = same, T(f"tu media con {bot.name(g['champ'])}", f"your average on {bot.name(g['champ'])}")
    else:
        same_lane = [x for x in others if g.get("lane") and x.get("lane") == g["lane"]]
        base = same_lane if len(same_lane) >= 3 else others
        basis = T("tu media en esa línea", "your average in that lane") if base is same_lane else T(
            "tu media", "your average")
    my_kda = kda(g["k"], g["d"], g["a"])
    metrics = [{"k": "kda", "v": round(my_kda, 2), "avg": None}]
    if base:
        metrics[0]["avg"] = round(avg(kda(x["k"], x["d"], x["a"]) for x in base), 2)
    for key in ("cs", "dmg", "vis"):
        v = per_min(g, key)
        a = avg(per_min(x, key) for x in base) if base else None
        metrics.append({"k": key, "v": round(v, 1 if key != "dmg" else 0), "avg": None if a is None else round(a, 1 if key != "dmg" else 0)})
    m = {x["k"]: x for x in metrics}
    world = None
    if rift and g.get("lane"):
        try:
            for c in bot.stats.all_champions():
                if c["id"] == g["champ"]:
                    p = next((p for p in c.get("positions") or [] if p["name"] == g["lane"]), None)
                    world = round(((p or {}).get("stats") or {}).get("kda") or (c.get("average_stats") or {}).get("kda") or 0, 2) or None
        except Exception:
            world = None
    lane = g.get("lane")
    deaths_avg = avg(x["d"] for x in base) if base else None
    cs, cs_avg = m["cs"]["v"], m["cs"]["avg"]
    vis, vis_avg = m["vis"]["v"], m["vis"]["avg"]
    dmg, dmg_avg = m["dmg"]["v"], m["dmg"]["avg"]
    issues = []   # (gravedad, consejo): se da el del peor numero
    if g["d"] >= 7 and (deaths_avg is None or g["d"] >= deaths_avg * 1.3):
        issues.append((g["d"] / max(deaths_avg or 5, 1), T(
            f"Moriste {g['d']} veces" + (f" (sueles morir {deaths_avg:.0f})" if deaths_avg else "") +
            ". Antes de pelear mira el minimapa: si faltan enemigos, juega más atrás.",
            f"You died {g['d']} times" + (f" (you usually die {deaths_avg:.0f})" if deaths_avg else "") +
            ". Check the minimap before fighting: if enemies are missing, play safer.")))
    if rift and lane != "SUPPORT" and cs and (cs_avg and cs < cs_avg * 0.85 or cs < (4.0 if lane == "JUNGLE" else 5.0)):
        issues.append((max((cs_avg or 6) / cs, 1.3), T(
            f"Hiciste {cs:.1f} súbditos por minuto" + (f" (tu media: {cs_avg:.1f})" if cs_avg else "") +
            ". Entre peleas vuelve a farmear: una oleada vale casi tanto oro como un asesinato.",
            f"You got {cs:.1f} CS per minute" + (f" (your average: {cs_avg:.1f})" if cs_avg else "") +
            ". Between fights go back to farming: a wave is worth almost as much gold as a kill.")))
    low_vis = vis_avg and vis < vis_avg * 0.7
    if rift and (low_vis or lane in ("SUPPORT", "JUNGLE") and vis < 1.0):
        issues.append((max((vis_avg or 1) / max(vis, 0.1), 1.25), T(
            f"Tu visión fue baja ({vis:.1f} por minuto" + (f"; tu media: {vis_avg:.1f}" if vis_avg else "") +
            "). Compra Centinelas de control y usa tu abalorio cada vez que esté listo.",
            f"Your vision was low ({vis:.1f} per minute" + (f"; your average: {vis_avg:.1f}" if vis_avg else "") +
            "). Buy Control Wards and use your trinket whenever it's ready.")))
    if dmg_avg and dmg and dmg < dmg_avg * 0.75:
        issues.append((dmg_avg / dmg, T(
            f"Hiciste {dmg:.0f} de daño a campeones por minuto (tu media: {dmg_avg:.0f}): "
            "después del minuto 15 únete a las peleas de tu equipo.",
            f"You dealt {dmg:.0f} damage to champions per minute (your average: {dmg_avg:.0f}): "
            "after minute 15 join your team's fights.")))
    if mins < 15:
        tip = T("Partida muy corta: no saco conclusiones de esta.", "Very short game: no conclusions from this one.")
    elif issues:
        tip = max(issues)[1]
    elif world and my_kda >= world:
        tip = T(f"Buena partida: tu KDA ({my_kda:.1f}) supera la media mundial de {bot.name(g['champ'])} ({world:.1f}).",
                f"Good game: your KDA ({my_kda:.1f}) beats the worldwide average for {bot.name(g['champ'])} ({world:.1f}).")
    else:
        tip = T("Sin errores graves en tus números. Sigue así.", "No big problems in your numbers. Keep it up.")
    return {"id": g["id"], "champ": g["champ"], "win": g["win"], "lane": lane, "queue": g["queue"],
            "mins": round(mins, 1), "k": g["k"], "d": g["d"], "a": g["a"], "world_kda": world,
            "metrics": metrics, "basis": basis, "tip": tip, "when": g["when"] + g["secs"]}


def summary_log(bot, s):
    res = T("Victoria", "Victory") if s["win"] else T("Derrota", "Defeat")
    return T(f"Resumen de tu partida ({res} con {bot.name(s['champ'])}, {s['mins']:.0f} min): "
             f"{s['k']}/{s['d']}/{s['a']}. {s['tip']}",
             f"Game summary ({res} with {bot.name(s['champ'])}, {s['mins']:.0f} min): "
             f"{s['k']}/{s['d']}/{s['a']}. {s['tip']}")


# ---------------------------------------------------------------- LP (clasificatorias)
def abs_lp(tier, division, lp):
    """Puntos totales desde Hierro IV, para restar dos rangos aunque cambies de division."""
    if tier not in TIERS:
        return None
    t = TIERS.index(tier)
    if t >= 7:   # Maestro o mas: no hay divisiones
        return 7 * 400 + (lp or 0)
    return t * 400 + (DIVS.index(division) if division in DIVS else 0) * 100 + (lp or 0)


class Progress:
    """Guarda tu rango tras cada partida (progreso.json) para saber cuanto LP ganas y pierdes."""

    def __init__(self, folder):
        self.path = os.path.join(folder, "progreso.json")
        self.lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("snap", {})
        self.data.setdefault("games", [])
        self.current = {}

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def update(self, lcu, log=None):
        """Lee tu rango; si jugaste una clasificatoria desde la ultima vez, apunta cuanto LP cambio.
        Devuelve las colas en las que hubo una partida nueva."""
        r = lcu.get("/lol-ranked/v1/current-ranked-stats") or {}
        changed = []
        with self.lock:
            for q in r.get("queues") or []:
                qt = q.get("queueType")
                if qt not in RANKED_QUEUES.values():
                    continue
                cur = {"tier": q.get("tier") or "", "division": q.get("division") or "", "lp": q.get("leaguePoints") or 0,
                       "wins": q.get("wins") or 0, "losses": q.get("losses") or 0,
                       "provisional": bool(q.get("isProvisional")), "when": time.time()}
                self.current[qt] = cur
                old = self.data["snap"].get(qt)
                self.data["snap"][qt] = cur
                if not old:
                    continue
                played = (cur["wins"] + cur["losses"]) - (old["wins"] + old["losses"])
                if played <= 0:
                    continue
                a, b = abs_lp(old["tier"], old["division"], old["lp"]), abs_lp(cur["tier"], cur["division"], cur["lp"])
                won = cur["wins"] > old["wins"]
                rec = {"q": qt, "when": cur["when"], "win": won, "games": played,
                       "delta": (b - a) if a is not None and b is not None and played == 1 else None,
                       "tier": cur["tier"], "division": cur["division"], "lp": cur["lp"]}
                self.data["games"].append(rec)
                changed.append(qt)
                if log and rec["delta"] is not None:
                    name = T("SoloQ", "Solo/Duo") if qt == "RANKED_SOLO_5x5" else "Flex"
                    log(T(f"{name}: {'+' if rec['delta'] >= 0 else ''}{rec['delta']} LP "
                          f"({cur['tier'].title()} {cur['division']} {cur['lp']} LP).",
                          f"{name}: {'+' if rec['delta'] >= 0 else ''}{rec['delta']} LP "
                          f"({cur['tier'].title()} {cur['division']} {cur['lp']} LP)."))
            del self.data["games"][:-300]
            self.save()
        return changed

    def view(self, goal=None):
        out = []
        for qt in ("RANKED_SOLO_5x5", "RANKED_FLEX_SR"):
            cur = self.current.get(qt) or self.data["snap"].get(qt)
            if not cur or not cur.get("tier") or cur["tier"] in ("", "NONE"):
                if cur and (cur.get("wins") or cur.get("losses")):
                    out.append({"q": qt, "tier": None, "wins": cur["wins"], "losses": cur["losses"], "provisional": True})
                continue
            recs = [g for g in self.data["games"] if g["q"] == qt]
            known = [g for g in recs if g.get("delta") is not None]
            gains = [g["delta"] for g in known if g["win"] and g["delta"] > 0][-15:]
            losses = [-g["delta"] for g in known if not g["win"] and g["delta"] < 0][-15:]
            gain, loss = avg(gains), avg(losses)
            total = cur["wins"] + cur["losses"]
            last = known[-20:]
            wr = (sum(g["win"] for g in last) / len(last)) if len(last) >= 5 else (cur["wins"] / total if total else 0.5)
            to_next = None
            apex = cur["tier"] in ("MASTER", "GRANDMASTER", "CHALLENGER")
            if gain and not apex:
                net = wr * gain - (1 - wr) * (loss or gain)
                need = max(1, 100 - cur["lp"])
                to_next = math.ceil(need / net) if net > 0.5 else None
            out.append({"q": qt, "tier": cur["tier"], "division": "" if apex else cur["division"], "lp": cur["lp"],
                        "wins": cur["wins"], "losses": cur["losses"], "provisional": cur.get("provisional", False),
                        "gain": round(gain) if gain else None, "loss": round(loss) if loss else None,
                        "to_next": to_next, "wr_recent": round(wr, 3),
                        "recent": [{"win": g["win"], "delta": g["delta"], "when": g["when"]} for g in recs[-12:]],
                        "line": [abs_lp(g["tier"], g["division"], g["lp"]) for g in recs[-30:]],
                        "goal": goal_view(cur, goal, wr, gain, loss) if goal and goal.get("q") == qt else None})
        return out


# ---------------------------------------------------------------- contra quien pierdes tu
class Rivals:
    """Tu rival de linea en cada partida (rivales.json): el historial del cliente solo trae tus datos,
    asi que se lee el detalle de cada partida una vez y se guarda."""

    def __init__(self, folder):
        self.path = os.path.join(folder, "rivales.json")
        self.lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def update(self, lcu, history, puuid, limit=12):
        """Lee el detalle de hasta `limit` partidas nuevas de la Grieta. Devuelve cuantas leyo."""
        # Las partidas guardadas sin jugadores ("pl", de versiones viejas) se vuelven a leer
        todo = [g for g in history if g["queue"] in RIFT_QUEUES and "pl" not in self.data.get(str(g["id"]), {})][:limit]
        for g in todo:
            try:
                d = lcu.get(f"/lol-match-history/v1/games/{g['id']}") or {}
            except Exception:
                break
            parts = d.get("participants") or []
            pid = next((i.get("participantId") for i in d.get("participantIdentities") or []
                        if (i.get("player") or {}).get("puuid") == puuid), None)
            me = next((x for x in parts if x.get("participantId") == pid), None)
            rec = {"champ": g["champ"], "win": g["win"], "when": g["when"], "lane": g.get("lane"), "vs": None, "en": [], "pl": []}
            if me:
                rec["pl"] = game_players(d, parts, me, puuid)
                enemies = [x for x in parts if x.get("teamId") != me.get("teamId")]
                rec["en"] = [x.get("championId") for x in enemies]
                lane = game_lane(me)
                same = [x for x in enemies if lane and game_lane(x) == lane]
                if len(same) == 1:
                    rec["vs"] = same[0].get("championId")
            with self.lock:
                self.data[str(g["id"])] = rec
        if todo:
            with self.lock:
                if len(self.data) > 400:   # solo las mas recientes
                    for k in sorted(self.data, key=lambda k: self.data[k].get("when", 0))[:-400]:
                        del self.data[k]
                self.save()
        return len(todo)

    def record(self, lane=None):
        """{rival: [victorias tuyas, partidas]} contra tu rival de linea (de una linea o de todas)."""
        out = {}
        with self.lock:
            for r in self.data.values():
                if r.get("vs") and (not lane or r.get("lane") == lane):
                    x = out.setdefault(r["vs"], [0, 0])
                    x[0] += bool(r["win"])
                    x[1] += 1
        return out

    def nemesis(self, lane=None, min_games=3, max_wr=0.4):
        """Rivales contra los que mas pierdes: [(rival, victorias, partidas)], el peor primero."""
        rows = [(c, w, g) for c, (w, g) in self.record(lane).items() if g >= min_games and w / g <= max_wr]
        return sorted(rows, key=lambda r: (r[1] / r[2], -r[2]))


def game_players(d, parts, me, my_puuid):
    """Los otros 9 jugadores de una partida: quien era, con que campeon y como le fue."""
    who = {i.get("participantId"): i.get("player") or {} for i in d.get("participantIdentities") or []}
    team_dmg = {}
    for x in parts:
        team_dmg[x.get("teamId")] = team_dmg.get(x.get("teamId"), 0) + ((x.get("stats") or {}).get("totalDamageDealtToChampions") or 0)
    out = []
    for x in parts:
        pl = who.get(x.get("participantId")) or {}
        if not pl.get("puuid") or pl.get("puuid") == my_puuid:
            continue
        st = x.get("stats") or {}
        name = pl.get("gameName") or pl.get("summonerName") or ""
        out.append({"p": pl["puuid"], "n": f"{name}#{pl['tagLine']}" if name and pl.get("tagLine") else name,
                    "c": x.get("championId"), "al": x.get("teamId") == me.get("teamId"),
                    "k": st.get("kills", 0), "d": st.get("deaths", 0), "a": st.get("assists", 0),
                    "ds": round((st.get("totalDamageDealtToChampions") or 0) / max(1, team_dmg.get(x.get("teamId"), 0)), 2)})
    return out


def met_before(rivals, puuid):
    """Tus partidas anteriores con o contra ese jugador (de la mas nueva a la mas vieja)."""
    out = []
    with rivals.lock:
        for r in rivals.data.values():
            x = next((x for x in r.get("pl") or [] if x.get("p") == puuid), None)
            if x:
                out.append(dict(x, win=r["win"], when=r["when"], mine=r["champ"]))
    return sorted(out, key=lambda x: -x["when"])


def scout_games(raw, puuid):
    """Partidas recientes de otro jugador (el cliente da solo sus propios datos en cada una)."""
    out = []
    for g in (raw.get("games") or {}).get("games") or []:
        parts = g.get("participants") or []
        if not parts or (g.get("gameDuration") or 0) < 300:
            continue
        me = parts[0]
        st = me.get("stats") or {}
        out.append({"c": me.get("championId"), "win": bool(st.get("win")), "q": g.get("queueId"),
                    "k": st.get("kills", 0), "d": st.get("deaths", 0), "a": st.get("assists", 0),
                    "lane": game_lane(me), "when": (g.get("gameCreation") or 0) / 1000})
    return sorted(out, key=lambda x: -x["when"])


def player_card(bot, info, champ, ally, lane=None, queue=None, rivals=None):
    """Lo que conviene saber de un jugador de tu partida.
    info: {puuid, name, ranked (queueMap), games (scout_games)} ya descargado."""
    name = bot.name
    flags = []      # (1 bueno / -1 malo / 0 dato, texto)
    rk = (info.get("ranked") or {})
    order = ["RANKED_FLEX_SR", "RANKED_SOLO_5x5"] if queue == 440 else ["RANKED_SOLO_5x5", "RANKED_FLEX_SR"]
    q = next((rk[k] for k in order if (rk.get(k) or {}).get("tier") in TIERS), None)
    rank = None
    if q:   # el cliente no da las derrotas de otros jugadores: solo rango y LP
        rank = {"tier": q["tier"], "div": q.get("division") if q["tier"] not in TIERS[7:] else None,
                "lp": q.get("leaguePoints", 0)}
    games = [g for g in info.get("games") or [] if g["q"] in RIFT_QUEUES] or info.get("games") or []
    rec = None
    if games:
        n = len(games); wins = sum(g["win"] for g in games)
        streak = 1
        while streak < n and games[streak]["win"] == games[0]["win"]:
            streak += 1
        k = avg(kda(g["k"], g["d"], g["a"]) for g in games)
        rec = {"games": n, "wins": wins, "kda": round(k, 1), "streak": streak if streak >= 2 else 0, "streak_win": games[0]["win"]}
        if streak >= 3:
            flags.append((1, T(f"{streak} victorias seguidas", f"{streak} wins in a row")) if games[0]["win"] else
                         (-1, T(f"{streak} derrotas seguidas (puede estar en tilt)", f"{streak} losses in a row (may be tilted)")))
        if n >= 8 and wins / n >= 0.65:
            flags.append((1, T(f"ganó {wins} de sus últimas {n}", f"won {wins} of their last {n}")))
        elif n >= 8 and wins / n <= 0.35:
            flags.append((-1, T(f"perdió {n - wins} de sus últimas {n}", f"lost {n - wins} of their last {n}")))
        if n >= 5 and k >= 4:
            flags.append((1, T(f"KDA de {k:.1f} en sus últimas partidas", f"{k:.1f} KDA lately")))
        elif n >= 5 and k < 1.8:
            flags.append((-1, T(f"KDA de {k:.1f} en sus últimas partidas", f"{k:.1f} KDA lately")))
        if champ:
            cg = [g for g in games if g["c"] == champ]
            if len(cg) >= 4:
                cw = sum(g["win"] for g in cg)
                if cw / len(cg) >= 0.55:
                    flags.append((1, T(f"juega mucho {name(champ)}: {cw} de {len(cg)} ganadas", f"plays a lot of {name(champ)}: won {cw} of {len(cg)}")))
                elif cw / len(cg) <= 0.35:
                    flags.append((-1, T(f"pierde mucho con {name(champ)}: {cw} de {len(cg)}", f"loses a lot on {name(champ)}: {cw} of {len(cg)}")))
                else:
                    flags.append((0, T(f"{len(cg)} partidas recientes con {name(champ)}", f"{len(cg)} recent games on {name(champ)}")))
            elif n >= 10 and not cg:
                flags.append((0, T(f"no ha jugado {name(champ)} en sus últimas {n} partidas", f"hasn't played {name(champ)} in their last {n} games")))
        lanes = [g["lane"] for g in games if g["lane"]]
        if lane and len(lanes) >= 6:
            top = max(set(lanes), key=lanes.count)
            if top != lane and lanes.count(top) / len(lanes) >= 0.6 and lanes.count(lane) <= 1:
                flags.append((-1, T(f"fuera de su línea (suele ir {LANE_ES.get(top, top)})", f"off-role (usually plays {top.title()})")))
    met = None
    past = met_before(rivals, info["puuid"]) if rivals else []
    if past:
        withme = [x for x in past if x["al"]]
        vs = [x for x in past if not x["al"]]
        kk = avg(kda(x["k"], x["d"], x["a"]) for x in past)
        ds = avg(x.get("ds") or 0 for x in past)
        score = 1 if kk >= 3.5 or ds >= 0.28 else -1 if kk < 1.8 else 0
        met = {"with": len(withme), "with_wins": sum(x["win"] for x in withme),
               "vs": len(vs), "vs_wins": sum(x["win"] for x in vs), "kda": round(kk, 1),
               "rating": score,
               "last": {"when": past[0]["when"], "c": past[0]["c"], "k": past[0]["k"], "d": past[0]["d"],
                        "a": past[0]["a"], "al": past[0]["al"], "win": past[0]["win"]}}
        parts = []
        if withme:
            parts.append(T(f"jugaron juntos {len(withme)} {'vez' if len(withme) == 1 else 'veces'} (ganaron {met['with_wins']})",
                           f"played together {len(withme)}x (won {met['with_wins']})"))
        if vs:
            parts.append(T(f"en contra {len(vs)} {'vez' if len(vs) == 1 else 'veces'} (ganaste {met['vs_wins']})",
                           f"you faced them {len(vs)}x (you won {met['vs_wins']})"))
        how = {1: T("jugó bien", "played well"), -1: T("jugó mal", "played badly"), 0: T("jugó normal", "played average")}[met["rating"]]
        met["text"] = T("Ya coincidieron: ", "You've met: ") + ", ".join(parts) + f"; {how} (KDA {kk:.1f})."
    score = sum(f[0] for f in flags) + (met["rating"] if met else 0)
    return {"puuid": info["puuid"], "name": info.get("name") or "?", "champ": champ or 0, "ally": ally,
            "lane": lane, "rank": rank, "recent": rec, "met": met,
            "flags": [{"g": g, "t": t} for g, t in flags],
            "verdict": 1 if score >= 2 else -1 if score <= -2 else 0}


LANE_ES = {"TOP": "Top", "JUNGLE": "Jungla", "MID": "Mid", "ADC": "ADC", "SUPPORT": "Support"}


def slot_name(h):
    if h < 6:
        return T("de madrugada", "late at night")
    if h < 12:
        return T("por la mañana", "in the morning")
    if h < 18:
        return T("por la tarde", "in the afternoon")
    return T("por la noche", "in the evening")


def weekly_review(bot, progress, rivals):
    """Tus ultimos 7 dias: mejor y peor campeon, linea donde mas LP subes, horas y rivales dificiles."""
    since = time.time() - 7 * 86400
    games = [g for g in bot.history if g["queue"] in RIFT_QUEUES and g["when"] >= since]
    if len(games) < 3:
        return {"games": len(games)}
    out = {"games": len(games), "wins": sum(g["win"] for g in games)}
    champs = {}
    for g in games:
        c = champs.setdefault(g["champ"], [0, 0])
        c[0] += g["win"]
        c[1] += 1
    rated = [(w / n, n, cid) for cid, (w, n) in champs.items() if n >= 2]
    if rated:
        best = max(rated)
        out["best"] = {"id": best[2], "wins": champs[best[2]][0], "games": best[1]}
        worst = min(rated, key=lambda r: (r[0], -r[1]))
        if worst[2] != best[2]:
            out["worst"] = {"id": worst[2], "wins": champs[worst[2]][0], "games": worst[1]}
    # LP por linea: cada clasificatoria apuntada se une con su partida del historial
    lp = {}
    if progress:
        ranked = [g for g in games if g["queue"] in RANKED_QUEUES]
        for rec in progress.data.get("games") or []:
            if rec.get("delta") is None or rec["when"] < since:
                continue
            cands = [g for g in ranked if RANKED_QUEUES[g["queue"]] == rec["q"] and
                     0 <= rec["when"] - (g["when"] + g["secs"]) < 3 * 3600 and g["win"] == rec["win"]]
            if cands and cands[0].get("lane"):
                x = lp.setdefault(cands[0]["lane"], [0, 0])
                x[0] += rec["delta"]
                x[1] += 1
    if lp:
        lane, (d, n) = max(lp.items(), key=lambda kv: kv[1][0])
        out["lp_lane"] = {"lane": lane, "lp": d, "games": n}
        out["lp_lanes"] = [{"lane": k, "lp": v[0], "games": v[1]} for k, v in sorted(lp.items(), key=lambda kv: -kv[1][0])]
    lanes = {}
    for g in games:
        if g.get("lane"):
            x = lanes.setdefault(g["lane"], [0, 0])
            x[0] += g["win"]
            x[1] += 1
    good = [(w / n, n, ln) for ln, (w, n) in lanes.items() if n >= 2]
    if good:
        r = max(good)
        out["best_lane"] = {"lane": r[2], "wins": lanes[r[2]][0], "games": r[1]}
    slots = {}
    for g in games:
        h = time.localtime(g["when"]).tm_hour
        k = 0 if h < 6 else 1 if h < 12 else 2 if h < 18 else 3
        x = slots.setdefault(k, [0, 0])
        x[0] += g["win"]
        x[1] += 1
    out["hours"] = [{"slot": k, "name": slot_name(k * 6), "wins": v[0], "games": v[1]} for k, v in sorted(slots.items())]
    hs = [(v[0] / v[1], v[1], k) for k, v in slots.items() if v[1] >= 2]
    if len(hs) >= 2:
        b = max(hs)
        out["best_hour"] = {"name": slot_name(b[2] * 6), "wins": slots[b[2]][0], "games": b[1]}
    if rivals:
        out["rivals"] = [{"id": c, "wins": w, "games": n} for c, w, n in rivals.nemesis(min_games=2, max_wr=0.5)[:3]]
    return out


def goal_view(cur, goal, wr, gain, loss):
    """Cuanto te falta para tu meta de LP y cuantas partidas, a tu ritmo."""
    if not goal or goal.get("q") is None:
        return None
    target = abs_lp(goal.get("tier"), goal.get("division") or "IV", 0)
    now = abs_lp(cur["tier"], cur.get("division"), cur["lp"])
    if target is None or now is None:
        return None
    start = goal.get("from")
    start = now if start is None else min(start, now)
    need = target - now
    out = {"tier": goal["tier"], "division": goal.get("division") or "", "need": max(0, need), "done": need <= 0,
           "pct": 1.0 if need <= 0 else round(max(0.0, (now - start) / max(1, target - start)), 3), "games": None}
    if need > 0 and gain:
        net = wr * gain - (1 - wr) * (loss or gain)
        out["games"] = math.ceil(need / net) if net > 0.5 else None
        out["net"] = round(net, 1)
    return out


# ---------------------------------------------------------------- plan de partida (pantalla de carga)
WIN_CON = {
    "assassin": ("Busca al tirador o al mago enemigo cuando esté solo o fuera de posición.",
                 "Hunt the enemy marksman or mage when they're alone or out of position."),
    "mage": ("Controla las zonas con tus habilidades y pelea desde lejos, detrás de tu línea frontal.",
             "Control zones with your spells and fight from range, behind your frontline."),
    "tank": ("Inicia las peleas y protege a tus tiradores: tu trabajo es que ellos pegen.",
             "Start the fights and protect your carries: your job is to let them deal damage."),
    "fighter": ("Presiona una línea lateral y obliga a que vengan a por ti; en las peleas, entra después del tanque.",
                "Push a side lane and force them to come to you; in fights, go in after your tank."),
    "marksman": ("Mantente detrás de tu línea frontal y pega a lo que tengas más cerca: si vives, ganas la pelea.",
                 "Stay behind your frontline and hit what's closest: if you survive, you win the fight."),
    "support": ("Pon visión antes de cada objetivo y protege (o abre el camino) a tu tirador.",
                "Ward before every objective and protect (or engage for) your carry."),
}
WATCH = {
    "assassin": ("es asesino: no camines solo por la jungla y guarda tu Flash.", "is an assassin: don't walk alone through the jungle and keep Flash up."),
    "mage": ("es mago con mucho daño de golpe: no te quedes en línea con sus habilidades.", "is a burst mage: don't stand in line with their spells."),
    "marksman": ("es su tirador: si lo alcanzan en las peleas, se acaba la pelea.", "is their carry: if your team reaches them in fights, the fight is over."),
    "fighter": ("gana las peleas largas: no lo dejes entrar sin que gaste sus habilidades antes.", "wins extended fights: make them use their abilities before you commit."),
    "tank": ("inicia sus peleas: si lo esquivan, su equipo se queda sin entrada.", "starts their fights: dodge their engage and their team has no way in."),
    "support": ("es quien protege a su tirador: si cae primero, su tirador queda solo.", "protects their carry: take them down first and the carry is alone."),
}


def game_plan(bot, cid, opgg_pos, vs, enemies):
    """3 claves para la partida: como ganas, cuando eres mas fuerte y a quien vigilar."""
    if not cid:
        return None
    info = bot.champ_info(cid)
    pos = opgg_pos or bot.stats.main_position(cid)
    keys = []
    role = next((r for r in info["roles"] if r in WIN_CON), None)
    wr = None
    if vs:
        try:
            row = next((r for r in bot.stats.counters(cid, pos) if r.get("champion_id") == vs), None)
            if row and row.get("play", 0) >= 100:
                wr = row["win"] / row["play"]
        except Exception:
            pass
    lane_txt = ""
    if vs and wr is not None:
        lane_txt = (T(f"Tu línea contra {bot.name(vs)} es favorable ({wr:.0%}): busca ventaja y ayuda a tu equipo con ella. ",
                      f"Your lane against {bot.name(vs)} is favorable ({wr:.0%}): get ahead and use it to help your team. ")
                    if wr >= 0.51 else
                    T(f"Tu línea contra {bot.name(vs)} es difícil ({wr:.0%}): farmea seguro y no regales muertes. ",
                      f"Your lane against {bot.name(vs)} is hard ({wr:.0%}): farm safely and don't give kills. ")
                    if wr <= 0.48 else "")
    if role:
        keys.append({"k": "win", "t": T("Cómo ganas", "How you win"), "v": lane_txt + T(*WIN_CON[role])})
    # cuando es mas fuerte tu campeon (win rate segun la duracion de la partida, op.gg)
    try:
        rates = {g["game_length"]: g["rate"] for g in (bot.stats.build(cid, pos) or {}).get("game_lengths") or []}
    except Exception:
        rates = {}
    if len(rates) >= 3:
        best = max(rates, key=rates.get)
        label = {0: T("antes del minuto 25", "before minute 25"), 25: T("entre los minutos 25 y 30", "between minutes 25 and 30"),
                 30: T("entre los minutos 30 y 35", "between minutes 30 and 35"), 35: T("entre los minutos 35 y 40", "between minutes 35 and 40"),
                 40: T("después del minuto 40", "after minute 40")}.get(best, "")
        early = best == 0 or (rates.get(0, 0) >= max(rates.values()) - 0.005)
        tip = (T("Pelea por los objetivos pronto (dragones, larvas, heraldo) y cierra la partida rápido.",
                 "Fight for early objectives (dragons, grubs, herald) and close the game fast.") if early else
               T("No pasa nada si la línea va pareja: farmea, evita peleas malas y espera tus objetos.",
                 "It's fine if lane is even: farm, avoid bad fights and wait for your items."))
        keys.append({"k": "time", "t": T("Cuándo eres más fuerte", "When you're strongest"),
                     "v": T(f"{bot.name(cid)} gana más {label} ({rates[best]:.1%}). ", f"{bot.name(cid)} wins most {label} ({rates[best]:.1%}). ") + tip})
    # a quien vigilar: asesinos primero, luego el que mas gana en su linea
    threat, why = None, None
    ens = [e for e in enemies or [] if e]
    if ens:
        score = {}
        try:
            allc = {c["id"]: c for c in bot.stats.all_champions()}
        except Exception:
            allc = {}
        for e in ens:
            r = bot.champ_info(e)["roles"]
            st = ((allc.get(e) or {}).get("average_stats") or {})
            score[e] = st.get("win_rate", 0.5) + (0.05 if "assassin" in r[:1] else 0) + (0.02 if e == vs else 0)
        threat = max(score, key=score.get)
        role_t = next((r for r in bot.champ_info(threat)["roles"] if r in WATCH), None)
        why = T(*WATCH[role_t]) if role_t else T("es el campeón enemigo más fuerte del parche.", "is the strongest enemy champion this patch.")
        keys.append({"k": "watch", "t": T("A quién vigilar", "Who to watch"), "v": f"{bot.name(threat)} {why}", "id": threat})
    if not keys:
        return None
    return {"champ": cid, "vs": vs, "keys": keys, "at": time.time()}


# ---------------------------------------------------------------- pagina de estadisticas
def stats_page(bot, progress, rivals=None):
    games = [g for g in bot.history if g["queue"] in RIFT_QUEUES and "k" in g]
    out = {"games": len(games), "ranked": progress.view(bot.cfg.get("meta_lp")) if progress else []}
    try:
        out["week"] = weekly_review(bot, progress, rivals)
    except Exception:
        out["week"] = None
    if not games:
        return out
    wins = sum(g["win"] for g in games)
    out["wins"] = wins
    out["kda"] = round(kda(sum(g["k"] for g in games), sum(g["d"] for g in games), sum(g["a"] for g in games)), 2)
    lane_games = [g for g in games if g.get("lane") != "SUPPORT"]
    out["cs"] = round(avg(per_min(g, "cs") for g in lane_games), 1) if lane_games else None
    # racha actual (de la mas nueva hacia atras)
    first = games[0]["win"]
    n = 0
    for g in games:
        if g["win"] != first:
            break
        n += 1
    out["streak"] = {"win": first, "n": n}
    out["last"] = [{"id": g["id"], "champ": g["champ"], "win": g["win"], "k": g["k"], "d": g["d"], "a": g["a"],
                    "lane": g.get("lane"), "queue": g["queue"], "when": g["when"], "mins": round(g["secs"] / 60)}
                   for g in games[:20]]
    champs = {}
    for g in games:
        c = champs.setdefault(g["champ"], {"id": g["champ"], "games": 0, "wins": 0, "k": 0, "d": 0, "a": 0})
        c["games"] += 1
        c["wins"] += g["win"]
        c["k"] += g["k"]; c["d"] += g["d"]; c["a"] += g["a"]
    out["champs"] = sorted(({"id": c["id"], "games": c["games"], "wins": c["wins"],
                             "kda": round(kda(c["k"], c["d"], c["a"]), 2)} for c in champs.values()),
                           key=lambda c: (-c["games"], -c["wins"]))[:12]
    lanes = {}
    for g in games:
        if g.get("lane"):
            ln = lanes.setdefault(g["lane"], [0, 0])
            ln[0] += g["win"]
            ln[1] += 1
    out["lanes"] = [{"lane": k, "wins": v[0], "games": v[1]} for k, v in
                    sorted(lanes.items(), key=lambda kv: -kv[1][1])]
    # tendencia: win rate de las ultimas 10 partidas, partida a partida (de la mas vieja a la mas nueva)
    seq = [g["win"] for g in reversed(games[:60])]
    out["trend"] = [round(sum(seq[max(0, i - 9):i + 1]) / len(seq[max(0, i - 9):i + 1]), 3)
                    for i in range(len(seq))][9:] if len(seq) >= 10 else []
    return out


# ---------------------------------------------------------------- ayuda en partida (Live Client Data)
# Objetos que cambian como tienes que pelear contra quien los compra
KEY_ITEMS = {
    3157: ("puede volverse invulnerable 2,5 s: no gastes tu definitiva justo cuando lo active.",
           "can go invulnerable for 2.5 s: don't waste your ultimate right when they use it."),
    3140: ("puede quitarse un control: guarda tu inmovilización para después de que lo use.",
           "can remove a crowd control: save your CC for after they use it."),
    3139: ("puede quitarse un control: guarda tu inmovilización para después de que lo use.",
           "can remove a crowd control: save your CC for after they use it."),
    6035: ("puede quitarse un control: guarda tu inmovilización para después de que lo use.",
           "can remove a crowd control: save your CC for after they use it."),
    3026: ("revive una vez: no lo persigas hasta su torre para rematarlo.",
           "revives once: don't chase them under their tower to finish them."),
    3102: ("tiene un escudo que bloquea una habilidad: rómpelo con una habilidad barata antes de la importante.",
           "has a shield that blocks one ability: break it with a cheap one before the important one."),
    3814: ("tiene un escudo que bloquea una habilidad: rómpelo con una habilidad barata antes de la importante.",
           "has a shield that blocks one ability: break it with a cheap one before the important one."),
    3075: ("devuelve daño a los ataques básicos y corta la curación.", "reflects damage from basic attacks and cuts healing."),
}
ANTIHEAL_DONE = {3165, 3033, 3075, 3011, 6609, 3123, 3916, 3076}
HEALERS = {16, 350, 266, 8, 517, 36, 19, 9, 50, 233, 267, 37, 147, 235, 420, 2, 57, 154, 106, 48, 75,
           39, 114, 360, 902, 427, 141, 234, 200, 887, 82, 223}
ARMOR_PEN = {3036, 6694, 3033, 3071, 6676}     # Lord Dominik, Serylda, Recordatorio Letal, Cuchilla Negra...
MAGIC_PEN = {3135, 3137, 4645, 3020}            # Baculo del Vacio, Floracion Maldita, Llama Sombria...
COUNTER = {   # objeto defensivo razonable segun tu clase
    "mage": {"heal": 3165, "mr": 3102, "armor": 3157, "pen_ar": None, "pen_mr": 3135},
    "marksman": {"heal": 3033, "mr": 3139, "armor": 3026, "pen_ar": 3036, "pen_mr": None},
    "assassin": {"heal": 6609, "mr": 3156, "armor": 3026, "pen_ar": 6694, "pen_mr": 3135},
    "fighter": {"heal": 6609, "mr": 3156, "armor": 6333, "pen_ar": 3071, "pen_mr": None},
    "tank": {"heal": 3075, "mr": 4401, "armor": 3075, "pen_ar": None, "pen_mr": None},
    "support": {"heal": 3916, "mr": 3222, "armor": 3190, "pen_ar": None, "pen_mr": None},
}
_NOVERIFY = ssl.create_default_context()
_NOVERIFY.check_hostname = False
_NOVERIFY.verify_mode = ssl.CERT_NONE   # la API del juego (127.0.0.1:2999) usa un certificado propio


class LiveGame:
    """Lee la partida en curso cada pocos segundos con la API oficial del juego (solo lectura)."""

    def __init__(self, bot, log):
        self.bot = bot
        self.log = log
        self.busy = False
        self.next_at = 0
        self.reset()

    def reset(self):
        self.seen = set()          # (jugador, objeto) ya visto
        self.fed = set()           # jugadores enemigos que ya avisamos que van fuertes
        self.alerts = []
        self.tip = None
        self.started = False
        self.game_time = 0
        self.events_seen = set()   # EventID ya procesados
        self.timers = {}           # objetivo -> {"at": segundo en que reaparece, "warned": bool, "who": equipo}
        self.dragons = {}          # equipo -> dragones que lleva

    def view(self):
        if not self.started:
            return None
        timers = [{"k": k, "at": round(v["at"]), "left": round(v["at"] - self.game_time), "who": v.get("who")}
                  for k, v in self.timers.items() if v["at"] > self.game_time]
        return {"alerts": self.alerts[-6:][::-1], "tip": self.tip, "time": self.game_time,
                "timers": sorted(timers, key=lambda t: t["at"])}

    def poll(self, in_game):
        if not in_game:
            if self.started:
                self.reset()
            return
        if self.busy or time.time() < self.next_at or not self.bot.cfg.get("ayuda_partida", True):
            return
        self.busy = True
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self):
        try:
            with urllib.request.urlopen(LIVE_URL, context=_NOVERIFY, timeout=2) as r:
                data = json.loads(r.read())
            self.update(data)
            self.next_at = time.time() + 4
        except Exception:
            self.next_at = time.time() + 5   # la partida aun carga (o no hay partida): se reintenta
        finally:
            self.busy = False

    def champ_id(self, p):
        raw = p.get("rawChampionName") or ""
        if "displayname_" in raw:
            cid = self.bot.champ_by_name.get(raw.split("displayname_", 1)[1].lower().replace("_", ""))
            if cid:
                return cid
        return self.bot.champ_by_name.get(re.sub(r"[^a-z0-9]", "", (p.get("championName") or "").lower()))

    def update(self, data):
        bot = self.bot
        players = data.get("allPlayers") or []
        ap = data.get("activePlayer") or {}
        my_ids = {ap.get("riotId"), ap.get("summonerName")} - {None, ""}
        me = next((p for p in players if {p.get("riotId"), p.get("summonerName")} & my_ids), None)
        if not me:
            return
        self.game_time = (data.get("gameData") or {}).get("gameTime") or 0
        first = not self.started
        self.started = True
        items = bot.item_data()
        my_cid = self.champ_id(me)
        my_items = {i.get("itemID") for i in me.get("items") or []}
        enemies = [p for p in players if p.get("team") != me.get("team")]
        name = lambda p: bot.name(self.champ_id(p)) if self.champ_id(p) else (p.get("championName") or "?")
        # objetos clave y enemigos que van muy fuertes
        for p in enemies:
            who = p.get("riotId") or p.get("summonerName") or p.get("championName")
            for it in p.get("items") or []:
                iid = it.get("itemID")
                key = (who, iid)
                if key in self.seen:
                    continue
                self.seen.add(key)
                text = None
                if iid in KEY_ITEMS:
                    text = T(*KEY_ITEMS[iid])
                elif iid in ANTIHEAL_DONE and my_cid in HEALERS and (items.get(iid) or {}).get("priceTotal", 0) >= 2000:
                    text = T("compró anticuración: tus curaciones valen menos contra él.",
                             "bought anti-heal: your healing is weaker against them.")
                if text and not (first and self.game_time > 90):   # al abrir a mitad de partida no se avisa lo viejo
                    iname = (items.get(iid) or {}).get("name") or it.get("displayName") or str(iid)
                    self.add_alert(self.champ_id(p), iid, T(f"{name(p)} compró {iname}: {text}",
                                                            f"{name(p)} bought {iname}: {text}"))
            sc = p.get("scores") or {}
            k, d = sc.get("kills", 0), sc.get("deaths", 0)
            if k >= 5 and k - d >= 4 and who not in self.fed:
                self.fed.add(who)
                if not first or self.game_time < 90:
                    self.add_alert(self.champ_id(p), None, T(
                        f"{name(p)} va muy fuerte ({k}/{d}/{sc.get('assists', 0)}): no pelees contra él a solas.",
                        f"{name(p)} is very fed ({k}/{d}/{sc.get('assists', 0)}): don't fight them alone."))
        self.tip = self.next_item(my_cid, my_items, enemies, items)
        if self.bot.cfg.get("temporizadores", True):
            self.objectives(data, players, me, first)

    OBJ_NAMES = {"dragon": ("El dragón", "Dragon"), "elder": ("El dragón ancestral", "Elder Dragon"),
                 "baron": ("El Barón Nashor", "Baron Nashor")}

    def objectives(self, data, players, me, first):
        """Dragon, Baron y Heraldo: cuando caen se apunta su reaparicion y se avisa 1 minuto antes."""
        team_of = {}
        for p in players:
            for k in ("riotIdGameName", "summonerName", "riotId"):
                if p.get(k):
                    team_of[p[k]] = p.get("team")
                    team_of[p[k].split("#")[0]] = p.get("team")
        mine = me.get("team")
        for ev in (data.get("events") or {}).get("Events") or []:
            eid = ev.get("EventID")
            name = ev.get("EventName")
            if eid in self.events_seen or name not in ("DragonKill", "BaronKill", "HeraldKill"):
                continue
            self.events_seen.add(eid)
            t = ev.get("EventTime") or self.game_time
            team = team_of.get(ev.get("KillerName") or "")
            who = None if team is None else ("ally" if team == mine else "enemy")
            us = T("tu equipo", "your team") if who == "ally" else T("el equipo enemigo", "the enemy team") if who == "enemy" else None
            old = self.game_time - t > 60   # al abrir a mitad de partida: se apunta pero no se avisa
            if name == "HeraldKill":
                if not old:
                    self.add_alert(None, None, T(f"Cayó el Heraldo{' para ' + us if us else ''}: no reaparece.",
                                                 f"Rift Herald taken{' by ' + us if us else ''}: it doesn't respawn."))
                continue
            elder = (ev.get("DragonType") or "").lower() == "elder"
            killed = "baron" if name == "BaronKill" else "elder" if elder else "dragon"
            if name == "BaronKill":
                key, wait = "baron", 360
            elif elder:
                key, wait = "elder", 360
            else:
                if team is not None:
                    self.dragons[team] = self.dragons.get(team, 0) + 1
                soul = any(n >= 4 for n in self.dragons.values())
                key, wait = ("elder", 360) if soul else ("dragon", 300)
            self.timers[key] = {"at": t + wait, "warned": False, "who": who}
            if key == "elder":
                self.timers.pop("dragon", None)   # con el alma ya no salen dragones normales
            if not old:
                what = T(*self.OBJ_NAMES[killed])
                nxt = T("Reaparece", "It respawns") if key == killed else T(f"{T(*self.OBJ_NAMES[key])} aparece", f"{T(*self.OBJ_NAMES[key])} spawns")
                self.add_alert(None, None, T(f"{what} cayó{' para ' + us if us else ''}. {nxt} en el minuto {mmss(t + wait)}.",
                                             f"{what} taken{' by ' + us if us else ''}. {nxt} at {mmss(t + wait)}."))
        for key, tm in self.timers.items():
            left = tm["at"] - self.game_time
            if not tm["warned"] and 0 < left <= 62:
                tm["warned"] = True
                self.add_alert(None, None, T(f"{T(*self.OBJ_NAMES[key])} reaparece en 1 minuto (minuto {mmss(tm['at'])}): prepara visión y ve con tu equipo.",
                                             f"{T(*self.OBJ_NAMES[key])} respawns in 1 minute ({mmss(tm['at'])}): set up vision and group with your team."))

    def add_alert(self, cid, iid, text):
        self.alerts.append({"champ": cid, "item": iid, "text": text, "t": round(self.game_time)})
        self.log(text)

    def next_item(self, my_cid, mine, enemies, items):
        """Proximo objeto recomendado segun como va la partida (solo un consejo)."""
        bot = self.bot
        if not my_cid:
            return None
        info = bot.champ_info(my_cid)
        role = next((r for r in info["roles"] if r in COUNTER), "fighter")
        if info["dmg"] == "kMagic" and role in ("fighter", "assassin"):
            role = "mage"
        style = bot.style_of(my_cid)
        if style:   # el consejo sigue el estilo que elegiste, no la clase del campeon
            role = E.BY_KEY[style]["role"]
        cats = lambda i: set((items.get(i) or {}).get("categories") or [])
        has = lambda cat: any(cat in cats(i) and "Boots" not in cats(i) for i in mine)
        ok = lambda i: i and i in items and i not in mine

        def out(iid, why):
            return {"item": iid, "name": items[iid].get("name", str(iid)), "why": why}

        fed = sorted(enemies, key=lambda p: -((p.get("scores") or {}).get("kills", 0) - (p.get("scores") or {}).get("deaths", 0)))
        top = fed[0] if fed else None
        top_k = (top.get("scores") or {}).get("kills", 0) if top else 0
        healers = [p for p in enemies if self.champ_id(p) in HEALERS]
        if healers and self.game_time > 600 and not (mine & ANTIHEAL_DONE) and ok(COUNTER[role]["heal"]):
            names = ", ".join(bot.name(self.champ_id(p)) for p in healers[:2])
            return out(COUNTER[role]["heal"], T(f"anticuración: {names} se curan mucho.", f"anti-heal: {names} heal a lot."))
        if top and top_k >= 4:
            dmg = bot.champ_info(self.champ_id(top))["dmg"] if self.champ_id(top) else ""
            tname = bot.name(self.champ_id(top))
            if dmg == "kMagic" and not has("SpellBlock") and ok(COUNTER[role]["mr"]):
                return out(COUNTER[role]["mr"], T(f"resistencia mágica: {tname} va fuerte y hace daño mágico.",
                                                  f"magic resist: {tname} is fed and deals magic damage."))
            if dmg == "kPhysical" and not has("Armor") and ok(COUNTER[role]["armor"]):
                return out(COUNTER[role]["armor"], T(f"armadura: {tname} va fuerte y hace daño físico.",
                                                     f"armor: {tname} is fed and deals physical damage."))
        armor = sum(1 for p in enemies for i in p.get("items") or [] if "Armor" in cats(i.get("itemID")) and
                    (items.get(i.get("itemID")) or {}).get("priceTotal", 0) >= 2000)
        mres = sum(1 for p in enemies for i in p.get("items") or [] if "SpellBlock" in cats(i.get("itemID")) and
                   (items.get(i.get("itemID")) or {}).get("priceTotal", 0) >= 2000)
        if armor >= 4 and info["dmg"] == "kPhysical" and not (mine & ARMOR_PEN) and ok(COUNTER[role]["pen_ar"]):
            return out(COUNTER[role]["pen_ar"], T("penetración de armadura: el equipo enemigo compra mucha armadura.",
                                                  "armor penetration: the enemy team is building a lot of armor."))
        if mres >= 4 and info["dmg"] == "kMagic" and not (mine & MAGIC_PEN) and ok(COUNTER[role]["pen_mr"]):
            return out(COUNTER[role]["pen_mr"], T("penetración mágica: el equipo enemigo compra mucha resistencia mágica.",
                                                  "magic penetration: the enemy team is building a lot of magic resist."))
        for b in bot.view.get("items") or []:
            if b.get("t", "").lower().startswith(("inicio", "start")):
                continue
            for iid in b.get("ids") or []:
                if ok(iid) and (items[iid].get("priceTotal", 0) >= 900):
                    return out(iid, T("el siguiente de tu set de objetos.", "the next one from your item set."))
        return None


# ---------------------------------------------------------------- notificaciones del sistema
def notify(title, text):
    """Notificacion de Windows (o de Mac). No bloquea y si falla no pasa nada."""
    def run():
        try:
            if MAC:
                subprocess.run(["osascript", "-e", "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run",
                                title, text], timeout=10, capture_output=True)
                return
            ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                  "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
                  "$e = [Security.SecurityElement];"
                  "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
                  "$x.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>' + $e::Escape($env:LB_TITLE) + "
                  "'</text><text>' + $e::Escape($env:LB_TEXT) + '</text></binding></visual><audio silent=\"false\"/></toast>');"
                  "$t = New-Object Windows.UI.Notifications.ToastNotification $x;"
                  "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
                  "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($t)")
            env = dict(os.environ, LB_TITLE=title, LB_TEXT=text)
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
                           env=env, timeout=20, capture_output=True, creationflags=0x08000000)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- campeones para ampliar tu lista
def suggestions(bot, owned=None):
    """Por linea: 3 campeones buenos ahora mismo y parecidos a tus mains de esa linea."""
    min_play = max(300, int(bot.cfg.get("min_partidas", 1000)))
    out = {}
    for lane in ("TOP", "JUNGLE", "MID", "ADC", "SUPPORT"):
        mains = bot.mains(lane)
        avoid = set(mains)
        table = bot.stats.lane_table(lane)
        like = {}
        for m in mains:
            i = bot.champ_info(m)
            if i["roles"]:
                like.setdefault(i["roles"][0], m)
        cands = []
        for cid, st in table.items():
            if cid in avoid or st.get("play", 0) < min_play or st.get("role_rate", 0) < 0.5:
                continue
            wr = (st["win_rate"] * st["play"] + 0.5 * 150) / (st["play"] + 150)
            score, why = wr, None
            if like:
                roles = bot.champ_info(cid)["roles"]
                twin = next((like[r] for r in roles[:1] if r in like), None) or next((like[r] for r in roles if r in like), None)
                if twin:
                    score += 0.012
                    why = T(f"parecido a tu {bot.name(twin)}", f"similar to your {bot.name(twin)}")
            mine = bot.my_stats.get(cid)
            if mine and mine[1] >= 3:
                score += max(-0.02, min(0.02, (mine[0] / mine[1] - 0.5) * 0.1))
            cands.append((score, cid, st["win_rate"], why))
        cands.sort(reverse=True)
        out[lane] = [{"id": cid, "wr": round(wr, 4), "why": why, "owned": owned is None or cid in owned}
                     for _, cid, wr, why in cands[:3]]
    return out
