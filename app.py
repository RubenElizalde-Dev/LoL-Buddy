"""
LoL Buddy - interfaz
Abre una ventana (Edge en modo app) con la interfaz y corre el bot en segundo plano.
Uso: python app.py   (o doble clic en Iniciar.bat)
"""
import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Sin consola (pythonw / .exe) no hay stdout/stderr: se redirigen a nada.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import lol_auto as L
import preflight
import remote
import simular
import updater

VERSION = "1.16.0"
BUSY_PHASES = ("ReadyCheck", "ChampSelect", "GameStart", "InProgress", "Reconnect")
UPDATE_CHECK_SECONDS = 10 * 60
UPDATE = {"found": None, "busy": False}   # version nueva encontrada en GitHub (tag, url)

HERE = L.HERE
# ui.html va dentro del .exe (carpeta temporal _MEIPASS) o junto al script
RES = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
UI_PATH = os.path.join(RES, "ui.html")
ICON_PATH = os.path.join(RES, "icono.ico")
DEFAULT_CONFIG = {
    "mains": {"TOP": [], "JUNGLE": [], "MID": [], "ADC": [], "SUPPORT": []},
    "auto_accept": True, "auto_ban": True, "auto_pick": True, "lock_in": True,
    "auto_runes": True, "auto_spells": True, "auto_items": True, "main_winrate_minimo": 0.49,
    "rango_estadisticas": "emerald_plus", "min_partidas": 1000, "min_role_rate": 0.15,
    "rol_principal_minimo": 0.5, "accept_delay_seconds": 1, "pick_delay_seconds": 2,
    "ban_delay_seconds": 1.5, "ban_retry_seconds": 3, "activo": True, "evitar": {}, "primer_pick": "main", "tutorial_visto": False,
    "first_pick": {"TOP": [], "JUNGLE": [], "MID": [], "ADC": [], "SUPPORT": []},
    "flash_tecla": {"TOP": "D", "JUNGLE": "D", "MID": "D", "ADC": "D", "SUPPORT": "D"},
    "dar_opciones": True, "opciones_segundos": 10, "avisar_al_elegir": True, "skin_aleatoria": True,
    "historial_propio": True, "composicion_equipo": True, "sinergia": True, "aviso_matchup": True,
    "matchup_dificil": 0.47, "aram_auto": True, "aram_reroll": True, "aviso_descanso": True, "idioma": "es",
    "resumen_partida": True, "ayuda_partida": True, "notificaciones": True, "runas_propias": {},
    "movil": False, "movil_segundos": 25,
    "duo": True, "rivales_dificiles": True, "temporizadores": True, "plan_partida": True, "info_jugadores": True, "cerrar_en_partida": True, "modo_ligero": False,
    "meta_lp": None, "perfiles": {}, "perfil": "", "guia_version": 1,
}
PORT = int(os.environ.get("LOLAUTO_PORT", "47821"))
CDRAGON = "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/"
EDITABLE = {
    "auto_accept": bool, "auto_ban": bool, "auto_pick": bool, "lock_in": bool,
    "auto_runes": bool, "auto_spells": bool, "auto_items": bool, "tutorial_visto": bool, "primer_pick": str, "main_winrate_minimo": float,
    "rol_principal_minimo": float, "rango_estadisticas": str, "pick_delay_seconds": float,
    "ban_delay_seconds": float, "ban_retry_seconds": float, "accept_delay_seconds": float,
    "dar_opciones": bool, "opciones_segundos": float, "avisar_al_elegir": bool, "skin_aleatoria": bool,
    "historial_propio": bool, "composicion_equipo": bool, "sinergia": bool, "aviso_matchup": bool,
    "matchup_dificil": float, "aram_auto": bool, "aram_reroll": bool, "aviso_descanso": bool, "idioma": str,
    "resumen_partida": bool, "ayuda_partida": bool, "notificaciones": bool,
    "movil": bool, "movil_segundos": float,
    "duo": bool, "rivales_dificiles": bool, "temporizadores": bool, "plan_partida": bool, "info_jugadores": bool, "cerrar_en_partida": bool, "modo_ligero": bool, "guia_version": int,
}
# Modo ligero: para PCs justas. Apaga lo que lee mucho del cliente o de internet y lo que trabaja
# durante la partida; aceptar, banear, elegir, runas, hechizos y objetos siguen igual.
# Tus ajustes no se borran: al quitar el modo ligero vuelven a como los tenias.
LITE_OFF = ("info_jugadores", "rivales_dificiles", "ayuda_partida", "temporizadores", "plan_partida",
            "duo", "sinergia", "aviso_matchup")
LITE_ON = ("cerrar_en_partida",)


class Config(dict):
    """La configuracion, pero con el modo ligero aplicado al leerla (en disco se guarda tal cual)."""
    def _lite(self, k):
        return (k in LITE_OFF or k in LITE_ON) and dict.get(self, "modo_ligero")

    def get(self, k, default=None):
        return (k in LITE_ON) if self._lite(k) else dict.get(self, k, default)

    def __getitem__(self, k):
        return (k in LITE_ON) if self._lite(k) else dict.__getitem__(self, k)


# Lo que guarda un perfil (mains, first picks, evitar, flash y los ajustes de la pestana Ajustes)
PROFILE_KEYS = ["mains", "first_pick", "evitar", "flash_tecla"] + [
    k for k in EDITABLE if k not in ("tutorial_visto", "guia_version", "idioma", "movil", "movil_segundos")]
LANES = ["TOP", "JUNGLE", "MID", "ADC", "SUPPORT"]


class App:
    def __init__(self):
        if not os.path.exists(L.CONFIG_PATH):
            write_config(DEFAULT_CONFIG)
        with open(L.CONFIG_PATH, encoding="utf-8") as f:
            self.cfg = Config({**DEFAULT_CONFIG, **json.load(f)})
        self.running = self.cfg.get("activo", True)
        L.LANG["code"] = "en" if self.cfg.get("idioma") == "en" else "es"
        self.lcu = None
        self.bot = None
        self.summoner = None
        self.phase = None
        self.static = None
        self.static_rev = 0     # sube cada vez que cambian los datos de campeones (la ventana los recarga)
        self.lanes_try = 0
        self.splash = {}
        self.assets = {}
        self.sim_bot = None
        self.sim_running = False
        self.sim_fake = None
        self.last_poll = None
        self.bye_at = None      # la ventana aviso que se cerro
        self.lock = threading.Lock()
        self.setup = preflight.LeagueSetup()
        self.remote = remote.Remote(self)          # controlar desde el celular
        self.remote.apply(self.cfg.get("movil", False))

    # ------------------------------------------------------------ conexion y bucle
    def try_connect(self):
        creds = L.find_credentials()
        if not creds:
            return False
        lcu = L.LCU(*creds)
        try:
            me = lcu.get("/lol-summoner/v1/current-summoner") or {}
        except Exception:
            return False
        if not me:
            return False
        self.lcu = lcu
        self.summoner = {"name": me.get("gameName") or me.get("displayName") or "?",
                         "tag": me.get("tagLine") or "",
                         "icon": f"/lol-game-data/assets/v1/profile-icons/{me.get('profileIconId', 1)}.jpg",
                         "level": me.get("summonerLevel")}
        self.bot = L.AutoChampSelect(lcu, self.cfg)
        self.bot.phone_ready = self.remote.ready
        self.bot.load_champions()
        self.load_static()
        L.log(f"Conectado al cliente como {self.summoner['name']}.")
        return True

    def load_static(self):
        champs = self.lcu.get("/lol-game-data/assets/v1/champion-summary.json") or []
        perks = self.lcu.get("/lol-game-data/assets/v1/perks.json") or []
        styles = (self.lcu.get("/lol-game-data/assets/v1/perkstyles.json") or {}).get("styles", [])
        spells = self.lcu.get("/lol-game-data/assets/v1/summoner-spells.json") or []
        static = {
            "lanes_ok": False,
            "champions": sorted([{"id": c["id"], "name": c["name"], "alias": c.get("alias", ""),
                                  "icon": c["squarePortraitPath"]}
                                 for c in champs if 0 < c["id"] < 10000], key=lambda c: c["name"]),
            "perks": {p["id"]: {"name": p["name"], "icon": p["iconPath"]} for p in perks},
            "styles": {s["id"]: {"name": s["name"], "icon": s["iconPath"]} for s in styles},
            "spells": {s["id"]: {"name": s["name"], "icon": s["iconPath"]} for s in spells},
            "items": {i["id"]: {"name": i["name"], "icon": i["iconPath"]}
                      for i in (self.lcu.get("/lol-game-data/assets/v1/items.json") or [])},
        }
        self.static = static
        self.static_rev += 1
        threading.Thread(target=self.load_lanes, daemon=True).start()

    def load_lanes(self):
        """Lineas de cada campeon (op.gg) para los filtros del selector: su linea principal
        y las que juega de verdad (>= 35 % de sus partidas; asi Viktor no sale de ADC).
        Va aparte para no hacer esperar a la conexion; si op.gg falla, se reintenta."""
        self.lanes_try = time.time()
        static, bot = self.static, self.bot
        if not static or not bot or static.get("lanes_ok"):
            return

        def real_lanes(c):
            pos = sorted(c.get("positions") or [], key=lambda p: -(p.get("stats") or {}).get("role_rate", 0))
            return [p["name"] for i, p in enumerate(pos)
                    if i == 0 or (p.get("stats") or {}).get("role_rate", 0) >= 0.35]
        try:
            lanes = {c["id"]: real_lanes(c) for c in bot.stats.all_champions()}
        except Exception as e:
            L.log(f"No pude leer las lineas de los campeones (lo intento de nuevo en 30 s): {e}")
            return
        if not lanes:
            return
        for c in static["champions"]:
            c["lanes"] = lanes.get(c["id"], [])
        static["lanes_ok"] = True
        self.static_rev += 1   # la ventana vuelve a pedir los campeones, ya con sus lineas

    def loop(self):
        last_try = 0
        while True:
            try:
                if not self.lcu:
                    if time.time() - last_try > 5:
                        last_try = time.time()
                        if not self.try_connect():
                            self.phase = None
                else:
                    self.phase = self.lcu.get("/lol-gameflow/v1/gameflow-phase")
                    if self.phase == "ChampSelect" and self.sim_bot and not self.sim_running:
                        self.sim_bot = None  # una seleccion real reemplaza la simulacion
                    if (self.static and not self.static.get("lanes_ok")
                            and time.time() - self.lanes_try > 30):
                        self.lanes_try = time.time()
                        threading.Thread(target=self.load_lanes, daemon=True).start()
                    if self.running:
                        self.bot.tick()
            except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
                if self.lcu and not self.client_alive():
                    L.log("Se perdio la conexion con el cliente. Esperando a que vuelva...")
                    self.lcu = self.bot = self.summoner = None
                    self.phase = None
            except Exception as e:
                L.log(f"Error: {e}")
            # En la seleccion se mira el cliente 3 veces por segundo: un cambio de linea u orden
            # en el ultimo segundo se detecta a tiempo.
            time.sleep(0.3 if self.phase == "ChampSelect" else
                       2 if self.cfg.get("modo_ligero") and self.phase != "ReadyCheck" else 1)

    def client_alive(self):
        try:
            self.lcu.get("/lol-gameflow/v1/gameflow-phase")
            return True
        except Exception:
            return False

    # ------------------------------------------------------------ acciones de la interfaz
    def state(self, since):
        self.last_poll = time.time()
        shown = self.sim_bot or self.bot
        return {
            "connected": bool(self.lcu),
            "summoner": self.summoner,
            "phase": self.phase,
            "version": VERSION,
            "static_rev": self.static_rev,
            "updated_from": UPDATED_FROM,
            "update": ({"version": UPDATE["found"][0].lstrip("v"), "busy": UPDATE["busy"],
                        "blocked": self.phase in BUSY_PHASES} if UPDATE["found"] else None),
            "running": self.running,
            "simulation": bool(self.sim_bot),
            "sim_running": self.sim_running,
            "sim_status": ({k: L.tr(v) for k, v in self.sim_fake.status().items()}
                           if self.sim_running and self.sim_fake else None),
            "view": self.view_tr(shown.view) if shown else None,
            "rest": self.bot.rest_hint if self.bot else None,
            "my_stats": self.bot.my_stats if self.bot else {},
            "last_game": self.bot.last_game if self.bot else None,
            "live": self.bot.live.view() if self.bot and self.phase == "InProgress" else None,
            "history_at": self.bot.history_at if self.bot else 0,
            "plan": self.bot.game_plan if self.bot and self.phase in ("GameStart", "InProgress", "Reconnect") else None,
            "lobby_duo": self.bot.duo if self.bot and self.phase in ("Lobby", "Matchmaking") else None,
            "setup": self.setup.state(),
            "movil": self.remote.view(),
            "log": [{"id": i, "text": t} for i, t in L.LOG_LINES if i > since],
        }

    @staticmethod
    def view_tr(view):
        """Los textos de la seleccion en tu idioma (se escriben en espanol)."""
        if L.LANG["code"] != "en" or not view:
            return view
        v = dict(view)
        for k in ("reason", "items_note", "rune_source"):
            v[k] = L.tr(v.get(k))
        if v.get("choice"):
            v["choice"] = dict(v["choice"], options=[dict(o, why=L.tr(o.get("why"))) for o in v["choice"]["options"]])
        return v

    def save_config(self, changes):
        with self.lock:
            for k, typ in EDITABLE.items():
                if k in changes:
                    self.cfg[k] = typ(changes[k])
            if "mains" in changes:
                mains = {}
                for lane in LANES:
                    names = [str(n) for n in (changes["mains"].get(lane) or [])][:5]
                    mains[lane] = names
                self.cfg["mains"] = mains
            if "first_pick" in changes:
                self.cfg["first_pick"] = {lane: [str(n) for n in ((changes["first_pick"] or {}).get(lane) or [])][:5]
                                          for lane in LANES}
            if "evitar" in changes:
                self.cfg["evitar"] = {str(k): [str(e) for e in v][:10]
                                      for k, v in (changes["evitar"] or {}).items() if v}
            if "flash_tecla" in changes:
                self.cfg["flash_tecla"] = {lane: ("F" if str((changes["flash_tecla"] or {}).get(lane, "D")).upper() == "F" else "D")
                                           for lane in LANES}
            if "runas_propias" in changes:   # solo se pueden quitar desde aqui (se guardan desde la seleccion)
                keep = {str(k) for k in (changes["runas_propias"] or {})}
                self.cfg["runas_propias"] = {k: v for k, v in (self.cfg.get("runas_propias") or {}).items() if k in keep}
            if "idioma" in changes:
                self.cfg["idioma"] = "en" if changes["idioma"] == "en" else "es"
                L.LANG["code"] = self.cfg["idioma"]
            if "meta_lp" in changes:
                self.cfg["meta_lp"] = self.lp_goal(changes["meta_lp"])
            if "movil_segundos" in changes:
                self.cfg["movil_segundos"] = min(28.0, max(10.0, self.cfg["movil_segundos"]))
            if "movil" in changes:
                self.remote.apply(self.cfg["movil"])
            if "aviso_descanso" in changes and self.bot:
                self.bot.check_rest()
            if "rango_estadisticas" in changes and self.bot:
                self.bot.stats = L.Stats(self.cfg["rango_estadisticas"])
            self.cfg["activo"] = self.running
            prof = self.cfg.get("perfil")
            if prof and prof in (self.cfg.get("perfiles") or {}):   # el perfil activo guarda tus cambios
                self.cfg["perfiles"][prof] = self.snapshot()
            write_config(self.cfg)

    def snapshot(self):
        return copy.deepcopy({k: self.cfg.get(k) for k in PROFILE_KEYS if k in self.cfg})

    def profile(self, data):
        """Perfiles de configuracion: guardar el actual con un nombre, cambiar a otro o borrarlo."""
        action, name = data.get("action"), str(data.get("name") or "").strip()[:30]
        with self.lock:
            profs = self.cfg.setdefault("perfiles", {})
            if action == "save" and name:
                if name not in profs and len(profs) >= 8:
                    return {"ok": False, "error": "max"}
                profs[name] = self.snapshot()
                self.cfg["perfil"] = name
                L.log(L.T(f"Perfil «{name}» guardado.", f"Profile “{name}” saved."))
            elif action == "load" and name in profs:
                snap = copy.deepcopy(profs[name])
                self.cfg["perfil"] = ""            # que no se sobrescriba mientras se carga
            elif action == "delete" and name in profs:
                del profs[name]
                if self.cfg.get("perfil") == name:
                    self.cfg["perfil"] = ""
            else:
                return {"ok": False}
            write_config(self.cfg)
        if action == "load":
            self.save_config(snap)
            with self.lock:
                self.cfg["perfil"] = name
                write_config(self.cfg)
            L.log(L.T(f"Perfil «{name}» activado.", f"Profile “{name}” activated."))
        return {"ok": True, "config": self.cfg}

    def lp_goal(self, g):
        """Meta de LP: {q, tier, division, from}. "from" = tus LP al ponerla (para la barra de progreso)."""
        if not isinstance(g, dict) or g.get("tier") not in L.X.TIERS:
            return None
        q = "RANKED_FLEX_SR" if g.get("q") == "RANKED_FLEX_SR" else "RANKED_SOLO_5x5"
        div = g.get("division") if g.get("division") in L.X.DIVS and L.X.TIERS.index(g["tier"]) < 7 else ""
        cur = None
        if self.bot:
            c = self.bot.progress.current.get(q) or self.bot.progress.data["snap"].get(q)
            if c and c.get("tier") in L.X.TIERS:
                cur = L.X.abs_lp(c["tier"], c.get("division"), c.get("lp"))
        old = self.cfg.get("meta_lp") or {}
        same = old.get("q") == q and old.get("tier") == g["tier"] and old.get("division", "") == div
        return {"q": q, "tier": g["tier"], "division": div, "from": old.get("from") if same else cur}

    def reset_settings(self):
        """Vuelve la pestana Ajustes a como venia al descargar la app.
        No toca tus mains, first picks ni campeones a evitar."""
        keys = [k for k in EDITABLE if k not in ("tutorial_visto", "guia_version", "idioma")] + ["flash_tecla", "min_partidas", "min_role_rate"]
        self.save_config({k: json.loads(json.dumps(DEFAULT_CONFIG[k])) for k in keys if k in EDITABLE or k == "flash_tecla"})
        with self.lock:
            for k in ("min_partidas", "min_role_rate"):
                self.cfg[k] = DEFAULT_CONFIG[k]
            write_config(self.cfg)
        L.log("Ajustes restablecidos a los de fábrica (tus mains y first picks no se tocaron).")

    def own_runes(self, data):
        if not self.bot:
            return {"ok": False}
        with self.lock:
            if data.get("action") == "save":
                cid = self.bot.save_own_runes()
            else:
                cid = self.bot.forget_own_runes(int(data.get("id") or 0)) and int(data.get("id") or 0)
            if cid:
                write_config(self.cfg)
        return {"ok": bool(cid), "config": self.cfg}

    def stats_page(self):
        if not self.bot:
            return {}
        return L.X.stats_page(self.bot, self.bot.progress, self.bot.rivals)

    def suggestions(self):
        if not self.bot:
            return {}
        hit = getattr(self, "_sugg", None)
        key = (json.dumps(self.cfg.get("mains"), sort_keys=True), self.bot.history_at)
        if hit and hit[0] == key and time.time() - hit[1] < 3600:
            return hit[2]
        try:
            owned = {c["id"] for c in self.lcu.get("/lol-champions/v1/owned-champions-minimal") or []
                     if (c.get("ownership") or {}).get("owned", True)}
        except Exception:
            owned = None
        data = L.X.suggestions(self.bot, owned or None)
        self._sugg = (key, time.time(), data)
        return data

    def set_running(self, value):
        self.running = bool(value)
        self.cfg["activo"] = self.running
        write_config(self.cfg)
        L.log("Bot ACTIVADO." if self.running else "Bot en PAUSA (no hara nada en el cliente).")

    def simulate(self, lane):
        if self.sim_running or not self.lcu:
            return False
        lane = simular.POS_ALIASES.get(lane.lower(), "middle")

        def run():
            self.sim_running = True
            try:
                cfg = copy.deepcopy(self.cfg)
                cfg.update(pick_delay_seconds=0, accept_delay_seconds=0, ban_delay_seconds=0,
                           ban_retry_seconds=0, notificaciones=False)
                fake = simular.FakeLCU(self.lcu, lane)
                self.sim_fake = fake
                bot = L.AutoChampSelect(fake, cfg)
                bot.phone_ready = self.remote.ready
                fake.stats = bot.stats
                bot.champ_name, bot.champ_by_name = self.bot.champ_name, self.bot.champ_by_name
                # tu historial ya leido (la simulacion no lo vuelve a leer)
                bot.history, bot.my_stats, bot.history_dirty = self.bot.history, self.bot.my_stats, False
                fake.names = bot.champ_name
                self.sim_bot = bot
                lane_name = {"top": "Top", "jungle": "Jungla", "middle": "Mid", "bottom": "ADC", "utility": "Support"}[lane]
                L.log(f"--- Simulación de {lane_name} iniciada (no toca tu cliente). ---")
                for _ in range(300):
                    bot.tick()
                    fake.advance()
                    if fake.done:
                        break
                    bot.tick()        # que la interfaz vea al instante lo que acaba de pasar
                    time.sleep(0.8)
                time.sleep(1.5)   # que se vea "Simulación terminada" un momento
                L.log("--- Simulación terminada. ---")
            except Exception as e:
                L.log(f"Error en la simulacion: {e}")
            finally:
                self.sim_running = False

        threading.Thread(target=run, daemon=True).start()
        return True

    def splash_path(self, cid):
        if cid not in self.splash and self.lcu:
            data = self.lcu.get(f"/lol-game-data/assets/v1/champions/{cid}.json") or {}
            skins = data.get("skins") or [{}]
            self.splash[cid] = skins[0].get("uncenteredSplashPath") or skins[0].get("splashPath")
        return self.splash.get(cid)

    def asset(self, path):
        """Imagenes del cliente (con cache). Devuelve (bytes, tipo) o None."""
        if path in self.assets:
            return self.assets[path]
        if not self.lcu or not path.startswith("/lol-game-data/"):
            return None
        r = urllib.request.Request(self.lcu.base + path, headers={"Authorization": self.lcu.headers["Authorization"]})
        try:
            with urllib.request.urlopen(r, context=self.lcu.ctx, timeout=10) as resp:
                item = (resp.read(), resp.headers.get("Content-Type", "image/png"))
        except Exception:
            return None
        if len(self.assets) > 800:
            self.assets.clear()
        self.assets[path] = item
        return item


def write_config(cfg):
    tmp = L.CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, L.CONFIG_PATH)


def cdragon_url(path):
    rest = path.replace("/lol-game-data/assets/", "", 1).lower()
    return CDRAGON + rest


# ------------------------------------------------------------ servidor web local
APP = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body=b"", ctype="application/json", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        # el icono nunca se guarda en cache (si cambia, la ventana y la barra de tareas lo ven al momento)
        cache = "max-age=86400" if ctype.startswith("image/") and ctype != "image/x-icon" else "no-store"
        if "Cache-Control" not in (headers or {}):
            self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj, default=list).encode())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                with open(UI_PATH, "rb") as f:
                    return self.send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/favicon.ico" and os.path.exists(ICON_PATH):
                with open(ICON_PATH, "rb") as f:
                    return self.send(200, f.read(), "image/x-icon")
            if u.path.startswith("/icon-") and u.path.endswith(".png"):
                png = icon_png(int(u.path[6:-4] or 0)) if u.path[6:-4].isdigit() else None
                if png:
                    return self.send(200, png, "image/png", {"Cache-Control": "no-store"})
                return self.send(404, b"")
            if u.path == "/manifest.json":
                man = {"name": "LoL Buddy", "short_name": "LoL Buddy", "display": "standalone",
                       "background_color": "#05080f", "theme_color": "#05080f",
                       "icons": [{"src": f"/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"}
                                 for n in (48, 64, 128, 256)]}
                return self.send(200, json.dumps(man).encode(), "application/manifest+json")
            if u.path == "/api/state":
                return self.json(APP.state(int((q.get("since") or ["0"])[0])))
            if u.path == "/api/static":
                return self.json(APP.static or {})
            if u.path == "/api/config":
                return self.json(APP.cfg)
            if u.path == "/api/stats":
                return self.json(APP.stats_page())
            if u.path == "/api/suggestions":
                return self.json(APP.suggestions())
            if u.path == "/api/movil":
                return self.json(APP.remote.view(with_qr=True))
            if u.path == "/asset":
                p = (q.get("p") or [""])[0]
                item = APP.asset(p)
                if item:
                    return self.send(200, item[0], item[1])
                return self.send(302, headers={"Location": cdragon_url(p)})
            if u.path.startswith("/splash/"):
                cid = int(u.path.rsplit("/", 1)[1])
                p = APP.splash_path(cid)
                item = APP.asset(p) if p else None
                if item:
                    return self.send(200, item[0], item[1])
                return self.send(302, headers={
                    "Location": f"https://cdn.communitydragon.org/latest/champion/{cid}/splash-art/centered"})
            self.send(404, b"{}")
        except Exception as e:
            traceback.print_exc()
            self.json({"error": str(e)}, 500)

    def do_POST(self):
        try:
            data = self.body()
            if self.path == "/api/config":
                APP.save_config(data)
                return self.json({"ok": True, "config": APP.cfg})
            if self.path == "/api/reset_settings":
                APP.reset_settings()
                return self.json({"ok": True, "config": APP.cfg})
            if self.path == "/api/update":
                return self.json(start_update())
            if self.path == "/api/update_check":   # boton "Buscar actualizacion"
                return self.json(check_update_now())
            if self.path == "/api/running":
                APP.set_running(data.get("running"))
                return self.json({"ok": True})
            if self.path == "/api/league_install":
                return self.json({"ok": APP.setup.install(str(data.get("region", "")))})
            if self.path == "/api/league_dismiss":
                APP.setup.dismissed = True
                return self.json({"ok": True})
            if self.path == "/api/choose":   # elegiste una de las 3 opciones (ban o pick)
                shown = APP.sim_bot or APP.bot
                ok = bool(shown) and shown.user_choose(int(data.get("id") or 0))
                return self.json({"ok": ok})
            if self.path == "/api/build":   # elegiste un estilo de juego (vacio = recomendado)
                sim = APP.sim_bot
                shown = sim or APP.bot
                return self.json({"ok": bool(shown) and shown.choose_build(
                    str(data.get("k") or ""), now=bool(sim) and not APP.sim_running)})
            if self.path == "/api/quit":   # se abrio otra version de LoL Buddy y toma su lugar
                L.log("Se abrió otra versión de LoL Buddy; esta se cierra.")
                threading.Timer(0.3, lambda: (APP.remote.stop_tunnel(), os._exit(0))).start()
                return self.json({"ok": True})
            if self.path == "/api/bye":   # la ventana se esta cerrando (o recargando)
                APP.bye_at = time.time()
                return self.json({"ok": True})
            if self.path == "/api/profile":   # perfiles de configuracion
                return self.json(APP.profile(data))
            if self.path == "/api/runes":   # guardar u olvidar tus propias runas de un campeon
                return self.json(APP.own_runes(data))
            if self.path == "/api/movil":   # desvincular celulares o mandar un aviso de prueba
                if data.get("action") == "unlink":
                    APP.remote.unlink_all()
                elif data.get("action") == "test":
                    APP.remote.test()
                return self.json(APP.remote.view(with_qr=True))
            if self.path == "/api/simulate":
                return self.json({"ok": APP.simulate(data.get("lane", "mid"))})
            self.send(404, b"{}")
        except Exception as e:
            traceback.print_exc()
            self.json({"error": str(e)}, 500)


class Server(ThreadingHTTPServer):
    """Puerto exclusivo: si ya hay un LoL Buddy abierto, no se puede abrir otro bot."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def icon_png(size):
    """PNG de ese tamano sacado de icono.ico (para que la ventana y la barra de tareas se vean nitidas)."""
    import struct
    with open(ICON_PATH, "rb") as f:
        data = f.read()
    count = struct.unpack_from("<H", data, 4)[0]
    for i in range(count):
        w, _h, _c, _r, _p, _b, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        if (w or 256) == size:
            return data[offset:offset + length]
    return None


def window_icon_loop():
    """Pone el pinguino a tamano real en la ventana y la barra de tareas.
    Edge en modo app usa el favicon de 16 px estirado (se ve borroso), asi que se lo cambiamos."""
    if os.name != "nt" or not os.path.exists(ICON_PATH):
        return
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.LoadImageW.restype = wintypes.HANDLE
    u.SendMessageW.restype = ctypes.c_ssize_t
    u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    try:  # para leer la escala real de la pantalla (125 %, 150 %...)
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    WM_SETICON, WM_GETICON, SM_CXICON, SM_CXSMICON = 0x80, 0x7F, 11, 49
    cache = {}

    def icon(px):
        if px not in cache:
            cache[px] = u.LoadImageW(None, ICON_PATH, 1, px, px, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        return cache[px]

    def metric(idx, dpi):
        try:
            return u.GetSystemMetricsForDpi(idx, dpi)
        except Exception:
            return u.GetSystemMetrics(idx)

    found = []
    seen_at = None    # cuando se vio la ventana por ultima vez
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        if u.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(hwnd, buf, 64)
            if buf.value == "Chrome_WidgetWin_1":
                u.GetWindowTextW(hwnd, buf, 64)
                if buf.value == "LoL Buddy":
                    found.append(hwnd)
        return True

    each_cb = proc(each)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    raised = False    # ya se trajo la ventana al frente para esta eleccion
    was_main = True   # LoL Buddy ya estaba delante cuando hubo que avisar: se queda abierta al terminar
    prev_fg = None    # ventana que tenias delante antes del aviso (p. ej. el cliente de League)
    hide_at = None    # cuando minimizar la ventana tras elegir (si no era la principal)

    def bring_to_front(hwnd):
        """La trae al frente UNA vez (tambien encima del cliente de League) y le da el foco.
        No se queda 'siempre encima': despues puedes minimizarla o cambiar de ventana."""
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)                                  # SW_RESTORE
        u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x43)                 # HWND_TOPMOST: pasa delante de todo...
        u.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x43)                 # ...y vuelve a ser normal (HWND_NOTOPMOST)
        # Windows solo deja tomar el foco a quien ya lo tiene: nos "pegamos" a esa ventana un momento
        fg = u.GetForegroundWindow()
        me_t = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_t = u.GetWindowThreadProcessId(fg, None) if fg else 0
        if fg_t and fg_t != me_t:
            u.AttachThreadInput(me_t, fg_t, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        if fg_t and fg_t != me_t:
            u.AttachThreadInput(me_t, fg_t, False)

    while True:
        try:
            found.clear()
            u.EnumWindows(each_cb, 0)
            # En partida la ventana se cierra para dejarle la memoria al juego y vuelve sola al terminar
            if sleep_window(u, found):
                seen_at = None
                time.sleep(0.5)
                continue
            # Se cerro la ventana de LoL Buddy: se cierra el programa (y deja de elegir por ti)
            if found:
                seen_at = time.time()
            elif seen_at and time.time() - seen_at > 4 and not UPDATE["busy"]:
                quit_closed()
            for hwnd in found:
                try:
                    dpi = u.GetDpiForWindow(hwnd) or 96
                except Exception:
                    dpi = 96
                big, small = icon(metric(SM_CXICON, dpi)), icon(metric(SM_CXSMICON, dpi))
                if big and u.SendMessageW(hwnd, WM_GETICON, 1, 0) != big:
                    u.SendMessageW(hwnd, WM_SETICON, 1, big)
                if small and u.SendMessageW(hwnd, WM_GETICON, 0, 0) != small:
                    u.SendMessageW(hwnd, WM_SETICON, 0, small)
            # Te toca elegir entre 3 opciones: la ventana se abre delante UNA vez para que lo veas.
            # Lo que hagas despues (minimizarla, cambiar de ventana) se respeta: no se vuelve a traer.
            bot = APP.sim_bot or APP.bot if APP else None
            ch = (bot.view.get("choice") if bot else None) or None
            waiting = bool(ch and not ch.get("picked"))
            if waiting and not raised and found and APP.cfg.get("avisar_al_elegir", True):
                raised = True
                # Se mira antes de traerla: ¿la estabas usando tu?
                fg = u.GetForegroundWindow()
                was_main = fg in found and not u.IsIconic(fg)
                prev_fg = None if was_main else fg
                hide_at = None
                for hwnd in found:
                    bring_to_front(hwnd)
            elif not waiting and raised:
                raised = False
                if not was_main:
                    hide_at = time.time() + 1.5   # un momento para que veas lo elegido
            if hide_at and time.time() >= hide_at:
                hide_at = None
                # Solo si sigues en LoL Buddy: se minimiza y vuelves a lo que tenias (el cliente de League).
                # Si ya la minimizaste o te fuiste a otra ventana, no se toca nada.
                fg = u.GetForegroundWindow()
                if fg in found and not u.IsIconic(fg):
                    for hwnd in found:
                        u.ShowWindow(hwnd, 6)                       # SW_MINIMIZE
                    if prev_fg and u.IsWindow(prev_fg):
                        u.SetForegroundWindow(prev_fg)
        except Exception:
            pass
        time.sleep(0.5)


WINDOW = {"proc": None, "asleep": False, "was_min": False, "min_on_wake": False, "prev_fg": None}


def sleep_window(u, found):
    """Cierra la ventana al empezar la partida (si no la estas mirando) y la vuelve a abrir al
    terminar, minimizada si lo estaba. Devuelve True mientras la ventana esta dormida."""
    if not APP:
        return False
    ph = APP.phase
    in_game = ph in ("GameStart", "InProgress", "Reconnect")
    if WINDOW["asleep"]:
        APP.last_poll, APP.bye_at = time.time(), None     # que no se cierre el programa sin ventana
        if found:                                         # la volviste a abrir tu
            WINDOW["asleep"] = False
            return False
        if not in_game:
            WINDOW["asleep"] = False
            WINDOW["min_on_wake"] = WINDOW["was_min"]
            WINDOW["prev_fg"] = u.GetForegroundWindow()
            L.log("La partida terminó: vuelvo a abrir la ventana de LoL Buddy.")
            open_window(f"http://127.0.0.1:{PORT}/")
            APP.last_poll = time.time()
        return True
    if found and WINDOW["min_on_wake"]:
        WINDOW["min_on_wake"] = False
        for hwnd in found:
            u.ShowWindow(hwnd, 7)                         # SW_SHOWMINNOACTIVE
        if WINDOW["prev_fg"] and u.IsWindow(WINDOW["prev_fg"]):
            u.SetForegroundWindow(WINDOW["prev_fg"])
    bot = APP.bot
    choosing = bool(bot and (bot.view.get("choice") or {}) and not bot.view["choice"].get("picked"))
    if (found and ph == "InProgress" and APP.cfg.get("cerrar_en_partida", True) and not APP.sim_running
            and not choosing and u.GetForegroundWindow() not in found):
        WINDOW["was_min"] = all(u.IsIconic(h) for h in found)
        WINDOW["asleep"] = True
        APP.last_poll = time.time()
        for hwnd in found:
            u.PostMessageW(hwnd, 0x10, 0, 0)              # WM_CLOSE: se cierra como si pulsaras la X
        threading.Timer(6, kill_window).start()           # por si quedo algun proceso de Edge
        L.log("Empezó la partida: cierro la ventana de LoL Buddy para que el juego tenga más memoria. "
              "Sigo funcionando y la vuelvo a abrir al terminar.")
        return True
    return False


def kill_window():
    p = WINDOW["proc"]
    if WINDOW["asleep"] and p and p.poll() is None:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# La ventana es un Edge aparte: sin extensiones, barra lateral, compras, traductor ni servicios de
# fondo que no hacen falta para una sola pagina local (unos 230 MB menos de RAM y 4 procesos menos).
LIGHT_WINDOW = [
    "--disable-extensions", "--disable-component-extensions-with-background-pages",
    "--disable-background-networking", "--disable-component-update", "--disable-sync",
    "--disable-default-apps", "--no-default-browser-check", "--disable-breakpad",
    "--disable-features=msEdgeSidebarV2,msShoppingTrigger,msEdgeShoppingUI,EdgeCollections,msUndersideButton,"
    "Translate,msEdgeTranslate,AutofillServerCommunication,MediaRouter,OptimizationHints,msImplicitSignin,"
    "msEdgeEnhanceImages,msEdgeAutoDarkMode,SpareRendererForSitePerProcess",
    "--disk-cache-size=8000000",
]


def open_window(url):
    exe = preflight.find_browser()
    profile = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "LoLAutoChampSelect", "ventana")
    if exe:
        WINDOW["proc"] = subprocess.Popen([exe, f"--app={url}", "--window-size=1340,880", "--autoplay-policy=no-user-gesture-required",
                          f"--user-data-dir={profile}", "--no-first-run"] + LIGHT_WINDOW)
        return
    webbrowser.open(url)


def quit_closed():
    L.log("Ventana cerrada. Adios.")
    APP.remote.stop_tunnel()
    os._exit(0)


def watchdog():
    """Cierra el programa cuando cierras la ventana: al momento si avisa al cerrarse,
    o si deja de preguntar por el estado (por si el aviso no llega)."""
    started = time.time()
    while True:
        time.sleep(1)
        if WINDOW["asleep"]:
            continue
        bye = APP.bye_at
        # 4 s de margen: si solo se recargo, vuelve a preguntar y no se cierra
        if bye and (APP.last_poll or 0) < bye and time.time() - bye > 4:
            quit_closed()
        if APP.last_poll and time.time() - APP.last_poll > 150:
            quit_closed()
        # Reiniciado tras actualizar sin abrir ventana: si la ventana anterior ya no existe, se cierra.
        if UPDATED_FROM and not APP.last_poll and time.time() - started > 90:
            APP.remote.stop_tunnel()
            os._exit(0)


def update_now(found):
    """Descarga e instala la version nueva y reinicia (solo cuando el usuario pulsa Actualizar)."""
    tag, url = found
    L.log(f"Actualizando a {tag}. Descargando...")
    try:
        updater.install(url)
    except Exception as e:
        L.log(f"No pude actualizar: {e}")
        UPDATE["busy"] = False
        return
    L.log(f"Actualizado a {tag}. Reiniciando...")
    args = [a for a in sys.argv[1:] if not a.startswith("--updated-from=")] + [f"--updated-from={VERSION}"]
    if "--no-window" not in args:
        args.append("--no-window")  # la ventana que ya tienes abierta se conecta sola a la nueva
    APP.remote.stop_tunnel()
    SERVER.shutdown()       # para el servidor limpiamente (libera el puerto para la version nueva)
    SERVER.server_close()
    updater.restart(args)
    updater.hard_exit()


def start_update():
    if not UPDATE["found"] or UPDATE["busy"]:
        return {"ok": False, "msg": "No hay actualizacion pendiente."}
    if APP.phase in BUSY_PHASES:
        return {"ok": False, "msg": "Termina la partida o la seleccion de campeon y vuelve a intentarlo."}
    UPDATE["busy"] = True
    threading.Thread(target=update_now, args=(UPDATE["found"],), daemon=True).start()
    return {"ok": True}


CHECK = {"at": 0, "last": None}


def check_update_now():
    """Boton "Buscar actualizacion": mira GitHub en el momento (como mucho una vez cada 10 s,
    para no gastar el limite de consultas de GitHub)."""
    if time.time() - CHECK["at"] < 10 and CHECK["last"]:
        return CHECK["last"]
    CHECK["at"] = time.time()
    try:
        found = updater.latest()
    except Exception:
        CHECK["last"] = None
        return {"ok": False, "error": "offline"}
    if found and updater.parse(found[0]) > updater.parse(VERSION):
        if updater.FROZEN:   # con Python (sin .exe) solo se avisa: no hay nada que reemplazar
            if found != UPDATE["found"]:
                L.log(f"Hay una version nueva: {found[0]}. Pulsa Actualizar cuando quieras.")
            UPDATE["found"] = found
        res = {"ok": True, "found": found[0].lstrip("v"), "can_update": updater.FROZEN}
    else:
        res = {"ok": True, "found": None, "current": VERSION}
    CHECK["last"] = res
    return res


def update_check_loop():
    """Revisa GitHub al abrir y cada 10 minutos; solo avisa (el boton aparece en la interfaz)."""
    while True:
        found = updater.newer_than(VERSION)
        if found and found != UPDATE["found"]:
            L.log(f"Hay una version nueva: {found[0]}. Pulsa Actualizar cuando quieras.")
        if found:
            UPDATE["found"] = found
        time.sleep(UPDATE_CHECK_SECONDS)


def running_version(url):
    """Version del LoL Buddy que ya esta abierto en el puerto (None si no responde)."""
    try:
        with urllib.request.urlopen(url + "api/state", timeout=3) as r:
            return json.loads(r.read()).get("version") or "?"
    except Exception:
        return None


def port_owner_pids():
    """Procesos que escuchan en el puerto de LoL Buddy (para cerrar una version vieja)."""
    try:
        if L.MAC:
            out = subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"], capture_output=True,
                                 text=True, timeout=10).stdout
            return [int(x) for x in out.split()]
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return list({int(l.split()[-1]) for l in out.splitlines()
                     if f"127.0.0.1:{PORT} " in l and "LISTEN" in l.upper()})
    except Exception:
        return []


def replace_old_instance(url):
    """Si esta abierta otra version (p. ej. la anterior sigue de fondo), se cierra para abrir esta.
    Devuelve True si el puerto quedo libre."""
    other = running_version(url)
    if other == VERSION:
        return False          # es esta misma version: solo se abre la ventana
    L.log(f"Estaba abierta otra versión de LoL Buddy ({other or 'desconocida'}); la cierro para abrir la v{VERSION}.")
    try:  # versiones nuevas: se cierran solas al pedirlo
        req = urllib.request.Request(url + "api/quit", data=b"{}", method="POST")
        urllib.request.urlopen(req, timeout=3).read()
    except Exception:
        pass
    for i in range(20):
        time.sleep(0.5)
        if not running_version(url):
            return True
        if i == 4:  # versiones viejas no tienen /api/quit: se cierra el proceso
            for pid in port_owner_pids():
                if pid != os.getpid():
                    try:
                        if L.MAC:
                            os.kill(pid, 9)
                        else:
                            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    except Exception:
                        pass
    return not running_version(url)


UPDATED_FROM = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--updated-from=")), None)


def main():
    global APP, SERVER
    url = f"http://127.0.0.1:{PORT}/"
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        server = None
        # Ya hay uno abierto: si es otra version (la vieja seguia de fondo), se cierra y se abre esta.
        if replace_old_instance(url):
            for _ in range(10):
                try:
                    server = Server(("127.0.0.1", PORT), Handler)
                    break
                except OSError:
                    time.sleep(0.5)
        if not server:
            open_window(url)   # es esta misma version: solo abre la ventana
            return
    SERVER = server
    if updater.FROZEN:
        threading.Thread(target=updater.cleanup_old, daemon=True).start()
    APP = App()
    L.log(f"LoL Buddy v{VERSION} iniciado." + (f" (actualizado desde v{UPDATED_FROM})" if UPDATED_FROM else ""))
    if updater.FROZEN:
        threading.Thread(target=update_check_loop, daemon=True).start()
    threading.Thread(target=APP.loop, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    threading.Thread(target=window_icon_loop, daemon=True).start()
    if "--no-window" not in sys.argv:
        preflight.ensure_browser()  # si falta Edge, pregunta e instala
        open_window(url)
    server.serve_forever()
    while UPDATE["busy"]:   # el servidor se paro para actualizar: se espera a que se cierre este proceso
        time.sleep(1)


if __name__ == "__main__":
    main()
