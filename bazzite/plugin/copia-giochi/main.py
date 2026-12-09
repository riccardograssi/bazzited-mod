import asyncio
import hashlib
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

PI_ROOT = "/var/mnt/pi-streaming"
SKIP_SUFFIX = {".txt", ".json", ".xml", ".md", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".log"}
# Mount di sistema da non trattare come HDD giochi collegato al PC
_SKIP_MEDIA = {"pi-streaming", "win", "boot", "efi", "root", "home"}


def _user_home():
    for key in ("DECKY_USER_HOME",):
        value = os.environ.get(key)
        if value and Path(value).is_dir():
            return Path(value)
    try:
        import decky_plugin
        value = getattr(decky_plugin, "DECKY_USER_HOME", "") or ""
        if value and Path(value).is_dir():
            return Path(value)
    except Exception:
        pass
    for candidate in (Path("/home/riccardo"), Path("/var/home/riccardo")):
        if candidate.is_dir():
            return candidate
    return Path.home()


def _rom_root():
    return _user_home() / "Emulation" / "roms"


def _media_user_dirs():
    names = set()
    for key in ("USER", "DECKY_USER"):
        value = os.environ.get(key)
        if value:
            names.add(value)
    names.add(_user_home().name)
    names.add("riccardo")
    return names


def _looks_like_games_root(root):
    root = Path(root)
    return (root / "Download" / "Games").is_dir()


def _local_disk_roots():
    """HDD/SSD collegati al PC (udisks /run/media/...), non la share di rete."""
    found = []
    seen = set()
    bases = [Path("/run/media"), Path("/media")]
    for base in bases:
        if not base.is_dir():
            continue
        try:
            top = list(base.iterdir())
        except OSError:
            continue
        for entry in top:
            candidates = []
            if entry.name in _media_user_dirs() and entry.is_dir():
                try:
                    candidates.extend(Path(p.path) for p in os.scandir(entry))
                except OSError:
                    pass
            else:
                candidates.append(entry)
            for volume in candidates:
                if volume.name.lower() in _SKIP_MEDIA:
                    continue
                for root in (volume, volume / "Streaming", volume / "pi-streaming"):
                    try:
                        if not _looks_like_games_root(root):
                            continue
                    except OSError:
                        continue
                    key = str(root.resolve()) if root.exists() else str(root)
                    if key in seen:
                        continue
                    seen.add(key)
                    found.append(Path(root))
                    break
    return found


def _network_root_ok():
    try:
        return _looks_like_games_root(PI_ROOT)
    except OSError:
        return False


def _source_roots():
    """Prima la share di rete, poi eventuali dischi USB/SATA montati in locale."""
    roots = []
    if _network_root_ok():
        roots.append(Path(PI_ROOT))
    for root in _local_disk_roots():
        if root not in roots:
            roots.append(root)
    return roots


def _games_root():
    for root in _source_roots():
        games = root / "Download" / "Games"
        if games.is_dir():
            return games
    return Path(PI_ROOT) / "Download" / "Games"


def _resolve_under_games(relative):
    relative = str(relative or "").lstrip("/").replace("\\", "/")
    if not relative:
        return None
    for root in _source_roots():
        path = root / "Download" / "Games" / relative
        try:
            if path.exists():
                return path
        except OSError:
            continue
    return None


def _resolve_source_file(preferred):
    """Risolve un file: path rete preferito, altrimenti stesso percorso relativo su HDD locale."""
    preferred = Path(preferred)
    try:
        if preferred.is_file():
            return preferred
    except OSError:
        pass
    text = str(preferred).replace("\\", "/")
    marker = "/Download/Games/"
    idx = text.find(marker)
    if idx >= 0:
        found = _resolve_under_games(text[idx + len(marker):])
        if found and found.is_file():
            return found
    return preferred


def _resolve_pc_folder(folder_name, preferred=None):
    if preferred:
        preferred = Path(preferred)
        try:
            if preferred.is_dir():
                return preferred
        except OSError:
            pass
    found = _resolve_under_games(f"pc/{folder_name}")
    if found and found.is_dir():
        return found
    return preferred or (_pi_pc() / folder_name)


def _map_path():
    return _user_home() / ".config" / "game-copy" / "map.json"

_job = {
    "busy": False,
    "path": "",
    "name": "",
    "done": 0,
    "total": 0,
    "message": "",
    "error": "",
    "scan": False,
    "scan_message": "",
}
_size_cache = {}


def _log(message):
    try:
        import decky_plugin
        decky_plugin.logger.info(str(message))
    except Exception:
        print(message, flush=True)


def _load_map():
    try:
        return json.loads(_map_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_map(data):
    path = _map_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _inside(path, root):
    try:
        Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(root)))
        return True
    except Exception:
        return False


def _source_size(path):
    cached = _size_cache.get(path)
    if cached:
        return cached
    try:
        size = os.path.getsize(path)
    except Exception:
        size = 0
    if size:
        _size_cache[path] = size
    return size


def _proc_cmds():
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except Exception:
            continue
        if not raw:
            continue
        parts = [part.decode("utf-8", "replace") for part in raw.split(b"\x00") if part]
        if parts:
            yield parts


def _external_copies():
    found = {}
    rom_root = str(_rom_root())
    for parts in _proc_cmds():
        if Path(parts[0]).name != "cp" or len(parts) < 3:
            continue
        source, dest = parts[-2], parts[-1]
        if dest.startswith(rom_root) and source.startswith(PI_ROOT):
            found[dest] = source
    return found


def _running_roms():
    found = set()
    rom_root = str(_rom_root())
    for parts in _proc_cmds():
        for part in parts:
            if part.startswith(rom_root):
                found.add(part)
    return found


def _describe(entry, running, copies, mapped):
    key = str(entry)
    if entry.is_symlink():
        source = os.path.realpath(entry)
        resolved = _resolve_source_file(source)
        # Accetta share di rete o stessa struttura su HDD collegato al PC
        ok = str(source).startswith(PI_ROOT) or any(
            _inside(resolved, root / "Download" / "Games") for root in _source_roots()
        )
        if not ok and not str(source).startswith(PI_ROOT):
            return None
        size_path = resolved if resolved.is_file() else source
        return {
            "path": key,
            "name": entry.name,
            "system": entry.parent.name,
            "where": "pi",
            "running": key in running,
            "size": _source_size(str(size_path)),
            "total": _source_size(str(size_path)),
        }
    if not entry.is_file():
        return None
    source = copies.get(key) or mapped.get(key) or ""
    if key in copies and source:
        total = _source_size(source)
        return {
            "path": key,
            "name": entry.name,
            "system": entry.parent.name,
            "where": "copying",
            "running": key in running,
            "size": entry.stat().st_size,
            "total": total,
        }
    if source.startswith(PI_ROOT):
        return {
            "path": key,
            "name": entry.name,
            "system": entry.parent.name,
            "where": "local",
            "running": key in running,
            "size": entry.stat().st_size,
            "total": entry.stat().st_size,
        }
    return None


def _skip_switch(name):
    lowered = name.lower()
    if "update" in lowered or "dlc" in lowered:
        return True
    if "[v" in lowered and "[v0]" not in lowered and name.lower().endswith(".nsp"):
        return True
    # DLC packs: descriptive bracket containing " - "
    if re.search(r"\[[^\]]+\s-\s[^\]]+\]", name):
        return True
    return re.search(r"\[[0-9A-Fa-f]{13}800\]", name) is not None


def _skip_ps2(name):
    # multi-track dumps: only keep cue/chd/iso, not (Track NN).bin
    return re.search(r"\(Track\s*\d+\)", name, re.I) is not None


def _iter_game_files(root, extensions, depth):
    root = Path(root)
    if not root.is_dir():
        return

    def walk(folder, level):
        try:
            children = list(os.scandir(folder))
        except OSError:
            return
        for entry in children:
            suffix = Path(entry.name).suffix.lower()
            if entry.is_file(follow_symlinks=False) and suffix in extensions:
                yield Path(entry.path)
            elif entry.is_dir(follow_symlinks=False) and level < depth:
                yield from walk(entry.path, level + 1)

    yield from walk(root, 0)


def _link_new_roms():
    home = _user_home()
    pi_games = _games_root()
    roms = home / "Emulation" / "roms"
    sources = [
        (pi_games / "Ps2" / "Iso", roms / "ps2", {".iso", ".chd", ".cue", ".cso"}, 1, _skip_ps2),
        (pi_games / "Ps3" / "games", roms / "ps3", {".iso"}, 2, None),
        (pi_games / "nintendo" / "rom", roms / "switch", {".nsp", ".xci"}, 1, _skip_switch),
        (pi_games / "nintendo" / "rom", roms / "gba", {".gba"}, 1, None),
        (pi_games / "nintendo" / "rom", roms / "gb", {".gb"}, 1, None),
        (pi_games / "nintendo" / "rom", roms / "gbc", {".gbc"}, 1, None),
        (pi_games / "nintendo" / "rom", roms / "nds", {".nds"}, 1, None),
        (pi_games / "nintendo" / "rom", roms / "n3ds", {".3ds", ".cia"}, 1, None),
    ]
    added = 0
    for source, dest, extensions, depth, skip in sources:
        dest.mkdir(parents=True, exist_ok=True)
        for game in _iter_game_files(source, extensions, depth):
            if skip and skip(game.name):
                continue
            target = dest / game.name
            if target.exists() or target.is_symlink():
                continue
            target.symlink_to(game)
            added += 1
            _log("linked " + game.name)
    return added


_JUNK_EXE = (
    "unins", "uninstall", "setup", "redist", "vcredist", "vc_redist", "dxsetup",
    "dotnet", "crashhandler", "unitycrash", "crashreport", "installer", "7z",
    "cleanup", "touchup", "overlay", "injector", "crashpad",
)
_JUNK_DIR = {
    "redist", "_commonredist", "directx", "dotnet", "__macosx", "support", "installers",
    "uninstall", "__installer", "__overlay", "overlay",
}


def _safe_title(name):
    cleaned = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")
    return cleaned or "Gioco"


def _junk_exe(name):
    lowered = name.lower()
    return any(word in lowered for word in _JUNK_EXE)


def _gog_game(folder, info):
    try:
        data = json.loads(info.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    tasks = data.get("playTasks") or []
    chosen = next((task for task in tasks if task.get("isPrimary")), None)
    if chosen is None:
        chosen = next((task for task in tasks if task.get("category") == "game"), None)
    if not chosen:
        return None
    relative = str(chosen.get("path") or "").replace("\\", "/")
    if not relative:
        return None
    exe = folder / relative
    if exe.is_file():
        return exe, data.get("name") or folder.name
    return None


def _file_exists(path, seconds=8):
    try:
        result = subprocess.run(
            ["timeout", str(seconds), "test", "-f", str(path)],
            timeout=seconds + 3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _candidate_exes(folder):
    tokens = [part for part in re.split(r"[^a-z0-9]+", folder.name.lower()) if part]
    glued = "".join(tokens)
    names = []
    for stem in (glued, folder.name, tokens[0] if tokens else "", "game", "launcher"):
        cleaned = stem.strip()
        if cleaned:
            names.append(cleaned + ".exe")
    found = []
    seen = set()
    for name in names:
        candidate = folder / name
        key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        if _file_exists(candidate):
            found.append(candidate)
    return found


def _subfolders(folder, seconds=20):
    try:
        result = subprocess.run(
            [
                "timeout", str(seconds), "find", str(folder),
                "-mindepth", "1", "-maxdepth", "1", "-type", "d", "-printf", "%f\n",
            ],
            capture_output=True,
            text=True,
            timeout=seconds + 5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    folders = []
    for line in result.stdout.splitlines():
        name = line.strip()
        if name and not name.startswith(".") and name.lower() not in _JUNK_DIR:
            folders.append(folder / name)
    return folders


def _find_top_files(folder, seconds=20, depth=1):
    try:
        result = subprocess.run(
            [
                "timeout", str(seconds), "find", str(folder), "-maxdepth", str(depth),
                "(", "-iname", "*.exe", "-o", "-iname", "goggame-*.info", ")",
                "-printf", "%P\n",
            ],
            capture_output=True,
            text=True,
            timeout=seconds + 5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return [], None
    exes = []
    gog = None
    for line in result.stdout.splitlines():
        name = line.strip()
        relative = Path(name)
        if not name or any(part.lower() in _JUNK_DIR for part in relative.parts) or _junk_exe(relative.name):
            continue
        path = folder / relative
        if relative.name.lower().startswith("goggame-") and relative.name.lower().endswith(".info"):
            gog = path
        elif relative.name.lower().endswith(".exe"):
            exes.append(path)
    return exes, gog


def _find_named_exes(folder, seconds=40):
    pieces = [part for part in re.split(r"[^a-z0-9]+", folder.name.lower()) if part]
    glued = "".join(pieces)
    patterns = ["*shipping.exe"]
    if len(glued) > 3:
        patterns.insert(0, f"*{glued}*.exe")
    command = ["timeout", str(seconds), "find", str(folder), "-maxdepth", "5", "("]
    for index, pattern in enumerate(patterns):
        if index:
            command.append("-o")
        command.extend(["-iname", pattern])
    command.extend([")", "-printf", "%P\n"])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=seconds + 5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in result.stdout.splitlines():
        relative = Path(line.strip())
        if not line.strip() or any(part.lower() in _JUNK_DIR for part in relative.parts):
            continue
        if not relative.name.lower().endswith(".exe") or _junk_exe(relative.name):
            continue
        found.append(folder / relative)
    return found


def _choose_exe(folder, exes):
    if not exes:
        return None
    tokens = [part for part in re.split(r"[^a-z0-9]+", folder.name.lower()) if len(part) > 2]
    named = [exe for exe in exes if any(token in exe.stem.lower() for token in tokens)]
    pool = named or exes
    playable = [exe for exe in pool if "trial" not in exe.stem.lower()]
    pool = playable or pool

    def size(exe):
        try:
            return exe.stat().st_size
        except OSError:
            return 0

    return max(pool, key=size)


def _best_exe(folder):
    direct = _candidate_exes(folder)
    chosen = _choose_exe(folder, direct)
    if chosen is not None:
        return chosen, folder.name
    exes, gog = _find_top_files(folder, depth=1)
    if not exes and gog is None:
        exes, gog = _find_top_files(folder, depth=2)
    if gog is not None:
        found = _gog_game(gog.parent, gog)
        if found:
            return found
    chosen = _choose_exe(folder, exes)
    if chosen is None:
        chosen = _choose_exe(folder, _find_named_exes(folder))
    if chosen is None:
        return None
    return chosen, folder.name


def _write_windows_script(dest, launcher, exe, title):
    script = dest / (_safe_title(title) + ".sh")
    app_id = 3000000000 + (int(hashlib.md5(str(exe).encode()).hexdigest()[:8], 16) % 1000000000)
    body = "\n".join([
        "#!/bin/bash",
        f"cd {shlex.quote(str(exe.parent))} || exit 1",
        f"exec {shlex.quote(str(launcher))} -p 11.0 -i {app_id} {shlex.quote(str(exe))} \"$@\"",
        "",
    ])
    previous = script.read_text(encoding="utf-8") if script.exists() else ""
    if previous == body:
        return 0
    if previous and str(_local_pc()) in previous:
        return 0
    script.write_text(body, encoding="utf-8")
    os.chmod(script, 0o755)
    _log("windows " + title)
    if os.environ.get("GAME_COPY_VERBOSE"):
        print("WINDOWS_GAME", title, flush=True)
    return 1


def _prepare_windows_games():
    home = _user_home()
    source = _games_root() / "pc"
    dest = home / "Emulation" / "roms" / "windows"
    launcher = home / "Emulation" / "tools" / "proton-launch.sh"
    dest.mkdir(parents=True, exist_ok=True)
    if not source.is_dir() or not launcher.is_file():
        return 0
    _job["scan_message"] = "Cerco i giochi Windows"
    added = 0
    try:
        entries = list(os.scandir(source))
    except OSError:
        return 0
    if os.environ.get("GAME_COPY_VERBOSE"):
        print("WINDOWS_FOLDERS", len(entries), flush=True)
    for entry in entries:
        if entry.name.startswith(".") or entry.name.lower() in _JUNK_DIR:
            continue
        folder = Path(entry.path)
        if os.environ.get("GAME_COPY_VERBOSE"):
            print("WINDOWS_LOOK", entry.name, flush=True)
        if entry.is_file(follow_symlinks=False) and folder.suffix.lower() == ".exe" and not _junk_exe(folder.name):
            picked = (folder, folder.stem)
        elif entry.is_dir(follow_symlinks=False):
            picked = _best_exe(folder)
            if not picked:
                for sub in _subfolders(folder)[:40]:
                    nested = _best_exe(sub)
                    if nested:
                        added += _write_windows_script(dest, launcher, nested[0], sub.name)
                continue
        else:
            continue
        if not picked:
            continue
        added += _write_windows_script(dest, launcher, picked[0], picked[1])
    return added


def _ensure_windows_parser():
    home = _user_home()
    path = home / ".config" / "steam-rom-manager" / "userData" / "userConfigurations.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if any(item.get("configTitle") == "Windows - Proton" for item in data):
        return
    template = next(item for item in data if item.get("parserType") == "Glob")
    parser = json.loads(json.dumps(template))
    parser["configTitle"] = "Windows - Proton"
    parser["parserId"] = "1765050000001"
    parser["romDirectory"] = "${romsdirglobal}/windows"
    parser["executable"] = {
        "path": "/bin/bash",
        "shortcutPassthrough": False,
        "appendArgsToExecutable": False,
    }
    parser["executableArgs"] = "\"${filePath}\""
    parser["executableModifier"] = "\"${exePath}\""
    parser["startInDirectory"] = ""
    parser["parserInputs"] = {"glob": "**/${title}.sh"}
    parser["disabled"] = False
    parser["steamCategories"] = ["Windows"]
    parser["compatToolName"] = ""
    parser["compatToolNameCustom"] = ""
    parser["scriptWrapper"] = {"enabled": False, "preLaunch": {"script": "", "delay": 0}, "postLaunch": {"script": "", "delay": 0}, "postExit": {"script": "", "delay": 0}}
    backup = path.with_name("userConfigurations.json.bak-windows")
    if not backup.exists():
        backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data + [parser], indent=2), encoding="utf-8")
    os.replace(tmp, path)


async def _run_srm_add():
    home = _user_home()
    binary = home / ".local" / "bin" / "srm"
    if not binary.is_file():
        raise RuntimeError("Manca il programma di scansione")
    env = os.environ.copy()
    env["HOME"] = str(home)
    env["SRM_USER_DATA_DIR"] = str(home / ".config" / "steam-rom-manager" / "userData")
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/" + str(os.getuid()))
    process = await asyncio.create_subprocess_exec(
        str(binary),
        "add",
        cwd=str(home),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    output, _unused = await process.communicate()
    text = output.decode("utf-8", "replace") if output else ""
    log_path = home / ".config" / "game-copy" / "scan.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(text[-8000:], encoding="utf-8")
    return process.returncode, text



def _local_pc():
    return _user_home() / "Emulation" / "pc"


def _pi_pc():
    return Path(PI_ROOT) / "Download" / "Games" / "pc"


def _shortcut_appids():
    found = {}
    roots = [
        _user_home() / ".local/share/Steam/userdata",
        _user_home() / ".steam/steam/userdata",
    ]
    needle = b"\x01appname\x00"
    appid_key = b"\x02appid\x00"
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.glob("*/config/shortcuts.vdf"):
            try:
                data = path.read_bytes()
            except OSError:
                continue
            pos = 0
            while True:
                i = data.find(needle, pos)
                if i < 0:
                    break
                j = i + len(needle)
                k = data.find(b"\x00", j)
                if k < 0:
                    break
                name = data[j:k].decode("utf-8", "replace").strip()
                prefix = data[max(0, i - 16):i]
                a = prefix.rfind(appid_key)
                end = a + len(appid_key) + 4
                if a >= 0 and end <= len(prefix) and name:
                    appid = int.from_bytes(prefix[a + len(appid_key):end], "little") & 0xFFFFFFFF
                    found[name.lower()] = appid
                pos = k + 1
    return found

def _attach_appid(info, shortcuts):
    stem = Path(info["name"]).stem.lower()
    name = info["name"].lower()
    info["appid"] = shortcuts.get(stem) or shortcuts.get(name) or 0
    return info


def _windows_info(script, running, copies):
    try:
        text = script.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    pi_root = str(_pi_pc())
    local_root = str(_local_pc())
    folder = ""
    where = ""
    if local_root in text:
        where = "local"
        marker = local_root + "/"
        idx = text.find(marker)
        rest = text[idx + len(marker):]
        folder = rest.split("/")[0].split("'")[0].split('"')[0]
    elif pi_root in text:
        where = "pi"
        marker = pi_root + "/"
        idx = text.find(marker)
        rest = text[idx + len(marker):]
        folder = rest.split("/")[0].split("'")[0].split('"')[0]
    else:
        return None
    if not folder:
        folder = script.stem
    preferred_pi = _pi_pc() / folder
    pi_dir = _resolve_pc_folder(folder, preferred_pi)
    local_dir = _local_pc() / folder
    key = str(script)
    if any(str(local_dir) in " ".join(parts) and Path(parts[0]).name == "rsync" for parts in _proc_cmds()):
        where = "copying"
    # Se lo script punta alla rete ma il gioco c'è solo sull'HDD locale, resta "pi" (da copiare)
    if where == "pi":
        try:
            if not preferred_pi.is_dir() and pi_dir.is_dir():
                where = "pi"
        except OSError:
            pass
    exe = ""
    for raw in text.replace("'", " ").replace('"', " ").split():
        if raw.lower().endswith(".exe"):
            exe = raw
            break
    is_running = False
    needles = [str(script), script.name]
    if exe:
        needles.append(exe)
        needles.append(Path(exe).name)
    for part in running:
        if any(needle and needle in part for needle in needles):
            is_running = True
            break
    if not is_running:
        for parts in _proc_cmds():
            joined = " ".join(parts)
            if any(needle and needle in joined for needle in needles):
                is_running = True
                break
    size = 0
    total = 0
    return {
        "path": key,
        "name": script.stem,
        "system": "windows",
        "where": where,
        "running": is_running,
        "size": size,
        "total": total,
        "kind": "windows",
        "pi_dir": str(pi_dir),
        "local_dir": str(local_dir),
    }


def _rewrite_windows_script(script, old_root, new_root):
    text = script.read_text(encoding="utf-8")
    if old_root not in text:
        raise RuntimeError("percorso del gioco non trovato nello script")
    script.write_text(text.replace(old_root, new_root), encoding="utf-8")
    os.chmod(script, 0o755)


def _rsync_progress(src, dst):
    dst.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-a", "--info=progress2", str(src).rstrip("/") + "/", str(dst).rstrip("/") + "/"]
    # progress2 aggiorna con \r, non con \n: non usare readline().
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=0)
    last = 0
    buf = ""
    try:
        while True:
            chunk = proc.stdout.read(256)
            if not chunk:
                break
            buf += chunk.replace(",", "")
            while True:
                idx_n = buf.find("\n")
                idx_r = buf.find("\r")
                if idx_n < 0 and idx_r < 0:
                    break
                if idx_n < 0:
                    cut = idx_r
                elif idx_r < 0:
                    cut = idx_n
                else:
                    cut = min(idx_n, idx_r)
                line = buf[:cut].strip()
                buf = buf[cut + 1 :]
                if not line:
                    continue
                parts = line.split()
                if not parts or not parts[0].isdigit():
                    continue
                last = int(parts[0])
                _job["done"] = last
                if len(parts) > 1 and parts[1].endswith("%"):
                    try:
                        pct = int(parts[1].rstrip("%"))
                        if pct > 0 and last:
                            _job["total"] = max(_job["total"], int(last * 100 / max(pct, 1)))
                            _job["pct"] = pct
                    except ValueError:
                        pass
                _job["message"] = "Copia sul disco locale"
    finally:
        code = proc.wait()
    if code != 0:
        raise RuntimeError("copia non riuscita")


class Plugin:
    async def list_games(self):
        games = []
        rom_root = _rom_root()
        if not rom_root.is_dir():
            return games
        running = _running_roms()
        copies = _external_copies()
        mapped = _load_map()
        shortcuts = _shortcut_appids()
        for folder in sorted(rom_root.iterdir(), key=lambda item: item.name.lower()):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            try:
                entries = list(folder.iterdir())
            except Exception:
                continue
            for entry in entries:
                if entry.name.startswith(".") or entry.suffix.lower() in SKIP_SUFFIX:
                    continue
                if folder.name == "windows" and entry.suffix.lower() == ".sh":
                    info = _windows_info(entry, running, copies)
                    if info:
                        games.append(_attach_appid(info, shortcuts))
                    continue
                if entry.is_dir() and not entry.is_symlink():
                    continue
                info = _describe(entry, running, copies, mapped)
                if info:
                    games.append(_attach_appid(info, shortcuts))
        games.sort(key=lambda game: (not game["running"], game["where"] != "copying", game["name"].lower()))
        return games

    async def list_actions(self):
        return await self.list_games()

    async def menu_hooked(self, message: str = ""):
        _log("menu " + str(message))
        return {"ok": True, "message": message}

    async def copy_status(self):
        return dict(_job)

    async def copy_to_local(self, path: str):
        if _job["busy"]:
            return {"ok": False, "error": "C'è già una copia in corso"}
        dest = Path(path)
        if dest.suffix.lower() == ".sh" and dest.parent.name == "windows":
            info = _windows_info(dest, _running_roms(), {})
            if not info:
                return {"ok": False, "error": "Non riconosco questo gioco Windows"}
            if info["running"]:
                return {"ok": False, "error": "Chiudi il gioco prima di copiarlo"}
            if info["where"] == "local":
                return {"ok": True, "message": "È già sul disco locale"}
            pi_dir = _resolve_pc_folder(info["name"], info.get("pi_dir"))
            local_dir = Path(info["local_dir"])
            if not pi_dir or not Path(pi_dir).is_dir():
                return {
                    "ok": False,
                    "error": "Gioco non trovato in rete né su un HDD collegato al PC",
                }
            source_kind = "rete" if _inside(pi_dir, PI_ROOT) else "disco collegato"
            _job.update(
                busy=True,
                path=str(dest),
                name=info["name"],
                done=0,
                total=0,
                message=f"Copia dal {source_kind}",
                error="",
            )
            asyncio.get_running_loop().create_task(self._copy_windows(dest, Path(pi_dir), local_dir, info["name"]))
            return {"ok": True}
        if not _inside(dest, _rom_root()) or not dest.is_symlink():
            return {"ok": False, "error": "Questo gioco non è collegato al disco del Pi"}
        preferred = Path(os.path.realpath(dest))
        source = _resolve_source_file(preferred)
        if not source.is_file():
            return {
                "ok": False,
                "error": "File non trovato in rete né su un HDD collegato al PC",
            }
        if str(dest) in _external_copies():
            return {"ok": False, "error": "La copia è già in corso"}
        total = source.stat().st_size
        source_kind = "rete" if _inside(source, PI_ROOT) else "disco collegato"
        _job.update(
            busy=True,
            path=str(dest),
            name=dest.name,
            done=0,
            total=total,
            message=f"Copia dal {source_kind}",
            error="",
        )
        # In mappa teniamo il path rete (per restore), anche se abbiamo letto dall'HDD
        map_source = preferred if str(preferred).startswith(PI_ROOT) else source
        asyncio.get_running_loop().create_task(self._copy(dest, source, total, map_source))
        return {"ok": True}

    async def _copy_windows(self, script: Path, pi_dir: Path, local_dir: Path, name: str):
        try:
            def _seed_total():
                try:
                    # du con timeout: su CIFS rglob può restare bloccato e lasciare la % a 0
                    import subprocess as _sp

                    proc = _sp.run(
                        ["timeout", "15", "du", "-sb", str(pi_dir)],
                        capture_output=True,
                        text=True,
                    )
                    if proc.returncode == 0 and proc.stdout.strip():
                        total = int(proc.stdout.split()[0])
                        if total:
                            _job["total"] = total
                            return
                except Exception:
                    pass

            await asyncio.to_thread(_seed_total)
            await asyncio.to_thread(_rsync_progress, pi_dir, local_dir)
            # Nello script resta il path originale (rete); se abbiamo copiato da HDD locale
            # sostituiamo comunque il percorso cartella presente nel file.
            text = script.read_text(encoding="utf-8")
            script_root = str(_pi_pc() / name)
            if script_root not in text:
                script_root = str(pi_dir) if str(pi_dir) in text else ""
                if not script_root:
                    for root in _source_roots():
                        candidate = str(root / "Download" / "Games" / "pc" / name)
                        if candidate in text:
                            script_root = candidate
                            break
            if not script_root:
                raise RuntimeError("percorso del gioco non trovato nello script")
            await asyncio.to_thread(_rewrite_windows_script, script, script_root, str(local_dir))
            data = _load_map()
            data[str(script)] = {
                "kind": "windows",
                "pi": str(_pi_pc() / name),
                "source": str(pi_dir),
                "local": str(local_dir),
            }
            _save_map(data)
            _job["message"] = "Copiato sul disco locale"
            _job["error"] = ""
            _log("copied windows " + name)
        except Exception as exc:
            _job["error"] = str(exc)
            _job["message"] = "Copia non riuscita"
            _log("copy windows failed: " + str(exc))
        finally:
            _job["busy"] = False

    async def _copy(self, dest: Path, source: Path, total: int, map_source: Path = None):
        tmp = dest.with_name(dest.name + ".copying")
        try:
            await asyncio.to_thread(self._copy_file, dest, source, tmp, total, map_source)
            _job["message"] = "Copiato sul disco locale"
            _job["error"] = ""
            _job["done"] = total
            _log("copied " + dest.name)
        except Exception as exc:
            _job["error"] = str(exc)
            _job["message"] = "Copia non riuscita"
            _log("copy failed: " + str(exc))
            try:
                if tmp.exists() and not tmp.is_symlink():
                    tmp.unlink()
            except Exception:
                pass
        finally:
            _job["busy"] = False

    def _copy_file(self, dest: Path, source: Path, tmp: Path, total: int, map_source: Path = None):
        if tmp.is_symlink() or tmp.exists():
            tmp.unlink()
        with open(source, "rb") as src, open(tmp, "wb") as out:
            while True:
                chunk = src.read(8 * 1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                _job["done"] = out.tell()
            out.flush()
            os.fsync(out.fileno())
        if tmp.stat().st_size != total:
            raise RuntimeError("copia incompleta")
        if not dest.is_symlink():
            raise RuntimeError("il collegamento è cambiato durante la copia")
        remembered = str(map_source or os.path.realpath(dest))
        dest.unlink()
        os.replace(tmp, dest)
        try:
            owner = _rom_root().stat()
            os.chown(dest, owner.st_uid, owner.st_gid)
            os.chmod(dest, 0o664)
        except Exception:
            pass
        data = _load_map()
        data[str(dest)] = remembered
        _save_map(data)

    async def restore_to_pi(self, path: str):
        if _job["busy"]:
            return {"ok": False, "error": "C'è già una copia in corso"}
        dest = Path(path)
        if dest.suffix.lower() == ".sh" and dest.parent.name == "windows":
            info = _windows_info(dest, _running_roms(), {})
            if not info:
                return {"ok": False, "error": "Non riconosco questo gioco Windows"}
            if info["running"]:
                return {"ok": False, "error": "Chiudi il gioco prima di riportarlo sul Pi"}
            if info["where"] == "pi":
                return {"ok": True}
            _job.update(
                busy=True,
                path=str(dest),
                name=info["name"],
                done=0,
                total=1,
                message="Riporto sul disco del Pi",
                error="",
            )
            asyncio.get_running_loop().create_task(self._restore_windows(dest, Path(info["pi_dir"]), Path(info["local_dir"]), info["name"]))
            return {"ok": True}
        if not _inside(dest, _rom_root()):
            return {"ok": False, "error": "Percorso non valido"}
        if dest.is_symlink():
            return {"ok": True}
        if str(dest) in _external_copies():
            return {"ok": False, "error": "La copia è ancora in corso"}
        source = _load_map().get(str(dest), "")
        if isinstance(source, dict):
            source = source.get("pi", "")
        if not source.startswith(PI_ROOT):
            return {"ok": False, "error": "Non so dov'era questo gioco sul Pi"}
        src = Path(source)
        if not src.is_file():
            return {"ok": False, "error": "Il file sul disco del Pi non c'è più"}
        if not dest.is_file() or dest.stat().st_size != src.stat().st_size:
            return {"ok": False, "error": "La copia locale non è completa"}
        dest.unlink()
        dest.symlink_to(src)
        data = _load_map()
        data.pop(str(dest), None)
        _save_map(data)
        _log("restored " + dest.name)
        return {"ok": True}

    async def _restore_windows(self, script: Path, pi_dir: Path, local_dir: Path, name: str):
        try:
            await asyncio.to_thread(_rewrite_windows_script, script, str(local_dir), str(pi_dir))
            if local_dir.is_dir() and _inside(local_dir, _local_pc()):
                subprocess.run(["rm", "-rf", str(local_dir)], check=False)
            data = _load_map()
            data.pop(str(script), None)
            _save_map(data)
            _job["done"] = 1
            _job["message"] = "Di nuovo sul disco del Pi"
            _job["error"] = ""
            _log("restored windows " + name)
        except Exception as exc:
            _job["error"] = str(exc)
            _job["message"] = "Ripristino non riuscito"
            _log("restore windows failed: " + str(exc))
        finally:
            _job["busy"] = False

    async def refresh_library(self):
        if _job["scan"]:
            return {"ok": False, "error": "La scansione è già in corso"}
        if _job["busy"]:
            return {"ok": False, "error": "Aspetta che finisca la copia"}
        _job["scan"] = True
        _job["scan_message"] = "Cerco i giochi nuovi"
        asyncio.get_running_loop().create_task(self._refresh_library())
        return {"ok": True, "message": "Scansione avviata, emulatori e giochi Windows. La console si ricarica e i giochi nuovi compaiono in libreria."}

    async def _refresh_library(self):
        try:
            added = await asyncio.to_thread(_link_new_roms)
            windows = await asyncio.to_thread(_prepare_windows_games)
            await asyncio.to_thread(_ensure_windows_parser)
            _job["scan_message"] = f"Rom {added}, Windows {windows}. Aggiorno la libreria"
            _log("linked " + str(added) + " windows " + str(windows))
            code, output = await _run_srm_add()
            if code != 0:
                _job["scan_message"] = output[-240:] or "Scansione non riuscita"
                _log("srm failed " + str(code))
            else:
                _job["scan_message"] = "Libreria aggiornata"
        except Exception as exc:
            _job["scan_message"] = str(exc)
            _log("scan failed: " + str(exc))
        finally:
            _job["scan"] = False

    async def reboot_to_windows(self):
        def _reboot():
            script = Path.home() / ".local" / "bin" / "passa-a-playnite.sh"
            if script.is_file():
                subprocess.Popen(["sudo", "-n", str(script)])
                return
            try:
                subprocess.run(["sudo", "-n", "efibootmgr", "-n", "0000"], check=False)
            except Exception:
                pass
            subprocess.Popen(["systemctl", "reboot"])

        asyncio.get_running_loop().create_task(asyncio.to_thread(_reboot))
        return {"ok": True, "message": "Riavvio su Playnite"}
