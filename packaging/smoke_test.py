from __future__ import annotations

import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path


def write_test_image(path: Path) -> None:
    width = height = 16
    row = b"\x00" + b"\xff\xff\xff" * width
    pixels = row * height

    def chunk(kind: bytes, data: bytes) -> bytes:
        content = kind + data
        return (
            struct.pack(">I", len(data))
            + content
            + struct.pack(">I", zlib.crc32(content) & 0xFFFFFFFF)
        )

    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(image)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        raise SystemExit("usage: smoke_test.py <frozen-app>")

    with tempfile.TemporaryDirectory() as temp_dir:
        image_path = Path(temp_dir) / "smoke-test.png"
        write_test_image(image_path)
        environment = os.environ.copy()
        environment["QT_QPA_PLATFORM"] = "offscreen"
        environment.pop("PYTHONHOME", None)
        environment.pop("PYTHONPATH", None)
        environment.pop("VIRTUAL_ENV", None)
        result = subprocess.run(
            [argv[1], "--smoke-test", str(image_path)],
            env=environment,
            check=False,
        )
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
