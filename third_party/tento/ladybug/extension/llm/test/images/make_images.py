"""Writes small PNG test images (solid shapes on white) with the standard library only."""
import struct, sys, zlib, os

def png(path, w, h, pixel):
    raw = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(w)) for y in range(h))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(data)

W = H = 128
WHITE = (255, 255, 255)
def circle(color):
    return lambda x, y: color if (x - 64) ** 2 + (y - 64) ** 2 <= 44 ** 2 else WHITE
def square(color):
    return lambda x, y: color if 24 <= x < 104 and 24 <= y < 104 else WHITE
def triangle(color):
    return lambda x, y: color if 20 <= y < 108 and abs(x - 64) <= (y - 20) / 2 else WHITE
def stripes(x, y):
    return (0, 0, 0) if (x // 16) % 2 == 0 else WHITE

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
shapes = {
    "red_circle": circle((220, 20, 20)), "blue_circle": circle((20, 40, 220)),
    "green_square": square((20, 170, 40)), "red_square": square((220, 20, 20)),
    "yellow_triangle": triangle((240, 210, 0)), "black_stripes": stripes,
}
for name, fn in shapes.items():
    png(os.path.join(out, name + ".png"), W, H, fn)
print(sorted(os.listdir(out)))
