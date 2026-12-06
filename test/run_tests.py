#!/usr/bin/env python3
"""The libraries on real Rayforce processes: cfg.rfl by the scripts it is loaded from, pconn.rfl against a server
that is killed and started again."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

RAYFORCE = os.environ.get("RAYFORCE") or shutil.which("rayforce")
LIB = Path(__file__).resolve().parents[1] / "lib"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(script, env=None, cwd=None, timeout=30):
    """Evaluate `script` in a fresh process; the output, with the exit status."""
    env = {**os.environ, "RAYFORCE_HOME": str(LIB), **(env or {})}
    done = subprocess.run([RAYFORCE], input=script + "\n(exit 0)\n", capture_output=True, text=True,
                          env=env, cwd=cwd, timeout=timeout)
    return done.stdout + done.stderr


def spawn(args, script_text=None, cwd=None, env=None):
    if script_text is not None:
        path = Path(cwd) / "service.rfl"
        path.write_text(script_text)
        args = [*args, str(path)]
    return subprocess.Popen([RAYFORCE, *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env={**os.environ, "RAYFORCE_HOME": str(LIB), **(env or {})})


def listening(port, deadline=10):
    stop = time.monotonic() + deadline
    while time.monotonic() < stop:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=.1):
                return
        except OSError:
            time.sleep(.05)
    raise RuntimeError(f"nothing listens on {port}")


def query(port, expr):
    out = run(f'(set h (.ipc.open "127.0.0.1:{port}" 2000))\n(println "R:" (.ipc.send h "{expr}"))')
    lines = [line for line in out.splitlines() if line.startswith("R:")]
    assert lines, out
    return lines[-1][2:].strip()


def wait_for(port, expr, wanted, deadline=15):
    stop = time.monotonic() + deadline
    got = None
    while time.monotonic() < stop:
        got = query(port, expr)
        if got == wanted:
            return
        time.sleep(.1)
    raise AssertionError(f"{expr} is {got}, wanted {wanted}")


def cfg_tests(work):
    good = work / "good.rfl"
    good.write_text("{bars: {root: \"/x\" max_rows: 5} front: {ih_port: 5018}}")

    def cfg(body, **env):
        return run('(load "cfg.rfl")\n' + body, env=env)

    assert "R: {}" in cfg('(println "R:" (cfg_load "CFG_TEST"))', CFG_TEST=""), "unset is empty"
    out = cfg('(set c (cfg_load "CFG_TEST"))\n(println "R:" (key c))', CFG_TEST=str(good))
    assert "R: [bars front]" in out, out
    out = cfg("""(set c (cfg_load "CFG_TEST"))
(println "R:" (cfg_value (cfg_section c 'bars ['root 'max_rows]) 'max_rows 1))""", CFG_TEST=str(good))
    assert "R: 5" in out, out
    out = cfg("""(println "R:" (cfg_value (cfg_section (cfg_load "CFG_TEST") 'refdata ['root]) 'root "dflt"))""",
              CFG_TEST=str(good))
    assert "R: dflt" in out, out
    # Every mistake names the variable and the path, or what the keys are about.
    missing = str(work / "missing.rfl")
    assert "CFG_TEST" in cfg('(cfg_load "CFG_TEST")', CFG_TEST=missing) and missing in cfg('(cfg_load "CFG_TEST")', CFG_TEST=missing)
    (work / "list.rfl").write_text("[1 2 3]")
    out = cfg('(cfg_load "CFG_TEST")', CFG_TEST=str(work / "list.rfl"))
    assert "must be a dictionary" in out and "list.rfl" in out, out
    (work / "junk.rfl").write_text("{bars: ")
    out = cfg('(cfg_load "CFG_TEST")', CFG_TEST=str(work / "junk.rfl"))
    assert "junk.rfl" in out and "CFG_TEST" in out, out
    (work / "evil.rfl").write_text("(println \"RAN\")")
    assert "RAN" not in cfg('(cfg_load "CFG_TEST")', CFG_TEST=str(work / "evil.rfl")).replace('"RAN"', ""), "code is not evaluated"
    out = cfg("""(cfg_check_keys (cfg_load "CFG_TEST") ['bars] "CFG_TEST")""", CFG_TEST=str(good))
    assert "CFG_TEST has unknown keys" in out, out
    out = cfg("""(cfg_section (cfg_load "CFG_TEST") 'bars ['root])""", CFG_TEST=str(good))
    assert "bars has unknown keys" in out, out
    print("PASS cfg: load, check, section and value, and every mistake says what it is about", flush=True)


PCONN = """(load "pconn.rfl")
(set connects 0)
(pconn_start "t" "127.0.0.1:%(server)d" 500 100 400 %(idle)d
  (fn [h] (set connects (+ connects 1)))
  (fn [h] null))
"""


def pconn_tests(work):
    server_port, client_port = free_port(), free_port()
    server = spawn(["-p", f"127.0.0.1:{server_port}"], cwd=work)
    client = None
    try:
        listening(server_port)
        client = spawn(["-p", f"127.0.0.1:{client_port}"], PCONN % dict(server=server_port, idle=0), cwd=work)
        listening(client_port)
        wait_for(client_port, "(as 'STR pconn.state)", "up")
        assert query(client_port, "connects") == "1"
        server.kill()
        server.wait()
        wait_for(client_port, "(as 'STR pconn.state)", "waiting")
        time.sleep(1.5)  # long enough for several refused attempts
        server = spawn(["-p", f"127.0.0.1:{server_port}"], cwd=work)
        listening(server_port)
        wait_for(client_port, "(as 'STR pconn.state)", "up")
        assert int(query(client_port, "connects")) == 2, "the connect callback runs on every connect"
        assert int(query(client_port, "pconn.reconnects")) >= 1
        assert int(query(client_port, "pconn.failures")) >= 1, "the failed attempts are counted"
        query(client_port, "(pconn_stop)")
        wait_for(client_port, "(as 'STR pconn.state)", "stopped")
        print("PASS pconn: connects, notices a dead server, reconnects, stops", flush=True)
    finally:
        for process in (client, server):
            if process:
                process.kill()
                process.wait()

    # A connection that is quiet for longer than the bound is dropped and made again.
    server_port, client_port = free_port(), free_port()
    server = spawn(["-p", f"127.0.0.1:{server_port}"], cwd=work)
    client = None
    try:
        listening(server_port)
        client = spawn(["-p", f"127.0.0.1:{client_port}"], PCONN % dict(server=server_port, idle=300), cwd=work)
        listening(client_port)
        wait_for(client_port, "(as 'STR pconn.state)", "up")
        stop = time.monotonic() + 15
        while int(query(client_port, "pconn.stalls")) == 0 and time.monotonic() < stop:
            time.sleep(.2)
        assert int(query(client_port, "pconn.stalls")) > 0, "the watchdog drops a silent connection"
        wait_for(client_port, "(as 'STR pconn.state)", "up")
        assert int(query(client_port, "pconn.connections")) > 1
        print("PASS pconn: the idle watchdog drops a silent connection and reconnects", flush=True)
    finally:
        for process in (client, server):
            if process:
                process.kill()
                process.wait()


def main():
    if not RAYFORCE:
        raise RuntimeError("Install rayforce or set RAYFORCE to run the tests")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cfg_tests(work)
        pconn_tests(work)


if __name__ == "__main__":
    sys.exit(main())
