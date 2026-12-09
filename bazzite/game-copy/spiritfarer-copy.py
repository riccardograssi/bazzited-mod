import os
from pathlib import Path

src = "/var/home/riccardo/Emulation/storage/ryujinx/updates/Spiritfarer[0100BD400DC52800][1.15][983040][15.0.1].nsp"
dst = "/var/home/riccardo/Emulation/storage/ryujinx/updates/Spiritfarer-1.15.local.nsp"
status_path = Path("/tmp/spiritfarer-copy.status")
total = 3899451728

def report(phase, done):
    status_path.write_text(f"{phase} {done} {total}\n", encoding="utf-8")

report("start", 0)
try:
    with open(src, "rb", buffering=0) as src_file, open(dst, "wb", buffering=0) as dst_file:
        report("copia", 0)
        done = 0
        next_report = 0
        while True:
            buf = src_file.read(8 * 1024 * 1024)
            if not buf:
                break
            dst_file.write(buf)
            done += len(buf)
            if done >= next_report:
                report("copia", done)
                next_report = done + 64 * 1024 * 1024
        dst_file.flush()
        os.fsync(dst_file.fileno())
    if done != total:
        report("error", done)
        raise SystemExit(1)
    updates = Path("/var/home/riccardo/.config/Ryujinx/games/0100bd400dc52000/updates.json")
    updates.parent.mkdir(parents=True, exist_ok=True)
    updates.write_text(
        '{"selected": "%s", "paths": ["%s"]}\n' % (dst, dst),
        encoding="utf-8",
    )
    report("done", done)
except Exception as exc:
    report("error", 0)
    status_path.write_text("error 0 %s\n" % str(exc)[:180], encoding="utf-8")
    raise
