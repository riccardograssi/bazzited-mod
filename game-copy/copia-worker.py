import json, os, sys, time
from pathlib import Path

STATUS = Path("/tmp/copia-live.json")
MAP = Path("/var/home/riccardo/.config/game-copy/map.json")

def write(payload):
    payload["pid"] = os.getpid()
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, STATUS)

def fail(payload, message):
    payload["phase"] = "error"
    payload["error"] = message
    write(payload)
    print(message, flush=True)

def main():
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    dest = Path(request["path"])
    payload = {
        "appid": int(request["appid"]) & 0xFFFFFFFF,
        "name": request.get("name") or dest.stem,
        "pct": 0,
        "done": 0,
        "total": 0,
        "phase": "copia",
        "path": str(dest),
    }
    write(payload)
    if not dest.is_symlink():
        fail(payload, "non e un collegamento")
        return
    source = os.readlink(dest)
    if not source.startswith("/"):
        source = str((dest.parent / source).resolve())
    if not source.startswith("/var/mnt/pi-streaming/"):
        fail(payload, "sorgente inattesa")
        return
    tmp = dest.with_name(dest.name + ".copying")
    try:
        with open(source, "rb") as src:
            total = os.fstat(src.fileno()).st_size
            payload["total"] = total
            write(payload)
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
            with open(tmp, "wb") as out:
                while True:
                    chunk = src.read(8 * 1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done = out.tell()
                    payload["done"] = done
                    payload["pct"] = min(99, int(done * 100 / total)) if total else 0
                    write(payload)
                out.flush()
                os.fsync(out.fileno())
        if tmp.stat().st_size != total:
            raise RuntimeError("copia incompleta")
        if not dest.is_symlink():
            raise RuntimeError("il collegamento e cambiato")
        dest.unlink()
        os.replace(tmp, dest)
        try:
            parent = dest.parent.stat()
            os.chown(dest, parent.st_uid, parent.st_gid)
            os.chmod(dest, 0o664)
        except OSError:
            pass
        data = {}
        if MAP.exists():
            data = json.loads(MAP.read_text(encoding="utf-8"))
        data[str(dest)] = source
        MAP.write_text(json.dumps(data), encoding="utf-8")
        payload["phase"] = "done"
        payload["pct"] = 100
        payload["done"] = total
        write(payload)
        print("copied", dest.name, flush=True)
    except Exception as exc:
        try:
            if tmp.exists() and not tmp.is_symlink():
                tmp.unlink()
        except OSError:
            pass
        fail(payload, str(exc))

if __name__ == "__main__":
    main()
