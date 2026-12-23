"""QR-код без зависимостей: байтовый режим, коррекция M, версии 1-10 (ISO/IEC 18004)."""

# версия: (байт коррекции на блок, [байт данных в каждом блоке])
BLOCKS = {1: (10, [16]), 2: (16, [28]), 3: (26, [44]), 4: (18, [32] * 2), 5: (24, [43] * 2),
          6: (16, [27] * 4), 7: (18, [31] * 4), 8: (22, [38] * 2 + [39] * 2),
          9: (22, [36] * 3 + [37] * 2), 10: (26, [43] * 4 + [44])}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
         7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
         lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
         lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)

# поле GF(256), многочлен 0x11D
EXP, LOG = [1] * 512, [0] * 256
for _i in range(1, 512):
    _v = EXP[_i - 1] << 1
    EXP[_i] = _v ^ 0x11D if _v > 255 else _v
for _i in range(255):
    LOG[EXP[_i]] = _i


def _mul(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def _rs(data, n):
    """Остаток Рида-Соломона: n байт коррекции."""
    gen = [1]
    for i in range(n):
        gen = [a ^ _mul(b, EXP[i]) for a, b in zip(gen + [0], [0] + gen)]
    rem = [0] * n
    for d in data:
        k = d ^ rem[0]
        rem = [a ^ _mul(g, k) for a, g in zip(rem[1:] + [0], gen[1:])]
    return rem


def _bch(value, poly):
    """value и остаток от деления на poly: для сведений о формате и версии."""
    n = poly.bit_length() - 1
    rem = value << n
    while rem.bit_length() > n:
        rem ^= poly << (rem.bit_length() - n - 1)
    return value << n | rem


def _codewords(raw):
    """(версия, байты с коррекцией в порядке записи)."""
    for ver, (ec, sizes) in BLOCKS.items():
        cnt, total = 16 if ver > 9 else 8, sum(sizes)
        if 4 + cnt + 8 * len(raw) <= 8 * total:
            break
    else:
        raise ValueError("text is too long for a QR code")
    bits = "0100" + format(len(raw), f"0{cnt}b") + "".join(format(b, "08b") for b in raw)
    bits += "0" * min(4, 8 * total - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(total - len(data))]
    blocks, pos = [], 0
    for s in sizes:
        blocks.append(data[pos:pos + s])
        pos += s
    out = [b[i] for i in range(max(sizes)) for b in blocks if i < len(b)]
    ecs = [_rs(b, ec) for b in blocks]
    return ver, out + [e[i] for i in range(ec) for e in ecs]


def _frame(ver):
    """Служебные узоры; None = место для данных. Поля формата заняты нулями."""
    n = 17 + 4 * ver
    m = [[None] * n for _ in range(n)]
    for i in range(n):
        m[6][i] = m[i][6] = 1 - i % 2
    for r0, c0 in ((3, 3), (3, n - 4), (n - 4, 3)):         # поисковые квадраты с белой рамкой
        for r in range(max(0, r0 - 4), min(n, r0 + 5)):
            for c in range(max(0, c0 - 4), min(n, c0 + 5)):
                m[r][c] = int(max(abs(r - r0), abs(c - c0)) in (0, 1, 3))
    for r0 in ALIGN[ver]:
        for c0 in ALIGN[ver]:
            if (r0, c0) in ((6, 6), (6, n - 7), (n - 7, 6)):
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    m[r0 + r][c0 + c] = int(max(abs(r), abs(c)) != 1)
    _format(m, None)
    if ver > 6:
        info = _bch(ver, 0x1F25)
        for i in range(18):
            a, b = n - 11 + i % 3, i // 3
            m[a][b] = m[b][a] = info >> i & 1
    return m


def _format(m, mask):
    """Уровень M (00) и номер маски, две копии; mask=None только занимает место."""
    n, v = len(m), 0 if mask is None else _bch(mask, 0x537) ^ 0x5412
    for i in range(15):
        b = v >> i & 1
        m[i if i < 6 else i + 1 if i < 8 else n - 15 + i][8] = b
        m[8][n - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = b
    m[n - 8][8] = 1                                         # всегда тёмный модуль


def _fill(m, words):
    """Данные змейкой снизу вверх парами столбцов; возвращает их клетки."""
    n, cells = len(m), []
    for k, right in enumerate([*range(n - 1, 6, -2), 5, 3, 1]):
        for r in range(n) if k % 2 else range(n - 1, -1, -1):
            cells += [(r, c) for c in (right, right - 1) if m[r][c] is None]
    for i, (r, c) in enumerate(cells):
        m[r][c] = words[i // 8] >> (7 - i % 8) & 1 if i // 8 < len(words) else 0
    return cells


def _penalty(m):
    n, score = len(m), 0
    rows = ["".join(map(str, r)) for r in m]
    for s in rows + ["".join(map(str, c)) for c in zip(*m)]:
        run = 1
        for i in range(1, n + 1):
            if i < n and s[i] == s[i - 1]:
                run += 1
            else:
                score += run - 2 if run > 4 else 0
                run = 1
        score += 40 * sum(s.startswith(p, i) for i in range(n - 10) for p in ("10111010000", "00001011101"))
    score += 3 * sum(rows[r][c:c + 2] == rows[r + 1][c:c + 2] in ("00", "11")
                     for r in range(n - 1) for c in range(n - 1))
    dark = sum(s.count("1") for s in rows)
    return score + 10 * (abs(20 * dark - 10 * n * n) // (n * n))


def _draw(text, mask=None):
    """Матрица 0/1; без номера маски берётся лучшая по штрафам."""
    ver, words = _codewords(text.encode("utf-8"))
    base = _frame(ver)
    cells, best = _fill(base, words), None
    for k in range(8) if mask is None else (mask,):
        m = [r[:] for r in base]
        for r, c in cells:
            m[r][c] ^= MASKS[k](r, c) == 0
        _format(m, k)
        p = _penalty(m)
        if best is None or p < best[0]:
            best = p, m
    return best[1]


def matrix(text):
    """Строки из "0" и "1" (1 = тёмный), без белого поля. ValueError, если текст длиннее 213 байт."""
    return ["".join(map(str, r)) for r in _draw(text)]
