"""Musica original para el comercial (sintetizada, sin derechos de terceros).
Sincronizada con las escenas de promo.html: 0-3.8 intro, drop en 3.8, cierre en 27.4, fin 31."""
import numpy as np, wave, pathlib
from scipy.signal import butter, sosfilt

SR = 44100
DUR = 31.0
N = int(SR * DUR)
rng = np.random.default_rng(7)
L = np.zeros(N); R = np.zeros(N)

def T(sec): return int(sec * SR)
def add(sig, at, gain=1.0, pan=0.0):
    i = T(at)
    if i >= N: return
    sig = sig[: N - i] * gain
    L[i:i + len(sig)] += sig * (1 - max(0, pan))
    R[i:i + len(sig)] += sig * (1 + min(0, pan))
def t_(d): return np.arange(int(d * SR)) / SR
def lp(x, f, o=2): return sosfilt(butter(o, f, "low", fs=SR, output="sos"), x)
def hp(x, f, o=2): return sosfilt(butter(o, f, "high", fs=SR, output="sos"), x)
def bp(x, lo, hi): return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)
def hz(m): return 440 * 2 ** ((m - 69) / 12)
def saw(f, d, det=(0,)):
    t = t_(d); out = 0
    for c in det:
        ff = f * 2 ** (c / 1200)
        out = out + 2 * ((t * ff + rng.random()) % 1) - 1
    return out / len(det)

BPM = 125; B = 60 / BPM; START = 3.8; END = 27.4
# Am - F - C - G
CH = [(57, [57, 60, 64, 69]), (53, [53, 57, 60, 65]), (48, [55, 60, 64, 67]), (55, [55, 59, 62, 67])]

# ---------- drums
def kick():
    t = t_(0.35)
    f = 45 + 110 * np.exp(-t * 35)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9) * 1.0
def clap():
    t = t_(0.25); n = rng.standard_normal(len(t))
    return bp(n, 900, 5000) * np.exp(-t * 18) * 0.9
def hat(open_=False):
    t = t_(0.18 if open_ else 0.05); n = rng.standard_normal(len(t))
    return hp(n, 7000) * np.exp(-t * (14 if open_ else 70)) * 0.35

beats = np.arange(START, END - 0.01, B)
duck = np.ones(N)
for k, bt in enumerate(beats):
    add(kick(), bt, 0.9)
    i = T(bt); w = T(0.22)
    seg = 1 - 0.65 * np.exp(-np.arange(min(w, N - i)) / SR * 14)
    duck[i:i + len(seg)] = np.minimum(duck[i:i + len(seg)], seg)
    if k % 2 == 1: add(clap(), bt, 0.55)
    add(hat(k % 4 == 3), bt + B / 2, 0.8, pan=0.3)
    add(hat(), bt + B / 4, 0.35, pan=-0.3); add(hat(), bt + 3 * B / 4, 0.35, pan=-0.3)

# ---------- bass, arp, pad
bassL = np.zeros(N); padL = np.zeros(N); padR = np.zeros(N)
bar = 4 * B
t0 = START; ci = 0
while t0 < END - 0.01:
    root, notes = CH[ci % 4]
    # bajo en corcheas
    for e in range(8):
        at = t0 + e * B / 2
        if at >= END: break
        d = B / 2 * 0.9
        s = lp(saw(hz(root - 12), d, (0, 7)), 900) * np.exp(-t_(d) * 4)
        i = T(at); bassL[i:i + len(s)] += s[: N - i] * (0.55 if e % 2 else 0.4)
    # arpegio en semicorcheas
    pat = [0, 1, 2, 3, 2, 1, 3, 2]
    for s16 in range(16):
        at = t0 + s16 * B / 4
        if at >= END: break
        m = notes[pat[s16 % 8]] + 12
        d = 0.22
        sig = lp(saw(hz(m), d, (-6, 6)), 3500) * np.exp(-t_(d) * 16)
        add(sig, at, 0.13, pan=0.45 if s16 % 2 else -0.45)
    # pad
    d = min(bar, END - t0) + 0.3
    pd = sum(saw(hz(m), d, (-12, 0, 12)) for m in notes) / 4
    env = np.minimum(1, t_(d) / 0.3) * np.minimum(1, (d - t_(d)) / 0.3)
    pd = lp(pd, 1600) * env
    i = T(t0); n = len(pd[: N - i])
    padL[i:i + n] += pd[:n] * 0.16; padR[i:i + n] += np.roll(pd, 220)[:n] * 0.16
    t0 += bar; ci += 1
L += (bassL + padL) * duck; R += (bassL + padR) * duck

# ---------- intro (0 - 3.8): pad oscuro, tic tac de la cola, golpe en "NO ACEPTADA", subida
d = 3.8
intro = lp(sum(saw(hz(m), d, (-10, 0, 10)) for m in (45, 52, 57, 60)) / 4, 700)
intro *= np.minimum(1, t_(d) / 0.4) * 0.22
add(intro, 0, 1.0)
for k in range(6):  # tic tac mientras se vacia el circulo
    tt = t_(0.06); add(np.sin(2 * np.pi * (1800 if k % 2 == 0 else 1400) * tt) * np.exp(-tt * 60), 0.55 + k * 0.4, 0.35)
tb = t_(1.2)  # golpe
boom = np.sin(2 * np.pi * np.cumsum(38 + 80 * np.exp(-tb * 20)) / SR) * np.exp(-tb * 3.5)
add(boom + lp(rng.standard_normal(len(tb)), 2500) * np.exp(-tb * 10) * 0.5, 2.95, 0.9)
tr = t_(0.8)  # subida al drop
riser = bp(rng.standard_normal(len(tr)), 1500, 9000) * (tr / 0.8) ** 2
add(riser, 3.0, 0.35)

# ---------- efectos sincronizados con la imagen
def whoosh(d=0.5):
    t = t_(d); n = rng.standard_normal(len(t))
    env = np.sin(np.pi * t / d) ** 2
    return bp(n, 600, 6000) * env
for at in (8.8, 13.8, 18.6, 23.6):
    add(whoosh(), at - 0.3, 0.22)
def blip(f, d=0.12):
    t = t_(d); return np.sin(2 * np.pi * f * t) * np.exp(-t * 30)
for k, at in enumerate((5.0, 5.8, 6.6, 7.4)):  # checks
    add(blip(hz(81 + [0, 3, 7, 12][k])), at, 0.22)
add(blip(hz(88), 0.4) + blip(hz(93), 0.4) * 0.6, 9.3, 0.25)   # notificacion
add(blip(hz(95), 0.3), 9.45, 0.18)
add(hp(rng.standard_normal(T(0.03)), 2000) * 0.5, 11.6, 0.3)   # toque
for at in (14.5, 15.4, 16.3, 19.6, 20.0, 20.4):
    add(blip(hz(76), 0.15), at, 0.15)

# ---------- cierre (27.4 - 31): acorde grande con cola
d = 3.6
fin = sum(saw(hz(m), d, (-8, 0, 8)) for m in (45, 57, 64, 69, 72, 76)) / 6
fin = lp(fin, 2200) * np.exp(-t_(d) * 0.9)
tk = t_(0.6); hit = np.sin(2 * np.pi * np.cumsum(40 + 90 * np.exp(-tk * 25)) / SR) * np.exp(-tk * 6)
add(fin, 27.4, 0.45); add(hit, 27.4, 0.9); add(clap(), 27.4, 0.5)
for k, m in enumerate((81, 84, 88, 93)):
    add(blip(hz(m), 0.5), 27.8 + k * 0.12, 0.12, pan=(-0.4 if k % 2 else 0.4))

# eco simple para dar espacio
for x in (L, R):
    y = x.copy(); dl = T(B * 0.75)
    x[dl:] += y[:-dl] * 0.18
# fundido final
fade = np.ones(N); fs = T(1.2); fade[-fs:] = np.linspace(1, 0, fs) ** 2
L *= fade; R *= fade
mx = np.max(np.abs(np.concatenate([L, R])))
st = (np.stack([L, R], 1) / mx * 0.89 * 32767).astype(np.int16)
out = pathlib.Path(__file__).with_name("musica.wav")
with wave.open(str(out), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(st.tobytes())
print("ok", out)
