"""
Controlar LoL Buddy desde el celular.

- Un tunel gratis de Cloudflare (sin cuenta) da una direccion https publica que llega a un servidor
  pequeno de esta PC que SOLO sirve el estado de la seleccion y recibe tu eleccion. Nada mas de la
  app (ajustes, cerrar, etc.) se puede tocar desde fuera.
- Cada peticion necesita la clave secreta que va en el QR (y solo la tiene tu celular).
- La pagina del celular vive en una direccion fija (GitHub Pages) para que las notificaciones push
  sigan funcionando aunque la direccion del tunel cambie al reiniciar: cada aviso lleva la actual.
"""
import hmac
import json
import os
import platform
import re
import secrets
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import lol_auto as L
import qr
import webpush

PWA_URL = os.environ.get("LOLAUTO_PWA_URL", "https://rubenelizalde-dev.github.io/LoL-Buddy/movil/")
PWA_ORIGIN = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(PWA_URL))
CONTACT = "https://github.com/RubenElizalde-Dev/LoL-Buddy"   # lo piden Google/Apple para las notificaciones
DATA_PATH = os.path.join(L.HERE, "movil.json")
WIN = sys.platform == "win32"
CLOUDFLARED = os.path.join(L.HERE, "cloudflared.exe" if WIN else "cloudflared")
CF_BASE = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
MAX_PHONES = 5
LANE_NAMES = {"es": {"TOP": "Top", "JUNGLE": "Jungla", "MID": "Mid", "ADC": "ADC", "SUPPORT": "Support"},
              "en": {"TOP": "Top", "JUNGLE": "Jungle", "MID": "Mid", "ADC": "ADC", "SUPPORT": "Support"}}


def T(es, en):
    return en if L.LANG["code"] == "en" else es


class Remote:
    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.on = False
        self.status = "off"          # off | downloading | starting | ready | error
        self.error = None
        self.url = None              # direccion actual del tunel
        self.proc = None
        self.server = None
        self.port = None
        self.last_seen = 0           # ultima vez que el celular pregunto el estado
        self.data = self.load()
        self.watch = {}
        threading.Thread(target=self.watch_loop, daemon=True).start()

    # ------------------------------------------------------------ datos guardados (clave, llaves, celulares)
    def load(self):
        try:
            with open(DATA_PATH, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
        if not data.get("token") or not data.get("vapid"):
            data = {"token": secrets.token_urlsafe(18), "vapid": format(webpush.new_key(), "064x"), "phones": []}
            self.save(data)
        return data

    def save(self, data=None):
        data = data or self.data
        tmp = DATA_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        os.replace(tmp, DATA_PATH)

    @property
    def vapid_key(self):
        return int(self.data["vapid"], 16)

    def phones(self):
        return list(self.data.get("phones") or [])

    def ready(self):
        """Hay un celular vinculado y la conexion esta lista: se da mas tiempo para elegir."""
        return self.on and self.status == "ready" and bool(self.phones())

    def test(self):
        """Aviso de prueba, como mucho uno cada 15 s (muchos seguidos hacen que el celular los silencie)."""
        if time.time() - getattr(self, "_test_at", 0) < 15:
            return False
        self._test_at = time.time()
        self.push("LoL Buddy", T("Así te llegarán los avisos.", "This is how notifications will look."), "lb-test")
        return True

    def unlink_all(self):
        with self.lock:
            self.data = {"token": secrets.token_urlsafe(18), "vapid": format(webpush.new_key(), "064x"), "phones": []}
            self.save()
        L.log(T("Desvinculé todos los celulares. Escanea el QR nuevo para volver a conectar uno.",
                "Unlinked every phone. Scan the new QR code to connect one again."))

    # ------------------------------------------------------------ encender / apagar
    def apply(self, enabled):
        if enabled and not self.on:
            self.on = True
            self.error = None
            threading.Thread(target=self.run, daemon=True).start()
        elif not enabled and self.on:
            self.on = False
            self.stop_tunnel()
            self.url = None
            self.status = "off"

    def run(self):
        try:
            if not self.server:
                self.start_server()
            self.tunnel_loop()
        except Exception as e:
            self.status, self.error = "error", str(e)
            L.log(T(f"No pude conectar el celular: {e}", f"Couldn't connect the phone: {e}"))

    def start_server(self):
        remote = self

        class H(Handler):
            R = remote
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    # ------------------------------------------------------------ tunel de Cloudflare
    def download(self):
        if os.path.exists(CLOUDFLARED) and os.path.getsize(CLOUDFLARED) > 1_000_000:
            return
        self.status = "downloading"
        L.log(T("Descargando el conector de Cloudflare para el celular (solo la primera vez)...",
                "Downloading the Cloudflare connector for your phone (first time only)..."))
        if WIN:
            name = "cloudflared-windows-amd64.exe"
        elif sys.platform == "darwin":
            name = "cloudflared-darwin-" + ("arm64" if platform.machine() == "arm64" else "amd64") + ".tgz"
        else:
            name = "cloudflared-linux-amd64"
        tmp = CLOUDFLARED + ".part"
        with urllib.request.urlopen(CF_BASE + name, timeout=120) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        if name.endswith(".tgz"):
            with tarfile.open(tmp) as t:
                member = next(m for m in t.getmembers() if os.path.basename(m.name) == "cloudflared" and m.isfile())
                src = t.extractfile(member)
                with open(CLOUDFLARED, "wb") as f:
                    f.write(src.read())
            os.remove(tmp)
        else:
            os.replace(tmp, CLOUDFLARED)
        if not WIN:
            os.chmod(CLOUDFLARED, 0o755)

    def tunnel_loop(self):
        wait = 5
        while self.on:
            try:
                self.download()
            except Exception as e:
                self.status, self.error = "error", T(f"no pude descargar el conector ({e})", f"couldn't download the connector ({e})")
                time.sleep(30)
                continue
            self.status = "starting"
            self.kill_leftover()
            flags = 0x08000000 if WIN else 0   # CREATE_NO_WINDOW
            try:
                self.proc = subprocess.Popen([CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}"],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                             creationflags=flags)
            except Exception as e:
                self.status, self.error = "error", str(e)
                time.sleep(30)
                continue
            attach_to_job(self.proc)
            self.remember_pid(self.proc.pid)
            started = time.time()
            threading.Thread(target=self.health_loop, args=(self.proc,), daemon=True).start()
            for raw in self.proc.stdout:
                line = raw.decode("utf-8", "replace")
                m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if m and not self.url:
                    self.url = m.group(0)
                if self.url and self.status != "ready" and ("Registered tunnel connection" in line or "connection=" in line):
                    self.status, self.error = "ready", None
                    wait = 5
                    L.log(T("Celular: conexión lista.", "Phone: connection ready."))
                    self.ready_push()
            self.proc.wait()
            self.url = None
            if not self.on:
                break
            self.status = "starting"
            if time.time() - started < 60:
                wait = min(wait * 2, 120)
            time.sleep(wait)

    def health_loop(self, proc):
        """Los tuneles gratis a veces se quedan sin responder: si falla dos veces seguidas, se reinicia."""
        fails = 0
        while self.on and proc.poll() is None:
            time.sleep(90)
            if self.status != "ready" or not self.url:
                continue
            try:
                with urllib.request.urlopen(self.url + "/r/ping", timeout=15) as r:
                    fails = 0 if r.status == 200 else fails + 1
            except Exception:
                fails += 1
            if fails >= 2:
                L.log(T("Celular: la conexión dejó de responder, la reinicio.", "Phone: the connection stopped responding, restarting it."))
                self.status = "starting"
                proc.kill()
                return

    def stop_tunnel(self):
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except Exception:
                pass

    def remember_pid(self, pid):
        self.data["pid"] = pid
        try:
            self.save()
        except Exception:
            pass

    def kill_leftover(self):
        """Si LoL Buddy se cerro de golpe, el conector anterior pudo quedar abierto: se cierra."""
        pid = self.data.get("pid")
        if not pid:
            return
        try:
            if WIN:
                out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                                     text=True, creationflags=0x08000000).stdout.lower()
                if "cloudflared" in out:
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=0x08000000)
            else:
                out = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True, text=True).stdout
                if "cloudflared" in out:
                    os.kill(pid, 9)
        except Exception:
            pass

    # ------------------------------------------------------------ lo que se muestra en Ajustes
    def pair_url(self):
        if not self.url:
            return None
        frag = urllib.parse.urlencode({"u": self.url, "k": self.data["token"], "l": L.LANG["code"]})
        return f"{PWA_URL}#{frag}"

    def view(self, with_qr=False):
        out = {"on": self.on, "status": self.status, "error": self.error, "phones": len(self.phones()),
               "seen": self.last_seen}
        if with_qr:
            link = self.pair_url() if self.status == "ready" else None
            out["link"] = link
            out["qr"] = qr.svg(link, px=5) if link else None
            out["names"] = [p.get("name") or "?" for p in self.phones()]
        return out

    # ------------------------------------------------------------ lo que ve el celular
    def state(self):
        app = self.app
        bot = app.sim_bot or app.bot
        name = bot.name if bot else (lambda c: str(c))
        in_select = bool(bot) and (app.phase == "ChampSelect" or bool(app.sim_bot))
        v = app.view_tr(bot.view) if bot and in_select else None
        out = {"connected": bool(app.lcu), "phase": "ChampSelect" if in_select else app.phase,
               "lang": L.LANG["code"], "running": app.running, "simulation": bool(app.sim_bot),
               "summoner": (app.summoner or {}).get("name"), "now": time.time()}
        if v:
            ch = v.get("choice")
            if ch:
                ch = {"kind": ch["kind"], "left": round(ch.get("left") or 0, 1), "seconds": ch.get("seconds"),
                      "picked": ch.get("picked"), "auto": ch.get("auto"),
                      "options": [{"id": o["id"], "name": name(o["id"]), "why": o.get("why")} for o in ch["options"]]}
            out.update(lane=v.get("lane"), mode=v.get("mode"), stage=v.get("stage"), choice=ch,
                       ban=v.get("ban"), ban_name=name(v["ban"]) if v.get("ban") else None,
                       pick=v.get("pick"), pick_name=name(v["pick"]) if v.get("pick") else None,
                       vs=v.get("vs"), vs_name=name(v["vs"]) if v.get("vs") else None,
                       reason=v.get("reason"))
            wn = v.get("warning")
            if isinstance(wn, dict):
                out["warning"] = {"wr": wn.get("wr"), "tips": list(wn.get("tips") or [])}
        w = self.watch
        if app.phase in ("GameStart", "InProgress") and w.get("pick") and bot:
            out["game"] = {"pick": w["pick"], "pick_name": name(w["pick"]),
                           "vs": w.get("vs"), "vs_name": name(w["vs"]) if w.get("vs") else None}
            plan = getattr(app.bot, "game_plan", None) if app.bot else None
            if plan and plan.get("champ") == w["pick"]:
                out["game"]["plan"] = [{"t": k["t"], "v": k["v"]} for k in plan["keys"]]
        live = app.bot.live.view() if app.bot and app.phase == "InProgress" else None
        if live:
            tip = live.get("tip") or {}
            out["live"] = {"tip": f"{tip.get('name')}: {tip.get('why')}" if tip.get("name") else None,
                           "alerts": [a.get("text") for a in live.get("alerts") or [] if isinstance(a, dict)][:3],
                           "timers": [{"k": t["k"], "at": t["at"], "who": t.get("who")} for t in live.get("timers") or []],
                           "time": live.get("time")}
        return out

    def choose(self, cid):
        bot = self.app.sim_bot or self.app.bot
        return bool(bot) and bot.user_choose(int(cid or 0), phone=True)

    def add_phone(self, sub, name):
        if not isinstance(sub, dict) or not str(sub.get("endpoint", "")).startswith("https://"):
            return False
        keys = sub.get("keys") or {}
        if not keys.get("p256dh") or not keys.get("auth"):
            return False
        with self.lock:
            phones = [p for p in self.phones() if p["sub"]["endpoint"] != sub["endpoint"]]
            phones.append({"sub": {"endpoint": sub["endpoint"], "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}},
                           "name": str(name or "")[:40], "added": int(time.time())})
            self.data["phones"] = phones[-MAX_PHONES:]
            self.save()
        L.log(T("Celular vinculado: te avisaré ahí cuando encuentre partida.", "Phone linked: I'll notify you there when I find a match."))
        return True

    def remove_phone(self, endpoint):
        with self.lock:
            self.data["phones"] = [p for p in self.phones() if p["sub"]["endpoint"] != endpoint]
            self.save()

    # ------------------------------------------------------------ avisos (push)
    def ready_push(self):
        """La direccion de tu PC cambia en cada arranque: un aviso sin sonido se la lleva al celular."""
        if time.time() - getattr(self, "_ready_at", 0) < 60:
            return
        self._ready_at = time.time()
        self.push("LoL Buddy", T("Está listo en tu PC.", "It's ready on your PC."), "lb-ready", ttl=600, silent=True)

    def push(self, title, body, tag, ttl=60, silent=False):
        phones = self.phones()
        if not (self.on and phones and self.url):
            return
        data = {"title": title, "body": body, "tag": tag, "url": self.url, "at": int(time.time() * 1000)}
        if silent:
            data["silent"] = True

        def go(p):
            # Sin "Topic": Google limita mucho los avisos que se reemplazan entre si (unos 20 seguidos y luego
            # 1 cada 3 minutos). El celular ya reemplaza el aviso anterior por su etiqueta (tag).
            code = webpush.send(p["sub"], data, self.vapid_key, CONTACT, ttl=ttl)
            if code in (404, 410):   # el celular borro la suscripcion
                self.remove_phone(p["sub"]["endpoint"])
            elif code not in (200, 201, 202):
                L.log(T(f"Celular: el aviso no se pudo enviar (código {code}).", f"Phone: the notification couldn't be sent (code {code})."))
        for p in phones:
            threading.Thread(target=go, args=(p,), daemon=True).start()

    def watch_loop(self):
        """Mira lo que pasa en el cliente y avisa al celular de lo importante."""
        while True:
            time.sleep(0.4)
            try:
                if self.on and self.phones():
                    self.check()
            except Exception as e:
                L.log(f"Error del aviso al celular: {e}")

    def check(self):
        app, w = self.app, self.watch
        bot = app.sim_bot or app.bot
        phase = "ChampSelect" if app.sim_running else app.phase
        prev = w.get("phase")
        w["phase"] = phase
        lane_names = LANE_NAMES[L.LANG["code"]]
        if phase == "ReadyCheck" and prev != "ReadyCheck":
            auto = app.running and app.cfg.get("auto_accept", True)
            self.push(T("¡Partida encontrada!", "Match found!"),
                      T("La acepté por ti. Te aviso tu línea.", "I accepted it for you. Your role is next.") if auto
                      else T("Acéptala en el cliente.", "Accept it in the client."), "lb-game", ttl=20)
        if phase != "ChampSelect":
            if prev == "ChampSelect" and phase in ("Lobby", "Matchmaking", "None", None) and not w.get("sim"):
                self.push(T("Selección cancelada", "Champ select cancelled"),
                          T("Alguien salió de la selección. ", "Someone dodged. ") +
                          (T("Ya vuelves a estar en cola.", "You're back in queue.") if phase == "Matchmaking" else ""), "lb-game", ttl=60)
            if phase in ("GameStart", "InProgress") and prev in ("ChampSelect", "GameStart") and not w.get("started"):
                w["started"] = True
                me = bot.name(w["pick"]) if bot and w.get("pick") else None
                vs = bot.name(w["vs"]) if bot and w.get("vs") else None
                self.push(T("¡Ya empieza la partida!", "The game is starting!"),
                          (T(f"Juegas {me}", f"You're playing {me}") + (T(f" contra {vs}", f" against {vs}") if vs else "") + ". "
                           if me else "") + T("Corre a la PC.", "Head to your PC."), "lb-game", ttl=120)
            if phase not in ("GameStart", "InProgress"):
                w.pop("started", None)
                w.pop("pick", None)
                w.pop("vs", None)
            w.pop("lane", None)
            w.pop("choice", None)
            w["sim"] = False
            return
        w["sim"] = bool(app.sim_running)
        if not bot:
            return
        v = bot.view
        if not app.sim_running:
            w["pick"], w["vs"] = v.get("pick") or w.get("pick"), v.get("vs") or w.get("vs")
        lane = v.get("lane")
        if lane and lane != w.get("lane") and not v.get("choice"):
            w["lane"] = lane
            if v.get("mode") == "ARAM":
                text = T("Es ARAM: elijo del banco por ti.", "It's ARAM: I'll pick from the bench for you.")
            elif lane in lane_names:
                text = T(f"Te tocó {lane_names[lane]}. Te aviso cuando toque elegir.",
                         f"You got {lane_names[lane]}. I'll ping you when it's time to choose.")
            else:
                text = T("Selección a ciegas. Te aviso cuando toque elegir.", "Blind pick. I'll ping you when it's time to choose.")
            self.push(T("Selección de campeones", "Champ select"), text, "lb-game", ttl=60)
        ch = v.get("choice")
        st = getattr(bot, "offer_state", None)
        if ch and not ch.get("picked") and st:
            key = (ch["kind"], st.get("action"))
            if key != w.get("choice"):
                w["choice"] = key
                w["lane"] = lane
                names = ", ".join(bot.name(o["id"]) for o in ch["options"])
                secs = int(ch.get("left") or 0)
                title = (T("Elige tu baneo", "Choose your ban") if ch["kind"] == "ban"
                         else T("Elige tu campeón", "Choose your champion")) + (f" · {lane_names[lane]}" if lane in lane_names else "")
                self.push(title, f"{names} · " + T(f"tienes {secs} s, si no, tomo {bot.name(ch['options'][0]['id'])}.",
                                                   f"{secs}s left, otherwise I'll take {bot.name(ch['options'][0]['id'])}."),
                          "lb-choice", ttl=max(5, secs))


class Handler(BaseHTTPRequestHandler):
    R = None   # el Remote (se pone al crear el servidor)

    def log_message(self, *a):
        pass

    def cors(self):
        origin = self.headers.get("Origin")
        if origin == PWA_ORIGIN:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-LB-Key")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Max-Age", "600")

    def reply(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.cors()
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        key = self.headers.get("X-LB-Key") or ""
        return hmac.compare_digest(key.encode(), self.R.data["token"].encode())

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/r/ping":
            return self.reply(200, {"ok": True})
        if not self.authorized():
            return self.reply(403, {"error": "key"})
        try:
            if path == "/r/state":
                self.R.last_seen = time.time()
                return self.reply(200, self.R.state())
            if path == "/r/info":
                return self.reply(200, {"vapid": webpush.b64u(webpush.pub_bytes(self.R.vapid_key)),
                                        "lang": L.LANG["code"], "phones": len(self.R.phones())})
        except Exception as e:
            return self.reply(500, {"error": str(e)})
        self.reply(404, {})

    def do_POST(self):
        if not self.authorized():
            return self.reply(403, {"error": "key"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 16384)
            data = json.loads(self.rfile.read(n) or b"{}")
            path = urllib.parse.urlsplit(self.path).path
            if path == "/r/choose":
                return self.reply(200, {"ok": self.R.choose(data.get("id"))})
            if path == "/r/subscribe":
                return self.reply(200, {"ok": self.R.add_phone(data.get("sub"), data.get("name"))})
            if path == "/r/unsubscribe":
                self.R.remove_phone(str(data.get("endpoint", "")))
                return self.reply(200, {"ok": True})
            if path == "/r/test":
                return self.reply(200, {"ok": self.R.test()})
        except Exception as e:
            return self.reply(500, {"error": str(e)})
        self.reply(404, {})


# ------------------------------------------------------------ que el conector se cierre junto con LoL Buddy (Windows)
_JOB = None


def attach_to_job(proc):
    """En Windows mete el conector en un 'job' que se cierra al cerrarse LoL Buddy, aunque sea de golpe."""
    global _JOB
    if not WIN:
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        if not _JOB:
            job = k32.CreateJobObjectW(None, None)

            class LIMIT(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", LIMIT), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]
            info = EXT()
            info.Basic.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
            _JOB = job
        h = k32.OpenProcess(0x0001 | 0x0100, False, proc.pid)   # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        if h:
            k32.AssignProcessToJobObject(wintypes.HANDLE(_JOB), wintypes.HANDLE(h))
            k32.CloseHandle(wintypes.HANDLE(h))
    except Exception:
        pass
