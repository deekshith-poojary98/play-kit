"""Load pixels and draw an image.

The example builds a small image in memory, writes it as a PNG, and loads that
file with pk.load_image. No separate asset file is required.

Run: python examples/05_images.py
"""

import struct
import tempfile
import zlib
from pathlib import Path

import play_kit as pk

SIZE = 16


def checker_pixels() -> bytes:
    pixels = bytearray()
    for y in range(SIZE):
        for x in range(SIZE):
            if (x // 4 + y // 4) % 2 == 0:
                pixels += bytes((255, 160, 40, 255))
            else:
                pixels += bytes((40, 120, 220, 255))
    return bytes(pixels)


def write_png(path: Path, width: int, height: int, rgba: bytes) -> None:
    """Write an RGBA PNG using only the standard library."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    raw = b"".join(b"\x00" + rgba[y * width * 4 : (y + 1) * width * 4] for y in range(height))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


png_path = Path(tempfile.mkdtemp()) / "checker.png"
write_png(png_path, SIZE, SIZE, checker_pixels())
image = pk.load_image(png_path)
same = pk.load_image(png_path)
png_path.unlink()

app = pk.create_app(800, 600, "Images")


@app.on_draw
def draw(canvas):
    canvas.background("#101820")
    canvas.image(image, 280, 300, scale=8)
    canvas.image(same, 520, 300, scale=8, rotation=20)
    # The two draws share one loaded image: same is image.


app.start()
