"""从 assets/icon.svg 的几何参数生成各尺寸 PNG（无外部依赖，4x 超采样抗锯齿）。"""

import struct
import zlib
import pathlib

SS = 4  # supersampling factor
C1 = (0x25, 0x63, 0xEB)
C2 = (0x6D, 0x28, 0xD9)


def in_round_rect(px, py, x, y, w, h, r):
    if px < x or px > x + w or py < y or py > y + h:
        return False
    cx = min(max(px, x + r), x + w - r)
    cy = min(max(py, y + r), y + h - r)
    return (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def sample(px, py):
    """返回 (r,g,b,a)，坐标在 0-128 设计稿空间。"""
    if not in_round_rect(px, py, 4, 4, 120, 120, 28):
        return (0, 0, 0, 0)
    for (x, y, w, h) in ((32, 38, 64, 13), (32, 58, 64, 13), (32, 78, 38, 13)):
        if in_round_rect(px, py, x, y, w, h, 6.5):
            return (255, 255, 255, 255)
    t = ((px - 4) / 120 + (py - 4) / 120) / 2
    color = tuple(round(C1[i] + (C2[i] - C1[i]) * t) for i in range(3))
    return (*color, 255)


def render(size):
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(SS):
                for sx in range(SS):
                    px = (x + (sx + 0.5) / SS) * 128 / size
                    py = (y + (sy + 0.5) / SS) * 128 / size
                    r, g, b, a = sample(px, py)
                    # 预乘后再平均，避免透明边缘发黑
                    acc[0] += r * a
                    acc[1] += g * a
                    acc[2] += b * a
                    acc[3] += a
            total = SS * SS
            alpha = acc[3] / total
            if alpha <= 0:
                row += bytes((0, 0, 0, 0))
            else:
                row += bytes((
                    round(acc[0] / acc[3]),
                    round(acc[1] / acc[3]),
                    round(acc[2] / acc[3]),
                    round(alpha),
                ))
        rows.append(bytes(row))
    return rows


def write_png(path, size, rows):
    raw = b"".join(b"\x00" + row for row in rows)

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


def main():
    out = pathlib.Path("public/icons")
    out.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 48, 128):
        write_png(out / f"icon{size}.png", size, render(size))
        print(f"icon{size}.png")


if __name__ == "__main__":
    main()
