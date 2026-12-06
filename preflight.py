"""
Comprobaciones al arrancar: lo que LoL Buddy necesita fuera del .exe.
  - Un navegador para la ventana (Edge viene con Windows; sirve Chrome).
  - League of Legends instalado.
Si falta algo, se pregunta y se instala con winget (paquetes oficiales).
"""
import ctypes
import glob
import os
import shutil
import subprocess
import sys
import threading
import webbrowser

MAC = sys.platform == "darwin"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)

LEAGUE_REGIONS = [
    ("LA1", "Latinoamerica Norte (LAN)"), ("LA2", "Latinoamerica Sur (LAS)"),
    ("NA", "Norteamerica (NA)"), ("BR", "Brasil (BR)"), ("EUW", "Europa Oeste (EUW)"),
    ("EUNE", "Europa Nordica y Este (EUNE)"), ("KR", "Corea (KR)"), ("JP", "Japon (JP)"),
    ("OC1", "Oceania (OCE)"), ("TR", "Turquia (TR)"), ("RU", "Rusia (RU)"),
    ("SG2", "Singapur (SG)"), ("PH2", "Filipinas (PH)"), ("TH2", "Tailandia (TH)"),
    ("TW2", "Taiwan (TW)"), ("VN2", "Vietnam (VN)"),
]
LEAGUE_DOWNLOAD_PAGE = "https://www.leagueoflegends.com/es-mx/download/"
EDGE_DOWNLOAD_PAGE = "https://www.microsoft.com/edge/download"


# ------------------------------------------------------------ dialogos de Windows
def _osascript_dialog(title, text, buttons, icon):
    esc = lambda t: t.replace("\\", "\\\\").replace('"', '\\"')
    btns = ", ".join(f'"{esc(b)}"' for b in buttons)
    script = (f'display dialog "{esc(text)}" with title "{esc(title)}" buttons {{{btns}}} '
              f'default button "{esc(buttons[-1])}" with icon {icon}')
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        return r.returncode == 0 and buttons[-1] in r.stdout
    except OSError:
        return False


def ask(title, text):
    """Pregunta Si/No con un cuadro de Windows (o de Mac). Devuelve True si responde Si."""
    if MAC:
        return _osascript_dialog(title, text, ["No", "Sí"], "note")
    MB_YESNO, MB_ICONQUESTION, MB_TOPMOST = 0x4, 0x20, 0x40000
    return ctypes.windll.user32.MessageBoxW(0, text, title, MB_YESNO | MB_ICONQUESTION | MB_TOPMOST) == 6


def info(title, text, error=False):
    if MAC:
        _osascript_dialog(title, text, ["OK"], "stop" if error else "note")
        return
    MB_OK, MB_ICONINFO, MB_ICONERROR, MB_TOPMOST = 0x0, 0x40, 0x10, 0x40000
    ctypes.windll.user32.MessageBoxW(0, text, title, MB_OK | (MB_ICONERROR if error else MB_ICONINFO) | MB_TOPMOST)


# ------------------------------------------------------------ deteccion
def find_browser():
    if MAC:
        apps = ["Google Chrome.app/Contents/MacOS/Google Chrome",
                "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "Brave Browser.app/Contents/MacOS/Brave Browser",
                "Chromium.app/Contents/MacOS/Chromium"]
        candidates = [os.path.join(d, a) for a in apps
                      for d in ("/Applications", os.path.expanduser("~/Applications"))]
        return next((c for c in candidates if os.path.exists(c)), None)
    candidates = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    return next((c for c in candidates if c and os.path.exists(c)), None)


def league_installed():
    if os.environ.get("LOLAUTO_SIMULAR_SIN_LEAGUE"):  # solo para probar la interfaz
        return False
    if MAC:
        return any(os.path.isdir(p) for p in (
            "/Applications/League of Legends.app",
            os.path.expanduser("~/Applications/League of Legends.app"),
            "/Users/Shared/Riot Games/Metadata/league_of_legends.live"))
    if os.path.isdir(r"C:\ProgramData\Riot Games\Metadata\league_of_legends.live"):
        return True
    for drive in "CDEFG":
        if glob.glob(fr"{drive}:\Riot Games\League of Legends\LeagueClient.exe"):
            return True
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Riot Game league_of_legends.live"
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, key))
        return True
    except OSError:
        return False


def winget_available():
    return not MAC and bool(shutil.which("winget"))


def winget_install(package_id, visible=True):
    """Instala un paquete oficial con winget. Devuelve (ok, mensaje)."""
    if not winget_available():
        return False, "winget no esta disponible en este Windows."
    cmd = ["winget", "install", "--id", package_id, "-e",
           "--accept-source-agreements", "--accept-package-agreements"]
    try:
        p = subprocess.run(cmd, creationflags=NEW_CONSOLE if visible else NO_WINDOW,
                           stdin=subprocess.DEVNULL)
    except OSError as e:
        return False, str(e)
    # 0 = instalado; -1978335189 (0x8A15002B) = ya estaba instalado / sin actualizacion
    if p.returncode in (0, -1978335189, 2316632107):
        return True, "Instalado."
    return False, f"winget termino con codigo {p.returncode}."


# ------------------------------------------------------------ navegador (antes de abrir la ventana)
def ensure_browser():
    """Si no hay navegador para la ventana, ofrece instalar Microsoft Edge."""
    if find_browser():
        return True
    if MAC:  # en Mac se usa el navegador predeterminado (Safari) si no hay Chrome ni Edge
        return False
    if not ask("LoL Buddy - Falta un componente",
               "LoL Buddy usa Microsoft Edge para mostrar su ventana y no lo encuentro en tu PC.\n\n"
               "¿Quieres instalarlo ahora? (paquete oficial de Microsoft, unos minutos)"):
        info("LoL Buddy", "Sin Edge intentare abrir la interfaz en tu navegador predeterminado.")
        return False
    ok, msg = winget_install("Microsoft.Edge")
    if ok and find_browser():
        info("LoL Buddy", "Microsoft Edge instalado. Abriendo LoL Buddy...")
        return True
    info("LoL Buddy", f"No pude instalar Edge automaticamente ({msg}).\n\n"
                     f"Puedes descargarlo de:\n{EDGE_DOWNLOAD_PAGE}", error=True)
    try:
        webbrowser.open(EDGE_DOWNLOAD_PAGE)
    except Exception:
        pass
    return False


# ------------------------------------------------------------ League (desde la interfaz)
class LeagueSetup:
    """Estado de la instalacion de League, para mostrarla en la interfaz."""

    def __init__(self):
        self.installed = league_installed()
        self.installing = False
        self.message = ""
        self.dismissed = False

    def state(self):
        if not self.installing and not self.installed:
            self.installed = league_installed()
        return {"installed": self.installed, "installing": self.installing, "message": self.message,
                "dismissed": self.dismissed, "winget": winget_available(),
                "regions": LEAGUE_REGIONS}

    def install(self, region):
        codes = {c for c, _ in LEAGUE_REGIONS}
        if self.installing or region not in codes:
            return False
        if not winget_available():
            self.message = "winget no esta disponible. Abri la pagina oficial de descarga."
            webbrowser.open(LEAGUE_DOWNLOAD_PAGE)
            return False

        def run():
            self.installing = True
            self.message = "Instalando League of Legends... (se abrio una ventana con el progreso)"
            ok, msg = winget_install(f"RiotGames.LeagueOfLegends.{region}")
            self.installing = False
            self.installed = league_installed() or ok
            self.message = ("Listo. Se abrira el cliente de Riot para terminar la descarga del juego; "
                            "inicia sesion y LoL Buddy se conectara solo.") if ok else \
                           f"No se pudo instalar ({msg}). Prueba desde {LEAGUE_DOWNLOAD_PAGE}"

        threading.Thread(target=run, daemon=True).start()
        return True
