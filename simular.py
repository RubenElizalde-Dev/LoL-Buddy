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
    """Responde como el cliente durante una seleccion de campeon inventada."""

    def __init__(self, real, position, stats=None):
        self.real = real
        self.stats = stats
        self.pos = position
        self.step = 0
        self.accepted = False
        self.ban_champ = 0
        self.pick = {"id": 2, "championId": 0, "completed": False}
        self.ban = {"id": 1, "championId": 0, "completed": False}
        self.spells = None
        self.rune_page = None
        self.item_sets = None
        self.enemy_ids = []
        self.ignored_bans = 0
        self.ally_ids = {}                      # linea -> campeon de cada aliado (al azar de su linea)
        all_ids = [c["id"] for c in real.get("/lol-game-data/assets/v1/champion-summary.json") or []]
        self.all_ids = [i for i in all_ids if 0 < i < 10000]

    # -- fases
    def phase(self):
        return ["ReadyCheck", "ChampSelect", "ChampSelect", "ChampSelect", "ChampSelect", "InProgress"][
            min(self.step, 5)]

    def advance(self):
        if self.step == 0 and self.accepted:
            self.step = 1
        elif self.step == 1:
            self.step = 2                       # empieza la fase de baneos
            self.pick_allies()
        elif self.step == 2 and self.ban["completed"]:
            self.step = 3                       # enemigos eligen, te toca
            stats = self.stats or L.Stats("emerald_plus")
            used = {self.ban["championId"], *self.ally_ids.values()}
            self.enemy_ids = []
            for l in LANES:                     # un campeon al azar de cada linea
                c = random.choice([c for c in lane_pool(stats, l) if c not in used])
                used.add(c)
                self.enemy_ids.append(c)
            rival = self.enemy_ids[LANES.index(self.pos)]
            print(f"\n   >> El equipo enemigo eligio. Tu rival de linea es {self.name(rival)}.\n")
        elif self.step == 3 and self.pick["completed"]:
            self.step = 4
        elif self.step == 4:
            self.step = 5

    def pick_allies(self):
        stats = self.stats or L.Stats("emerald_plus")
        used = set()
        for l in LANES:
            if l != self.pos:
                c = random.choice([c for c in lane_pool(stats, l) if c not in used])
                used.add(c)
                self.ally_ids[l] = c

    def name(self, cid):
        return self.names.get(cid, cid)

    def session(self):
        lanes = ["top", "jungle", "middle", "bottom", "utility"]
        ME = lanes.index(self.pos)
        my_team = [{"cellId": i, "assignedPosition": lane, "championId": 0, "championPickIntent": 0}
                   for i, lane in enumerate(lanes)]
        me = my_team[ME]
        me["championPickIntent"] = self.pick["championId"]
        if self.pick["completed"]:
            me["championId"] = self.pick["championId"]
        # los aliados muestran su campeon (el bot no deberia banearlos) y lo bloquean cuando eligen los enemigos
        for p in my_team:
            c = self.ally_ids.get(p["assignedPosition"], 0)
            if p["cellId"] != ME and c:
                p["championPickIntent"] = c
                if self.step >= 3:
                    p["championId"] = c
        their = [{"cellId": 5 + i, "championId": (self.enemy_ids[i] if self.enemy_ids else 0)} for i in range(5)]
        ban_act = dict(self.ban, type="ban", actorCellId=ME, isAllyAction=True,
                       isInProgress=self.step in (1, 2) and not self.ban["completed"])
        pick_act = dict(self.pick, type="pick", actorCellId=ME, isAllyAction=True,
                        isInProgress=self.step == 3 and not self.pick["completed"])
        return {"localPlayerCellId": ME, "myTeam": my_team, "theirTeam": their,
                "bans": {"myTeamBans": [], "theirTeamBans": []}, "actions": [[ban_act], [pick_act]],
                "timer": {"phase": "PLANNING" if self.step == 1 else "BAN_PICK"}}

    # -- API
    def req(self, method, path, body=None):
        if path == "/lol-gameflow/v1/gameflow-phase":
            return self.phase()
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
            return self.all_ids
        m = re.match(r"/lol-champ-select/v1/session/actions/(\d+)(/complete)?$", path)
        if m:
            act = self.ban if m.group(1) == "1" else self.pick
            # Como el cliente real: al abrir la fase de baneo ignora las primeras ordenes.
            if act is self.ban and (self.step == 1 or self.ignored_bans < 1):
                self.ignored_bans += 1
                return None
            if body and "championId" in body:
                act["championId"] = body["championId"]
            if m.group(2) or (body and body.get("completed")):
                act["completed"] = True
            return None
        if path == "/lol-champ-select/v1/session/my-selection":
            self.spells = body
            return None
        if path == "/lol-perks/v1/pages":
            if method == "POST":
                self.rune_page = body
            return [] if method == "GET" else None
        if path.startswith("/lol-item-sets/"):
            if method == "PUT":
                self.item_sets = body
                return None
            return {"accountId": 0, "itemSets": [], "timestamp": 0}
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
    for _ in range(25):
        bot.tick()
        fake.advance()
        if fake.step == 5:
            bot.tick()
            break
    ok = bool(fake.accepted and fake.ban["completed"] and fake.pick["completed"]
              and fake.spells and fake.rune_page)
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
    real = L.connect()
    perks = real.get("/lol-perks/v1/perks") or []
    perk_names = {p["id"]: p["name"] for p in perks}
    args = [POS_ALIASES.get(a.lower()) for a in sys.argv[1:]]
    positions = [a for a in args if a] or ["top", "jungle", "middle", "bottom", "utility"]
    results = [simulate(real, cfg, p, perk_names) for p in positions]
    print(f"{sum(results)}/{len(results)} simulaciones correctas.")


if __name__ == "__main__":
    main()
