"""
Codigo QR (modo bytes, correccion M, versiones 1 a 15) dibujado como SVG.
Sin dependencias: es para el QR que vincula tu celular en Ajustes.
"""
# version -> (codigos de correccion por bloque, [(bloques, datos por bloque), ...])
EC_M = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]), 5: (24, [(2, 43)]),
        6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]), 9: (22, [(3, 36), (2, 37)]),
        10: (26, [(4, 43), (1, 44)]), 11: (30, [(1, 50), (4, 51)]), 12: (22, [(6, 36), (2, 37)]),
        13: (22, [(8, 37), (1, 38)]), 14: (24, [(4, 40), (5, 41)]), 15: (24, [(5, 41), (5, 42)])}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42],
         9: [6, 26, 46], 10: [6, 28, 50], 11: [6, 30, 54], 12: [6, 32, 58], 13: [6, 34, 62],
         14: [6, 26, 46, 66], 15: [6, 26, 48, 70]}

EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def _rs(data, n):
    gen = [1]
    for i in range(n):
        out = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            out[j] ^= g
            out[j + 1] ^= EXP[LOG[g] + i] if g else 0
        gen = out
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, len(gen)):
                if gen[j]:
                    rem[i + j] ^= EXP[LOG[gen[j]] + LOG[c]]
    return rem[len(data):]


def _bch(value, poly, bits):
    v = value << bits
    plen = poly.bit_length()
    while v.bit_length() >= plen:
        v ^= poly << (v.bit_length() - plen)
    return (value << bits) | v


MASKS = [lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
         lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0,
         lambda r, c: (r * c) % 2 + (r * c) % 3 == 0, lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
         lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0]


def _codewords(data, ver):
    ec, groups = EC_M[ver]
    capacity = sum(b * d for b, d in groups)
    bits = "0100" + format(len(data), "08b" if ver < 10 else "016b") + "".join(format(b, "08b") for b in data)
    bits += "0" * min(4, capacity * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    while len(words) < capacity:
        words.append(pad[(len(words) - len(bits) // 8) % 2])
    blocks, pos = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(words[pos:pos + size])
            pos += size
    ecb = [_rs(b, ec) for b in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ec):
        out += [b[i] for b in ecb]
    return out


def _base(ver):
    size = 17 + 4 * ver
    m = [[None] * size for _ in range(size)]

    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= r0 + r < size and 0 <= c0 + c < size:
                    on = 0 <= r <= 6 and 0 <= c <= 6 and (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4))
                    m[r0 + r][c0 + c] = on
    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i in range(8, size - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    pos = ALIGN[ver]
    for r in pos:
        for c in pos:
            if (r == 6 and c == 6) or (r == 6 and c == pos[-1]) or (r == pos[-1] and c == 6):
                continue   # ahi estan los buscadores
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    m[r + dr][c + dc] = max(abs(dr), abs(dc)) != 1
    m[size - 8][8] = True   # modulo oscuro
    for i in range(9):      # reserva de la informacion de formato
        if m[8][i] is None:
            m[8][i] = False
        if m[i][8] is None:
            m[i][8] = False
    for i in range(8):
        m[8][size - 1 - i] = False
        m[size - 1 - i][8] = False
    if ver >= 7:
        info = _bch(ver, 0x1F25, 12)
        for i in range(18):
            bit = bool((info >> i) & 1)
            m[size - 11 + i % 3][i // 3] = bit
            m[i // 3][size - 11 + i % 3] = bit
    return m


def _place(base, words, mask):
    size = len(base)
    m = [row[:] for row in base]
    bits = [(w >> (7 - i)) & 1 for w in words for i in range(8)]
    k = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        for i in range(size):
            r = size - 1 - i if up else i
            for c in (col, col - 1):
                if base[r][c] is None:
                    bit = bits[k] if k < len(bits) else 0
                    k += 1
                    m[r][c] = bool(bit) ^ MASKS[mask](r, c)
        up = not up
        col -= 2
    _format(m, _bch(mask, 0x537, 10) ^ 0x5412)   # correccion M = 00
    return m


def _format(m, fmt):
    size = len(m)
    bit = [bool((fmt >> i) & 1) for i in range(15)]
    for i in range(6):
        m[i][8] = bit[i]
    m[7][8], m[8][8], m[8][7] = bit[6], bit[7], bit[8]
    for i in range(9, 15):
        m[8][14 - i] = bit[i]
    for i in range(8):
        m[8][size - 1 - i] = bit[i]
    for i in range(8, 15):
        m[size - 15 + i][8] = bit[i]
    m[size - 8][8] = True


def _penalty(m):
    size = len(m)
    score = 0
    for rows in (m, list(zip(*m))):
        for row in rows:
            run = 1
            for i in range(1, size):
                if row[i] == row[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        score += run - 2
                    run = 1
            if run >= 5:
                score += run - 2
            s = "".join("1" if v else "0" for v in row)
            score += 40 * (s.count("10111010000") + s.count("00001011101"))
    for r in range(size - 1):
        for c in range(size - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    dark = sum(v for row in m for v in row) * 100 // (size * size)
    score += abs(dark - 50) // 5 * 10
    return score


def matrix(text, mask=None):
    data = text.encode("utf-8")
    ver = next((v for v in EC_M if sum(b * d for b, d in EC_M[v][1]) - (2 if v < 10 else 3) >= len(data)), None)
    if ver is None:
        raise ValueError("texto demasiado largo para el QR")
    words = _codewords(data, ver)
    base = _base(ver)
    if mask is not None:
        return _place(base, words, mask)
    return min((_place(base, words, k) for k in range(8)), key=_penalty)


def svg(text, px=6, border=4, dark="#05080f", light="#ffffff"):
    m = matrix(text)
    size = len(m) + 2 * border
    path = "".join(f"M{c + border},{r + border}h1v1h-1z" for r, row in enumerate(m) for c, v in enumerate(row) if v)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size * px}" height="{size * px}" '
            f'shape-rendering="crispEdges"><rect width="{size}" height="{size}" fill="{light}"/>'
            f'<path d="{path}" fill="{dark}"/></svg>')
