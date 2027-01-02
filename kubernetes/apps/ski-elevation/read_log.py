"""Put the files together that spots.py wrote into its log. This runs at a desk, and not in the pod.

python3 read_log.py NEW-FOLDER READ...

Each READ is a file with what a log reader gave: the whole log, or one answer of it. A reader can cut
an answer in the middle, so a line counts only when its CRC-32 is right. What is missing or changed
comes out by its number, and then nothing is written.
"""

import base64
import binascii
import hashlib
import io
import re
import sys
import tarfile
import zlib
from pathlib import Path

PART = re.compile(r"PART (\d{4}) ([0-9a-f]{8}) ([A-Za-z0-9+/=]+)\s*$")
EXPORT = re.compile(r"EXPORT .*: (\d+) bytes, (\d+) parts, sha256 ([0-9a-f]{64})\s*$")


class NotWhole(Exception):
    """Something of the log is missing or changed."""


def body_of(texts: list[str]) -> bytes:
    good: dict[int, set[str]] = {}
    seen, heads = set(), set()
    for line in (line for text in texts for line in text.splitlines()):
        if hit := EXPORT.search(line):
            heads.add((int(hit[1]), int(hit[2]), hit[3]))
        elif hit := PART.search(line):
            seen.add(int(hit[1]))
            if f"{zlib.crc32(hit[3].encode()):08x}" == hit[2]:
                good.setdefault(int(hit[1]), set()).add(hit[3])
    if len(heads) != 1:
        raise NotWhole(f"{len(heads)} different EXPORT lines, and it must be one")
    ((size, count, wanted),) = heads
    faults = []
    for i in range(1, count + 1):
        if i not in good:
            faults.append(f"part {i}: {'changed or cut' if i in seen else 'missing'}")
        elif len(good[i]) > 1:
            faults.append(f"part {i}: two different ones, so these are reads of two runs")
    faults += [f"part {i}: more than the {count} of this log" for i in sorted(good) if not 1 <= i <= count]
    if faults:
        raise NotWhole("\n".join(faults))
    try:
        body = base64.b64decode("".join("".join(good[i]) for i in range(1, count + 1)), validate=True)
    except binascii.Error:
        raise NotWhole("the parts are no base64") from None
    if (len(body), hashlib.sha256(body).hexdigest()) != (size, wanted):
        raise NotWhole("each part is right, and the SHA-256 of all is not the one of EXPORT")
    return body


def main(folder: str, *reads: str) -> int:
    try:
        body = body_of([Path(read).read_text(errors="replace") for read in reads])
    except NotWhole as fault:
        print(fault)
        return 1
    out = Path(folder)
    out.mkdir(parents=True)  # a new one, so that nothing of an older run is in it
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:xz") as tar:
        tar.extractall(out, filter="data")
    for path in sorted(out.iterdir()):
        print(f"{path.name}: {path.stat().st_size} bytes")
    print("all parts are there, and the SHA-256 is right")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
