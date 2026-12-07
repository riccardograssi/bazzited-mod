import json, os, socket, struct, sys

HOST = "127.0.0.1"
PORT = 8080


def http_get(path):
    import subprocess
    data = subprocess.check_output(["curl", "-s", "--max-time", "5", f"http://{HOST}:{PORT}{path}"])
    return json.loads(data)


def connect(ws_url):
    path = ws_url.split(HOST + ":" + str(PORT), 1)[1]
    sock = socket.create_connection((HOST, PORT), timeout=8)
    key = __import__("base64").b64encode(os.urandom(16)).decode()
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {HOST}:{PORT}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    )
    sock.sendall(req.encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += sock.recv(4096)
    return sock


def send_text(sock, text):
    payload = text.encode()
    mask = os.urandom(4)
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header += struct.pack(">H", n)
    else:
        header.append(0x80 | 127)
        header += struct.pack(">Q", n)
    header += mask
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def recv_text(sock):
    def exact(n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise SystemExit("socket closed")
            buf += chunk
        return buf

    while True:
        b0, b1 = exact(2)
        opcode = b0 & 15
        ln = b1 & 127
        if ln == 126:
            ln = struct.unpack(">H", exact(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", exact(8))[0]
        if b1 & 128:
            mask = exact(4)
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(exact(ln)))
        else:
            data = exact(ln)
        if opcode == 8:
            raise SystemExit("ws closed")
        if opcode == 1:
            return data.decode()


def call(sock, method, params=None, msg_id=1):
    send_text(sock, json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(recv_text(sock))
        if msg.get("id") == msg_id:
            return msg


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "probe"
    targets = http_get("/json/list")
    wanted = [t for t in targets if t.get("title") in ("SharedJSContext", "Modalità Big Picture di Steam")]
    for target in wanted:
        print("TARGET", target["title"])
        sock = connect(target["webSocketDebuggerUrl"])
        if action == "probe":
            expr = r'''(() => {
              const menus = [...document.querySelectorAll('[role="menu"]')].map(m => m.getAttribute("aria-label"));
              return JSON.stringify({href: location.href, menus, hasFn: typeof window.__copiaAggiornaLibreria});
            })()'''
            result = call(sock, "Runtime.evaluate", {"expression": expr, "returnByValue": True})
            print(result.get("result", {}).get("result", {}).get("value"))
        elif action == "reload" and target["title"] == "Modalità Big Picture di Steam":
            result = call(sock, "Page.reload", {"ignoreCache": True})
            print("reload", result.get("result"))
        sock.close()
    if action == "restore":
        gamepad = next(t for t in targets if "Valve%20Steam%20Gamepad" in (t.get("url") or "") or "Valve Steam Gamepad" in (t.get("url") or ""))
        print("RESTORE", gamepad.get("title"), gamepad.get("url")[:80])
        sock = connect(gamepad["webSocketDebuggerUrl"])
        url = "https://steamloopback.host/index.html?LOCAL_HOSTNAME=bazzite&LANGUAGE=italian&COUNTRY=IT&LAUNCHER_TYPE=0&CLIENT_SESSION=1796592512&PACKAGE_CL=1794536281&IN_CLIENT=true&PLATFORM=linux&ARCH=x64&IS_STEAMOS=true&ON_STEAMOS_CLIENT_BRANCH=true&IN_GAMESCOPE=true"
        result = call(sock, "Page.navigate", {"url": url})
        print("navigate", result.get("result"))
        sock.close()


if __name__ == "__main__":
    main()
