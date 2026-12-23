"""Запуск: py tests\\test_qr.py — QR-код читается отдельным декодером, написанным по стандарту."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "app"))

import qr  # noqa: E402

URL = "http://192.168.1.23:8770/m#" + "aB3_-xYz09KLmnOPqrstUV"
MAX = [14, 26, 42, 62, 84, 106, 122, 152, 180, 213]     # байт в версиях 1-10, уровень M (таблица 7)
# опубликованные строки формата (уровень M, маски 0-7) и версии
FORMAT = ["101010000010010", "101000100100101", "101111001111100", "101101101001011",
          "100010111111001", "100000011001110", "100111110010111", "100101010100000"]
VERSION = {7: "000111110010010100", 8: "001000010110111100", 9: "001001101010011001", 10: "001010010011010011"}
# версия: (всего байт, байт коррекции на блок, блоков), таблица 9
TOTAL = {1: (26, 10, 1), 2: (44, 16, 1), 3: (70, 26, 1), 4: (100, 18, 2), 5: (134, 24, 2),
         6: (172, 16, 4), 7: (196, 18, 4), 8: (242, 22, 4), 9: (292, 22, 5), 10: (346, 26, 5)}
CENTERS = {7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46), 10: (6, 28, 50)}


def gmul(a, b):
    """Умножение в GF(256) сдвигами, без таблиц кодировщика."""
    out = 0
    while b:
        if b & 1:
            out ^= a
        a, b = a << 1, b >> 1
        if a & 256:
            a ^= 0x11D
    return out


def syndromes(block, n):
    out, x = [], 1
    for _ in range(n):
        s = 0
        for b in block:
            s = gmul(s, x) ^ b
        out.append(s)
        x = gmul(x, 2)
    return out


def flip(mask, i, j):
    return [(i + j) % 2 == 0, i % 2 == 0, j % 3 == 0, (i + j) % 3 == 0, (i // 2 + j // 3) % 2 == 0,
            (i * j) % 2 + (i * j) % 3 == 0, ((i * j) % 2 + (i * j) % 3) % 2 == 0,
            ((i + j) % 2 + (i * j) % 3) % 2 == 0][mask]


def decode(m):
    """(текст, версия, маска). Любое отклонение от стандарта даёт AssertionError."""
    n = len(m)
    ver = (n - 17) // 4
    assert n == 17 + 4 * ver and all(len(r) == n and set(r) <= {"0", "1"} for r in m)
    finder = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]
    for r, c in ((0, 0), (0, n - 7), (n - 7, 0)):
        assert [m[r + i][c:c + 7] for i in range(7)] == finder
    for i in range(8):                                      # белые рамки поисковых квадратов
        for r, c in ((7, i), (i, 7), (7, n - 8 + i), (i, n - 8), (n - 8, i), (n - 8 + i, 7)):
            assert m[r][c] == "0"
    for i in range(8, n - 8):
        assert m[6][i] == m[i][6] == "10"[i % 2]
    assert m[n - 8][8] == "1"
    used = {(r, c) for r in range(n) for c in range(n)
            if r == 6 or c == 6 or r < 9 and (c < 9 or c > n - 9) or r > n - 9 and c < 9}
    mids = CENTERS.get(ver, () if ver == 1 else (6, n - 7))
    for r in mids:
        for c in mids:
            if (r, c) not in ((6, 6), (6, n - 7), (n - 7, 6)):
                assert [m[r + i][c - 2:c + 3] for i in range(-2, 3)] == ["11111", "10001", "10101", "10001", "11111"]
                used |= {(r + i, c + j) for i in range(-2, 3) for j in range(-2, 3)}
    if ver > 6:                                             # старший бит дальше всего от угла
        low = "".join(m[r][c] for c in range(5, -1, -1) for r in range(n - 9, n - 12, -1))
        top = "".join(m[r][c] for r in range(5, -1, -1) for c in range(n - 9, n - 12, -1))
        assert low == top == VERSION[ver]
        used |= {p for a in range(6) for b in range(n - 11, n - 8) for p in ((a, b), (b, a))}
    one = m[8][:6] + m[8][7:9] + m[7][8] + "".join(m[r][8] for r in range(5, -1, -1))
    two = "".join(m[r][8] for r in range(n - 1, n - 8, -1)) + m[8][n - 8:]
    assert one == two
    mask = FORMAT.index(one)
    bits, c, up = "", n - 1, True
    while c > 0:
        if c == 6:
            c -= 1
        for k in range(n):
            r = n - 1 - k if up else k
            for j in (c, c - 1):
                if (r, j) not in used:
                    bits += str(int(m[r][j]) ^ flip(mask, r, j))
        c, up = c - 2, not up
    total, ec, count = TOTAL[ver]
    assert len(bits) // 8 == total and "1" not in bits[total * 8:]
    words = [int(bits[i * 8:i * 8 + 8], 2) for i in range(total)]
    size, extra = divmod(total - ec * count, count)         # последние extra блоков длиннее на байт
    blocks = [words[b:size * count:count] for b in range(count)]
    for b in range(extra):
        blocks[count - extra + b].append(words[size * count + b])
    data = []
    for b, block in enumerate(blocks):
        assert not any(syndromes(block + words[total - ec * count + b::count], ec))
        data += block
    s = "".join(format(x, "08b") for x in data)
    assert s[:4] == "0100"
    head = 20 if ver > 9 else 12
    end = head + 8 * int(s[4:head], 2)
    assert "1" not in s[end:end + 4]
    pad = data[(min(end + 4, len(s)) + 7) // 8:]
    assert pad == [(0xEC, 0x11)[i % 2] for i in range(len(pad))]
    return bytes(int(s[i:i + 8], 2) for i in range(head, end, 8)).decode("utf-8"), ver, mask


class QR(unittest.TestCase):
    def test_published_values(self):
        for k in range(8):
            self.assertEqual(format(qr._bch(k, 0x537) ^ 0x5412, "015b"), FORMAT[k])
        for v, s in VERSION.items():
            self.assertEqual(format(qr._bch(v, 0x1F25), "018b"), s)
        # пример "01234567" версии 1-M из ISO/IEC 18004
        self.assertEqual(bytes(qr._rs(bytes.fromhex("10200C566180EC11EC11EC11EC11EC11"), 10)).hex(), "a524d4c1ed36c7872c55")

    def test_url(self):
        m = qr.matrix(URL)
        self.assertEqual(decode(m)[:2], (URL, 4))
        self.assertEqual(m, qr.matrix(URL))

    def test_every_version_and_mask(self):
        low = 0
        for ver, top in enumerate(MAX, 1):
            for size in (low, top - 1, top):                # первый, предпоследний и последний размер версии
                text = (URL * 5)[:size]
                self.assertEqual(decode(qr.matrix(text))[:2], (text, ver))
            for k in range(8):
                m = ["".join(map(str, r)) for r in qr._draw(text, k)]
                self.assertEqual(decode(m), (text, ver, k))
            low = top + 1

    def test_utf8(self):
        for text in ("Хомяк Пип", "日本語 🐹 ñ", "\0\n\x7f"):
            self.assertEqual(decode(qr.matrix(text))[0], text)

    def test_best_mask(self):
        scores = [qr._penalty(qr._draw(URL, k)) for k in range(8)]
        self.assertEqual(decode(qr.matrix(URL))[2], scores.index(min(scores)))

    def test_penalty(self):
        # всё белое 21x21: строки и столбцы 2*21*19, квадраты 3*400, доля тёмных 100
        self.assertEqual(qr._penalty([[0] * 21 for _ in range(21)]), 798 + 1200 + 100)

    def test_too_long(self):
        for text in ("a" * 214, "я" * 107):
            with self.assertRaises(ValueError):
                qr.matrix(text)

    def test_decoder_notices_damage(self):
        m = qr.matrix(URL)
        m[20] = m[20][:20] + "10"[int(m[20][20])] + m[20][21:]
        with self.assertRaises(AssertionError):
            decode(m)


if __name__ == "__main__":
    unittest.main(verbosity=1)
