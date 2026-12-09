import json, os, socket, base64, time, subprocess, traceback
from pathlib import Path

LOG = Path("/tmp/copia-progress.log")

def log(msg):
    line = str(msg)
    prev = LOG.read_text() if LOG.exists() else ""
    LOG.write_text(prev + line + "\n")
    print(line, flush=True)

LIVE = Path("/tmp/copia-live.json")

def live_job():
    try:
        data = json.loads(LIVE.read_text(encoding="utf-8"))
    except Exception:
        return None
    phase = data.get("phase") or ""
    pid = int(data.get("pid") or 0)
    if phase == "copia" and pid and not os.path.exists("/proc/%s" % pid):
        return None
    if phase not in ("copia", "done"):
        return None
    return data

def recvn(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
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
        sock.sendall(bytearray([0x8A, len(data)]) + data)
        return recv_frame(sock)
    return opcode, data

def connect(ws):
    rest = ws.split("://", 1)[1]
    hostport, path = rest.split("/", 1)
    host, port = hostport.split(":")
    sock = socket.create_connection((host, int(port)), timeout=10)
    key = base64.b64encode(os.urandom(16)).decode()
    req = (
        "GET /" + path + " HTTP/1.1\r\n"
        "Host: " + hostport + "\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        "Sec-WebSocket-Key: " + key + "\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(req.encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    if b" 101 " not in resp.split(b"\r\n", 1)[0]:
        raise RuntimeError("handshake")
    sock.settimeout(8)
    return sock

def page_url():
    import urllib.request
    pages = json.load(urllib.request.urlopen("http://127.0.0.1:8080/json/list", timeout=5))
    page = next(p for p in pages if "Modalit" in (p.get("title") or ""))
    return page["webSocketDebuggerUrl"]

def evaluate(sock, expr):
    send_frame(sock, json.dumps({
        "id": 1,
        "method": "Runtime.evaluate",
        "params": {"expression": expr, "returnByValue": True},
    }).encode())
    while True:
        opcode, data = recv_frame(sock)
        if opcode != 1:
            continue
        msg = json.loads(data.decode())
        if msg.get("id") == 1:
            res = msg.get("result") or {}
            if res.get("exceptionDetails"):
                log("js " + json.dumps(res["exceptionDetails"])[:300])
            return (res.get("result") or {}).get("value")

GUARD = r"""
(() => {
  window.__copiaBusy = window.__copiaBusy || {};
  function busyFor(id) {
    if (id && typeof id === "object") id = id.appid || id.m_unAppIDLow || id.m_gameid || "";
    const text = String(id);
    const num = Number(text) >>> 0;
    return window.__copiaBusy[String(num)] || window.__copiaBusy[text] || null;
  }
  function installRun() {
    const apps = window.SteamClient && window.SteamClient.Apps;
    if (!apps || typeof apps.RunGame !== "function" || apps.RunGame.__copia) return !!apps;
    const orig = apps.RunGame.bind(apps);
    function wrapped(gameId) {
      if (busyFor(gameId)) return;
      return orig.apply(this, arguments);
    }
    wrapped.__copia = true;
    apps.RunGame = wrapped;
    return true;
  }
  window.__copiaInstallRun = installRun;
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
  let proto = null;
  const seen = new Set();
  function walk(fiber) {
    while (fiber) {
      if (seen.has(fiber)) break;
      seen.add(fiber);
      const inst = fiber.stateNode;
      if (inst && typeof inst.GetPrimaryActionMenuItem === "function") proto = Object.getPrototypeOf(inst);
      if (fiber.child) walk(fiber.child);
      fiber = fiber.sibling;
    }
  }
  roots.forEach(walk);
  if (proto && !proto.GetPrimaryActionMenuItem.__copia) {
    const origPlay = proto.GetPrimaryActionMenuItem;
    proto.GetPrimaryActionMenuItem = function (apps) {
      const ret = origPlay.apply(this, arguments);
      try {
        const app = apps && apps[0];
        const hit = app && busyFor(app.appid);
        if (!hit || !ret || !ret.props) return ret;
        return Object.assign({}, ret, { props: Object.assign({}, ret.props, {
          onSelected: function () {},
          children: "Copia in corso " + (hit.label || (hit.pct + "%"))
        }) });
      } catch (error) {
        return ret;
      }
    };
    proto.GetPrimaryActionMenuItem.__copia = true;
  }
  function wrapMethod(obj, name) {
    if (!obj || !Object.prototype.hasOwnProperty.call(obj, name)) return false;
    const fn = obj[name];
    if (typeof fn !== "function" || fn.__copia) return false;
    function wrapped() {
      const overview = this && this.props && this.props.overview;
      if (overview && busyFor(overview.appid)) return;
      return fn.apply(this, arguments);
    }
    wrapped.__copia = true;
    obj[name] = wrapped;
    return true;
  }
  function lockPlay() {
    let locked = 0;
    const nodes = [];
    if (document.body) {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let textNode;
      while ((textNode = walker.nextNode())) {
        const text = textNode.textContent.trim();
        if (text === "Gioca" || text.indexOf("Copia") === 0) nodes.push(textNode.parentElement);
      }
    }
    for (const el of nodes) {
      const key = Object.keys(el).find(function (name) { return name.indexOf("reactFiber") !== -1; });
      if (!key) continue;
      let fiber = el[key];
      const inst = fiber && fiber.stateNode;
      if (inst && typeof inst.GetPrimaryActionMenuItem === "function") {
        const menuProto = Object.getPrototypeOf(inst);
        if (menuProto && !menuProto.GetPrimaryActionMenuItem.__copia) {
          const origPlay = menuProto.GetPrimaryActionMenuItem;
          menuProto.GetPrimaryActionMenuItem = function (apps) {
            const ret = origPlay.apply(this, arguments);
            try {
              const app = apps && apps[0];
              const hit = app && busyFor(app.appid);
              if (!hit || !ret || !ret.props) return ret;
              return Object.assign({}, ret, { props: Object.assign({}, ret.props, {
                onSelected: function () {},
                children: "Copia in corso " + (hit.label || (hit.pct + "%"))
              }) });
            } catch (error) {
              return ret;
            }
          };
          menuProto.GetPrimaryActionMenuItem.__copia = true;
        }
      }
      let guard = 0;
      while (fiber && guard < 20) {
        const owner = fiber.stateNode;
        const overview = owner && owner.props && owner.props.overview;
        if (overview && typeof owner.OnClick === "function") {
          if (wrapMethod(owner, "OnClick")) locked += 1;
          wrapMethod(owner, "PerformAppAction");
          wrapMethod(owner, "FocusActionButton");
          const playProto = Object.getPrototypeOf(owner);
          wrapMethod(playProto, "OnClick");
          wrapMethod(playProto, "PerformAppAction");
          wrapMethod(playProto, "FocusActionButton");
          const hit = busyFor(overview.appid);
          const label = el.childNodes.length === 1 && el.childNodes[0].nodeType === 3 ? el : null;
          if (label) {
            if (hit) {
              label.textContent = "Copia " + (hit.label || (hit.pct + "%"));
              label.__copiaLabel = true;
            } else if (label.__copiaLabel) {
              label.textContent = "Gioca";
              label.__copiaLabel = false;
            }
          }
          break;
        }
        fiber = fiber.return;
        guard += 1;
      }
    }
    return locked;
  }
  window.__copiaLockPlay = lockPlay;
  if (window.__copiaSweep) clearInterval(window.__copiaSweep);
  window.__copiaSweep = setInterval(lockPlay, 1500);
  lockPlay();
  window.__copiaRender = function (items) {
    let box = document.getElementById("copia-progress");
    if (!items || !items.length) {
      if (box) box.remove();
      return;
    }
    if (!box) {
      box = document.createElement("div");
      box.id = "copia-progress";
      box.style.cssText = "position:fixed;left:28px;bottom:28px;z-index:999999;width:480px;background:rgba(8,16,28,.92);color:#fff;padding:14px 16px;border-radius:10px;font:20px/1.3 sans-serif;box-shadow:0 8px 24px rgba(0,0,0,.4)";
      document.body.appendChild(box);
    }
    const bits = [];
    for (const item of items) {
      bits.push('<div style="margin:0 0 10px 0"><div>' + item.name + " — " + (item.label || (item.pct + "%")) + '</div><div style="height:12px;background:#243044;border-radius:6px;margin-top:8px;overflow:hidden"><div style="height:12px;width:' + item.pct + '%;background:#1a9fff"></div></div><div style="opacity:.8;font-size:15px;margin-top:6px">Non si avvia finche la copia non finisce</div></div>');
    }
    box.innerHTML = bits.join("");
  };
  return "guard run=" + installRun() + " menu=" + !!(proto && proto.GetPrimaryActionMenuItem.__copia) + " lock=" + (window.__copiaLockPlay ? window.__copiaLockPlay() : 0);
})()
"""

def journal_moves():
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = "/run/user/1000"
    env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/run/user/1000/bus"
    try:
        out = subprocess.check_output(
            ["journalctl", "--user", "-u", "copia-menu-live.service", "-o", "cat", "--no-pager", "-n", "40"],
            env=env, text=True, timeout=8,
        )
    except Exception as exc:
        log("journal " + str(exc))
        return {}
    active = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "move" and parts[1].isdigit():
            active[int(parts[1])] = True
        elif line.startswith("move result") or line.startswith("move failed"):
            active.clear()
    return active

def copying_bytes(path):
    if not path:
        return 0
    tmp = Path(str(path) + ".copying")
    try:
        st = tmp.lstat()
    except OSError:
        return 0
    import stat as statmod
    if statmod.S_ISREG(st.st_mode):
        return st.st_size
    return 0

def source_size(path):
    if not path:
        return 0
    try:
        link = os.readlink(path)
    except OSError:
        link = path
    try:
        proc = subprocess.run(["timeout", "2", "stat", "-c", "%s", link], capture_output=True, text=True)
    except Exception:
        return 0
    if proc.returncode != 0:
        return 0
    try:
        return int(proc.stdout.strip())
    except ValueError:
        return 0

def finished_local(path):
    if not path:
        return False
    import stat as statmod
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return statmod.S_ISREG(st.st_mode) and st.st_size > 1024 * 1024

def main():
    if LOG.exists():
        LOG.unlink()
    log("ready")
    done_hold = {}
    sock = None
    while True:
        try:
            if sock is None:
                sock = connect(page_url())
                log(str(evaluate(sock, GUARD)))
            job = live_job()
            items = []
            busy = {}
            if job:
                appid = int(job.get("appid") or 0) & 0xFFFFFFFF
                if job.get("phase") == "done":
                    done_hold[appid] = done_hold.get(appid, time.time())
                    if time.time() - done_hold[appid] > 5:
                        job = None
                    else:
                        pct = 100
                else:
                    done_hold.pop(appid, None)
                    pct = int(job.get("pct") or 0)
                    pct = max(0, min(99, pct))
                if job:
                    done = int(job.get("done") or 0)
                    total = int(job.get("total") or 0)
                    if total > 0 and done > 0 and job.get("phase") != "done":
                        pct = max(pct, min(99, int(done * 100 / total)))
                    label = "%s%%" % pct
                    if done > 0:
                        gb = done / (1024 ** 3)
                        if total > 0:
                            label = "%s%% (%.1f/%.1f GB)" % (pct, gb, total / (1024 ** 3))
                        else:
                            label = "%.1f GB" % gb
                            if pct <= 1:
                                pct = min(99, max(1, int(gb * 5)))  # barra indicativa se manca il totale
                    item = {"name": job.get("name") or "Gioco", "pct": pct, "label": label, "done": done, "total": total}
                    items.append(item)
                    busy[str(appid)] = item
                    busy[str(appid - 4294967296)] = item
            expr = "window.__copiaBusy = %s; if (window.__copiaInstallRun) window.__copiaInstallRun(); if (window.__copiaRender) window.__copiaRender(%s); 'ok %s'" % (
                json.dumps(busy), json.dumps(items), len(items)
            )
            log(str(evaluate(sock, expr)))
        except Exception as exc:
            log("loop " + traceback.format_exc().strip().splitlines()[-1])
            try:
                if sock:
                    sock.close()
            except Exception:
                pass
            sock = None
        time.sleep(1)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
