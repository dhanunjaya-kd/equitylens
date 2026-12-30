"""Create the optional update ZIP from two official Windows packages, without executing either."""
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile


def build(previous, current, output):
    with ZipFile(previous) as old, ZipFile(current) as new:
        source = old.read("VERSION").decode().strip()
        target = new.read("VERSION").decode().strip()
        version = r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
        if not all(re.fullmatch(version, tag) for tag in (source, target)):
            raise ValueError("Expected stable Windows packages")
        if tuple(map(int, source[1:].split("."))) >= tuple(map(int, target[1:].split("."))):
            raise ValueError("The base version must be older")
        result = Path(output) / f"EquityLens-Update-from-{source}-x64.zip"
        same = {}
        with ZipFile(result, "w", ZIP_DEFLATED) as patch:
            for entry in new.infolist():
                if entry.is_dir():
                    continue
                name = entry.filename
                data = new.read(entry)
                try:
                    before = old.getinfo(name)
                except KeyError:
                    before = None
                if before and before.file_size == entry.file_size and before.CRC == entry.CRC and old.read(before) == data:
                    same[name] = hashlib.sha256(data).hexdigest()
                else:
                    patch.writestr(name, data)
            patch.writestr("reuse.json", json.dumps({"base": source, "target": target, "files": same}, separators=(",", ":")))
        print(f"{source} to {target} reuses {len(same)} files. Download {result.stat().st_size:,} bytes.")
        return result


if __name__ == "__main__":
    build(*sys.argv[1:])
