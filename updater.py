"""
Actualizaciones: busca la ultima version publicada en GitHub (Releases), descarga el .exe,
lo cambia por el actual y reinicia el programa (solo cuando el usuario pulsa Actualizar). Solo funciona en el .exe (no al correr con Python).
"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

REPO = "RubenElizalde-Dev/lol-auto-champ-select-made-with-ai"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
HEADERS = {"User-Agent": "LoLAuto-updater", "Accept": "application/vnd.github+json"}
FROZEN = getattr(sys, "frozen", False)


def parse(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3])


def latest():
    """(version, url del .exe) de la ultima version publicada, o None."""
    req = urllib.request.Request(API, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=10) as r:
        rel = json.loads(r.read())
    exe = next((a for a in rel.get("assets") or [] if a.get("name", "").lower().endswith(".exe")), None)
    if not exe:
        return None
    return rel.get("tag_name", ""), exe["browser_download_url"]


def newer_than(current):
    try:
        found = latest()
    except Exception:
        return None  # sin internet o GitHub no responde: se intenta mas tarde
    if found and parse(found[0]) > parse(current):
        return found
    return None


def old_path():
    # junto al .exe, con su mismo nombre (sirve aunque se llame "LoL Auto.exe" o "LoL Buddy.exe")
    return os.path.splitext(sys.executable)[0] + ".old.exe"


def install(url):
    """Descarga el .exe nuevo y lo pone en lugar del actual (el actual queda como .old.exe)."""
    exe = sys.executable
    tmp = exe + ".new"
    req = urllib.request.Request(url, headers={"User-Agent": "LoLAuto-updater"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
    with open(tmp, "rb") as f:
        head = f.read(2)
    if head != b"MZ" or os.path.getsize(tmp) < 1_000_000:
        os.remove(tmp)
        raise RuntimeError("la descarga no es un .exe valido")
    old = old_path()
    if os.path.exists(old):
        os.remove(old)
    os.rename(exe, old)        # Windows deja renombrar un .exe que esta corriendo
    try:
        os.rename(tmp, exe)
    except OSError:
        os.rename(old, exe)    # si algo falla, se deja todo como estaba
        raise


def restart(args):
    """Abre el .exe (ya actualizado) como un programa nuevo e independiente, como un doble clic."""
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # que no reuse la carpeta temporal de este proceso
    os.startfile(sys.executable, "open", subprocess.list2cmdline(args), os.path.dirname(sys.executable))


def cleanup_old():
    """Borra el .exe anterior (puede tardar un momento en cerrarse)."""
    for _ in range(30):
        try:
            if os.path.exists(old_path()):
                os.remove(old_path())
            return
        except OSError:
            time.sleep(1)


def hard_exit():
    """Cierra este proceso al instante (os._exit desde un hilo puede quedarse colgado en Windows)."""
    try:
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p          # handle de 64 bits (si no, se trunca)
        k.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        k.TerminateProcess(k.GetCurrentProcess(), 0)
    finally:
        os._exit(0)
