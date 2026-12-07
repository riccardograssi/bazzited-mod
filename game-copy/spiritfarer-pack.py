import os
from pathlib import Path

reg = Path("/var/home/riccardo/.config/Ryujinx/bis/user/Contents/registered")
names = [
    "4aa2b40c3b9187b1dad26716e5d0fc76.nca",
    "371d7dfc24b3d3463fc948ef852e70f4.nca",
    "064bae31072119cbde71765afbfd7f7e.nca",
    "402ae518e216d6bc5bb8ae1407a49c1b.cnmt.nca",
]
sources = []
for name in names:
    folder = name[:-4] if name.endswith(".nca") and not name.endswith(".cnmt.nca") else name
    # cnmt file is stored as 402ae518....cnmt.nca/00
    path = reg / name / "00"
    if not path.exists():
        raise SystemExit("missing " + name)
    sources.append((name, path, path.stat().st_size))

string_blob = b"".join(name.encode("ascii") + b"\0" for name, _, _ in sources)
pad = (16 - (len(string_blob) % 16)) % 16
string_blob += b"\0" * pad
header_size = 16 + len(sources) * 24 + len(string_blob)
out = Path("/var/home/riccardo/Emulation/storage/ryujinx/updates/Spiritfarer-1.15.ssd.nsp")
status = Path("/tmp/spiritfarer-pack.status")
total = header_size + sum(size for _, _, size in sources)

def report(phase, done):
    status.write_text("%s %s %s\n" % (phase, done, total), encoding="utf-8")

report("start", 0)
with out.open("wb") as dst:
    dst.write(b"PFS0")
    dst.write(len(sources).to_bytes(4, "little"))
    dst.write(len(string_blob).to_bytes(4, "little"))
    dst.write((0).to_bytes(4, "little"))
    data_off = 0
    name_off = 0
    for name, _, size in sources:
        dst.write(data_off.to_bytes(8, "little"))
        dst.write(size.to_bytes(8, "little"))
        dst.write(name_off.to_bytes(4, "little"))
        dst.write((0).to_bytes(4, "little"))
        data_off += size
        name_off += len(name) + 1
    dst.write(string_blob)
    done = header_size
    report("copia", done)
    for _, path, size in sources:
        with path.open("rb", buffering=0) as src:
            remaining = size
            while remaining:
                buf = src.read(min(8 * 1024 * 1024, remaining))
                if not buf:
                    raise SystemExit("short read")
                dst.write(buf)
                remaining -= len(buf)
                done += len(buf)
        report("copia", done)
    dst.flush()
    os.fsync(dst.fileno())

if out.stat().st_size != total:
    report("error", out.stat().st_size)
    raise SystemExit(1)

updates = Path("/var/home/riccardo/.config/Ryujinx/games/0100bd400dc52000/updates.json")
updates.parent.mkdir(parents=True, exist_ok=True)
target = str(out)
updates.write_text('{"selected": "%s", "paths": ["%s"]}\n' % (target, target), encoding="utf-8")
report("done", total)
