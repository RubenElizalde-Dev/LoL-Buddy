"""
LoL Buddy (champ select)
---------------------
Habla con el cliente de League (LCU API local) y con las estadisticas de op.gg para:
  - aceptar la partida automaticamente
  - banear a los campeones MAS BANEADOS del parche (segun op.gg)
  - elegir el mejor campeon para la partida segun tu linea y tu rival de linea:
      * si uno de tus mains de esa linea (max 5 por linea) es bueno para esa partida, elige ese
      * si no, elige el mejor campeon disponible para la partida
  - ponerte las runas con mejor win rate para ese campeon contra tu rival
  - hechizos: Flash siempre en D y el mejor segundo hechizo en F

Solo usa la libreria estandar de Python. Edita config.json para cambiar tus mains.
Uso:  python lol_auto.py            (modo normal)
      python lol_auto.py --test     (comprueba conexion y datos, y sale)
"""
import base64
import json
import os
import re
import ssl
import subprocess
import sys
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

MAC = sys.platform == "darwin"
# Como .exe: config.json y registro.txt van junto al .exe.
# En Mac van en ~/Library/Application Support (dentro de la .app se perderian al actualizar).
if getattr(sys, "frozen", False) and MAC:
    HERE = os.path.expanduser("~/Library/Application Support/LoL Buddy")
    os.makedirs(HERE, exist_ok=True)
elif getattr(sys, "frozen", False):
    HERE = os.path.dirname(os.path.abspath(sys.executable))
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
DEFAULT_LOCKFILES = [
    r"C:\Riot Games\League of Legends\lockfile",
    r"D:\Riot Games\League of Legends\lockfile",
] if not MAC else [
    "/Applications/League of Legends.app/Contents/LoL/lockfile",
    os.path.expanduser("~/Applications/League of Legends.app/Contents/LoL/lockfile"),
]
FLASH = 4
# Campeones con mucha curacion (para comprar anticuracion)
HEALERS = {16, 350, 266, 8, 517, 36, 19, 9, 50, 233, 267, 37, 147, 235, 420, 2, 57, 154, 106, 48, 75,
           39, 114, 360, 902, 427, 141, 234, 200, 887, 82, 223}
ANTIHEAL = {3165, 3033, 3123, 3075, 3916, 3011, 6609, 3076}
# Si el campeon no suele comprar un objeto defensivo, uno razonable segun su clase
COUNTER_FALLBACK = {
    "mage": {"heal": 3165, "mr": 3102, "armor": 3157},
    "marksman": {"heal": 3033, "mr": 3139, "armor": 3026},
    "assassin": {"heal": 6609, "mr": 3156, "armor": 3026},
    "fighter": {"heal": 6609, "mr": 3156, "armor": 6333},
    "tank": {"heal": 3075, "mr": 4401, "armor": 3075},
    "support": {"heal": 3916, "mr": 3222, "armor": 3190},
}
SPELL_NAMES = {1: "Cleanse", 3: "Exhaust", 4: "Flash", 6: "Ghost", 7: "Heal", 11: "Smite",
               12: "Teleport", 13: "Clarity", 14: "Ignite", 21: "Barrier"}
# Linea del cliente -> nombre en op.gg
LANE_NAMES = {"TOP": "Top", "JUNGLE": "Jungla", "MIDDLE": "Mid", "BOTTOM": "ADC", "UTILITY": "Support"}
LCU_TO_OPGG = {"TOP": "TOP", "JUNGLE": "JUNGLE", "MIDDLE": "MID", "BOTTOM": "ADC", "UTILITY": "SUPPORT"}
OPGG_BASE = "https://lol-api-champion.op.gg/api/global/champions"
# Colas de la Grieta del Invocador que cuentan para tu historial (normal, ranked, rapida)
RIFT_QUEUES = {400, 420, 430, 440, 480, 490}
# Consejos segun el tipo de campeon de tu rival (roles del cliente)
CLASS_TIPS = {
    "assassin": ("Es asesino: desde nivel 6 puede matarte de un combo. Juega más atrás y guarda tu Flash.",
                 "Assassin: from level 6 they can kill you in one combo. Play further back and save Flash."),
    "mage": ("Es mago: te castiga a distancia. Farmea con cuidado y entra cuando falle sus habilidades.",
             "Mage: punishes you from range. Farm carefully and go in when they miss their spells."),
    "tank": ("Es tanque: no le ganas peleas largas al principio. Farmea y escala.",
             "Tank: you won't win long early fights. Farm and scale."),
    "fighter": ("Es luchador: gana los intercambios largos. Haz intercambios cortos y retírate.",
                "Fighter: wins long trades. Trade short and back off."),
    "marksman": ("Es tirador: es frágil si lo alcanzas. Busca pelear cuando tu jungla esté cerca.",
                 "Marksman: fragile if you reach them. Look for fights when your jungler is close."),
    "support": ("Es support: su fuerza está en su compañero. Vigila a los dos antes de entrar.",
                "Support: their strength is their partner. Watch both before you go in."),
}


LOG_PATH = os.path.join(HERE, "registro.txt")


LOG_LINES = []     # ultimas lineas, para la interfaz: (id, texto)
_log_id = [0]


def log(msg):
    line = time.strftime("[%H:%M:%S] ") + tr(msg)
    _log_id[0] += 1
    LOG_LINES.append((_log_id[0], line))
    del LOG_LINES[:-300]
    try:
        print(line, flush=True)
    except (OSError, ValueError, AttributeError):
        pass  # sin consola (pythonw)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d ") + line + "\n")
    except OSError:
        pass


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def to_id_list(raw):
    """El cliente puede devolver una lista de ids o un objeto que la contiene."""
    if isinstance(raw, dict):
        raw = next((v for v in raw.values() if isinstance(v, list)), [])
    out = []
    for x in raw or []:
        try:
            out.append(int(x["id"] if isinstance(x, dict) else x))
        except (KeyError, TypeError, ValueError):
            pass
    return out


from i18n import LANG, tr
import estilos as E
import extras as X   # idioma de los mensajes: "es" o "en" (lo cambia Ajustes)


def T(es, en):
    """El texto en el idioma elegido."""
    return en if LANG["code"] == "en" else es


def smooth(win, play, k=150):
    """Win rate suavizado: con pocas partidas se acerca a 50% (evita casualidades)."""
    return (win + 0.5 * k) / (play + k)


# ---------------------------------------------------------------- conexion LCU
def find_credentials():
    """Devuelve (port, password) leyendo el proceso del cliente o el lockfile."""
    try:
        if MAC:
            cmd = ["ps", "-A", "-ww", "-o", "command"]
        else:
            cmd = ["powershell", "-NoProfile", "-Command",
                   "(Get-CimInstance Win32_Process -Filter \"name='LeagueClientUx.exe'\").CommandLine"]
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        if MAC:
            out = "\n".join(l for l in out.splitlines() if "LeagueClientUx" in l)
        port = re.search(r"--app-port=(\d+)", out)
        token = re.search(r"--remoting-auth-token=([\w-]+)", out)
        if port and token:
            return port.group(1), token.group(1)
    except Exception:
        pass
    for path in DEFAULT_LOCKFILES:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                parts = f.read().strip().split(":")
            return parts[2], parts[3]
    return None


class LCU:
    def __init__(self, port, password):
        self.base = f"https://127.0.0.1:{port}"
        auth = base64.b64encode(f"riot:{password}".encode()).decode()
        self.headers = {"Authorization": f"Basic {auth}", "Accept": "application/json",
                        "Content-Type": "application/json"}
        # El cliente usa un certificado propio en localhost.
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, method=method, headers=self.headers)
        try:
            with urllib.request.urlopen(r, context=self.ctx, timeout=10) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise RuntimeError(f"{method} {path} -> {e.code} {e.read()[:200]!r}")

    def get(self, p): return self.req("GET", p)
    def post(self, p, b=None): return self.req("POST", p, b)
    def patch(self, p, b): return self.req("PATCH", p, b)
    def delete(self, p): return self.req("DELETE", p)


# ---------------------------------------------------------------- estadisticas online (op.gg)
class NotCached(LookupError):
    """Dato que no esta descargado y no hay tiempo de ir a internet por el."""


class Stats:
    def __init__(self, tier):
        self.tier = tier
        self.cache = {}
        self.local = threading.local()   # .cached_only: True = no se va a internet (fin del turno)

    def _get(self, path, ttl=3600, mode="ranked", **params):
        if mode != "arena":           # Arena no admite filtro de rango
            params["tier"] = self.tier
        url = f"{OPGG_BASE}/{mode}{path}?{urllib.parse.urlencode(params)}"
        hit = self.cache.get(url)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        if getattr(self.local, "cached_only", False):
            if hit:
                return hit[1]   # viejo pero sirve: no hay tiempo de esperar a internet
            raise NotCached(url)
        r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        with urllib.request.urlopen(r, timeout=15) as resp:
            data = json.loads(resp.read()).get("data")
        self.cache[url] = (time.time(), data)
        return data

    def all_champions(self):
        return self._get("") or []

    def most_banned(self):
        champs = self.all_champions()
        champs = sorted(champs, key=lambda c: (c.get("average_stats") or {}).get("ban_rate", 0), reverse=True)
        return [(c["id"], c["average_stats"]["ban_rate"]) for c in champs if c.get("average_stats")]

    def lane_table(self, opgg_pos):
        """{champId: {'win_rate', 'play', 'role_rate'}} para una linea."""
        out = {}
        for c in self.all_champions():
            for p in c.get("positions") or []:
                if p["name"] == opgg_pos and p.get("stats"):
                    out[c["id"]] = p["stats"]
        return out

    def counters(self, cid, opgg_pos):
        """Lista de rivales: win = partidas ganadas por cid contra champion_id."""
        try:
            return self._get(f"/{cid}/{opgg_pos}/counters") or []
        except (urllib.error.HTTPError, NotCached):
            return []

    def build(self, cid, opgg_pos, enemy=None):
        params = {"target_champion": enemy} if enemy else {}
        try:
            return self._get(f"/{cid}/{opgg_pos}", ttl=1800, **params) or {}
        except urllib.error.HTTPError:
            return {}

    def synergies(self, cid, opgg_pos):
        """Con quien gana mas cid: filas con synergy_champion_id, synergy_position, win, play."""
        try:
            return self._get(f"/{cid}/{opgg_pos}/synergies") or []
        except (urllib.error.HTTPError, NotCached):
            return []

    def aram_table(self):
        """{champId: (win_rate, partidas)} en ARAM."""
        out = {}
        for c in self._get("", mode="aram") or []:
            st = c.get("average_stats") or {}
            if st.get("play"):
                out[c["id"]] = (st.get("win_rate", 0.5), st["play"])
        return out

    def arena_table(self):
        """{champId: (partidas entre los 4 primeros, partidas)} en Arena."""
        out = {}
        for c in self._get("", mode="arena") or []:
            st = c.get("average_stats") or {}
            if st.get("play"):
                out[c["id"]] = (st.get("win", 0), st["play"])
        return out

    def arena_build(self, cid):
        try:
            return self._get(f"/{cid}", mode="arena", ttl=1800) or {}
        except urllib.error.HTTPError:
            return {}

    def main_position(self, cid):
        for c in self.all_champions():
            if c["id"] == cid and c.get("positions"):
                return max(c["positions"], key=lambda p: (p.get("stats") or {}).get("role_rate", 0))["name"]
        return "MID"


# ---------------------------------------------------------------- bot
class AutoChampSelect:
    def __init__(self, lcu, cfg):
        self.lcu = lcu
        self.cfg = cfg
        self.stats = Stats(cfg.get("rango_estadisticas", "emerald_plus"))
        self.champ_by_name = {}
        self.champ_name = {}
        self.game_seen = None         # partida (gameId) que ya leimos estando en juego
        # Tu historial (del cliente): con que campeones ganas tu, y rachas de derrotas
        self.history = []             # [{id, champ, win, queue, when, secs}] de la mas nueva a la mas vieja
        self.my_stats = {}            # {champId: [victorias, partidas]} en la Grieta
        self.history_at = 0           # cuando se leyo por ultima vez
        self.history_dirty = True     # hay que (re)leerlo: al empezar y tras cada partida
        self.history_busy = False
        self.rest_hint = None         # {"losses": n, "game": id} si llevas una racha de derrotas
        self.rest_logged = None
        self.in_game = False
        self.history_ended = None     # cuando termino la ultima partida (su resultado tarda en aparecer)
        self.history_next = 0
        self.last_game = None         # resumen de tu ultima partida (se muestra al terminar)
        self.lp_pending = None        # clasificatoria recien jugada cuyo LP aun no aparece
        self.rc_notified = False
        self.progress = X.Progress(HERE)
        self.rivals = X.Rivals(HERE)  # tu rival de linea en cada partida (contra quien pierdes tu)
        self.rivals_busy = False
        self.duo = None               # amigos en tu sala: {"members": [{puuid, id, name, pos}], "clash": linea}
        self.lobby_next = 0
        self.game_plan = None         # 3 claves para la partida (se muestra en la pantalla de carga)
        self.plan_for = None
        self.live = X.LiveGame(self, log)
        # Jugadores de tu partida: rango, racha y si ya jugaste con o contra ellos
        self.scout = {}               # puuid -> {puuid, name, ranked, games, at}
        self.scout_q = []
        self.scout_busy = False
        self.scout_logged = set()     # (partida, puuid) ya escritos en la actividad
        self.scout_next = 0
        self.scout_entries = None     # (gameId, jugadores, cola) de la partida en curso
        LANG["code"] = cfg.get("idioma", "es")
        self.reset()

    def reset(self):
        self.done_actions = set()
        self.attempts = {}
        self.failed_bans = set()
        self.ban_rejects = {}
        self.next_ban_try = 0
        self.my_hover = None          # campeon que hoveramos nosotros
        self.loadout_for = None       # (champId, linea, rival) al que ya pusimos runas
        self.items_for = None         # (champId, linea, enemigos) para el que ya pusimos objetos
        self.items_retry_at = 0
        self._items_logged = None
        self.announced = False
        self._prefetched = set()      # (rival, linea) cuyos counters ya se descargaron
        self.skin_for = None          # campeon al que ya le pusimos skin
        self.seat = None              # (celda, linea) que tenias; si cambia es que intercambiaste
        self.last_reason = None
        self.phase_end = None         # cuando se acaba tu turno segun el reloj del cliente
        self.offer_state = None       # 3 opciones que se le dan al usuario (ban o pick) y su cuenta atras
        self.queue_id = None
        self.mode = None              # modo de juego de esta seleccion (CLASSIC, ARAM, CHERRY = Arena...)
        self.aram_next = 0            # ARAM: cuando volver a mirar el banco
        self.aram_failed = set()      # ARAM: campeones del banco que el cliente no dejo tomar
        self.aram_rerolled = False
        self.warning_for = None       # (campeon, linea, rival) del que ya se calculo el aviso de matchup
        self.augments_for = None      # Arena: campeon del que ya se pusieron los aumentos recomendados
        # Lo que muestra la interfaz de la seleccion actual
        self.view = {"lane": None, "ban": None, "ban_rate": None, "hover": None, "pick": None,
                     "reason": None, "reason_vs": None, "vs": None, "allies": [], "enemies": [], "spells": None,
                     "runes": None, "rune_source": None, "timer": None,
                     "items": None, "items_note": None, "skills": None, "choice": None,
                     "warning": None, "augments": None, "mode": None, "runes_own": False,
                     # estilos entre los que elegir, el elegido (None = recomendado) y para que campeon
                     "builds": None, "build": None, "build_for": None}

    def load_champions(self):
        data = self.lcu.get("/lol-game-data/assets/v1/champion-summary.json") or []
        for c in data:
            # Ignora ids especiales de modos de juego (p. ej. 60103) que repiten nombres.
            if c["id"] <= 0 or c["id"] >= 10000:
                continue
            self.champ_name[c["id"]] = c["name"]
            self.champ_by_name[norm(c["name"])] = c["id"]
            self.champ_by_name[norm(c["alias"])] = c["id"]
        log(f"{len(self.champ_name)} campeones cargados.")

    def name(self, cid):
        return self.champ_name.get(cid, str(cid))

    def mains(self, opgg_pos=None):
        """Tus mains (max 5) de esa linea. Sin linea (blind): los de todas las lineas."""
        cfg = self.cfg.get("mains", {})
        if isinstance(cfg, list):          # formato antiguo: una sola lista
            names = cfg[:5]
        elif opgg_pos:
            names = (cfg.get(opgg_pos) or [])[:5]
        else:
            names = [n for lane in ("TOP", "JUNGLE", "MID", "ADC", "SUPPORT") for n in (cfg.get(lane) or [])[:5]]
        out = []
        for n in names:
            cid = self.champ_by_name.get(norm(n))
            if cid and cid not in out:
                out.append(cid)
            elif not cid:
                log(f"  (aviso) no reconozco el main '{n}' en config.json")
        return out

    def my_champions(self):
        """Todos tus mains y first picks de todas las lineas (nunca se banean)."""
        out = set(self.mains())
        for names in (self.cfg.get("first_pick") or {}).values():
            out |= {self.champ_by_name.get(norm(n)) for n in names or []} - {None}
        return out

    def avoided(self, main_id, enemy_id):
        """True si marcaste que no quieres jugar ese main contra ese rival."""
        if not enemy_id:
            return False
        for main_name, enemies in (self.cfg.get("evitar") or {}).items():
            if self.champ_by_name.get(norm(main_name)) == main_id:
                return any(self.champ_by_name.get(norm(e)) == enemy_id for e in enemies)
        return False

    # ---- tu historial: con que campeones ganas tu y si llevas una racha de derrotas
    def track_games(self, phase):
        if phase in ("GameStart", "InProgress", "Reconnect"):
            self.in_game = True
        elif self.in_game:
            self.in_game = False      # acaba de terminar una partida: su resultado entra al historial
            self.history_dirty = True
            self.history_ended = time.time()
            self.history_next = time.time() + 5
        if self.history_dirty and not self.history_busy and time.time() >= self.history_next:
            self.history_busy = True
            threading.Thread(target=self.load_history, daemon=True).start()

    def load_history(self):
        """Lee de fondo tus ultimas 100 partidas del cliente (no frena la seleccion)."""
        try:
            puuid = (self.lcu.get("/lol-summoner/v1/current-summoner") or {}).get("puuid")
            data = self.lcu.get("/lol-match-history/v1/products/lol/current-summoner/matches"
                                "?begIndex=0&endIndex=100") or {}
            out = []
            for g in (data.get("games") or {}).get("games") or []:
                parts = g.get("participants") or []
                pid = next((i.get("participantId") for i in g.get("participantIdentities") or []
                            if (i.get("player") or {}).get("puuid") == puuid), None)
                me = next((x for x in parts if x.get("participantId") == pid), None) or (
                    parts[0] if len(parts) == 1 else None)
                if not me or (g.get("gameDuration") or 0) < 300:   # las repeticiones (remakes) no cuentan
                    continue
                out.append({"id": g.get("gameId"), "champ": me.get("championId"),
                            "win": bool((me.get("stats") or {}).get("win")), "queue": g.get("queueId"),
                            "when": (g.get("gameCreation") or 0) / 1000, "secs": g.get("gameDuration") or 0,
                            **X.game_stats(me)})
            out.sort(key=lambda x: x["when"], reverse=True)
            stats = {}
            for x in out:
                if x["queue"] in RIFT_QUEUES:
                    st = stats.setdefault(x["champ"], [0, 0])
                    st[0] += x["win"]
                    st[1] += 1
            old = self.history[0]["id"] if self.history else None
            new = out[0]["id"] if out else None
            first = not self.history_at
            self.history, self.my_stats, self.history_at = out, stats, time.time()
            newest = out[0] if out else None
            if newest and (new != old and old is not None or first and
                           time.time() - (newest["when"] + newest["secs"]) < 15 * 60):
                self.post_game(newest)
            try:
                changed = self.progress.update(self.lcu, log)
            except Exception:
                changed = []
            if self.lp_pending in changed:
                self.lp_pending = None
            recent_end = self.history_ended and time.time() - self.history_ended < 300
            if recent_end and (new == old or self.lp_pending):
                self.history_next = time.time() + 20   # la partida (o su LP) aun no aparece: se mira otra vez
            else:
                self.history_dirty = False
                self.lp_pending = None
            if (self.cfg.get("rivales_dificiles", True) or self.cfg.get("info_jugadores", True)) and not self.rivals_busy:
                self.rivals_busy = True
                threading.Thread(target=self.fill_rivals, args=(puuid,), daemon=True).start()
            if first and stats:
                log(T(f"Leí tu historial: {sum(v[1] for v in stats.values())} partidas recientes en la Grieta.",
                      f"Read your match history: {sum(v[1] for v in stats.values())} recent Summoner's Rift games."))
            self.check_rest()
        except Exception as e:
            self.history_next = time.time() + 60
            if not self.history_at:
                log(T(f"No pude leer tu historial de partidas ({e}).", f"Couldn't read your match history ({e})."))
        finally:
            self.history_busy = False

    def fill_rivals(self, puuid):
        """Lee de fondo, poco a poco, contra quien jugaste cada partida (nunca durante la seleccion)."""
        try:
            while True:
                if getattr(self, "last_phase", None) in ("ReadyCheck", "ChampSelect"):
                    time.sleep(10)
                    continue
                if self.rivals.update(self.lcu, self.history, puuid, limit=5) < 5:
                    break
                time.sleep(1)
        except Exception:
            pass
        finally:
            self.rivals_busy = False

    def rival_record(self, vs, opgg_pos=None):
        """(victorias, partidas) tuyas contra ese rival de linea, o None si hay pocas."""
        if not vs or not self.cfg.get("rivales_dificiles", True):
            return None
        w, g = self.rivals.record(opgg_pos).get(vs) or self.rivals.record().get(vs) or (0, 0)
        return (w, g) if g >= 3 else None

    # ---- duo: amigos en tu sala
    def watch_lobby(self):
        if time.time() < self.lobby_next or not self.cfg.get("duo", True):
            self.duo = None if not self.cfg.get("duo", True) else self.duo
            return
        self.lobby_next = time.time() + 3
        lob = self.lcu.get("/lol-lobby/v2/lobby") or {}
        me = lob.get("localMember") or {}
        others = [m for m in lob.get("members") or [] if m.get("puuid") != me.get("puuid")]
        if not others or not self.cfg.get("duo", True):
            self.duo = None
            return
        members = [{"puuid": m.get("puuid"), "id": m.get("summonerId"),
                    "name": m.get("gameName") or m.get("summonerName") or "?",
                    "pos": LCU_TO_OPGG.get((m.get("firstPositionPreference") or "").upper())} for m in others]
        mine = LCU_TO_OPGG.get((me.get("firstPositionPreference") or "").upper())
        clash = next((m for m in members if mine and m["pos"] == mine), None)
        self.duo = {"members": members, "clash": mine if clash else None, "clash_with": clash["name"] if clash else None}
        key = (mine, clash["name"]) if clash else None
        if key and key != getattr(self, "_clash_logged", None):
            log(T(f"Tú y {clash['name']} eligieron la misma línea principal ({LANE_NAMES.get({v: k for k, v in LCU_TO_OPGG.items()}[mine], mine)}): "
                  f"cambia una de las dos para no pisarse.",
                  f"You and {clash['name']} picked the same main role ({mine}): change one so you don't overlap."))
        self._clash_logged = key

    def duo_in_select(self, s, cell):
        """Tu amigo en la seleccion: (campeon que lleva o mira, su linea, su nombre) o None."""
        if not self.duo:
            return None
        for m in self.duo["members"]:
            p = next((p for p in s["myTeam"] if p["cellId"] != cell and (
                (m["puuid"] and p.get("puuid") == m["puuid"]) or (m["id"] and p.get("summonerId") == m["id"]))), None)
            if p:
                return (p.get("championId") or p.get("championPickIntent") or 0,
                        LCU_TO_OPGG.get((p.get("assignedPosition") or "").upper()), m["name"])
        return None

    # ---- jugadores de tu partida
    def scout_worker(self):
        try:
            while self.scout_q:
                info = self.scout_q.pop(0)
                pu = info["puuid"]
                try:
                    if not info.get("name"):
                        sm = self.lcu.get(f"/lol-summoner/v2/summoners/puuid/{pu}") or {}
                        info["name"] = (f"{sm['gameName']}#{sm.get('tagLine', '')}".rstrip("#")
                                        if sm.get("gameName") else sm.get("displayName"))
                    info["ranked"] = (self.lcu.get(f"/lol-ranked/v1/ranked-stats/{pu}") or {}).get("queueMap") or {}
                    raw = self.lcu.get(f"/lol-match-history/v1/products/lol/{pu}/matches?begIndex=0&endIndex=19") or {}
                    info["games"] = X.scout_games(raw, pu)
                except Exception:
                    info.setdefault("games", [])
                info["at"] = time.time()
                self.scout[pu] = info
        finally:
            self.scout_busy = False

    def players_view(self, key, ents, queue=None):
        """Tarjetas de los jugadores (se descargan de fondo; las que faltan salen como 'cargando')."""
        now = time.time()
        queued = {i["puuid"] for i in self.scout_q}
        for e in ents:
            have = self.scout.get(e["puuid"])
            if (not have or now - have["at"] > 900) and e["puuid"] not in queued:
                self.scout_q.append({"puuid": e["puuid"], "name": e.get("name")})
        if self.scout_q and not self.scout_busy:
            self.scout_busy = True
            threading.Thread(target=self.scout_worker, daemon=True).start()
        out = []
        for e in ents:
            info = self.scout.get(e["puuid"])
            if not info:
                out.append({"puuid": e["puuid"], "name": e.get("name") or "…", "champ": e["champ"],
                            "ally": e["ally"], "lane": e.get("lane"), "loading": True})
                continue
            if e.get("name") and not info.get("name"):
                info["name"] = e["name"]
            try:
                card = X.player_card(self, info, e["champ"], e["ally"], e.get("lane"), queue, self.rivals)
            except Exception as ex:
                log(f"No pude revisar a un jugador: {ex}")
                continue
            out.append(card)
            lk = (key, e["puuid"])
            if lk not in self.scout_logged and (card["met"] or card["verdict"]) and e["champ"]:
                self.scout_logged.add(lk)
                who = (T("Aliado", "Ally") if e["ally"] else T("Rival", "Enemy")) + f" {card['name']} ({self.name(e['champ'])})"
                bits = [f["t"] for f in card["flags"] if f["g"]][:2]
                if card["met"]:
                    bits.insert(0, card["met"]["text"].rstrip("."))
                if bits:
                    log(f"{who}: " + "; ".join(bits) + ".")
        if len(self.scout_logged) > 300:
            self.scout_logged = set(list(self.scout_logged)[-100:])
        return out

    def scout_in_game(self):
        """En la pantalla de carga y en partida: tus aliados y tambien los enemigos."""
        if not self.cfg.get("info_jugadores", True):
            return
        if time.time() >= self.scout_next:
            self.scout_next = time.time() + 5
            gd = (self.lcu.get("/lol-gameflow/v1/session") or {}).get("gameData") or {}
            gid, q = gd.get("gameId"), gd.get("queue") or {}
            if not gid or q.get("gameMode") == "CHERRY":
                self.scout_entries = None
                return
            me = (self.lcu.get("/lol-summoner/v1/current-summoner") or {}).get("puuid")
            t1, t2 = gd.get("teamOne") or [], gd.get("teamTwo") or []
            mine, theirs = (t1, t2) if any(p.get("puuid") == me for p in t1) else (t2, t1)
            ent = lambda p, ally: {"puuid": p["puuid"], "ally": ally, "champ": p.get("championId") or 0,
                                   "lane": LCU_TO_OPGG.get((p.get("selectedPosition") or "").upper()),
                                   "name": None}   # se lee su Riot ID (nombre#tag)
            ents = [ent(p, True) for p in mine if p.get("puuid") and p["puuid"] != me] + \
                   [ent(p, False) for p in theirs if p.get("puuid")]
            self.scout_entries = (gid, ents, q.get("id"))
        if self.scout_entries:
            gid, ents, qid = self.scout_entries
            self.view["players"] = self.players_view(("game", gid), ents, qid)

    def make_plan(self, cid, opgg_pos, vs, enemies):
        try:
            plan = X.game_plan(self, cid, opgg_pos, vs, enemies)
        except Exception as e:
            log(f"No pude preparar el plan de partida: {e}")
            plan = None
        self.game_plan = plan
        if plan:
            log(T("Plan de partida: ", "Game plan: ") + " ".join(f"{k['t']}: {k['v']}" for k in plan["keys"]))

    def post_game(self, g):
        """Acaba de terminar una partida: resumen con un consejo y, si era clasificatoria, su LP."""
        if g["queue"] in X.RANKED_QUEUES and self.history_ended:
            self.lp_pending = X.RANKED_QUEUES[g["queue"]]
        if not self.cfg.get("resumen_partida", True):
            return
        try:
            s = X.game_summary(self, g)
        except Exception as e:
            log(f"No pude hacer el resumen de la partida: {e}")
            return
        if s:
            self.last_game = s
            log(X.summary_log(self, s))

    def check_rest(self):
        """3 derrotas seguidas (sin un descanso largo entre medias): se sugiere un descanso."""
        streak, newer = 0, None
        for x in self.history:
            if not x["queue"] or x["queue"] <= 0 or x["queue"] >= 3000:   # personalizadas y practica
                continue
            if newer is not None and newer - (x["when"] + x["secs"]) > 3600:
                break   # paso mas de 1 h entre partidas: es otra sesion
            if x["win"]:
                break
            streak += 1
            newer = x["when"]
        last = self.history[0] if self.history else None
        recent = last and time.time() - (last["when"] + last["secs"]) < 2 * 3600
        if self.cfg.get("aviso_descanso", True) and streak >= 3 and recent:
            self.rest_hint = {"losses": streak, "game": last["id"]}
            if self.rest_logged != last["id"]:
                self.rest_logged = last["id"]
                log(T(f"Llevas {streak} derrotas seguidas. Un descanso de 10-15 minutos suele ayudar.",
                      f"That's {streak} losses in a row. A 10-15 minute break usually helps."))
        else:
            self.rest_hint = None

    def personal(self, cid):
        """(ajuste, (victorias, partidas)): cuanto mejor o peor te va A TI con ese campeon."""
        if not self.cfg.get("historial_propio", True):
            return 0.0, None
        w, g = self.my_stats.get(cid, (0, 0))
        if g < 3:
            return 0.0, None
        # con pocas partidas pesa poco; con 30 o mas, pesa la mitad de tu diferencia con el 50 %
        adj = (smooth(w, g, 10) - 0.5) * min(g, 30) / 30 * 0.5
        return max(-0.04, min(0.04, adj)), (w, g)   # como mucho 4 puntos: no tapa un matchup muy malo

    # ---- lo que necesita tu equipo y tu pareja de la linea de abajo
    def team_needs(self, ctx):
        allies = [c for c in ctx.get("allies") or () if c]
        if not self.cfg.get("composicion_equipo", True) or len(allies) < 2:
            return None
        ap = ad = 0.0
        tank = False
        for a in allies:
            i = self.champ_info(a)
            if i["dmg"] == "kMagic": ap += 1
            elif i["dmg"] == "kPhysical": ad += 1
            elif i["dmg"] == "kMixed": ap += .5; ad += .5
            tank = tank or "tank" in i["roles"]
        n = len(allies)
        want = "kMagic" if ad >= max(2, n - .5) else "kPhysical" if ap >= max(2, n - .5) else None
        want_tank = n >= 3 and not tank and ctx.get("opgg_pos") in ("TOP", "JUNGLE", "SUPPORT")
        return {"dmg": want, "tank": want_tank} if (want or want_tank) else None

    def comp_bonus(self, cid, needs):
        if not needs:
            return 0.0, []
        i, b, notes = self.champ_info(cid), 0.0, []
        if needs["dmg"]:
            if i["dmg"] == needs["dmg"]:
                b += 0.02
                notes.append(T("da el daño mágico que le falta a tu equipo", "adds the magic damage your team lacks")
                             if needs["dmg"] == "kMagic" else
                             T("da el daño físico que le falta a tu equipo", "adds the physical damage your team lacks"))
            elif i["dmg"] == "kMixed":
                b += 0.01
            elif i["dmg"]:
                b -= 0.01
        if needs["tank"] and "tank" in i["roles"]:
            b += 0.015
            notes.append(T("es el tanque que le falta a tu equipo", "is the tank your team lacks"))
        return b, notes

    def partner(self, ctx):
        """ADC o support: tu compañero de linea (campeon, su linea) si ya eligio o esta mirando uno."""
        pos = ctx.get("opgg_pos")
        if not self.cfg.get("sinergia", True) or pos not in ("ADC", "SUPPORT"):
            return None
        other = "SUPPORT" if pos == "ADC" else "ADC"
        cid = (ctx.get("ally_lanes") or {}).get(other)
        return (cid, other) if cid else None

    def partners(self, ctx):
        """Con quien se busca sinergia: tu pareja de bot y tu amigo de la sala (duo).
        [(campeon, su linea, nombre del amigo o None)]"""
        out = []
        part = self.partner(ctx)
        if part:
            out.append((part[0], part[1], None))
        duo = ctx.get("duo")
        if duo and duo[0] and duo[1] and duo[1] != ctx.get("opgg_pos") and self.cfg.get("duo", True):
            if not any(p[0] == duo[0] for p in out):
                out.append((duo[0], duo[1], duo[2]))
            else:
                out = [(duo[0], duo[1], duo[2])]
        return out

    def adjustments(self, ctx, cands, table):
        """Ajustes al win rate de cada candidato (tu historial, tu equipo, tu pareja) y sus motivos."""
        needs = self.team_needs(ctx)
        syn = {}   # candidato -> (fila de op.gg, campeon del compañero, nombre del amigo)
        for pc, plane, friend in self.partners(ctx):
            for r in self.stats.synergies(pc, plane):
                if r.get("synergy_position") == ctx["opgg_pos"] and r.get("play", 0) >= 200:
                    c = r["synergy_champion_id"]
                    if c not in syn or r["win"] / r["play"] > syn[c][0]["win"] / syn[c][0]["play"]:
                        syn[c] = (r, pc, friend)
        adj, notes = {}, {}
        for c in cands:
            d, n = 0.0, []
            pb, rec = self.personal(c)
            if rec:
                d += pb
                if pb > 0.003:
                    n.append(T(f"tú ganas el {rec[0] / rec[1]:.0%} con él ({rec[1]} partidas)",
                               f"you win {rec[0] / rec[1]:.0%} with it ({rec[1]} games)"))
            cb, cn = self.comp_bonus(c, needs)
            d += cb
            n += cn
            hit = syn.get(c)
            if hit and c in table:
                row, pc, friend = hit
                together = smooth(row["win"], row["play"], 200)
                sb = max(-0.02, min(0.02, (together - table[c].get("win_rate", 0.5)) * 0.5))
                d += sb
                if sb >= 0.004:
                    who = T(f"el {self.name(pc)} de {friend}", f"{friend}'s {self.name(pc)}") if friend else T(
                        f"tu {self.name(pc)}", f"your {self.name(pc)}")
                    n.append(T(f"combina bien con {who} (ganan el {together:.1%} juntos)",
                               f"pairs well with {who} ({together:.1%} win rate together)"))
            adj[c], notes[c] = d, n
        return adj, notes

    # ---- aviso de matchup dificil
    def matchup_warning(self, cid, opgg_pos, vs):
        if not self.cfg.get("aviso_matchup", True) or not vs:
            return None
        row = next((r for r in self.stats.counters(cid, opgg_pos) if r.get("champion_id") == vs), None)
        rec = self.rival_record(vs, opgg_pos)
        mine_bad = rec and rec[0] / rec[1] <= 0.34
        if (not row or row.get("play", 0) < 100) and not mine_bad:
            return None
        wr = smooth(row["win"], row["play"], 100) if row and row.get("play", 0) >= 100 else 0.5
        if wr >= self.cfg.get("matchup_dificil", 0.47) and not mine_bad:
            return None
        tips = []
        if mine_bad:
            tips.append(T(f"Tú le has ganado a {self.name(vs)} solo {rec[0]} de {rec[1]} veces: juega seguro y pide ayuda a tu jungla.",
                          f"You've only beaten {self.name(vs)} {rec[0]} of {rec[1]} times: play safe and ask your jungler for help."))
        rv = self.champ_info(vs)
        if rv["dmg"] == "kMagic":
            tips.append(T("Su daño es mágico: compra resistencia mágica pronto (por ejemplo, Botas de Mercurio).",
                          "Their damage is magic: buy magic resist early (e.g. Mercury's Treads)."))
        elif rv["dmg"] == "kPhysical":
            tips.append(T("Su daño es físico: compra armadura pronto (por ejemplo, Botas de Acero Reforzado).",
                          "Their damage is physical: buy armor early (e.g. Plated Steelcaps)."))
        role = next((x for x in rv["roles"] if x in CLASS_TIPS), None)
        if role:
            tips.append(T(*CLASS_TIPS[role]))
        try:
            rates = {g["game_length"]: g["rate"] for g in (self.stats.build(cid, opgg_pos) or {}).get("game_lengths") or []}
            early, late = rates.get(25) or rates.get(0), rates.get(40) or rates.get(35)
            if early and late and late - early >= 0.015:
                tips.append(T("Tu campeón mejora en partidas largas: no fuerces peleas, farmea y espera tu momento.",
                              "Your champion gets stronger in long games: don't force fights, farm and wait."))
            elif early and late and early - late >= 0.015:
                tips.append(T("Tu campeón es más fuerte al principio: busca ventaja antes del minuto 25.",
                              "Your champion is stronger early: look for an advantage before minute 25."))
        except Exception:
            pass
        if row and row.get("play", 0) >= 100 and wr < self.cfg.get("matchup_dificil", 0.47):
            log(T(f"Matchup difícil: {self.name(cid)} solo le gana a {self.name(vs)} el {wr:.1%} de las veces. "
                  f"Consejos: {' '.join(tips)}",
                  f"Hard matchup: {self.name(cid)} only beats {self.name(vs)} {wr:.1%} of the time. "
                  f"Tips: {' '.join(tips)}"))
        else:
            wr = None
            log(T(f"Rival difícil para ti: {self.name(vs)}. Consejos: {' '.join(tips)}",
                  f"A hard opponent for you: {self.name(vs)}. Tips: {' '.join(tips)}"))
        return {"vs": vs, "wr": wr, "tips": tips[:3], "mine": list(rec) if rec else None}

    # ---- ARAM: el mejor campeon entre el tuyo y el banco
    def aram(self, s, me):
        if not self.cfg.get("aram_auto", True) or time.time() < self.aram_next:
            return
        self.aram_next = time.time() + 1.0
        mine = me.get("championId") or 0
        if not mine:
            return
        try:
            table = self.stats.aram_table()
        except Exception as e:
            self.aram_next = time.time() + 15
            log(T(f"No pude leer las estadísticas de ARAM ({e}).", f"Couldn't read ARAM stats ({e})."))
            return
        mains = set(self.mains())

        def wr(c):
            w, p = table.get(c, (0.5, 0))
            return smooth(w * p, p)

        score = lambda c: wr(c) + (0.02 if c in mains else 0)   # tus mains tienen un poco de ventaja
        fails = self.__dict__.setdefault("_aram_fail_count", {})
        bench = [b.get("championId") for b in s.get("benchChampions") or []
                 if b.get("championId") in table and fails.get(b.get("championId"), 0) < 3]
        best = max(bench, key=score, default=None)
        if best and score(best) >= score(mine) + 0.01:
            try:
                self.lcu.post(f"/lol-champ-select/v1/session/bench/swap/{best}")
                log(T(f"ARAM: cambié {self.name(mine)} por {self.name(best)} del banco "
                      f"(gana el {wr(best):.1%} contra {wr(mine):.1%}).",
                      f"ARAM: swapped {self.name(mine)} for {self.name(best)} from the bench "
                      f"({wr(best):.1%} vs {wr(mine):.1%} win rate)."))
                self.aram_next = time.time() + 2
            except Exception:
                fails[best] = fails.get(best, 0) + 1
            return
        self.view.update(pick=mine, hover=mine,
                         reason=T(f"en ARAM gana el {wr(mine):.1%} de sus partidas",
                                  f"wins {wr(mine):.1%} of its ARAM games"))
        if (self.cfg.get("aram_reroll", True) and not self.aram_rerolled and mine not in mains
                and (s.get("rerollsRemaining") or 0) > 0 and wr(mine) < 0.49):
            self.aram_rerolled = True
            try:
                self.lcu.post("/lol-champ-select/v1/session/my-selection/reroll")
                log(T(f"ARAM: {self.name(mine)} gana poco ({wr(mine):.1%}) y nada del banco es mejor: lo cambié al azar.",
                      f"ARAM: {self.name(mine)} wins little ({wr(mine):.1%}) and nothing on the bench is better: rerolled."))
            except Exception as e:
                log(T(f"ARAM: no pude cambiar el campeón al azar ({e}).", f"ARAM: couldn't reroll ({e})."))

    # ---- Arena: aumentos recomendados (se eligen dentro de la partida; aqui solo se muestran)
    def arena_augments(self, cid):
        if self.augments_for == cid:
            return
        self.augments_for = cid
        try:
            groups = (self.stats.arena_build(cid) or {}).get("augment_group") or []
            info = {a["id"]: a for a in self.lcu.get("/lol-game-data/assets/v1/cherry-augments.json") or []}
        except Exception as e:
            log(T(f"No pude leer los aumentos de Arena ({e}).", f"Couldn't read Arena augments ({e})."))
            return
        by_rarity = {}
        for gr in groups:
            for a in gr.get("augments") or []:
                meta = info.get(a.get("id"))
                if meta and a.get("play"):
                    by_rarity.setdefault(meta.get("rarity"), []).append((smooth(a.get("win", 0), a["play"], 200), a, meta))
        out = []
        for rk, label in (("kSilver", ("Plata", "Silver")), ("kGold", ("Oro", "Gold")),
                          ("kPrismatic", ("Prismático", "Prismatic"))):
            rows = by_rarity.get(rk) or []
            if not rows:
                continue
            top = max(a["play"] for _, a, _ in rows)
            rows = sorted((x for x in rows if x[1]["play"] >= top * 0.05), key=lambda x: -x[0])[:3]
            out.append({"rarity": T(*label), "list": [{"id": a["id"], "name": m.get("nameTRA") or str(a["id"]),
                                                        "icon": m.get("augmentSmallIconPath"), "wr": sc}
                                                       for sc, a, m in rows]})
        self.view["augments"] = out or None
        if out:
            log(T(f"Aumentos recomendados para {self.name(cid)} en Arena: ", f"Recommended Arena augments for {self.name(cid)}: ")
                + "; ".join(f"{g['rarity']}: {', '.join(x['name'] for x in g['list'])}" for g in out) + ".")

    # ---- reloj del cliente: ningun ajuste puede hacer que se te pase el turno
    SAFETY = 3.0   # segundos de margen antes de que el cliente cierre el turno

    def time_left(self):
        """Segundos utiles que quedan del turno actual (ya con margen), o None si el cliente no da reloj."""
        if self.phase_end is None:
            return None
        return max(0.0, self.phase_end - time.time() - self.SAFETY)

    def capped(self, secs):
        """'secs' recortado para que quepa en lo que queda del turno."""
        left = self.time_left()
        return float(secs) if left is None else min(float(secs), left)

    # ---- 3 opciones para que elijas (si no eliges a tiempo, se toma la primera)
    phone_ready = staticmethod(lambda: False)   # lo cambia la app: hay un celular vinculado y conectado

    def offer_seconds(self):
        phone = self.phone_ready()
        if not self.cfg.get("dar_opciones", True) and not phone:
            return 0
        secs = max(0.0, float(self.cfg.get("opciones_segundos", 10)))
        if phone:   # da tiempo a sacar el celular (el reloj del cliente igual pone el limite)
            secs = max(secs, float(self.cfg.get("movil_segundos", 25)))
        return secs

    def offer(self, kind, action_id, options):
        """Muestra las opciones y devuelve el campeon elegido, o None mientras corre la cuenta atras.
        options: [(campeon, motivo)] con la mejor primero."""
        secs = self.offer_seconds()
        if secs <= 0 or len(options) < 2:
            return options[0] if options else None
        st = self.offer_state
        if not st or st["action"] != action_id or st["kind"] != kind:
            fit = self.capped(secs)
            if fit < 1:
                log(f"Ya casi se acaba el turno: tomo la mejor opción, {self.name(options[0][0])}.")
                return options[0]
            st = self.offer_state = {"kind": kind, "action": action_id, "options": options[:3],
                                     "deadline": time.time() + fit, "seconds": fit, "picked": None, "auto": False}
            names = ", ".join(self.name(c) for c, _ in st["options"])
            short = f" (el cliente solo deja {fit:.0f} s)" if fit < secs else ""
            log(f"{'Baneo' if kind == 'ban' else 'Campeón'}: elige una de estas opciones en la ventana "
                f"({names}). Si no eliges en {fit:.0f} s{short}, tomo {self.name(st['options'][0][0])}.")
        elif self.phase_end is not None:
            # si el reloj del cliente se adelanta, la cuenta atras tambien
            st["deadline"] = min(st["deadline"], self.phase_end - self.SAFETY)
        self.view["choice"] = {"kind": kind, "seconds": st["seconds"],
                               "left": max(0.0, st["deadline"] - time.time()), "picked": st["picked"], "auto": st["auto"],
                               "options": [{"id": c, "why": why} for c, why in st["options"]],
                               "vs": getattr(self, "_live_vs", None) if kind == "pick" else None,
                               "lane": getattr(self, "_live_lane", None) if kind == "pick" else None}
        if st["picked"]:
            return next(o for o in st["options"] if o[0] == st["picked"])
        if time.time() >= st["deadline"]:
            st["picked"] = st["options"][0][0]
            st["auto"] = True
            self.view["choice"].update(picked=st["picked"], auto=True)
            log(f"No elegiste a tiempo: tomo la mejor opción, {self.name(st['picked'])}.")
            return st["options"][0]
        return None

    def user_choose(self, cid, phone=False):
        """El usuario eligio una de las opciones en la ventana (o en el celular)."""
        st = self.offer_state
        if not st or st["picked"] or cid not in [c for c, _ in st["options"]]:
            return False
        st["picked"] = cid
        log(f"Elegiste a {self.name(cid)} desde el celular." if phone else f"Elegiste a {self.name(cid)}.")
        return True

    def end_offer(self):
        self.offer_state = None
        self.view["choice"] = None

    # ---- fases
    def tick(self):
        phase = self.last_phase = self.lcu.get("/lol-gameflow/v1/gameflow-phase")
        self.stats.local.cached_only = False
        self.track_games(phase)
        self.live.poll(phase == "InProgress")
        if phase != "ReadyCheck":
            self.rc_notified = False
        elif not self.rc_notified:
            self.rc_notified = True
            if self.cfg.get("notificaciones", True):
                X.notify("LoL Buddy", T("¡Partida encontrada!", "Match found!") + " " + (
                    T("La acepto por ti.", "I'm accepting it for you.") if self.cfg.get("auto_accept", True)
                    else T("Acéptala en el cliente.", "Accept it in the client.")))
        if phase == "ReadyCheck":
            if self.cfg.get("auto_accept", True):
                rc = self.lcu.get("/lol-matchmaking/v1/ready-check") or {}
                if rc.get("playerResponse") == "None":
                    # El cliente da ~10 s para aceptar: nunca se espera mas alla de los 6 s.
                    waited = rc.get("timer") if isinstance(rc.get("timer"), (int, float)) else 0
                    time.sleep(max(0.0, min(float(self.cfg.get("accept_delay_seconds", 1)), 6 - waited)))
                    self.lcu.post("/lol-matchmaking/v1/ready-check/accept")
                    log("Partida encontrada: la acepté por ti.")
        elif phase == "ChampSelect":
            self.champ_select()
        else:
            if phase in ("Lobby", "Matchmaking"):
                try:
                    self.watch_lobby()
                except Exception:
                    self.duo = None
            if self.done_actions or self.loadout_for:
                log("Selección terminada. Listo para la siguiente partida.")
            view = self.view
            self.reset()
            if phase in ("GameStart", "InProgress", "Reconnect"):
                self.view = view  # la interfaz sigue mostrando tu campeon durante la partida
                try:
                    self.from_game()
                except Exception as e:
                    log(f"No pude leer la partida en curso: {e}")
                try:
                    self.scout_in_game()
                except Exception:
                    pass
                key = (view.get("pick"), view.get("vs"))
                if key[0] and key != self.plan_for and self.cfg.get("plan_partida", True) and self.mode != "CHERRY" \
                        and view.get("mode") not in ("ARAM", "KIWI", "CHERRY"):
                    self.plan_for = key
                    threading.Thread(target=self.make_plan, daemon=True, args=(
                        key[0], view.get("lane") if view.get("lane") != "BLIND" else None, key[1],
                        [e for e in view.get("enemies") or [] if e])).start()

    def from_game(self):
        """Si abres el programa (o se reconecta) con la partida ya empezada: lee los equipos de la
        partida, muestra tu campeon y tu rival y pone el set de objetos contra ese equipo."""
        gd = (self.lcu.get("/lol-gameflow/v1/session") or {}).get("gameData") or {}
        gid = gd.get("gameId")
        if not gid or self.game_seen == gid:
            return
        puuid = (self.lcu.get("/lol-summoner/v1/current-summoner") or {}).get("puuid")
        t1, t2 = gd.get("teamOne") or [], gd.get("teamTwo") or []
        mine, theirs = (t1, t2) if any(p.get("puuid") == puuid for p in t1) else (t2, t1)
        me = next((p for p in mine if p.get("puuid") == puuid), None)
        cid = (me or {}).get("championId") or next(
            (p.get("championId") for p in gd.get("playerChampionSelections") or [] if p.get("puuid") == puuid), 0)
        if not me or not cid:
            return  # aun no hay datos; se reintenta en el siguiente segundo
        self.game_seen = gid
        opgg_pos = LCU_TO_OPGG.get((me.get("selectedPosition") or "").upper())
        enemies = {p.get("championId") for p in theirs if p.get("championId", 0) > 0}
        v = self.view
        same = v.get("pick") == cid and v.get("items") and set(v.get("enemies") or []) - {0} == enemies
        if same:
            return  # ya lo hicimos durante la seleccion de campeon
        log(f"Ya estás en partida: juegas {self.name(cid)} contra "
            f"{', '.join(self.name(e) for e in enemies) or 'equipo desconocido'}.")
        pos_for_stats = opgg_pos or self.stats.main_position(cid)
        try:
            vs = self.enemy_laner(pos_for_stats, enemies)
        except Exception:
            vs = None
        v.update(lane=opgg_pos or "BLIND", pick=cid, hover=cid, vs=vs,
                 reason=(v.get("reason") if v.get("pick") == cid and v.get("reason_vs") == vs
                         else self.matchup_reason(cid, pos_for_stats, vs) if vs else "ya estabas en partida"),
                 reason_vs=vs,
                 allies=[{"id": p.get("championId") or 0, "me": p is me,
                          "lane": LCU_TO_OPGG.get((p.get("selectedPosition") or "").upper())} for p in mine],
                 enemies=[p.get("championId") or 0 for p in theirs])
        try:
            v["skills"] = self.skill_plan(cid, self.stats.build(cid, pos_for_stats, vs) or {})
        except Exception as e:
            log(f"No pude leer el orden de habilidades: {e}")
        if self.cfg.get("auto_items", True) or self.style_of(cid):
            try:
                self.set_items(cid, opgg_pos, enemies)
            except Exception as e:
                log(f"No pude poner el set de objetos: {e}")

    def champ_select(self):
        s = self.lcu.get("/lol-champ-select/v1/session")
        if not s:
            return
        cell = s["localPlayerCellId"]
        me = next((p for p in s["myTeam"] if p["cellId"] == cell), None)
        if not me:
            return
        pos = (me.get("assignedPosition") or "").upper()
        opgg_pos = LCU_TO_OPGG.get(pos)
        if not self.announced:
            log(f"Empezó la selección de campeón. Tu línea: {LANE_NAMES.get(pos, 'sin línea (blind)')}.")
            self.announced = True
            self.game_plan = self.plan_for = None

        if self.mode is None:
            try:
                gd = (self.lcu.get("/lol-gameflow/v1/session") or {}).get("gameData") or {}
                self.mode = (gd.get("queue") or {}).get("gameMode") or ""
                self.queue_id = (gd.get("queue") or {}).get("id")
            except Exception:
                self.mode = ""
            if s.get("benchEnabled") and self.mode not in ("ARAM", "KIWI"):
                self.mode = "ARAM"
            self.view["mode"] = self.mode
            if self.mode in ("ARAM", "KIWI"):
                log(T("Es ARAM: si en el banco hay un campeón mejor que el tuyo, lo cambio.",
                      "It's ARAM: if the bench has a better champion than yours, I'll swap."))
            elif self.mode == "CHERRY":
                log(T("Es Arena: elijo con las estadísticas de Arena y te muestro los mejores aumentos.",
                      "It's Arena: I pick with Arena stats and show you the best augments."))
        if s.get("benchEnabled") and self.cfg.get("auto_pick", True):
            self.aram(s, me)

        actions = [a for group in s.get("actions", []) for a in group]
        if self.seat and self.seat != (cell, pos):
            self.seat_changed(self.seat, cell, pos, me, actions)
        self.seat = (cell, pos)
        banned = set(s.get("bans", {}).get("myTeamBans", []) + s.get("bans", {}).get("theirTeamBans", []))
        banned |= {a["championId"] for a in actions if a["type"] == "ban" and a["completed"]}
        enemies = {p["championId"] for p in s.get("theirTeam", [])}
        enemies |= {a["championId"] for a in actions
                    if a["type"] == "pick" and a["completed"] and not a.get("isAllyAction", True)}
        allies = {p["championId"] for p in s["myTeam"] if p["cellId"] != cell}
        ally_intent = allies | {p.get("championPickIntent", 0) for p in s["myTeam"] if p["cellId"] != cell}
        taken = allies | enemies | {a["championId"] for a in actions if a["type"] == "pick" and a["completed"]}
        for st in (banned, enemies, allies, ally_intent, taken):
            st.discard(0)

        timer = s.get("timer") or {}
        timer_phase = timer.get("phase", "")
        left_ms = timer.get("adjustedTimeLeftInPhase")
        self.phase_end = (time.time() + left_ms / 1000
                          if isinstance(left_ms, (int, float)) and left_ms > 0 and not timer.get("isInfinite")
                          else None)
        # En que momento de la seleccion estamos (para el titulo de la interfaz)
        my_locked = any(a["type"] == "pick" and a["actorCellId"] == cell and a["completed"] for a in actions)
        if timer_phase == "FINALIZATION":
            stage = "final"
        elif my_locked:
            stage = "locked"
        elif timer_phase == "PLANNING":
            stage = "planning"
        elif any(a["type"] == "ban" and a.get("isInProgress") for a in actions):
            stage = "bans"
        else:
            stage = "picks"
        bans_s = s.get("bans") or {}
        ally_bans = list(bans_s.get("myTeamBans") or [])
        enemy_bans = list(bans_s.get("theirTeamBans") or [])
        for a in actions:
            if a["type"] == "ban" and a["completed"] and a.get("championId"):
                (ally_bans if a.get("isAllyAction", True) else enemy_bans).append(a["championId"])
        dedup = lambda xs: [x for i, x in enumerate(xs) if x and x > 0 and x not in xs[:i]]
        self.view.update(
            stage=stage, ally_bans=dedup(ally_bans), enemy_bans=dedup(enemy_bans),
            lane=opgg_pos or "BLIND", timer=timer_phase,
            # Solo campeones ya bloqueados (lo que alguien solo "mira" confunde)
            allies=[{"id": p.get("championId") or 0,
                     "me": p["cellId"] == cell, "lane": LCU_TO_OPGG.get((p.get("assignedPosition") or "").upper())}
                    for p in s["myTeam"]],
            enemies=[p.get("championId") or 0 for p in s.get("theirTeam", [])],
            bans=sorted(banned))
        # Lo que lleva cada aliado (bloqueado o mirando): para la composicion y la pareja de bot
        ally_lanes = {}
        for p in s["myTeam"]:
            lane = LCU_TO_OPGG.get((p.get("assignedPosition") or "").upper())
            c = p.get("championId") or p.get("championPickIntent") or 0
            if p["cellId"] != cell and lane and c:
                ally_lanes[lane] = c
        duo = self.duo_in_select(s, cell)
        self.view["duo"] = {"champ": duo[0], "lane": duo[1], "name": duo[2]} if duo else None
        if self.cfg.get("info_jugadores", True) and self.mode != "CHERRY":
            # Solo tus aliados: los nombres de los enemigos no se ven hasta la pantalla de carga
            ents = [{"puuid": p.get("puuid"), "ally": True,
                     "champ": p.get("championId") or p.get("championPickIntent") or 0,
                     "lane": LCU_TO_OPGG.get((p.get("assignedPosition") or "").upper()),
                     "name": f"{p['gameName']}#{p.get('tagLine', '')}".rstrip("#") if p.get("gameName") else None}
                    for p in s["myTeam"] if p["cellId"] != cell and p.get("puuid")]
            self.view["players"] = self.players_view(("cs", s.get("gameId")), ents, self.queue_id)
        ctx = dict(pos=pos, opgg_pos=opgg_pos, banned=banned, taken=taken, duo=duo,
                   ally_intent=ally_intent, enemies=enemies, allies=allies, ally_lanes=ally_lanes)
        self.prefetch_counters(enemies)
        self.prefetch_extra(ctx)
        # En los ultimos segundos del turno se decide solo con lo ya descargado: si te cambian
        # de linea u orden al final, no se pierde el turno esperando a internet.
        self.stats.local.cached_only = self.phase_end is not None and self.phase_end - time.time() < 8
        my_actions = [a for a in actions if a["actorCellId"] == cell and not a["completed"]
                      and a["id"] not in self.done_actions]
        # Si bloqueaste o baneaste a mano en el cliente, se quitan las opciones de la ventana
        if self.offer_state and self.offer_state["action"] not in {a["id"] for a in my_actions}:
            self.end_offer()
        for a in my_actions:
            # En PLANNING el cliente marca el ban "en curso" pero aun no deja banear.
            if (a["type"] == "ban" and a["isInProgress"] and timer_phase != "PLANNING"
                    and self.cfg.get("auto_ban", True)):
                self.do_ban(a, ctx)
            elif a["type"] == "pick" and self.cfg.get("auto_pick", True):
                self.do_pick(a, me, ctx)

        if my_locked and me.get("championId") and self.cfg.get("skin_aleatoria", True):
            self.random_skin(me)
        if self.mode == "CHERRY":
            # Arena: sin runas ni linea; los aumentos se eligen en la partida (aqui se recomiendan)
            if my_locked and me.get("championId"):
                self.view.update(pick=me["championId"], hover=me["championId"])
                self.arena_augments(me["championId"])
            return
        if me.get("championId"):
            pick_pending = any(a["type"] == "pick" and a["id"] not in self.done_actions for a in my_actions)
            # Runas, hechizos y objetos SI van a internet (necesitan los datos de tu linea), pero si tu
            # pick sigue pendiente en los ultimos segundos se dejan para despues: primero bloquear.
            if not (self.stats.local.cached_only and pick_pending):
                self.stats.local.cached_only = False
                self.set_loadout(me["championId"], opgg_pos, enemies)
                if self.cfg.get("auto_items", True) or self.style_of(me["championId"]):
                    self.update_items(me["championId"], opgg_pos, enemies)

    def random_skin(self, me):
        """Ya bloqueaste: pone una skin al azar de las que tienes de ese campeon (una vez)."""
        cid = me["championId"]
        if self.skin_for == cid:
            return
        current = me.get("selectedSkinId") or 0
        if current and current != cid * 1000:
            self.skin_for = cid   # ya elegiste una skin a mano: se respeta
            return
        try:
            carousel = self.lcu.get("/lol-champ-select/v1/skin-carousel-skins") or []
        except Exception as e:
            log(f"No pude leer tus skins ({e}).")
            self.skin_for = cid
            return
        if not any(s.get("championId") == cid for s in carousel):
            return   # el cliente aun no carga el carrusel de este campeon: se intenta en el siguiente segundo
        self.skin_for = cid
        owned = [s for s in carousel if s.get("championId") == cid and s.get("unlocked")
                 and not s.get("isBase") and not s.get("disabled")]
        if not owned:
            log(f"No tienes skins de {self.name(cid)}: se queda la normal.")
            return
        skin = random.choice(owned)
        chromas = [c for c in skin.get("childSkins") or [] if c.get("unlocked") and not c.get("disabled")]
        chroma = random.choice(chromas) if chromas else None
        self.lcu.patch("/lol-champ-select/v1/session/my-selection",
                       {"selectedSkinId": (chroma or skin)["id"]})
        extra = f" con el croma {chroma.get('name') or chroma['id']} (de {len(chromas)} que tienes)" if chroma else ""
        log(f"Skin al azar: {skin.get('name') or skin['id']}{extra}. Tienes {len(owned)} skins de {self.name(cid)}.")

    def prefetch_counters(self, enemies):
        """Descarga de fondo los counters del rival de CADA linea: si te cambian de linea
        en el ultimo segundo, no hay que esperar a internet para decidir."""
        todo = []
        for lane in LCU_TO_OPGG.values():
            try:
                vs = self.enemy_laner(lane, enemies)
            except Exception:
                return
            if vs and (vs, lane) not in self._prefetched:
                self._prefetched.add((vs, lane))
                todo.append((vs, lane))

        def run():
            for vs, lane in todo:
                try:
                    self.stats.counters(vs, lane)
                except Exception:
                    self._prefetched.discard((vs, lane))   # se reintenta en otro momento
        if todo:
            threading.Thread(target=run, daemon=True).start()

    def prefetch_extra(self, ctx):
        """De fondo: sinergias con tu pareja de bot y el tipo de cada campeon de tu linea
        (para la composicion), asi elegir no espera a nada."""
        todo = []
        part = self.partner(ctx)
        if part and ("syn",) + part not in self._prefetched:
            self._prefetched.add(("syn",) + part)
            todo.append(lambda: self.stats.synergies(*part))
        lane = ctx.get("opgg_pos")
        if lane and self.cfg.get("composicion_equipo", True) and ("info", lane) not in self._prefetched:
            self._prefetched.add(("info", lane))
            todo.append(lambda: [self.champ_info(c) for c in self.stats.lane_table(lane)])
        for fn in todo:
            def run(fn=fn):
                try:
                    fn()
                except Exception:
                    pass
            threading.Thread(target=run, daemon=True).start()

    def seat_changed(self, old, cell, pos, me, actions):
        """Intercambiaste linea u orden de seleccion: se olvida lo calculado para tu sitio anterior."""
        old_cell, old_pos = old
        if pos != old_pos:
            log(f"Cambiaste de línea: ahora juegas {LANE_NAMES.get(pos, 'sin línea')}. Recalculo tu campeón y tu baneo.")
        if cell != old_cell:
            order = [a["actorCellId"] for a in actions if a["type"] == "pick" and a.get("isAllyAction", True)]
            order = [c for i, c in enumerate(order) if c not in order[:i]]
            n = f"el pick {order.index(cell) + 1} de tu equipo" if cell in order else "otro turno"
            log(f"Cambiaste el orden de selección: ahora eres {n}. Recalculo tu campeón.")
        if self.offer_state and not self.offer_state["picked"]:
            self.end_offer()   # las opciones eran para tu sitio anterior
        # Lo que este hovereado ahora (tuyo o heredado del otro jugador) se puede cambiar
        # por la mejor opcion de tu nuevo sitio; no se toma como eleccion tuya.
        mine = next((a for a in actions if a["type"] == "pick" and a["actorCellId"] == cell
                     and not a["completed"]), None)
        self.my_hover = me.get("championPickIntent") or (mine or {}).get("championId") or None
        self.loadout_for = self.items_for = self._items_logged = None
        self.view.update(hover=None, reason=None, reason_vs=None, choice=None)

    # ---- baneo
    def retry_ok(self, action, what):
        """Cuenta intentos; el cliente a veces ignora la orden justo al cambiar de fase."""
        n = self.attempts.get(action["id"], 0) + 1
        self.attempts[action["id"]] = n
        if n > self.cfg.get("max_intentos", 15):
            log(f"No pude {what} después de varios intentos. Hazlo tú a mano.")
            self.done_actions.add(action["id"])
            return False
        if n > 1:
            log(f"  Vuelvo a intentar {what} (intento {n})...")
        return True

    def do_ban(self, action, ctx):
        if time.time() < self.next_ban_try:
            return  # espera entre intentos
        raw = self.lcu.get("/lol-champ-select/v1/bannable-champion-ids")
        # Algunas colas siempre devuelven [-1] aqui; entonces no se filtra y el cliente confirma.
        bannable = {c for c in to_id_list(raw) if c > 0}
        offering = self.offer_seconds() > 0
        if not offering or self.attempts.get(action["id"]):
            if not self.retry_ok(action, "banear"):
                return
        first = self.attempts.get(action["id"], 0) <= 1
        if first and not offering:
            time.sleep(self.capped(self.cfg.get("ban_delay_seconds", 1.5)))
        protect = self.my_champions() | ctx["ally_intent"] | ctx["banned"] | ctx["taken"]
        try:
            ranking = self.stats.most_banned()
        except Exception as e:
            log(f"No pude leer los mas baneados de internet ({e}).")
            ranking = []
        if first and not self.offer_state:
            self.diagnose(action, raw, protect, ranking)
        candidates = [(c, r) for c, r in ranking
                      if (not bannable or c in bannable) and c not in protect and c not in self.failed_bans]
        # Primero el mas baneado de TU linea (posibles rivales); si no hay linea, el mas baneado general.
        where = "que quedaba libre"
        if ctx["opgg_pos"]:
            try:
                lane = self.stats.lane_table(ctx["opgg_pos"])
                min_role = self.cfg.get("ban_rol_minimo", 0.3)   # que de verdad se juegue en tu linea
                in_lane = [(c, r) for c, r in candidates if (lane.get(c) or {}).get("role_rate", 0) >= min_role]
                if in_lane:
                    candidates = in_lane
                    where = "de tu línea"
            except Exception as e:
                log(f"No pude leer los campeones de tu linea ({e}); baneo el mas baneado general.")
        if not candidates:
            log("No encontré a quién banear; banea tú a mano.")
            self.end_offer()
            self.done_actions.add(action["id"])
            return
        rates = dict(candidates)
        options = [(c, f"lo banean en el {r:.0%} de las partidas") for c, r in candidates[:3]]
        # El rival de linea contra el que mas pierdes TU va primero (si se puede banear)
        if self.cfg.get("rivales_dificiles", True) and ctx["opgg_pos"]:
            all_rates = dict(ranking)
            for c, w, g in self.rivals.nemesis(ctx["opgg_pos"]):
                if (not bannable or c in bannable) and c not in protect and c not in self.failed_bans:
                    rates[c] = all_rates.get(c, 0.0)
                    options = [(c, f"tú solo le ganaste {w} de {g} partidas")] + [o for o in options if o[0] != c][:2]
                    if candidates[0][0] != c:
                        candidates = [(c, rates[c])] + [x for x in candidates if x[0] != c]
                        where = "contra el que más pierdes tú"
                    break
        st = self.offer_state
        if st and st["kind"] == "ban" and st["action"] == action["id"] and st["picked"] and st["picked"] not in rates:
            st = None   # tu eleccion ya no se puede banear: se muestran opciones nuevas
            self.offer_state = None
        picked = self.offer("ban", action["id"], options)
        if not picked:
            return   # esperando a que elijas
        cid = picked[0]
        rate = rates[cid]
        if not self.attempts.get(action["id"]):
            self.attempts[action["id"]] = 1
        if self.complete(action["id"], cid):
            mine = self.offer_state and self.offer_state.get("picked") == cid and cid != candidates[0][0]
            why = "lo elegiste tú" if mine else ("es el rival contra el que más pierdes tú" if where.startswith("contra")
                                                 else f"es el más baneado {where}")
            log(f"Baneé a {self.name(cid)}: {why} (lo banean en el {rate:.0%} de las partidas).")
            self.view.update(ban=cid, ban_rate=rate)
            self.end_offer()
            self.done_actions.add(action["id"])
            return
        # Solo se descarta al campeon si el cliente lo rechaza dos veces.
        self.ban_rejects[cid] = self.ban_rejects.get(cid, 0) + 1
        if self.ban_rejects[cid] >= 2:
            self.failed_bans.add(cid)
        wait = self.capped(self.cfg.get("ban_retry_seconds", 3))
        self.next_ban_try = time.time() + wait
        log(f"  El cliente aún no deja banear a {self.name(cid)}; lo intento de nuevo en {wait:.0f} s.")

    def diagnose(self, action, raw, protect, ranking):
        """Guarda lo que mando el cliente al banear, para poder depurar."""
        try:
            info = {
                "accion": action,
                "baneables_tipo": type(raw).__name__,
                "baneables_muestra": raw[:15] if isinstance(raw, list) else raw,
                "protegidos": sorted(protect),
                "ranking_top10": ranking[:10],
                "sesion": self.lcu.get("/lol-champ-select/v1/session"),
            }
            with open(os.path.join(HERE, "diagnostico.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, indent=1, default=str)
        except Exception as e:
            log(f"  (no pude guardar diagnostico: {e})")

    # ---- seleccion
    def enemy_laner(self, opgg_pos, enemies):
        """El rival que mas probablemente va a tu linea (por su % de juego en esa linea)."""
        if not opgg_pos or not enemies:
            return None
        table = self.stats.lane_table(opgg_pos)
        best = max(enemies, key=lambda e: (table.get(e) or {}).get("role_rate", 0))
        return best if (table.get(best) or {}).get("role_rate", 0) >= 0.10 else None

    def choose(self, ctx, pickable):
        """Devuelve (campeon, motivo)."""
        opgg_pos = ctx["opgg_pos"]
        unavailable = ctx["banned"] | ctx["taken"]
        mains = [m for m in self.mains(opgg_pos) if m in pickable and m not in unavailable]
        if self.mode == "CHERRY":   # Arena: estadisticas de Arena (quedar entre los 4 primeros)
            table = self.stats.arena_table()
            sc = {c: smooth(w, p) for c, (w, p) in table.items()
                  if p >= 300 and c in pickable and c not in unavailable}
            good = [(sc[m], m) for m in mains if m in sc and sc[m] >= 0.48]
            if good:
                v, m = max(good)
                return m, T(f"es tu main y en Arena queda entre los 4 primeros el {v:.1%} de las veces",
                            f"it's your main and finishes top 4 in Arena {v:.1%} of the time")
            if sc:
                v, c = max((v, c) for c, v in sc.items())
                return c, T(f"es el mejor de Arena: queda entre los 4 primeros el {v:.1%} de las veces",
                            f"best Arena pick: finishes top 4 {v:.1%} of the time")
        if not opgg_pos:  # blind / sin linea: primer main disponible
            duo = ctx.get("duo")
            if duo and duo[0] and mains and self.cfg.get("duo", True):
                # que no se pisen las lineas: un main de otra linea que la del campeon de tu amigo
                try:
                    taken_lane = self.stats.main_position(duo[0])
                    free = [m for m in mains if self.stats.main_position(m) != taken_lane]
                    if free and free[0] != mains[0]:
                        return free[0], T(f"es tu main y no choca con la línea de {duo[2]} ({self.name(duo[0])})",
                                          f"it's your main and doesn't overlap with {duo[2]}'s lane ({self.name(duo[0])})")
                except Exception:
                    pass
            if mains:
                return mains[0], "es tu main (partida sin líneas)"
            # Sin mains: el mejor campeon del momento (win rate general del parche).
            best = []
            for c in self.stats.all_champions():
                st = c.get("average_stats") or {}
                cid = c["id"]
                if (cid in pickable and cid not in unavailable
                        and st.get("play", 0) >= self.cfg.get("min_partidas", 1000)):
                    best.append((smooth(st["win_rate"] * st["play"], st["play"]), cid))
            if best:
                sc, cid = max(best)
                return cid, f"es el mejor campeón del momento: gana el {sc:.1%} de sus partidas (partida sin líneas)"
            return None, "sin linea y sin datos"

        table = self.stats.lane_table(opgg_pos)
        min_role = self.cfg.get("min_role_rate", 0.15)
        min_play = self.cfg.get("min_partidas", 1000)
        scores = {cid: smooth(st["win_rate"] * st["play"], st["play"])
                  for cid, st in table.items()
                  if st.get("play", 0) >= min_play and st.get("role_rate", 0) >= min_role}
        vs = self.enemy_laner(opgg_pos, ctx["enemies"])
        self._choice_vs = vs   # contra quien se escribio el motivo
        if vs:
            # counters del rival: win = partidas que gano EL RIVAL contra cada campeon
            for row in self.stats.counters(vs, opgg_pos):
                cid, play = row["champion_id"], row["play"]
                if cid in scores or cid in mains:
                    scores[cid] = smooth(play - row["win"], play)
        vs_txt = f" contra {self.name(vs)}" if vs else ""
        skipped = [m for m in mains if self.avoided(m, vs)]
        if skipped:
            mains = [m for m in mains if m not in skipped]
            key = (tuple(skipped), vs)
            if key not in self.__dict__.setdefault("_avoid_logged", set()):
                self._avoid_logged.add(key)  # se avisa una vez, no cada segundo
                log(f"  No elijo a {', '.join(self.name(m) for m in skipped)}{vs_txt} porque lo marcaste para evitar.")

        if not vs:
            # First pick o el rival aun no elige: tus picks seguros (pestana First pick),
            # si no hay, tu main (si quieres) o un pick seguro automatico.
            mine = [self.champ_by_name.get(norm(n)) for n in (self.cfg.get("first_pick") or {}).get(opgg_pos, [])]
            mine = [c for c in mine if c and c in pickable and c not in unavailable]
            if mine:
                return mine[0], "es uno de tus first picks (todavía no se sabe quién es tu rival)"
            mode = self.cfg.get("primer_pick", "main")
            if mode != "safe" and mains:
                return mains[0], "es tu main (todavía no se sabe quién es tu rival)"
            safe = self.safe_pick(opgg_pos, table, pickable, unavailable)
            if safe:
                return safe

        # Ajustes: tu propio historial, lo que le falta a tu equipo y tu pareja de la linea de abajo
        raw = dict(scores)
        adj, notes = self.adjustments(ctx, list(scores), table)
        for c in scores:
            scores[c] += adj.get(c, 0.0)
        extra = lambda c: (", y " + ", y ".join(notes[c]) if LANG["code"] != "en" else ", and " + ", and ".join(notes[c]))             if notes.get(c) else ""
        good = self.cfg.get("main_winrate_minimo", 0.49)
        rec = self.rival_record(vs, opgg_pos)
        if rec and rec[0] / rec[1] <= 0.4:
            # pierdes mucho contra este rival: se exige mas a tus mains y se prefiere un counter claro
            good += 0.01
            vs_txt += T(f" (tú le ganaste {rec[0]} de {rec[1]})", f" (you beat them {rec[0]} of {rec[1]})")
        main_scores = [(scores[m], m) for m in mains if m in scores]
        if main_scores:
            sc, m = max(main_scores)
            if sc >= good:
                return m, f"es tu main y gana el {raw[m]:.1%} de las veces{vs_txt}{extra(m)}"
        # Para elegir fuera de tus mains, solo campeones que de verdad se juegan en esa linea
        # (evita picks raros como Karthus ADC aunque tengan buen win rate).
        meta_role = self.cfg.get("rol_principal_minimo", 0.5)
        candidates = [(sc, c) for c, sc in scores.items()
                      if c in pickable and c not in unavailable
                      and table.get(c, {}).get("role_rate", 0) >= meta_role]
        if not candidates:
            return (mains[0], "es tu main (no hay datos de internet)") if mains else (None, "no encontré candidatos")
        sc, best = max(candidates)
        why = f"tus mains no rinden bien{vs_txt}, así que " if mains else ""
        return best, f"{why}es la mejor opción{vs_txt}: gana el {raw.get(best, sc):.1%} de las veces{extra(best)}"

    def safe_pick(self, opgg_pos, table, pickable, unavailable):
        """Campeon de la linea con buen win rate y sin counters fuertes (sus peores matchups no son malos)."""
        meta_role = self.cfg.get("rol_principal_minimo", 0.5)
        min_play = self.cfg.get("min_partidas", 1000)
        pool = sorted(((smooth(st["win_rate"] * st["play"], st["play"]), cid) for cid, st in table.items()
                       if cid in pickable and cid not in unavailable and st.get("play", 0) >= min_play
                       and st.get("role_rate", 0) >= meta_role), reverse=True)[:15]
        best = None
        for overall, cid in pool:
            rows = [r for r in self.stats.counters(cid, opgg_pos) if r.get("play", 0) >= 150]
            if len(rows) < 5:
                continue
            # win = partidas que gano ESTE campeon contra cada rival
            worst = sorted(smooth(r["win"], r["play"], 100) for r in rows)[:5]
            worst_avg = sum(worst) / len(worst)
            score = 0.5 * overall + 0.5 * worst_avg
            if not best or score > best[0]:
                best = (score, cid, overall, worst[0])
        if not best:
            return None
        _, cid, overall, worst = best
        return cid, (f"es un pick seguro (todavía no se sabe quién es tu rival): gana el {overall:.1%} de sus partidas "
                     f"y ni contra su peor rival baja de {worst:.1%}")

    def do_pick(self, action, me, ctx):
        unavailable = ctx["banned"] | ctx["taken"]
        # Si tu mismo hovereaste otro campeon a mano, se respeta tu eleccion.
        intent = me.get("championPickIntent") or action.get("championId") or 0
        if intent and self.my_hover and intent != self.my_hover and intent not in unavailable:
            choice, why = intent, "lo elegiste tú"
        else:
            pickable = set(to_id_list(self.lcu.get("/lol-champ-select/v1/pickable-champion-ids")))
            try:
                choice, why = self.choose(ctx, pickable)
            except Exception as e:
                log(f"No pude leer las estadísticas de internet ({e}); uso tus mains.")
                mains = [m for m in self.mains(ctx["opgg_pos"]) if m in pickable and m not in unavailable]
                choice, why = (mains[0], "es tu main") if mains else (None, "no hay datos")
        if not choice:
            if action["isInProgress"]:
                log(f"No pude decidir campeón ({why}). Elige tú a mano.")
                self.done_actions.add(action["id"])
            return

        path = f"/lol-champ-select/v1/session/actions/{action['id']}"
        if not action["isInProgress"]:
            # Fase de planeacion: solo hover (se re-evalua cuando llegue tu turno).
            if self.my_hover != choice and intent in (0, self.my_hover):
                self.lcu.patch(path, {"championId": choice})
                self.my_hover = choice
                log(f"Pre-seleccioné a {self.name(choice)}: {why}.")
            if self.my_hover == choice:
                self.view.update(hover=choice, reason=why, reason_vs=getattr(self, "_choice_vs", None))
            return

        if why != "lo elegiste tú" and self.offer_seconds() > 0:
            # quien sera tu rival, para mostrarlo encima de las opciones (se actualiza si elige mientras tanto)
            try:
                self._live_vs = self.enemy_laner(ctx["opgg_pos"], ctx["enemies"])
            except Exception:
                self._live_vs = None
            self._live_lane = ctx["opgg_pos"]
            st = self.offer_state
            if not st or st["action"] != action["id"] or st["kind"] != "pick":
                pickable = set(to_id_list(self.lcu.get("/lol-champ-select/v1/pickable-champion-ids")))
                options = [(choice, why)] + self.more_options(ctx, pickable, choice)
                self._offer_vs = getattr(self, "_choice_vs", None)
            else:
                options = [o for o in st["options"] if o[0] not in unavailable] or [(choice, why)]
                if st["picked"] and st["picked"] in unavailable:
                    self.offer_state = None   # te lo quitaron: opciones nuevas
            picked = self.offer("pick", action["id"], options)
            if not picked:
                # mientras eliges, en el cliente se ve la mejor opcion (o la que elegiste)
                show = (self.offer_state or {}).get("picked") or options[0][0]
                if self.my_hover != show:
                    self.lcu.patch(path, {"championId": show})
                    self.my_hover = show
                self.view.update(hover=show, reason=dict(options).get(show, why),
                                 reason_vs=getattr(self, "_offer_vs", None))
                return
            choice, why = picked
            self._choice_vs = getattr(self, "_offer_vs", None)
            if self.offer_state and self.offer_state["picked"] == choice and choice != options[0][0]:
                why = "lo elegiste tú de las opciones"
                self._choice_vs = None
        if not self.retry_ok(action, "elegir campeon"):
            return
        if self.attempts[action["id"]] == 1 and not self.offer_state:
            time.sleep(self.capped(self.cfg.get("pick_delay_seconds", 2)))
        if self.cfg.get("lock_in", True):
            if not self.complete(action["id"], choice):
                return  # se reintenta en el siguiente segundo
            log(f"Elegí y bloqueé a {self.name(choice)}: {why}.")
        else:
            self.lcu.patch(path, {"championId": choice})
            log(f"Seleccioné a {self.name(choice)} sin bloquearlo: {why}.")
        self.my_hover = choice
        self.view.update(pick=choice, hover=choice, reason=why,
                         reason_vs=getattr(self, "_choice_vs", None) if why != "lo elegiste tú" else None)
        self.end_offer()
        self.done_actions.add(action["id"])

    def more_options(self, ctx, pickable, first, n=2):
        """Las siguientes mejores opciones despues de 'first' (misma logica, quitando las anteriores)."""
        out, skip = [], {first}
        for _ in range(n):
            try:
                c, why = self.choose(dict(ctx, taken=ctx["taken"] | skip), pickable)
            except Exception:
                break
            if not c or c in skip:
                break
            out.append((c, why.replace("es la mejor opción", "también es buena opción")))
            skip.add(c)
        return out

    def action_done(self, action_id):
        s = self.lcu.get("/lol-champ-select/v1/session") or {}
        for group in s.get("actions", []):
            for a in group:
                if a["id"] == action_id:
                    return a.get("completed", False)
        return False

    def complete(self, action_id, cid):
        """Selecciona y confirma (ban o pick). Devuelve True solo si el cliente lo confirmo."""
        path = f"/lol-champ-select/v1/session/actions/{action_id}"
        for attempt in (
            lambda: self.lcu.patch(path, {"championId": cid, "completed": True}),
            lambda: (self.lcu.patch(path, {"championId": cid}), self.lcu.post(path + "/complete")),
        ):
            try:
                attempt()
            except RuntimeError as e:
                log(f"  El cliente rechazó la orden: {e}")
            time.sleep(0.4)
            if self.action_done(action_id):
                return True
        return False

    def matchup_reason(self, cid, opgg_pos, vs):
        """Texto corto de como le va a tu campeon contra tu rival de linea."""
        try:
            row = next((r for r in self.stats.counters(cid, opgg_pos) if r.get("champion_id") == vs), None)
        except Exception:
            row = None
        if row and row.get("play", 0) >= 50:
            return (f"tu rival de línea es {self.name(vs)}: {self.name(cid)} le gana "
                    f"el {smooth(row['win'], row['play'], 100):.1%} de las veces")
        return f"tu rival de línea es {self.name(vs)} (no hay suficientes datos de este enfrentamiento)"

    # ---- estilo de juego que eliges (AP, tanque, hibrido...)
    def style_of(self, cid):
        """Estilo elegido para este campeon (None = la build recomendada)."""
        return self.view.get("build") if self.view.get("build_for") == cid else None

    def style_build(self, cid, opgg_pos, key):
        items = self.item_data()
        try:
            build = self.stats.build(cid, opgg_pos) or {}   # sin filtrar por rival: asi salen mas estilos
        except Exception:
            build = {}   # sin internet quedan las builds base
        full = lambda i: i in items and items[i].get("priceTotal", 0) >= 2000 and "Boots" not in (items[i].get("categories") or [])
        return E.style_build(key, build, items, full, self.best_rune_page)

    def style_options(self, cid, opgg_pos):
        """Todos los estilos para la ventana: primero los que la gente juega, luego los experimentales."""
        out = []
        for s in E.STYLES:
            b = self.style_build(cid, opgg_pos, s["k"])
            out.append({"k": s["k"], "name": T(*s["name"]), "desc": T(*s["desc"]), "ids": b["core"],
                        "key": b["page"]["selectedPerkIds"][0], "wr": b["wr"], "play": b["play"]})
        return sorted(out, key=lambda o: -o["play"])

    def choose_build(self, key, now=False):
        """Elegiste un estilo en la ventana: el siguiente tick pone sus runas y objetos.
        now: aplicarlo ya (la simulacion terminada no tiene mas ticks)."""
        v, cid = self.view, self.view.get("build_for")
        if getattr(self, "last_phase", None) != "ChampSelect" or not cid or not v.get("builds") or (key and key not in E.BY_KEY):
            return False
        v["build"] = key or None
        if now:
            pos = v["lane"] if v.get("lane") != "BLIND" else None
            enemies = {e for e in v.get("enemies") or [] if e}
            self.set_loadout(cid, pos, enemies)
            self.update_items(cid, pos, enemies)
        return True

    # ---- runas y hechizos (se actualizan si el rival de linea aparece despues)
    def set_loadout(self, cid, opgg_pos, enemies):
        opgg_pos = opgg_pos or self.stats.main_position(cid)
        try:
            vs = self.enemy_laner(opgg_pos, enemies)
        except Exception:
            vs = None
        if self.view.get("build_for") != cid:
            self.view.update(build_for=cid, build=None, builds=None)   # otro campeon: se vuelve a elegir
        key = (cid, opgg_pos, vs)
        self.view.update(vs=vs, pick=self.view.get("pick") or cid)
        if self.warning_for != key:
            self.warning_for = key
            try:
                self.view["warning"] = self.matchup_warning(cid, opgg_pos, vs)
            except Exception:
                self.view["warning"] = None
        if vs and self.view.get("reason_vs") != vs:
            # El rival de linea cambio (o aparecio) despues de elegir: el texto se rehace contra el nuevo.
            self.view.update(reason=self.matchup_reason(cid, opgg_pos, vs), reason_vs=vs)
        style = self.style_of(cid)
        key += (style,)
        if self.loadout_for == key:
            return
        only_style = bool(self.loadout_for) and self.loadout_for[:3] == key[:3]   # los hechizos no cambian
        self.loadout_for = key
        if not only_style:
            try:
                self.view["builds"] = self.style_options(cid, opgg_pos)
            except Exception as e:
                log(T(f"No pude preparar los estilos de juego: {e}", f"Couldn't prepare the playstyles: {e}"))
        try:
            build = self.stats.build(cid, opgg_pos, vs)
        except Exception as e:
            log(f"No pude leer las runas de internet ({e}); uso las recomendadas por Riot.")
            build = {}
        try:
            self.view["skills"] = self.skill_plan(cid, build)
        except Exception as e:
            log(f"No pude leer el orden de habilidades: {e}")
        if self.cfg.get("auto_spells", True) and not only_style:
            try:
                self.set_spells(build, opgg_pos)
            except Exception as e:
                log(f"No pude poner hechizos: {e}")
        if self.cfg.get("auto_runes", True) or style:
            try:
                self.set_runes(cid, opgg_pos, vs, build)
            except Exception as e:
                log(f"No pude poner runas: {e}")

    # ---- objetos (set de objetos en la tienda del juego, segun tu campeon y el equipo enemigo)
    def champ_info(self, cid):
        cache = self.__dict__.setdefault("_champ_info", {})
        if cid not in cache:
            try:
                d = self.lcu.get(f"/lol-game-data/assets/v1/champions/{cid}.json") or {}
            except Exception:
                d = {}
            cache[cid] = {"dmg": (d.get("tacticalInfo") or {}).get("damageType", ""),
                          "roles": d.get("roles") or []}
        return cache[cid]

    def item_data(self):
        if not getattr(self, "_items", None):
            items = self.lcu.get("/lol-game-data/assets/v1/items.json") or []
            self._items = {i["id"]: i for i in items if i.get("inStore", True) is not False}
        return self._items

    def update_items(self, cid, opgg_pos, enemies):
        key = (cid, opgg_pos, frozenset(enemies), self.style_of(cid))   # con la linea: si te la cambian, se rehace
        if getattr(self, "items_for", None) == key or time.time() < getattr(self, "items_retry_at", 0):
            return
        self.items_for = key
        try:
            self.set_items(cid, opgg_pos, enemies)
        except Exception as e:
            log(f"No pude poner el set de objetos ({e}); lo intento de nuevo en 10 s.")
            self.items_for = None
            self.items_retry_at = time.time() + 10

    def set_items(self, cid, opgg_pos, enemies):
        opgg_pos = opgg_pos or self.stats.main_position(cid)
        try:
            vs = self.enemy_laner(opgg_pos, enemies)
        except Exception:
            vs = None
        build = self.stats.build(cid, opgg_pos, vs) or {}
        items = self.item_data()
        ok = lambda i: i in items

        def ranked(rows, by_win=False):
            rows = [r for r in rows or [] if r.get("ids") and all(ok(i) for i in r["ids"])]
            if not rows:
                return []
            top = max(r.get("play", 0) for r in rows)
            rows = [r for r in rows if r.get("play", 0) >= top * (0.3 if by_win else 0.1)]
            key = (lambda r: smooth(r.get("win", 0), r.get("play", 0), 30)) if by_win else (lambda r: r.get("play", 0))
            return sorted(rows, key=key, reverse=True)

        # Como es el equipo enemigo
        ap = ad = 0.0
        healers = []
        for e in enemies:
            dmg = self.champ_info(e)["dmg"]
            if dmg == "kMagic": ap += 1
            elif dmg == "kPhysical": ad += 1
            elif dmg == "kMixed": ap += .5; ad += .5
            if e in HEALERS:
                healers.append(e)
        heavy_ap, heavy_ad = ap >= 3, ad >= 3.5

        me = self.champ_info(cid)
        role = next((r for r in me["roles"] if r in COUNTER_FALLBACK), "fighter")
        if me["dmg"] == "kMagic" and role in ("fighter", "assassin"):
            role = "mage"
        full = lambda i: ok(i) and items[i].get("priceTotal", 0) >= 2000 and "Boots" not in (items[i].get("categories") or [])
        pool = []   # objetos completos que la gente de verdad compra con este campeon
        for k in ("core_items", "last_items", "mythic_items"):
            for r in build.get(k) or []:
                pool += [i for i in r.get("ids", []) if full(i) and i not in pool]

        start = ranked(build.get("starter_items"))
        # Nucleo: solo objetos completos (sin Sello Oscuro, Lagrima, etc.)
        # (se quitan los que no se compran en la tienda, como mejoras de Lagrima o el Sello Oscuro)
        core_rows = [dict(r, ids=[i for i in r["ids"] if full(i)]) for r in build.get("core_items") or [] if r.get("ids")]
        core = ranked([r for r in core_rows if len(r["ids"]) >= 2], by_win=True)
        boots_rows = ranked(build.get("boots"))
        boots = [r["ids"][0] for r in boots_rows]
        boot = None
        if boots:
            boot = boots[0]
            if heavy_ap and 3111 in boots: boot = 3111
            elif heavy_ad and 3047 in boots: boot = 3047
        core_ids = list(core[0]["ids"]) if core else []
        style = self.style_of(cid)
        if style:   # elegiste un estilo: sus objetos en vez de los recomendados
            st = self.style_build(cid, opgg_pos, style)
            core_ids, pool, role = st["core"], st["core"] + st["rest"], st["role"]
            if boots:   # sin botas en op.gg = campeon que no las usa
                boot = 3111 if st["boot"] == 3047 and heavy_ap else st["boot"]
            if opgg_pos not in ("JUNGLE", "SUPPORT"):   # esas lineas necesitan su objeto inicial propio
                start = [{"ids": st["start"]}]

        used = set(core_ids) | {boot}
        counter, why = [], []
        def pick_counter(cands, fallback, label):
            for i in cands + [fallback]:
                if i and ok(i) and i not in used and not (style and E.clash(i, used)):
                    counter.append(i); used.add(i); why.append(label); return
        cats = lambda i: set(items[i].get("categories") or [])
        if healers:
            pick_counter([i for i in pool if i in ANTIHEAL], COUNTER_FALLBACK[role]["heal"],
                         ("anticuración", "anticuración porque se curan mucho: " + ", ".join(self.name(h) for h in healers[:3])))
        if heavy_ap:
            pick_counter([i for i in pool if "SpellBlock" in cats(i) and "Boots" not in cats(i)],
                         COUNTER_FALLBACK[role]["mr"], ("resistencia mágica", f"resistencia mágica porque tienen mucho daño mágico ({ap:g} AP)"))
        if heavy_ad:
            pick_counter([i for i in pool if "Armor" in cats(i) and "Boots" not in cats(i)],
                         COUNTER_FALLBACK[role]["armor"], ("armadura", f"armadura porque tienen mucho daño físico ({ad:g} AD)"))

        others = [i for i in pool if i not in used and not (style and E.clash(i, used))][:6]
        blocks = []
        if start: blocks.append(("Inicio", list(start[0]["ids"]) + ([2055] if ok(2055) else [])))
        main = core_ids[:1] + ([boot] if boot else []) + core_ids[1:]
        style_name = T(*E.BY_KEY[style]["name"]) if style else ""
        if main: blocks.append(("Nucleo" + (f": {style_name}" if style else f" (vs {self.name(vs)})" if vs else ""), main))
        if counter: blocks.append(("Contra su equipo: " + ", ".join(w[0] for w in why), counter))
        if others: blocks.append(("Otros buenos", others))
        if not blocks:
            log("No encontré objetos para este campeón.")
            return
        # el set de la tienda va en tu idioma; se marca el bloque "contra su equipo" para la interfaz
        blocks = [(tr(t), ids, t.startswith("Contra su equipo")) for t, ids in blocks]

        title = f"LoL Buddy - {self.name(cid)}" + (f" {style_name}" if style else f" vs {self.name(vs)}" if vs else "")
        new = {"title": title, "uid": f"lolauto-{cid}", "associatedChampions": [cid], "associatedMaps": [11],
               "map": "any", "mode": "any", "type": "custom", "sortrank": 0, "startedFrom": "blank",
               "preferredItemSlots": [],
               "blocks": [{"type": t, "items": [{"id": str(i), "count": 1} for i in ids]} for t, ids, _ in blocks]}
        summ = self.lcu.get("/lol-summoner/v1/current-summoner") or {}
        sid = summ.get("summonerId")
        path = f"/lol-item-sets/v1/item-sets/{sid}/sets"
        cur = self.lcu.get(path) or {}
        sets = [s for s in cur.get("itemSets") or [] if not str(s.get("uid", "")).startswith("lolauto")]
        self.lcu.req("PUT", path, {"accountId": cur.get("accountId") or summ.get("accountId"),
                                   "itemSets": [new] + sets, "timestamp": int(time.time() * 1000)})
        self.view["items"] = [{"t": t, "ids": ids, "counter": c} for t, ids, c in blocks]
        self.view["items_note"] = f"Enemigos: {ap:g} AP · {ad:g} AD" + (
            f" · curan: {', '.join(self.name(h) for h in healers)}" if healers else "")
        names = lambda ids: ", ".join(items[i]["name"] for i in ids)
        summary = (tuple(main), tuple(counter))
        if getattr(self, "_items_logged", None) != summary:   # solo se avisa si el set cambia
            first = getattr(self, "_items_logged", None) is None or self._items_logged[0] != tuple(main)
            self._items_logged = summary
            if first:
                log(f"Set de objetos listo en la tienda: {names(main)}."
                    + (f" Contra su equipo: {names(counter)} ({'; '.join(w[1] for w in why)})." if counter else ""))
            elif counter:
                log(f"Ajusté el set contra su equipo: {names(counter)} ({'; '.join(w[1] for w in why)}).")

    def skill_plan(self, cid, build):
        """Orden de subida de habilidades mas usado (op.gg) para los 18 niveles, con iconos."""
        rows = [r for r in build.get("skills") or [] if r.get("order")]
        prio = [r for r in build.get("skill_masteries") or [] if r.get("ids")]
        if not rows:
            return None
        order = list(max(rows, key=lambda r: r.get("play", 0))["order"])[:18]
        priority = list(max(prio, key=lambda r: r.get("play", 0))["ids"]) if prio else []
        cap = {"Q": 5, "W": 5, "E": 5, "R": 3}
        while len(order) < 18:   # op.gg da 15 niveles: se completa (R en 16, luego lo que falte)
            n = len(order) + 1
            if n == 16 and order.count("R") < 3:
                order.append("R")
                continue
            nxt = next((k for k in priority + ["Q", "W", "E"] if order.count(k) < cap[k]), None)
            if not nxt:
                break
            order.append(nxt)
        d = self.lcu.get(f"/lol-game-data/assets/v1/champions/{cid}.json") or {}
        icons = {(s.get("spellKey") or "").upper(): {"icon": s.get("abilityIconPath"), "name": s.get("name")}
                 for s in d.get("spells") or []}
        return {"order": order, "priority": priority, "icons": icons}

    def spell_name(self, sid):
        """Nombre del hechizo como lo muestra tu cliente (en tu idioma)."""
        if not getattr(self, "_spell_names", None):
            try:
                self._spell_names = {x["id"]: x["name"] for x in
                                     self.lcu.get("/lol-game-data/assets/v1/summoner-spells.json") or []}
            except Exception:
                self._spell_names = {}
        return self._spell_names.get(sid) or SPELL_NAMES.get(sid, str(sid))

    def set_spells(self, build, opgg_pos):
        second = None
        for row in build.get("summoner_spells") or []:
            others = [s for s in row["ids"] if s != FLASH]
            if FLASH in row["ids"] and others:
                second = others[0]
                break
        if not second:
            second = {"JUNGLE": 11, "TOP": 12, "ADC": 7}.get(opgg_pos, 14)
        if opgg_pos == "JUNGLE":
            second = 11  # sin Smite no se puede jugar jungla
        # Flash en D o en F segun lo que elegiste para cada linea (por defecto D)
        key = str((self.cfg.get("flash_tecla") or {}).get(opgg_pos or "", "D")).upper()
        d, f = (second, FLASH) if key == "F" else (FLASH, second)
        self.lcu.patch("/lol-champ-select/v1/session/my-selection", {"spell1Id": d, "spell2Id": f})
        self.view["spells"] = [d, f]
        log(f"Hechizos: {self.spell_name(d)} en la D y {self.spell_name(f)} en la F.")

    def best_rune_page(self, build):
        rows = build.get("runes") or []
        total = sum(r["play"] for r in rows) or 1
        # Solo paginas usadas en al menos 8% de las partidas (evita casualidades).
        rows = [r for r in rows if r["play"] >= max(50, 0.08 * total)]
        if not rows:
            return None
        r = max(rows, key=lambda r: smooth(r["win"], r["play"], k=300))
        perks = r["primary_rune_ids"] + r["secondary_rune_ids"] + r["stat_mod_ids"]
        if len(perks) != 9:
            return None
        return {"primaryStyleId": r["primary_page_id"], "subStyleId": r["secondary_page_id"],
                "selectedPerkIds": perks, "wr": r["win"] / r["play"]}

    def riot_recommended(self, cid, opgg_pos):
        lcu_pos = {v: k for k, v in LCU_TO_OPGG.items()}.get(opgg_pos, "none").lower()
        pages = self.lcu.get(f"/lol-perks/v1/recommended-pages/champion/{cid}/position/{lcu_pos}/map/11") or []
        if not pages:
            return None
        p = pages[0]
        return {"primaryStyleId": p["primaryPerkStyleId"], "subStyleId": p["secondaryPerkStyleId"],
                "selectedPerkIds": [x["id"] for x in p["perks"]]}

    def own_runes(self, cid):
        page = (self.cfg.get("runas_propias") or {}).get(str(cid))
        if page and len(page.get("selectedPerkIds") or []) == 9:
            return {"primaryStyleId": page["primaryStyleId"], "subStyleId": page["subStyleId"],
                    "selectedPerkIds": list(page["selectedPerkIds"])}
        return None

    def save_own_runes(self):
        """Guarda la pagina de runas que tienes puesta ahora como tus runas de este campeon."""
        cid = self.view.get("pick") or self.view.get("hover")
        if not cid:
            return None
        cur = self.lcu.get("/lol-perks/v1/currentpage") or {}
        perks = cur.get("selectedPerkIds") or []
        if len(perks) != 9 or not cur.get("primaryStyleId"):
            return None
        page = {"primaryStyleId": cur["primaryStyleId"], "subStyleId": cur["subStyleId"], "selectedPerkIds": perks}
        self.cfg.setdefault("runas_propias", {})[str(cid)] = page
        self.view.update(runes={"primary": page["primaryStyleId"], "sub": page["subStyleId"], "perks": perks},
                         rune_source="tus runas guardadas", runes_own=True)
        log(f"Guardé tus runas para {self.name(cid)}: las usaré siempre con este campeón.")
        return cid

    def forget_own_runes(self, cid):
        if (self.cfg.get("runas_propias") or {}).pop(str(cid), None) is not None:
            if self.view.get("pick") == cid:
                self.view["runes_own"] = False
                self.loadout_for = None    # se vuelven a poner las de op.gg
            log(f"Olvidé tus runas de {self.name(cid)}: vuelvo a usar las que más ganan.")
            return True
        return False

    def set_runes(self, cid, opgg_pos, vs, build):
        style = self.style_of(cid)
        own = None if style else self.own_runes(cid)   # el estilo que eliges manda sobre tus runas guardadas
        page = (dict(self.style_build(cid, opgg_pos, style)["page"]) if style
                else own or self.best_rune_page(build))
        source = T("estilo ", "playstyle: ") + T(*E.BY_KEY[style]["name"]) if style else "tus runas guardadas" if own else (
            f"las que más ganan{(' contra ' + self.name(vs)) if vs else ''}: {page['wr']:.1%}") if page else None
        if not page:
            page = self.riot_recommended(cid, opgg_pos)
            source = "recomendadas por Riot"
        if not page:
            log("No encontré runas para este campeón.")
            return
        page.pop("wr", None)
        page.update(name=f"AUTO {self.name(cid)}"[:25], current=True)

        pages = self.lcu.get("/lol-perks/v1/pages") or []
        editable = [p for p in pages if p.get("isDeletable", p.get("isEditable"))]
        # Borra la pagina AUTO anterior; si no hay espacio, borra la pagina actual editable.
        for p in editable:
            if p["name"].startswith("AUTO"):
                self.lcu.delete(f"/lol-perks/v1/pages/{p['id']}")
                editable.remove(p)
                break
        owned = (self.lcu.get("/lol-perks/v1/inventory") or {}).get("ownedPageCount", 2)
        if len(editable) >= owned and editable:
            victim = next((p for p in editable if p.get("current")), editable[0])
            self.lcu.delete(f"/lol-perks/v1/pages/{victim['id']}")
        self.lcu.post("/lol-perks/v1/pages", page)
        self.view.update(runes={"primary": page["primaryStyleId"], "sub": page["subStyleId"],
                                "perks": page["selectedPerkIds"]}, rune_source=source, runes_own=bool(own))
        log(f"Puse las runas de {self.name(cid)}: {source}.")


# ---------------------------------------------------------------- main
def connect():
    while True:
        creds = find_credentials()
        if creds:
            lcu = LCU(*creds)
            try:
                lcu.get("/lol-summoner/v1/current-summoner")
                return lcu
            except Exception:
                pass
        log("Esperando a que abras el cliente de League...")
        time.sleep(5)


def self_test(bot):
    lcu, st = bot.lcu, bot.stats
    log(f"Fase actual: {lcu.get('/lol-gameflow/v1/gameflow-phase')}")
    top_bans = [f"{bot.name(c)} {r:.0%}" for c, r in st.most_banned()[:5]]
    log("Mas baneados ahora: " + ", ".join(top_bans))
    owned = lcu.get("/lol-champions/v1/owned-champions-minimal") or []
    pickable = {c["id"] for c in owned} or set(bot.champ_name)
    log(f"Campeones que tienes: {len(pickable)}")
    for pos in ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]:
        ctx = dict(pos=pos, opgg_pos=LCU_TO_OPGG[pos], banned=set(), taken=set(),
                   ally_intent=set(), enemies=set())
        cid, why = bot.choose(ctx, pickable)
        log(f"  {pos:8} -> {bot.name(cid)} ({why})")
    ctx = dict(pos="MIDDLE", opgg_pos="MID", banned=set(), taken=set(), ally_intent=set(), enemies={238})
    cid, why = bot.choose(ctx, pickable)
    log(f"  MIDDLE vs Zed -> {bot.name(cid)} ({why})")
    page = bot.best_rune_page(st.build(cid, "MID", 238))
    log(f"  Runas para {bot.name(cid)} vs Zed: {page['selectedPerkIds'] if page else 'NO DISPONIBLE'}")


def main():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    lcu = connect()
    me = lcu.get("/lol-summoner/v1/current-summoner") or {}
    log(f"Conectado al cliente como {me.get('gameName') or me.get('displayName', '?')}.")
    bot = AutoChampSelect(lcu, cfg)
    bot.load_champions()
    for lane in ("TOP", "JUNGLE", "MID", "ADC", "SUPPORT"):
        log(f"Mains {lane:7}: " + (", ".join(bot.name(m) for m in bot.mains(lane)) or "(ninguno)"))

    if "--test" in sys.argv:
        self_test(bot)
        return

    log("Listo. Busca partida y juega; yo me encargo del resto. (Ctrl+C para salir)")
    while True:
        try:
            bot.tick()
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if isinstance(e, urllib.error.URLError) and "127.0.0.1" not in str(getattr(e, "reason", "")) \
                    and "refused" not in str(e).lower():
                log(f"Error de red: {e}")
            else:
                log("Se perdio la conexion con el cliente. Reconectando...")
                bot.lcu = lcu = connect()
        except Exception as e:
            log(f"Error: {e}")
        # En la seleccion se mira el cliente 3 veces por segundo para reaccionar a tiempo a los cambios
        time.sleep(0.3 if getattr(bot, "last_phase", None) == "ChampSelect" else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Adios.")
