"""
Notificaciones push al celular (Web Push con VAPID y cifrado aes128gcm, RFC 8030 / 8291 / 8292).
Escrito solo con la libreria estandar de Python para no sumar dependencias al .exe ni a la version de Mac:
curva P-256 (ECDH y firma ES256), AES-128-GCM y HKDF. Los mensajes son pequenos, asi que la velocidad sobra.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

# ------------------------------------------------------------ curva P-256
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
A = P - 3
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def _mul(k, point):
    out = None
    while k:
        if k & 1:
            out = _add(out, point)
        point = _add(point, point)
        k >>= 1
    return out


def _on_curve(pt):
    x, y = pt
    return 0 <= x < P and 0 <= y < P and (y * y - x * x * x - A * x - B) % P == 0


def pub_bytes(d):
    x, y = _mul(d, G)
    return b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")


def _point(raw):
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError("clave publica invalida")
    pt = (int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big"))
    if not _on_curve(pt):
        raise ValueError("la clave no esta en la curva")
    return pt


def new_key():
    return secrets.randbelow(N - 1) + 1


def ecdh(d, peer_raw):
    return _mul(d, _point(peer_raw))[0].to_bytes(32, "big")


def sign_es256(d, msg):
    e = int.from_bytes(hashlib.sha256(msg).digest(), "big")
    while True:
        k = new_key()
        r = _mul(k, G)[0] % N
        if not r:
            continue
        s = pow(k, -1, N) * (e + r * d) % N
        if s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


# ------------------------------------------------------------ AES-128-GCM
def _sbox():
    box = [0] * 256
    p = q = 1
    while True:   # recorre GF(2^8) con el generador 3 y su inverso
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q ^ ((q << 1 | q >> 7) & 0xFF) ^ ((q << 2 | q >> 6) & 0xFF) ^ ((q << 3 | q >> 5) & 0xFF) ^ ((q << 4 | q >> 4) & 0xFF)
        box[p] = x ^ 0x63
        if p == 1:
            break
    box[0] = 0x63
    return box


SBOX = _sbox()


def _xt(b):
    return ((b << 1) ^ 0x1B) & 0xFF if b & 0x80 else b << 1


def _expand(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xt(rcon)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(11)]


def _encrypt_block(rk, block):
    s = [b ^ k for b, k in zip(block, rk[0])]
    for rnd in range(1, 11):
        s = [SBOX[b] for b in s]
        s = [s[(i + 4 * (i % 4)) % 16] for i in range(16)]   # ShiftRows (columnas de 4 bytes)
        if rnd != 10:
            out = []
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                t = a[0] ^ a[1] ^ a[2] ^ a[3]
                out += [a[i] ^ t ^ _xt(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
            s = out
        s = [b ^ k for b, k in zip(s, rk[rnd])]
    return bytes(s)


def _gmul(x, y):
    z = 0
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= y
        y = (y >> 1) ^ (0xE1 << 120) if y & 1 else y >> 1
    return z


def aes_gcm_encrypt(key, iv, data, aad=b""):
    rk = _expand(key)
    h = int.from_bytes(_encrypt_block(rk, bytes(16)), "big")
    j0 = iv + b"\x00\x00\x00\x01"
    out = bytearray()
    ctr = 2
    for i in range(0, len(data), 16):
        ks = _encrypt_block(rk, iv + ctr.to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
        ctr += 1

    def blocks(b):
        return [b[i:i + 16].ljust(16, b"\x00") for i in range(0, len(b), 16)]
    x = 0
    for blk in blocks(aad) + blocks(bytes(out)) + [(len(aad) * 8).to_bytes(8, "big") + (len(out) * 8).to_bytes(8, "big")]:
        x = _gmul(x ^ int.from_bytes(blk, "big"), h)
    tag = int.from_bytes(_encrypt_block(rk, j0), "big") ^ x
    return bytes(out) + tag.to_bytes(16, "big")


# ------------------------------------------------------------ Web Push
def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hmac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def encrypt(payload, p256dh, auth, as_key=None, salt=None):
    """Cifra el mensaje para un celular (RFC 8291). Devuelve el cuerpo aes128gcm listo para enviar."""
    ua_pub = unb64u(p256dh) if isinstance(p256dh, str) else p256dh
    auth = unb64u(auth) if isinstance(auth, str) else auth
    as_key = as_key or new_key()
    as_pub = pub_bytes(as_key)
    salt = salt or secrets.token_bytes(16)
    shared = ecdh(as_key, ua_pub)
    prk_key = _hmac(auth, shared)
    ikm = _hmac(prk_key, b"WebPush: info\x00" + ua_pub + as_pub + b"\x01")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    body = aes_gcm_encrypt(cek, nonce, payload + b"\x02")
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_pub)]) + as_pub + body


def vapid_header(d, endpoint, contact):
    u = urllib.parse.urlsplit(endpoint)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                              "sub": contact}, separators=(",", ":")).encode())
    sig = b64u(sign_es256(d, f"{head}.{claims}".encode()))
    return f"vapid t={head}.{claims}.{sig}, k={b64u(pub_bytes(d))}"


def send(sub, data, vapid_key, contact, ttl=60, urgency="high", topic=None, timeout=10):
    """Manda un aviso a una suscripcion {endpoint, keys:{p256dh, auth}}.
    Devuelve el codigo HTTP (201 = entregado al servicio de Google/Apple/Mozilla; 404/410 = ya no existe)."""
    endpoint = sub["endpoint"]
    if not endpoint.startswith("https://"):
        return 0
    body = encrypt(json.dumps(data, ensure_ascii=False).encode(), sub["keys"]["p256dh"], sub["keys"]["auth"])
    headers = {"TTL": str(int(ttl)), "Urgency": urgency, "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream",
               "Authorization": vapid_header(vapid_key, endpoint, contact)}
    if topic:
        headers["Topic"] = topic
    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


if __name__ == "__main__":   # prueba rapida: cifra y firma sin errores
    k = new_key()
    print(len(encrypt(b"hola", pub_bytes(new_key()), os.urandom(16))), vapid_header(k, "https://fcm.googleapis.com/x", "https://example.com")[:40])
