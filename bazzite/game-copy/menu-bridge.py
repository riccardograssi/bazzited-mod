#!/usr/bin/env python3
import asyncio, json, os, socket, base64, threading, traceback, time, urllib.request
from pathlib import Path

LOG = Path("/tmp/copia-menu-bridge.log")
send_lock = threading.Lock()

def log(msg):
    line = str(msg)
    try:
        prev = LOG.read_text() if LOG.exists() else ""
        LOG.write_text((prev + line + "\n")[-8000:])
    except Exception:
        pass
    print(line, flush=True)

import sys
sys.path.insert(0, "/var/home/riccardo/homebrew/plugins/copia-giochi")
import main as copia

def label_table():
    found = {}
    home = Path("/home/riccardo")
    if not home.is_dir():
        home = Path("/var/home/riccardo")
    roms = home / "Emulation" / "roms"
    names = {}
    needle = b"\x01appname\x00"
    appid_key = b"\x02appid\x00"
    for root in (home / ".local/share/Steam/userdata", home / ".steam/steam/userdata"):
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
                    names[name.lower()] = appid
                pos = k + 1

    def add(name, path, where):
        label = "Copia su SSD" if where == "pi" else "Riporta sul Pi"
        payload = {"label": label, "where": where, "name": name, "path": str(path)}
        key = name.lower().replace(".sh", "")
        found["name:" + key] = payload
        appid = names.get(key) or names.get(name.lower())
        if appid:
            found[str(appid)] = payload
            found[str(appid - 4294967296)] = payload

    mapped = {}
    try:
        mapped = json.loads((home / ".config/game-copy/map.json").read_text())
    except Exception:
        mapped = {}

    if roms.is_dir():
        for folder in roms.iterdir():
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            try:
                entries = list(folder.iterdir())
            except Exception:
                continue
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                if folder.name == "windows" and entry.suffix.lower() == ".sh":
                    try:
                        text = entry.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    if "/Emulation/pc/" in text:
                        where = "local"
                    elif "pi-streaming" in text:
                        where = "pi"
                    else:
                        continue
                    add(entry.stem, entry, where)
                    continue
                if entry.is_symlink():
                    try:
                        target = os.readlink(entry)
                    except OSError:
                        continue
                    if "pi-streaming" in target:
                        add(entry.name, entry, "pi")
                elif entry.is_file():
                    src = mapped.get(str(entry), "")
                    if isinstance(src, dict):
                        src = src.get("pi", "")
                    if str(src).startswith("/var/mnt/pi-streaming"):
                        add(entry.name, entry, "local")
    return found

def recvn(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("socket closed")
        buf += chunk
    return buf

def send_frame(sock, data):
    mask = os.urandom(4)
    n = len(data)
    header = bytearray([0x81])
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header += n.to_bytes(2, "big")
    else:
        header.append(0x80 | 127)
        header += n.to_bytes(8, "big")
    header += mask
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    with send_lock:
        sock.sendall(bytes(header) + masked)

def recv_frame(sock):
    b0, b1 = recvn(sock, 2)
    opcode = b0 & 15
    ln = b1 & 127
    if ln == 126:
        ln = int.from_bytes(recvn(sock, 2), "big")
    elif ln == 127:
        ln = int.from_bytes(recvn(sock, 8), "big")
    mask = recvn(sock, 4) if b1 & 128 else b""
    data = recvn(sock, ln) if ln else b""
    if mask:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    if opcode == 9:
        with send_lock:
            sock.sendall(bytearray([0x8A, len(data)]) + data)
        return recv_frame(sock)
    return opcode, data

def connect(ws_url):
    rest = ws_url.split("://", 1)[1]
    hostport, path = rest.split("/", 1)
    host, port = hostport.split(":")
    sock = socket.create_connection((host, int(port)), timeout=10)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall((
        f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
    ).encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    if b" 101 " not in resp.split(b"\r\n", 1)[0]:
        raise RuntimeError(resp.split(b"\r\n", 1)[0].decode())
    sock.settimeout(None)
    return sock

PATCH = r"""
(() => {
  window.__copiaById = __LABELS__;
  const MARK = "copia-sposta-hook-v2";
  const textOf = (el) => (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();

  function collectRoots() {
    const roots = [];
    for (const el of document.querySelectorAll("*")) {
      for (const name of Object.keys(el)) {
        if (name.indexOf("reactFiber") === -1 && name.indexOf("reactContainer") === -1) continue;
        let fiber = el[name];
        if (!fiber) continue;
        let root = fiber;
        let guard = 0;
        while (root.return && guard < 400) { root = root.return; guard += 1; }
        if (roots.indexOf(root) === -1) roots.push(root);
      }
    }
    return roots;
  }

  function findManageInsts() {
    const roots = collectRoots();
    const seen = new Set();
    const insts = [];
    let proto = null;
    function walk(fiber) {
      while (fiber) {
        if (seen.has(fiber)) break;
        seen.add(fiber);
        const inst = fiber.stateNode;
        if (inst && typeof inst.BuildManageSubmenu === "function") {
          proto = Object.getPrototypeOf(inst);
          if (insts.indexOf(inst) === -1) insts.push(inst);
        }
        if (fiber.child) walk(fiber.child);
        fiber = fiber.sibling;
      }
    }
    roots.forEach(walk);
    return { proto, insts };
  }

  function lookupInfo(app) {
    if (!app) return null;
    const id = Number(app.appid) >>> 0;
    const name = String(app.display_name || app.name || "").toLowerCase();
    return window.__copiaById[String(id)] || window.__copiaById[String(app.appid)] || window.__copiaById["name:" + name] || null;
  }

  function currentInfoFromUi() {
    const byId = window.__copiaById || {};
    for (const inst of findManageInsts().insts) {
      const overview = inst.props && inst.props.overview;
      const info = lookupInfo(overview);
      if (info) return { info, id: Number(overview.appid) >>> 0 };
    }
    for (const el of document.querySelectorAll('[role="menuitem"]')) {
      const t = textOf(el);
      if (!t || t.length > 80) continue;
      const info = byId["name:" + t.toLowerCase()];
      if (info) {
        const id = Object.keys(byId).find((k) => /^\d+$/.test(k) && byId[k] === info);
        return { info, id: id ? Number(id) >>> 0 : 0 };
      }
    }
    return null;
  }

  function installDomFallback() {
    const DOM_MARK = "copia-dom-v3";
    if (window.__copiaDomMark !== DOM_MARK) {
      if (window.__copiaDomObserver) {
        try { window.__copiaDomObserver.disconnect(); } catch (err) {}
        window.__copiaDomObserver = null;
      }
      const stuck = document.querySelector('[data-copia-ssd="1"]');
      if (stuck) stuck.remove();
      window.__copiaDomMark = DOM_MARK;
    }
    function clearLit(el) {
      if (!el) return;
      el.classList.remove("gpfocus");
      el.querySelectorAll(".gpfocus").forEach((node) => node.classList.remove("gpfocus"));
      el.style.background = "";
      el.style.boxShadow = "";
    }
    function paintFocus(item, on) {
      if (!item) return;
      item.classList.add("Focusable");
      if (on) {
        item.classList.add("gpfocus");
        item.style.background = "rgba(255,255,255,0.12)";
        item.style.boxShadow = "inset 3px 0 0 #1a9fff";
      } else {
        clearLit(item);
      }
    }
    function setLabel(item, text) {
      item.setAttribute("aria-label", text);
      const walker = document.createTreeWalker(item, NodeFilter.SHOW_TEXT);
      let node;
      let replaced = false;
      while ((node = walker.nextNode())) {
        const t = (node.textContent || "").trim();
        if (t && t.length < 80) {
          node.textContent = text;
          replaced = true;
          break;
        }
      }
      if (!replaced) item.textContent = text;
    }
    function menuTree(menu) {
      const key = Object.keys(menu).find((name) => name.startsWith("__reactFiber") || name.startsWith("__reactInternalInstance"));
      if (!key) return null;
      let fiber = menu[key];
      let guard = 0;
      while (fiber && guard < 80) {
        let hook = fiber.memoizedState;
        while (hook) {
          const current = hook.memoizedState && hook.memoizedState.current;
          if (current && current.m_rgChildren && current.m_element === menu) return current;
          hook = hook.next;
        }
        fiber = fiber.return;
        guard += 1;
      }
      return null;
    }
    function mountFocus(item) {
      if (item.__copiaFocusNode) return;
      const menu = item.closest('[role="menu"]');
      const tree = menu && menuTree(menu);
      if (!tree) return;
      const sampleEl = Array.from(menu.querySelectorAll('[role="menuitem"]')).find((el) => el !== item && el.getAttribute("data-copia-ssd") !== "1");
      const sample = (tree.m_rgChildren || []).find((child) => child.m_element === sampleEl);
      if (!sample || !sample.constructor) return;
      const node = new sample.constructor(sample.m_Tree, tree, sample.m_FocusRing);
      node.m_Properties = Object.assign({}, sample.m_Properties, { preferredFocus: false, autoFocus: false, focusable: true, disabled: false });
      node.OnMount(item);
      item.__copiaFocusNode = node;
      if (node.m_Focused && typeof node.m_Focused.Subscribe === "function") {
        node.__copiaFocusSub = node.m_Focused.Subscribe((value) => paintFocus(item, !!value));
        paintFocus(item, !!(node.m_Focused.Value || node.m_Focused.m_currentValue));
      } else {
        paintFocus(item, false);
      }
      if (typeof tree.EnsureChildrenSorted === "function") tree.EnsureChildrenSorted();
    }
    function arm(item, cur) {
      clearLit(item);
      item.tabIndex = 0;
      item.removeAttribute("disabled");
      item.setAttribute("aria-disabled", "false");
      item.setAttribute("role", "menuitem");
      item.classList.add("Panel", "Focusable");
      item.__copiaPayload = cur;
      setLabel(item, cur.info.label);
      if (!item.__copiaWired) {
        const go = (ev) => {
          try { if (ev) { ev.preventDefault(); ev.stopPropagation(); } } catch (err) {}
          const payload = item.__copiaPayload;
          if (!payload || !payload.info || !window.copiaMove) return;
          window.copiaMove(JSON.stringify({
            appid: String(payload.id || ""),
            path: payload.info.path,
            where: payload.info.where,
            name: payload.info.name
          }));
        };
        item.addEventListener("click", go, true);
        item.addEventListener("vgp_onok", go, true);
        item.__copiaWired = true;
      }
      try { mountFocus(item); } catch (err) { paintFocus(item, false); }
    }
    const paint = () => {
      try {
        const items = Array.from(document.querySelectorAll('[role="menuitem"]'));
        const cur = currentInfoFromUi();
        if (!cur || !cur.info) return;
        const native = items.find((el) => el.getAttribute("data-copia-ssd") !== "1" && textOf(el) === cur.info.label);
        const existing = document.querySelector('[data-copia-ssd="1"]');
        if (native) {
          if (existing) existing.remove();
          return;
        }
        if (existing && existing.isConnected) {
          arm(existing, cur);
          return;
        }
        const nascondi = items.find((el) => /^Nascondi questo gioco/i.test(textOf(el)));
        const removeShortcut = items.find((el) => /Elimina gioco non di Steam|Remove non-Steam/i.test(textOf(el)));
        const anchor = nascondi || removeShortcut;
        if (!anchor || !anchor.parentElement) return;
        const siblings = Array.from(anchor.parentElement.children).filter((el) => el.getAttribute && el.getAttribute("role") === "menuitem");
        if (siblings.length < 2 || siblings.length > 12) return;
        if (!siblings.some((el) => /Nascondi|Elimina gioco non di Steam|Hide this game|Remove non-Steam/i.test(textOf(el)))) return;
        const clone = anchor.cloneNode(true);
        clone.setAttribute("data-copia-ssd", "1");
        anchor.parentElement.insertBefore(clone, anchor);
        arm(clone, cur);
      } catch (err) {}
    };
    if (!window.__copiaDomObserver) {
      window.__copiaDomObserver = new MutationObserver(() => paint());
      window.__copiaDomObserver.observe(document.body, { childList: true, subtree: true });
    }
    paint();
  }

  const found = findManageInsts();
  if (!found.proto) {
    installDomFallback();
    return "noproto";
  }

  const current = found.proto.BuildManageSubmenu;
  const src = String(current);
  if (src.indexOf(MARK) !== -1) {
    window.__copiaHooked = true;
    installDomFallback();
    return "already";
  }

  let orig = window.__copiaOrigManage;
  if (!orig) {
    if (src.indexOf("BIsAppInBlockList") !== -1) {
      orig = current;
    } else {
      // Proto già wrappato da una sessione precedente: tieni la catena esistente e usa il fallback DOM.
      window.__copiaHooked = true;
      installDomFallback();
      return "badproto";
    }
  }
  window.__copiaOrigManage = orig;

  found.proto.BuildManageSubmenu = function () {
    const ret = orig.apply(this, arguments);
    try {
      void "copia-sposta-hook-v2";
      const apps = arguments[0];
      if (!apps || apps.length !== 1 || !ret || !ret.props) return ret;
      const app = apps[0];
      const id = Number(app.appid) >>> 0;
      const info = lookupInfo(app);
      if (!info) return ret;
      const kids = Array.isArray(ret.props.children) ? ret.props.children.slice() : [ret.props.children];
      if (kids.some((kid) => kid && kid.key === "copia-sposta")) return ret;
      const sample = kids.find((kid) => kid && kid.props && typeof kid.props.onSelected === "function");
      if (!sample) return ret;
      const item = {
        $$typeof: sample.$$typeof,
        type: sample.type,
        key: "copia-sposta",
        ref: null,
        props: Object.assign({}, sample.props, {
          onSelected: function () {
            if (window.copiaMove) window.copiaMove(JSON.stringify({ appid: String(id), path: info.path, where: info.where, name: info.name }));
          },
          children: info.label,
          disabled: false,
          bDisabled: false,
          selected: false,
          bSelected: false
        })
      };
      const at = kids.findIndex((kid) => kid && kid.props && typeof kid.props.onSelected === "function");
      kids.splice(at < 0 ? 0 : at, 0, item);
      return { $$typeof: ret.$$typeof, type: ret.type, key: ret.key, ref: ret.ref, props: Object.assign({}, ret.props, { children: kids }), _owner: ret._owner };
    } catch (error) {
      return ret;
    }
  };

  for (const inst of found.insts) {
    try { if (typeof inst.forceUpdate === "function") inst.forceUpdate(); } catch (err) {}
  }
  window.__copiaHooked = true;
  installDomFallback();
  return "hooked";
})()
"""

seq = {"n": 0}

def call(sock, method, params):
    seq["n"] += 1
    ident = seq["n"]
    send_frame(sock, json.dumps({"id": ident, "method": method, "params": params}).encode())
    while True:
        opcode, data = recv_frame(sock)
        if opcode != 1:
            continue
        msg = json.loads(data.decode())
        if msg.get("id") == ident:
            return msg
        if msg.get("method") == "Runtime.bindingCalled":
            start_move(sock, msg)

def start_move(sock, msg):
    params = msg.get("params") or {}
    if params.get("name") != "copiaMove":
        return
    payload = params.get("payload") or "{}"
    threading.Thread(target=do_move, args=(sock, payload), daemon=True).start()

LIVE = Path("/tmp/copia-live.json")
REQUEST = Path("/tmp/copia-request.json")
WORKER = Path("/var/home/riccardo/.config/game-copy/copia-worker.py")

def write_live(payload):
    payload = dict(payload)
    payload["pid"] = payload.get("pid") or os.getpid()
    tmp = LIVE.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, LIVE)

def refresh_labels(sock):
    table = label_table()
    expr = "window.__copiaById = " + json.dumps(table) + ";"
    seq["n"] += 1
    send_frame(sock, json.dumps({"id": seq["n"], "method": "Runtime.evaluate", "params": {"expression": expr, "returnByValue": True}}).encode())

def do_move(sock, payload):
    log("move " + str(payload))
    try:
        data = json.loads(payload) if isinstance(payload, str) else payload
        path = Path(data.get("path") or "")
        where = data.get("where") or "pi"
        appid = int(data.get("appid") or 0) & 0xFFFFFFFF
        name = data.get("name") or path.stem
        if where != "pi":
            plugin = copia.Plugin()
            result = asyncio.run(plugin.restore_to_pi(str(path)))
            log("restore " + json.dumps(result, ensure_ascii=False))
            write_live({"appid": appid, "name": name, "pct": 100, "phase": "done", "path": str(path), "pid": os.getpid()})
            refresh_labels(sock)
            return
        # already busy?
        try:
            live = json.loads(LIVE.read_text(encoding="utf-8"))
            if live.get("phase") == "copia" and int(live.get("pid") or 0) and Path("/proc/%s" % live["pid"]).exists():
                log("busy already")
                return
        except Exception:
            pass
        req = {"appid": appid, "name": name, "path": str(path)}
        REQUEST.write_text(json.dumps(req), encoding="utf-8")
        if path.suffix.lower() == ".sh" and path.parent.name == "windows":
            threading.Thread(target=run_windows_copy, args=(sock, req), daemon=True).start()
            return
        if path.is_symlink():
            import subprocess
            subprocess.Popen(["/usr/bin/python3", "-u", str(WORKER), str(REQUEST)], start_new_session=True)
            log("worker started")
            return
        # fallback plugin copy
        plugin = copia.Plugin()
        result = asyncio.run(plugin.copy_to_local(str(path)))
        log("copy " + json.dumps(result, ensure_ascii=False))
        refresh_labels(sock)
    except Exception:
        log(traceback.format_exc())

def _dir_size(path):
    total = 0
    root = Path(path)
    if not root.exists():
        return 0
    for entry in root.rglob("*"):
        try:
            if entry.is_file() and not entry.is_symlink():
                total += entry.stat().st_size
        except OSError:
            continue
    return total


def _rsync_running_for(dest):
    needle = str(dest).rstrip("/")
    for parts in copia._proc_cmds():
        if Path(parts[0]).name != "rsync":
            continue
        joined = " ".join(parts)
        if needle in joined:
            return True
    return False


def run_windows_copy(sock, req):
    appid = int(req.get("appid") or 0) & 0xFFFFFFFF
    name = req.get("name") or "Gioco"
    path = req.get("path") or ""
    write_live({"appid": appid, "name": name, "pct": 0, "done": 0, "total": 0, "phase": "copia", "path": path, "pid": os.getpid()})
    try:
        plugin = copia.Plugin()
        local_dir = Path(copia._local_pc() / name)
        try:
            info = copia._windows_info(Path(path), set(), {})
            if info:
                local_dir = Path(info.get("local_dir") or local_dir)
        except Exception:
            pass

        def _publish_progress():
            status = dict(copia._job)
            done = int(status.get("done") or 0)
            total = int(status.get("total") or 0)
            pct = int(status.get("pct") or 0)
            if done <= 0:
                done = _dir_size(local_dir)
            if total > 0:
                pct = max(pct, min(99, int(done * 100 / total)))
            elif pct <= 0 and done > 0:
                pct = 1
            write_live(
                {
                    "appid": appid,
                    "name": name,
                    "pct": min(99, pct),
                    "done": done,
                    "total": total,
                    "phase": "copia",
                    "path": path,
                    "pid": os.getpid(),
                }
            )

        # copy_to_local fa create_task: aggiorna live mentre aspettiamo la fine
        async def _run():
            result = await plugin.copy_to_local(path)
            if result and result.get("ok") is False:
                return result
            while copia._job.get("busy") or _rsync_running_for(local_dir):
                _publish_progress()
                await asyncio.sleep(1.0)
            return result or {"ok": True}

        result = asyncio.run(_run())
        log("windows start " + json.dumps(result, ensure_ascii=False))
        if result and result.get("ok") is False:
            write_live({"appid": appid, "name": name, "pct": 0, "phase": "error", "error": result.get("error") or "errore", "path": path, "pid": os.getpid()})
            return

        status = dict(copia._job)
        err = status.get("error") or ""
        if err:
            write_live({"appid": appid, "name": name, "pct": 0, "phase": "error", "error": err, "path": path, "pid": os.getpid()})
        else:
            done = int(status.get("done") or 0) or _dir_size(local_dir)
            total = int(status.get("total") or 0) or done
            write_live({"appid": appid, "name": name, "pct": 100, "done": done, "total": total, "phase": "done", "path": path, "pid": os.getpid()})
        refresh_labels(sock)
    except Exception:
        log(traceback.format_exc())
        write_live({"appid": appid, "name": name, "pct": 0, "phase": "error", "error": "copia fallita", "path": path, "pid": os.getpid()})

def wait_page():
    for _ in range(60):
        try:
            pages = json.load(urllib.request.urlopen("http://127.0.0.1:8080/json/list", timeout=5))
            page = next((p for p in pages if "Modalit" in (p.get("title") or "")), None)
            if page and page.get("webSocketDebuggerUrl"):
                return page
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("no big picture page")

def main_once():
    try:
        if LOG.exists():
            LOG.unlink()
    except Exception:
        pass
    log("start")
    table = label_table()
    log("labels " + str(len(table)))
    for key, val in table.items():
        if "takes" in key or "spirit" in key or "fifa 13" in key:
            log(key + " " + json.dumps(val, ensure_ascii=False))
    page = wait_page()
    sock = connect(page["webSocketDebuggerUrl"])
    call(sock, "Runtime.enable", {})
    call(sock, "Runtime.addBinding", {"name": "copiaMove"})
    expression = PATCH.replace("__LABELS__", json.dumps(table))
    result = call(sock, "Runtime.evaluate", {"expression": expression, "returnByValue": True})
    value = ((result.get("result") or {}).get("result") or {}).get("value")
    log("inject " + str(value))
    tries = 0
    while value == "noproto" and tries < 120:
        time.sleep(2)
        tries += 1
        call(sock, "Runtime.evaluate", {"expression": "window.__copiaHooked = false; true", "returnByValue": True})
        table = label_table()
        expression = PATCH.replace("__LABELS__", json.dumps(table))
        result = call(sock, "Runtime.evaluate", {"expression": expression, "returnByValue": True})
        value = ((result.get("result") or {}).get("result") or {}).get("value")
        if tries == 1 or tries % 10 == 0 or value == "hooked":
            log("retry " + str(tries) + " " + str(value))
        if value == "hooked":
            break
    last = time.time()
    last_inject = time.time()
    while True:
        sock.settimeout(2.0)
        try:
            opcode, data = recv_frame(sock)
        except socket.timeout:
            now = time.time()
            if now - last > 10:
                table = label_table()
                expr = "window.__copiaById = " + json.dumps(table) + ";"
                seq["n"] += 1
                send_frame(sock, json.dumps({"id": seq["n"], "method": "Runtime.evaluate", "params": {"expression": expr, "returnByValue": True}}).encode())
                last = now
            # Dopo il boot Big Picture non ha ancora BuildManageSubmenu:
            # ritenta l'hook ogni 15s finché non è hooked.
            if now - last_inject > 15:
                table = label_table()
                expression = PATCH.replace("__LABELS__", json.dumps(table))
                try:
                    result = call(sock, "Runtime.evaluate", {"expression": expression, "returnByValue": True})
                    value = ((result.get("result") or {}).get("result") or {}).get("value")
                    if value in ("hooked", "already"):
                        log("late inject " + str(value))
                    elif value == "noproto":
                        log("late noproto")
                    else:
                        log("late inject " + str(value))
                except Exception:
                    log(traceback.format_exc())
                    break
                last_inject = now
            continue
        sock.settimeout(None)
        if opcode == 1:
            msg = json.loads(data.decode())
            if msg.get("method") == "Runtime.bindingCalled":
                start_move(sock, msg)
        elif opcode == 8:
            log("closed")
            break

if __name__ == "__main__":
    while True:
        try:
            main_once()
        except Exception:
            log(traceback.format_exc())
        time.sleep(3)
