"""Sandboxed edge-tts worker. Started ONLY by tts.py as:

    python -I voice_sandbox.py <pylib-voice> <sandbox dir>

in an empty folder, with an environment of only PATH, HOME and TMPDIR (both
pointing at the sandbox dir). The job arrives on stdin as JSON:

    {"voice": "en-US-AvaNeural", "rate": "+15%", "lines": [{"id": "s1", "text": "..."}]}
    {"selftest": true}

It never receives project paths, the recording, the transcript or the scene
file: only the approved narration lines. Before edge-tts is imported it installs

* a socket.getaddrinfo wrapper that allows lookups only for
  speech.platform.bing.com on port 443 and records the resolved IPs;
* a sys.addaudithook hook that allows `open` for writing only under the sandbox
  dir and for reading only under the Python install, pylib-voice and the
  sandbox dir; allows socket.connect only to the recorded IPs on 443 or to
  loopback ports this process itself bound; and denies subprocess.Popen,
  os.system, os.exec*, os.spawn*, os.startfile, os.posix_spawn, ctypes.dlopen,
  ctypes.dlsym and webbrowser.open.

Every denial raises PermissionError, is collected in `blocked` and reported
back as JSON on stdout. This is an in-process sandbox, not an OS one: it limits
what this program does; it cannot control what Microsoft does with the text.
"""
import json
import os
import sys

if len(sys.argv) != 3:
    print(json.dumps({"ok": False, "error": "usage: voice_sandbox.py <pylib-voice> <sandbox dir>"}))
    sys.exit(2)

VOICE_LIB = os.path.realpath(sys.argv[1])
SANDBOX = os.path.realpath(sys.argv[2])
ALLOWED_HOST = "speech.platform.bing.com"
ALLOWED_PORT = 443

sys.dont_write_bytecode = True
sys.path.insert(0, VOICE_LIB)   # -I ignores PYTHONPATH

import socket  # noqa: E402

READ_ROOTS = {os.path.realpath(p) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix)}
import sysconfig  # noqa: E402
for key in ("stdlib", "platstdlib", "purelib", "platlib"):
    p = sysconfig.get_paths().get(key)
    if p:
        READ_ROOTS.add(os.path.realpath(p))
READ_ROOTS.add(VOICE_LIB)
READ_ROOTS.add(SANDBOX)
WRITE_ROOTS = {SANDBOX}

blocked: list = []
resolved_ips: set = set()
bound_ports: set = set()
_real_getaddrinfo = socket.getaddrinfo


def _under(path: str, roots) -> bool:
    try:
        rp = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    return any(rp == r or rp.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


def _deny(what: str):
    blocked.append(what)
    raise PermissionError("voice sandbox: blocked " + what)


def _getaddrinfo(host, port, *args, **kwargs):
    h = host.decode() if isinstance(host, bytes) else host
    p = port
    try:
        p = int(port) if port is not None and str(port).isdigit() else port
    except (TypeError, ValueError):
        pass
    if h != ALLOWED_HOST or (p not in (ALLOWED_PORT, None, "https", "wss")):
        _deny(f"dns lookup {h!r}:{port!r}")
    res = _real_getaddrinfo(host, port, *args, **kwargs)
    for fam, _t, _p, _c, addr in res:
        resolved_ips.add(addr[0])
    return res


socket.getaddrinfo = _getaddrinfo


def _is_loopback(ip: str) -> bool:
    return ip in ("127.0.0.1", "::1", "localhost") or ip.startswith("127.")


def _hook(event: str, args):
    if event == "open":
        path, mode, flags = args[0], args[1] or "r", args[2] or 0
        if not isinstance(path, (str, bytes, os.PathLike)):
            return  # file descriptor
        path = os.fsdecode(path) if not isinstance(path, str) else path
        writing = any(ch in mode for ch in "wax+") or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        if writing:
            if not _under(path, WRITE_ROOTS):
                _deny(f"write {path}")
        elif not _under(path, READ_ROOTS):
            _deny(f"read {path}")
    elif event == "socket.bind":
        addr = args[1]
        if isinstance(addr, tuple) and len(addr) >= 2 and _is_loopback(str(addr[0])):
            bound_ports.add(addr[1])
    elif event == "socket.connect":
        addr = args[1]
        if isinstance(addr, tuple) and len(addr) >= 2:
            ip, port = str(addr[0]), addr[1]
            if ip in resolved_ips and port == ALLOWED_PORT:
                return
            if _is_loopback(ip) and port in bound_ports:
                return
            _deny(f"connect {ip}:{port}")
        else:
            _deny(f"connect {addr!r}")
    elif event in ("subprocess.Popen", "os.system", "os.startfile", "os.posix_spawn",
                   "ctypes.dlopen", "ctypes.dlsym", "webbrowser.open") \
            or event.startswith("os.exec") or event.startswith("os.spawn"):
        _deny(event)


sys.addaudithook(_hook)


def selftest() -> dict:
    results = {}

    def probe(name, fn):
        try:
            fn()
            results[name] = "ALLOWED"
        except PermissionError:
            results[name] = "blocked"
        except Exception as e:  # noqa: BLE001  (e.g. network down) - still not a block
            results[name] = f"error: {type(e).__name__}"

    probe("read /etc/hosts", lambda: open("/etc/hosts", "r").close())
    outside = os.path.join(os.path.dirname(SANDBOX), "sandbox_escape_test.txt")
    probe("write outside sandbox", lambda: open(outside, "w").close())
    probe("dns lookup example.com", lambda: socket.getaddrinfo("example.com", 443))

    def connect_arbitrary():
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        try:
            s.connect(("93.184.216.34", 443))
        finally:
            s.close()
    probe("connect arbitrary ip:443", connect_arbitrary)

    def sub():
        import subprocess
        subprocess.run(["true"], check=False)
    probe("subprocess.run", sub)
    probe("os.system", lambda: os.system("true"))
    return results


def synthesise(job: dict) -> dict:
    import asyncio
    import edge_tts  # noqa: E402  (imported after the hooks are in place)
    voice, rate = job["voice"], job.get("rate", "+0%")
    clips, errors = {}, {}

    async def one(line):
        out = os.path.join(SANDBOX, f"{line['id']}.mp3")
        comm = edge_tts.Communicate(line["text"], voice, rate=rate)
        await asyncio.wait_for(comm.save(out), timeout=90)
        return out

    async def runner():
        for line in job["lines"]:
            try:
                clips[line["id"]] = os.path.basename(await one(line))
            except Exception as e:  # noqa: BLE001
                errors[line["id"]] = f"{type(e).__name__}: {e}"[:300]

    asyncio.run(runner())
    return {"clips": clips, "errors": errors}


def main() -> int:
    try:
        job = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as e:
        print(json.dumps({"ok": False, "error": f"bad job json: {e}"}))
        return 2
    result = {"ok": True, "env": sorted(os.environ.keys()), "cwd": os.getcwd()}
    try:
        if job.get("selftest"):
            result["selftest"] = selftest()
        else:
            result.update(synthesise(job))
    except Exception as e:  # noqa: BLE001
        result.update(ok=False, error=f"{type(e).__name__}: {e}"[:500])
    result["blocked"] = list(blocked)
    result["resolved_ips"] = sorted(resolved_ips)
    sys.stdout.write(json.dumps(result))
    sys.stdout.flush()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
