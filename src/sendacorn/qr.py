"""Pure-Python zero-dependency ISO/IEC 18004 QR Code encoder (Versions 1-6, ECC-L, Byte mode).

Supports UTF-8 payloads up to 134 bytes (plenty for LAN URLs) and renders both:
  - Compact UTF-8 half-block art for terminals (`render_terminal`)
  - Self-contained inline SVG for offline web UIs (`render_svg`)
"""
from __future__ import annotations

from typing import List, Optional, Tuple

# (version, total_data_codewords, num_blocks, data_per_block, ecc_per_block, align_centers)
_VERSION_SPECS: List[Tuple[int, int, int, int, int, List[int]]] = [
    (1, 19, 1, 19, 7, []),
    (2, 34, 1, 34, 10, [6, 18]),
    (3, 55, 1, 55, 15, [6, 22]),
    (4, 80, 1, 80, 20, [6, 26]),
    (5, 108, 1, 108, 26, [6, 30]),
    (6, 136, 2, 68, 18, [6, 34]),
]

# Precompute GF(256) exp/log tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: List[int], ecc_len: int) -> List[int]:
    gen = _rs_generator(ecc_len)
    rem = list(data) + [0] * ecc_len
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data) :]


def _select_version(payload_len: int) -> Tuple[int, int, int, int, int, List[int]]:
    # Byte mode overhead for Versions 1-6: 4-bit mode + 8-bit length = 12 bits -> needs <= total_data - 2 bytes
    for spec in _VERSION_SPECS:
        max_bytes = (spec[1] * 8 - 12) // 8
        if payload_len <= max_bytes:
            return spec
    raise ValueError(f"Payload too long for QR Versions 1-6 ({payload_len} bytes; max 134)")


def _encode_codewords(payload: bytes, spec: Tuple[int, int, int, int, int, List[int]]) -> List[int]:
    _, total_data, num_blocks, data_per_block, ecc_per_block, _ = spec
    bits: List[int] = []

    def append_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Mode indicator: Byte (0100) + 8-bit char count
    append_bits(0b0100, 4)
    append_bits(len(payload), 8)
    for b in payload:
        append_bits(b, 8)

    max_bits = total_data * 8
    term_len = min(4, max_bits - len(bits))
    append_bits(0, term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_cw: List[int] = []
    for i in range(0, len(bits), 8):
        byte_val = 0
        for bit in bits[i : i + 8]:
            byte_val = (byte_val << 1) | bit
        data_cw.append(byte_val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pad_bytes[pad_idx])
        pad_idx ^= 1

    # Split into RS blocks and interleave
    data_blocks: List[List[int]] = []
    ecc_blocks: List[List[int]] = []
    for b_idx in range(num_blocks):
        block = data_cw[b_idx * data_per_block : (b_idx + 1) * data_per_block]
        data_blocks.append(block)
        ecc_blocks.append(_rs_remainder(block, ecc_per_block))

    interleaved: List[int] = []
    for i in range(data_per_block):
        for block in data_blocks:
            interleaved.append(block[i])
    for i in range(ecc_per_block):
        for ecc in ecc_blocks:
            interleaved.append(ecc[i])
    return interleaved


def _format_bits(mask: int) -> int:
    # ECC Level L = 01
    data = (0b01 << 3) | mask
    rem = data << 10
    for shift in range(4, -1, -1):
        if rem & (1 << (shift + 10)):
            rem ^= 0x537 << shift
    return ((data << 10) | rem) ^ 0x5412


def _apply_format(modules: List[List[int]], size: int, mask: int) -> None:
    bits = _format_bits(mask)

    def bit(idx: int) -> int:
        # idx=0 is MSB (bit 14), idx=14 is LSB (bit 0)
        return (bits >> (14 - idx)) & 1

    top_left_row8 = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8)]
    top_left_col8 = [(7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    for idx, (r, c) in enumerate(top_left_row8 + top_left_col8):
        modules[r][c] = bit(idx)

    bottom_col8 = [(size - 1 - i, 8) for i in range(7)]
    right_row8 = [(8, size - 8 + i) for i in range(8)]
    for idx, (r, c) in enumerate(bottom_col8 + right_row8):
        modules[r][c] = bit(idx)


def _mask_condition(mask: int, r: int, c: int) -> bool:
    if mask == 0:
        return (r + c) % 2 == 0
    if mask == 1:
        return r % 2 == 0
    if mask == 2:
        return c % 3 == 0
    if mask == 3:
        return (r + c) % 3 == 0
    if mask == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask == 5:
        return ((r * c) % 2 + (r * c) % 3) == 0
    if mask == 6:
        return (((r * c) % 2 + (r * c) % 3) % 2) == 0
    return (((r + c) % 2 + (r * c) % 3) % 2) == 0


def _penalty(modules: List[List[int]]) -> int:
    n = len(modules)
    score = 0

    # Rule 1: adjacent modules in row/column with same color
    for r in range(n):
        run_color = modules[r][0]
        run_len = 1
        for c in range(1, n):
            if modules[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += run_len - 2
                run_color = modules[r][c]
                run_len = 1
        if run_len >= 5:
            score += run_len - 2
    for c in range(n):
        run_color = modules[0][c]
        run_len = 1
        for r in range(1, n):
            if modules[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += run_len - 2
                run_color = modules[r][c]
                run_len = 1
        if run_len >= 5:
            score += run_len - 2

    # Rule 2: 2x2 blocks of same color
    for r in range(n - 1):
        for c in range(n - 1):
            v = modules[r][c]
            if v == modules[r][c + 1] == modules[r + 1][c] == modules[r + 1][c + 1]:
                score += 3

    # Rule 3: finder-like pattern 1:1:3:1:1 with 4 light modules on either side
    p1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    p2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(n):
        row = modules[r]
        for c in range(n - 10):
            seg = tuple(row[c : c + 11])
            if seg == p1 or seg == p2:
                score += 40
    for c in range(n):
        for r in range(n - 10):
            seg = tuple(modules[r + k][c] for k in range(11))
            if seg == p1 or seg == p2:
                score += 40

    # Rule 4: dark/light balance
    dark = sum(sum(row) for row in modules)
    pct = (dark * 100) / (n * n)
    score += int(abs(pct - 50) // 5) * 10
    return score


def make_matrix(text: str) -> List[List[int]]:
    """Encode a UTF-8 string into a QR matrix of 0 (light) and 1 (dark) modules (no quiet zone)."""
    payload = text.encode("utf-8")
    spec = _select_version(len(payload))
    version, _, _, _, _, align_centers = spec
    size = 17 + 4 * version

    modules = [[0] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        modules[r][c] = val
        is_func[r][c] = True

    # 1. Finder patterns + separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, 1 if (in_outer and (on_border or in_center)) else 0)

    # 2. Alignment patterns
    for ar in align_centers:
        for ac in align_centers:
            if is_func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (max(abs(dr), abs(dc)) != 1) else 0
                    set_func(ar + dr, ac + dc, val)

    # 3. Timing patterns
    for i in range(8, size - 8):
        val = 1 if (i % 2 == 0) else 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # 4. Dark module + reserve format info positions
    set_func(size - 8, 8, 1)
    for i in range(9):
        if i != 6:
            set_func(8, i, 0)
            set_func(i, 8, 0)
    for i in range(size - 8, size):
        set_func(8, i, 0)
    for i in range(size - 7, size):
        set_func(i, 8, 0)

    # 5. Place data + ECC bits in zig-zag order
    codewords = _encode_codewords(payload, spec)
    bit_stream: List[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bit_stream.append((cw >> shift) & 1)

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    modules[row][c] = bit_stream[bit_idx] if bit_idx < len(bit_stream) else 0
                    bit_idx += 1
        upward = not upward
        col -= 2

    # 6. Pick best mask (0..7)
    best_grid: Optional[List[List[int]]] = None
    best_score = 10**9
    for mask in range(8):
        cand = [row[:] for row in modules]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_condition(mask, r, c):
                    cand[r][c] ^= 1
        _apply_format(cand, size, mask)
        sc = _penalty(cand)
        if sc < best_score:
            best_score = sc
            best_grid = cand

    assert best_grid is not None
    return best_grid


def render_svg(text: str, border: int = 4, module_px: int = 6) -> str:
    """Render a crisp inline SVG QR code with white background."""
    grid = make_matrix(text)
    n = len(grid)
    total = (n + 2 * border) * module_px
    paths: List[str] = []
    for r, row in enumerate(grid):
        for c, val in enumerate(row):
            if val:
                x = (c + border) * module_px
                y = (r + border) * module_px
                paths.append(f"M{x},{y}h{module_px}v{module_px}h-{module_px}z")
    d = "".join(paths)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<path d="{d}" fill="#0f172a"/>'
        f"</svg>"
    )


def render_terminal(text: str, border: int = 4, ascii_only: bool = False) -> str:
    """Render a compact QR code for terminal output (dark modules on light quiet zone)."""
    grid = make_matrix(text)
    n = len(grid)
    padded = (
        [[0] * (n + 2 * border) for _ in range(border)]
        + [[0] * border + row + [0] * border for row in grid]
        + [[0] * (n + 2 * border) for _ in range(border)]
    )
    if ascii_only:
        return "\n".join("".join("  " if v else "##" for v in row) for row in padded)
    if len(padded) % 2 == 1:
        padded.append([0] * len(padded[0]))

    # ANSI white background + black foreground guarantees scannability on BOTH dark and light terminals.
    lines: List[str] = []
    for r in range(0, len(padded), 2):
        top = padded[r]
        bot = padded[r + 1]
        chars: List[str] = []
        for t, b in zip(top, bot):
            if t and b:
                chars.append("█")
            elif t and not b:
                chars.append("▀")
            elif not t and b:
                chars.append("▄")
            else:
                chars.append(" ")
        lines.append("\033[30;47m" + "".join(chars) + "\033[0m")
    return "\n".join(lines)
