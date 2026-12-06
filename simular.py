"""
Simulador: finge una partida completa (aceptar -> banear -> enemigos eligen -> tu eliges)
para probar lol_auto.py SIN entrar en cola y SIN cambiar nada en tu cliente.
Usa datos reales del cliente (lista de campeones) y estadisticas reales de op.gg.

Uso:  python simular.py               (prueba en las 5 lineas)
      python simular.py mid           (solo una linea: top, jungle, mid, adc, support)
"""
import json
import random
import re
import sys

import lol_auto as L

POS_ALIASES = {"top": "top", "jungle": "jungle", "jg": "jungle", "mid": "middle", "middle": "middle",
               "adc": "bottom", "bot": "bottom", "bottom": "bottom", "support": "utility",
               "sup": "utility", "utility": "utility"}
LANES = ["top", "jungle", "middle", "bottom", "utility"]
# Por si op.gg no responde: rivales de ejemplo por linea
ENEMIES = {"top": [122, 24, 86, 516, 266], "jungle": [64, 121, 76, 254, 141], "middle": [134, 238, 7, 103, 61],
           "bottom": [222, 51, 81, 145, 21], "utility": [412, 89, 53, 117, 497]}


def lane_pool(stats, lane):
    """Campeones que de verdad se juegan en esa linea (op.gg), para elegir al azar."""
    try:
        table = stats.lane_table(L.LCU_TO_OPGG[lane.upper()])
        pool = [c for c, s in table.items() if s.get("role_rate", 0) >= 0.5 and s.get("play", 0) >= 500]
        if len(pool) >= 5:
            return pool
    except Exception:
        pass
    return list(ENEMIES[lane])


class FakeLCU:
    """Responde como el cliente durante una seleccion de campeon inventada, como una partida real:
    planificacion -> baneos (5 y 5, se revelan al final) -> picks 1-2-2-2-2-1 -> finalizacion."""

    TICKS_PLANNING = 3
    TICKS_TURN = 3          # lo que tarda cada turno de picks de los demas
    TICKS_FINAL = 3

    def __init__(self, real, position, stats=None):
        self.real = real
        self.stats = stats
        self.pos = position
        self.stage = "ready"            # ready, planning, bans, picks, final, game
        self.ticks = 0
        self.accepted = False
        self.done = False
        self.names = {}
        self.ban = {"id": 1, "championId": 0, "completed": False}    # tu baneo
        self.pick = {"id": 2, "championId": 0, "completed": False}   # tu pick
        self.ignored_bans = 0
        self.spells = None
        self.skin = 0                   # skin que te puso LoL Buddy
        self._skins = {}
        self.rune_page = None
        self.item_sets = None
        all_ids = [c["id"] for c in real.get("/lol-game-data/assets/v1/champion-summary.json") or []]
        self.all_ids = [i for i in all_ids if 0 < i < 10000]
        # Equipos: celdas 0-4 aliados (orden de pick), 5-9 enemigos. Tu lugar y las lineas, al azar.
        self.my_cell = random.randrange(5)
        others = [l for l in LANES if l != position]
        random.shuffle(others)
        self.ally_lane = {c: (position if c == self.my_cell else others.pop()) for c in range(5)}
        enemy_lanes = LANES[:]
        random.shuffle(enemy_lanes)
        self.enemy_lane = {5 + i: l for i, l in enumerate(enemy_lanes)}
        self.enemies_first = random.random() < 0.5
        a, e = list(range(5)), list(range(5, 10))
        first, second = (e, a) if self.enemies_first else (a, e)
        self.turns = [first[0:1], second[0:2], first[1:3], second[2:4], first[3:5], second[4:5]]
        self.turn = 0
        self.champ = {}                 # celda -> campeon (aliados: su hover; enemigos: al bloquear)
        self.locked = set()             # celdas que ya bloquearon
        self.ally_bans, self.enemy_bans = [], []
        self.bans_revealed = False

    # -- campeones al azar (cada uno de su linea)
    def _stats(self):
        return self.stats or L.Stats("emerald_plus")

    def _used(self):
        return set(self.champ.values()) | set(self.ally_bans) | set(self.enemy_bans) | {self.ban["championId"], self.pick["championId"]}

    def _random_for(self, lane):
        pool = [c for c in lane_pool(self._stats(), lane) if c not in self._used()]
        return random.choice(pool) if pool else random.choice([c for c in self.all_ids if c not in self._used()])

    def _opponent(self, cell):
        """Campeon ya bloqueado del rival de linea de esa celda (o None si aun no elige)."""
        if cell >= 5:
            lane = self.enemy_lane[cell]
            mine = next(c for c in range(5) if self.ally_lane[c] == lane)
            if mine == self.my_cell:
                return self.pick["championId"] if self.pick["completed"] else None
        else:
            lane = self.ally_lane[cell]
            mine = next(c for c in range(5, 10) if self.enemy_lane[c] == lane)
        return self.champ.get(mine) if mine in self.locked else None

    def _best_for(self, lane, cell):
        """Como elegiria un buen jugador: counter de su rival de linea si ya eligio;
        si no, uno de los mas fuertes de su linea. Un poco de azar entre los 3 mejores."""
        st = self._stats()
        opos = L.LCU_TO_OPGG[lane.upper()]
        used = self._used() - {self.champ.get(cell)}
        try:
            table = st.lane_table(opos)
        except Exception:
            table = {}
        scores = {c: L.smooth(v["win_rate"] * v["play"], v["play"]) for c, v in table.items()
                  if v.get("role_rate", 0) >= 0.5 and v.get("play", 0) >= 1000 and c not in used}
        why = "de los más fuertes de su línea"
        opp = self._opponent(cell)
        if opp:
            try:
                rows = st.counters(opp, opos)   # win = partidas que gano el rival contra cada campeon
            except Exception:
                rows = []
            counter = {r["champion_id"]: L.smooth(r["play"] - r["win"], r["play"]) for r in rows
                       if r["champion_id"] in scores and r.get("play", 0) >= 100}
            if counter:
                scores, why = counter, f"counter de {self.name(opp)}"
        if not scores:
            return self._random_for(lane), "al azar"
        best = sorted(scores, key=scores.get, reverse=True)[:3]
        return random.choice(best), why

    def _setup_draft(self):
        """Al empezar: hovers de tus aliados y los baneos que haran los demas."""
        try:
            top = [c for c, _ in self._stats().most_banned()[:16]]   # se banea lo mas peligroso
        except Exception:
            top = list(self.all_ids)
        for c in range(5):
            if c != self.my_cell:
                self.champ[c] = self._best_for(self.ally_lane[c], c)[0]   # lo que piensa elegir
        pool = [c for c in top if c not in self.champ.values()]
        random.shuffle(pool)
        self.ally_bans = pool[:5]       # 5 por si tu baneo coincide con uno (quedan 4 + el tuyo)
        self.enemy_bans = pool[5:11]    # 6: si tu baneo coincide con uno, quedan 5

    def name(self, cid):
        return self.names.get(cid, cid)

    # -- avance del tiempo (1 llamada = 1 "segundo")
    def phase(self):
        return {"ready": "ReadyCheck", "game": "InProgress"}.get(self.stage, "ChampSelect")

    def advance(self):
        self.ticks += 1
        if self.stage == "ready" and self.accepted:
            self.stage, self.ticks = "planning", 0
            self._setup_draft()
            side = "el equipo enemigo elige primero" if self.enemies_first else "tu equipo elige primero"
            print(f"\n   >> Seleccion de campeon: eres el pick {self.my_cell + 1} de tu equipo y {side}.\n")
        elif self.stage == "planning" and self.ticks >= self.TICKS_PLANNING:
            self.stage, self.ticks = "bans", 0
        elif self.stage == "bans" and self.ban["completed"] and self.ticks >= 2:
            self.bans_revealed = True
            self.ally_bans = [c for c in self.ally_bans if c != self.ban["championId"]][:4]
            self.enemy_bans = [c for c in self.enemy_bans if c != self.ban["championId"]][:5]
            self.stage, self.ticks = "picks", 0
        elif self.stage == "picks":
            cells = self.turns[self.turn]
            others = [c for c in cells if c != self.my_cell]
            if self.ticks >= self.TICKS_TURN:
                for c in others:
                    if c not in self.locked:
                        lane = self.enemy_lane[c] if c >= 5 else self.ally_lane[c]
                        self.champ[c], why = self._best_for(lane, c)
                        if c >= 5 and lane == self.pos:
                            print(f"\n   >> Tu rival de linea eligio a {self.name(self.champ[c])} ({why}).\n")
                        self.locked.add(c)
            if all(c in self.locked or (c == self.my_cell and self.pick["completed"]) for c in cells):
                if self.my_cell in cells:
                    self.locked.add(self.my_cell)
                self.turn += 1
                self.ticks = 0
                if self.turn >= len(self.turns):
                    self.stage = "final"
        elif self.stage == "final" and self.ticks >= self.TICKS_FINAL:
            self.stage = "game"
            self.done = True

    def status(self):
        """Lo que esta pasando ahora, para mostrarlo en la interfaz mientras corre la simulacion."""
        st = self.stage
        if st == "ready":
            return {"step": 0, "title": "Partida encontrada", "text": "Aceptando la partida por ti..."}
        if st == "planning":
            return {"step": 1, "title": "Planificación", "text": "Le enseño a tu equipo el campeón que pienso elegir."}
        if st == "bans":
            text = ("Tu baneo ya está puesto. Esperando a los demás..." if self.ban["completed"]
                    else "Elige a quién banear en las 3 opciones; si no eliges, baneo al más peligroso de tu línea.")
            return {"step": 1, "title": "Seleccionando baneos", "text": text}
        if st == "picks":
            cur = self.turns[self.turn] if self.turn < len(self.turns) else []
            n = f"Turno {self.turn + 1} de {len(self.turns)}"
            if self.my_cell in cur and not self.pick["completed"]:
                return {"step": 2, "title": "¡Es tu turno!", "text": f"{n}: elige una de las 3 opciones; si no eliges, bloqueo la mejor."}
            who = "el equipo enemigo" if cur and cur[0] >= 5 else "tus aliados"
            extra = " Tu campeón ya está bloqueado." if self.pick["completed"] else ""
            return {"step": 2, "title": "Selección de campeón",
                    "text": f"{n}: {'elige' if len(cur) == 1 else 'eligen'} {who} ({len(cur)}).{extra}"}
        if st == "final":
            return {"step": 3, "title": "Preparándose para la partida", "text": "Runas, hechizos y objetos listos."}
        return {"step": 4, "title": "Simulación terminada", "text": "Así funcionaría en una partida de verdad."}

    def _carousel(self):
        """Como el carrusel del cliente: las skins del campeon que bloqueaste; tienes la mitad (al azar)."""
        cid = self.pick["championId"]
        if not self.pick["completed"] or not cid:
            return []
        if cid not in self._skins:
            data = self.real.get(f"/lol-game-data/assets/v1/champions/{cid}.json") or {}
            self._skins[cid] = []
            for sk in data.get("skins") or []:
                mine = sk.get("isBase", False) or random.random() < 0.5
                self._skins[cid].append({
                    "championId": cid, "id": sk["id"], "name": sk.get("name"),
                    "isBase": sk.get("isBase", sk["id"] == cid * 1000), "disabled": False, "unlocked": mine,
                    # cromas: tienes la mitad de los de las skins que tienes
                    "childSkins": [{"championId": cid, "id": ch["id"], "name": ch.get("name"), "disabled": False,
                                    "unlocked": mine and random.random() < 0.5}
                                   for ch in sk.get("chromas") or []]})
        return self._skins[cid]

    def session(self):
        my_team = []
        for c in range(5):
            p = {"cellId": c, "assignedPosition": self.ally_lane[c], "championId": 0, "championPickIntent": 0}
            if c == self.my_cell:
                p["championPickIntent"] = self.pick["championId"]
                p["selectedSkinId"] = self.skin or self.pick["championId"] * 1000
                if self.pick["completed"]:
                    p["championId"] = self.pick["championId"]
            else:
                p["championPickIntent"] = self.champ.get(c, 0)
                if c in self.locked:
                    p["championId"] = self.champ[c]
            my_team.append(p)
        their = [{"cellId": c, "championId": self.champ[c] if c in self.locked else 0} for c in range(5, 10)]
        in_bans = self.stage in ("planning", "bans")
        ban_actions = [dict(self.ban, type="ban", actorCellId=self.my_cell, isAllyAction=True,
                            isInProgress=in_bans and not self.ban["completed"])]
        cur = self.turns[self.turn] if self.stage == "picks" and self.turn < len(self.turns) else []
        pick_groups = []
        for t, cells in enumerate(self.turns):
            group = []
            for c in cells:
                if c == self.my_cell:
                    group.append(dict(self.pick, type="pick", actorCellId=c, isAllyAction=True,
                                      isInProgress=c in cur and not self.pick["completed"]))
                else:
                    group.append({"id": 100 + c, "type": "pick", "actorCellId": c, "isAllyAction": c < 5,
                                  "championId": self.champ.get(c, 0) if c in self.locked else 0,
                                  "completed": c in self.locked, "isInProgress": c in cur and c not in self.locked})
            pick_groups.append(group)
        bans = {"myTeamBans": ([self.ban["championId"]] + self.ally_bans) if self.bans_revealed else [],
                "theirTeamBans": list(self.enemy_bans) if self.bans_revealed else []}
        timer = {"planning": "PLANNING", "final": "FINALIZATION"}.get(self.stage, "BAN_PICK")
        return {"localPlayerCellId": self.my_cell, "myTeam": my_team, "theirTeam": their,
                "bans": bans, "actions": [ban_actions] + pick_groups, "timer": {"phase": timer}}

    # -- API
    def req(self, method, path, body=None):
        if path == "/lol-gameflow/v1/gameflow-phase":
            return self.phase()
        if path == "/lol-gameflow/v1/session":
            return {}  # la simulacion no tiene "partida en curso" real
        if path == "/lol-matchmaking/v1/ready-check":
            return {"playerResponse": "Accepted" if self.accepted else "None"}
        if path == "/lol-matchmaking/v1/ready-check/accept":
            self.accepted = True
            return None
        if path == "/lol-champ-select/v1/session":
            return self.session()
        if path == "/lol-champ-select/v1/bannable-champion-ids":
            return [-1]  # tu cliente siempre devuelve esto
        if path == "/lol-champ-select/v1/pickable-champion-ids":
            return [c for c in self.all_ids if c not in self._used() or c == self.pick["championId"]]
        m = re.match(r"/lol-champ-select/v1/session/actions/(\d+)(/complete)?$", path)
        if m:
            act = self.ban if m.group(1) == "1" else self.pick
            # Como el cliente real: en planificacion y al abrir los baneos ignora la primera orden.
            if act is self.ban and (self.stage != "bans" or self.ignored_bans < 1):
                self.ignored_bans += 1
                return None
            if act is self.pick and (m.group(2) or (body and body.get("completed"))) and \
                    self.my_cell not in (self.turns[self.turn] if self.stage == "picks" else []):
                return None  # aun no es tu turno: solo se guarda el hover
            if body and "championId" in body:
                act["championId"] = body["championId"]
            if m.group(2) or (body and body.get("completed")):
                act["completed"] = True
            return None
        if path == "/lol-champ-select/v1/session/my-selection":
            if body and "selectedSkinId" in body:
                self.skin = body["selectedSkinId"]
            else:
                self.spells = body
            return None
        if path == "/lol-champ-select/v1/skin-carousel-skins":
            return self._carousel()
        if path.startswith("/lol-item-sets/"):
            if method == "PUT":
                self.item_sets = body
                return None
            return {"accountId": 0, "itemSets": [], "timestamp": 0}
        if path == "/lol-perks/v1/pages":
            if method == "POST":
                self.rune_page = body
            return [] if method == "GET" else None
        if path == "/lol-perks/v1/inventory":
            return {"ownedPageCount": 2}
        if method != "GET":
            raise RuntimeError(f"(simulador) llamada no esperada: {method} {path}")
        return self.real.get(path)   # datos de solo lectura del cliente real

    def get(self, p): return self.req("GET", p)
    def post(self, p, b=None): return self.req("POST", p, b)
    def patch(self, p, b): return self.req("PATCH", p, b)
    def delete(self, p): return self.req("DELETE", p)


def simulate(real, cfg, position, perk_names):
    print("=" * 60)
    print(f" SIMULACION - linea: {position.upper()}")
    print("=" * 60)
    fake = FakeLCU(real, position)
    bot = L.AutoChampSelect(fake, cfg)
    fake.stats = bot.stats
    bot.load_champions()
    fake.names = bot.champ_name
    for _ in range(300):
        bot.tick()
        fake.advance()
        if fake.done:
            break
    ok = bool(fake.accepted and fake.ban["completed"] and fake.pick["completed"]
              and fake.spells and fake.rune_page)
    v = bot.view
    print(f"   Texto en En vivo: {bot.name(v.get('pick'))} vs {bot.name(v['vs']) if v.get('vs') else '-'}: {v.get('reason')}")
    if v.get("vs") and bot.name(v["vs"]) not in (v.get("reason") or ""):
        print("   !! El texto no habla de tu rival actual.")
        ok = False
    if fake.rune_page:
        print("   Runas:", ", ".join(perk_names.get(p, str(p)) for p in fake.rune_page["selectedPerkIds"]))
    print(f"\n   RESULTADO: {'TODO OK' if ok else 'ALGO FALLO'}\n")
    return ok


def main():
    with open(L.CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["pick_delay_seconds"] = 0
    cfg["accept_delay_seconds"] = 0
    cfg["ban_delay_seconds"] = 0
    cfg["ban_retry_seconds"] = 0
    cfg["dar_opciones"] = False   # en consola no hay ventana para elegir
    real = L.connect()
    perks = real.get("/lol-perks/v1/perks") or []
    perk_names = {p["id"]: p["name"] for p in perks}
    args = [POS_ALIASES.get(a.lower()) for a in sys.argv[1:]]
    positions = [a for a in args if a] or ["top", "jungle", "middle", "bottom", "utility"]
    results = [simulate(real, cfg, p, perk_names) for p in positions]
    print(f"{sum(results)}/{len(results)} simulaciones correctas.")


if __name__ == "__main__":
    main()
