"""Get one elevation tile of the USGS, and prove that it is the one that we chose.

The store gives no SHA-256. Its ETag is the MD5 of the MD5 of each part of 5 MiB, so
the size and the ETag together show that the file is whole and not a newer one.
"""

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

PART = 5 * 1024 * 1024


def copy(source, target, part: int = PART) -> tuple[int, str, str]:
    """The size, the ETag and the SHA-256 of what was copied."""
    whole, parts, size = hashlib.sha256(), [], 0
    while True:
        block = b""
        while len(block) < part and (more := source.read(part - len(block))):
            block += more
        if not block:
            break
        target.write(block)
        whole.update(block)
        parts.append(hashlib.md5(block, usedforsecurity=False).digest())
        size += len(block)
    of_parts = hashlib.md5(b"".join(parts), usedforsecurity=False).hexdigest()
    return size, f"{of_parts}-{len(parts)}", whole.hexdigest()


def main() -> int:
    address = os.environ["TILE_URL"]
    with urllib.request.urlopen(address, timeout=60) as source, Path(sys.argv[1]).open("wb") as target:
        size, etag, sha256 = copy(source, target)
    print(f"tile {address}\nsize {size}\netag {etag}\nsha256 {sha256}", flush=True)
    if (str(size), etag) != (os.environ["TILE_SIZE"], os.environ["TILE_ETAG"]):
        print("BROKEN: this is not the tile that we chose", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
