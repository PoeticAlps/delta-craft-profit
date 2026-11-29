import zlib, struct

def png(path, size):
    bg = (30, 30, 33, 255); bar = (240, 119, 106, 255)
    px = [[bg for _ in range(size)] for _ in range(size)]
    r = size * 0.22
    for y in range(size):
        for x in range(size):
            dx = min(x, size - 1 - x); dy = min(y, size - 1 - y)
            if dx < r and dy < r:
                cx = r - dx; cy = r - dy
                if cx * cx + cy * cy > r * r:
                    px[y][x] = (0, 0, 0, 0)
    bars = [(0.24, 0.52), (0.42, 0.66), (0.60, 0.80)]
    bw = size * 0.10; gap = size * 0.055; left = size * 0.21
    for i, top in enumerate([0.52, 0.40, 0.30]):
        x0 = int(left + i * (bw + gap)); x1 = int(x0 + bw)
        y0 = int(size * top); y1 = int(size * 0.78)
        for y in range(y0, y1):
            for x in range(x0, min(x1, size)):
                px[y][x] = bar
    raw = b"".join(b"\x00" + b"".join(struct.pack("4B", *px[y][x]) for x in range(size)) for y in range(size))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    open(path, "wb").write(data)

png("icon-180.png", 180)
png("icon-512.png", 512)
print("icons ok")
