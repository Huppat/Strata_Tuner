#!/usr/bin/env python3
"""Stop only this installation's tuner before ``start.sh`` starts a new one.

The helper is not the Strata model server.  A process is signalled only when its
command line names this folder's tuner/anlassen/reconnect script and the requested
port.  The HTTP identity is used as an additional hint, never as permission to
kill an unknown process.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SCRIPTS = {"tuner.py", "anlassen.sh", "reconnect.sh"}


def process_info(pid: int) -> dict[str, Any] | None:
    """Read a Linux process without trusting a PID file alone."""
    proc = Path("/proc") / str(pid)
    try:
        raw = (proc / "cmdline").read_bytes()
        args = [os.fsdecode(part) for part in raw.split(b"\0") if part]
        cwd = (proc / "cwd").resolve()
        stat = (proc / "stat").read_text(encoding="utf-8")
        # The command name can contain spaces or parentheses; fields after the
        # last ')' have stable positions.  Field 22 is the process start time.
        fields = stat.rsplit(")", 1)[1].split()
        return {
            "pid": pid,
            "args": args,
            "cwd": cwd,
            "state": fields[0],
            "start": fields[19],
        }
    except (OSError, IndexError, ValueError):
        return None


def _script_path(argument: str, cwd: Path) -> Path:
    path = Path(argument)
    if not path.is_absolute():
        path = cwd / path
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path


def _port(args: list[str]) -> int | None:
    value: str | None = None
    for index, argument in enumerate(args):
        if argument == "--port" and index + 1 < len(args):
            value = args[index + 1]
        elif argument.startswith("--port="):
            value = argument.split("=", 1)[1]
    if value is None:
        return 8790
    try:
        return int(value)
    except ValueError:
        return None


def process_matches(info: dict[str, Any], root: Path, port: int) -> bool:
    """Whether *info* is this folder's helper on exactly *port*."""
    args = info.get("args") or []
    if not args or info.get("state") == "Z":
        return False
    executable = Path(str(args[0])).name
    if not (executable.startswith("python") or executable in {"sh", "bash", "dash"}):
        return False
    cwd = Path(info.get("cwd") or root)
    scripts = {root / name for name in SCRIPTS}
    # The first non-option argument is the script for the usual python/sh
    # invocations.  Do not accept a later --config argument merely because its
    # filename happens to be tuner.py.
    script_arguments = [str(argument) for argument in args[1:]
                        if not str(argument).startswith("-")]
    if not script_arguments or _script_path(script_arguments[0], cwd) not in scripts:
        return False
    return _port([str(argument) for argument in args]) == port


def same_process(info: dict[str, Any], root: Path, port: int) -> bool:
    """Recheck PID, start time and command before every signal."""
    current = process_info(int(info["pid"]))
    return bool(current and current.get("start") == info.get("start")
                and process_matches(current, root, port))


def matching_processes(root: Path, port: int, hints: list[int]) -> list[dict[str, Any]]:
    """Find verified helpers, including one that has not opened its port yet."""
    found: dict[int, dict[str, Any]] = {}
    candidates = list(hints)
    proc_root = Path("/proc")
    if proc_root.is_dir():
        try:
            candidates.extend(int(entry.name) for entry in proc_root.iterdir()
                              if entry.name.isdigit())
        except OSError:
            pass
    for pid in candidates:
        if pid <= 1 or pid in found:
            continue
        info = process_info(pid)
        if info and process_matches(info, root, port):
            found[pid] = info
    return [found[pid] for pid in sorted(found)]


def http_json(url: str, path: str) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(url + path, timeout=0.7) as response:
            if response.status != 200:
                return None
            data = json.loads(response.read().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def identify(url: str) -> tuple[bool, bool | None, int | None]:
    """Return (is_tuner, is_lan, pid_hint), including old helper versions."""
    info = http_json(url, "/api/helper")
    if info and info.get("service") == "strata-tuner":
        pid = info.get("pid")
        return True, bool(info.get("lan")), pid if isinstance(pid, int) and pid > 1 else None
    # The previous helper has no /api/helper.  Its existing read-only routes
    # identify it, but process_matches still has to approve any signal.
    normal = http_json(url, "/api/update")
    if normal and ({"laufend", "protokoll", "meldung"} & set(normal)):
        return True, False, None
    lan = http_json(url, "/api/lan/state")
    if lan and lan.get("lan_modus") is True:
        return True, True, None
    return False, None, None


def port_free(port: int) -> bool:
    """Check the actual bind address, not just an HTTP response."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _recorded_pid(pidfile: Path) -> int | None:
    try:
        value = int(pidfile.read_text(encoding="utf-8").strip())
        return value if value > 1 else None
    except (OSError, ValueError):
        return None


def _terminate(info: dict[str, Any], root: Path, port: int) -> bool:
    pid = int(info["pid"])
    if not same_process(info, root, port):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError as exc:
        print(f"Der Tuner-Prozess {pid} konnte nicht beendet werden: {exc}", file=sys.stderr)
        return False
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not same_process(info, root, port):
            return True
        time.sleep(0.1)
    # A helper that ignores SIGTERM is still this verified process.  SIGKILL is
    # limited to that PID; no Strata worker or engine is signalled here.
    if same_process(info, root, port):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return True
        except OSError as exc:
            print(f"Der Tuner-Prozess {pid} konnte nicht erzwungen beendet werden: {exc}", file=sys.stderr)
            return False
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not same_process(info, root, port):
            return True
        time.sleep(0.1)
    print(f"Der Tuner-Prozess {pid} antwortet nicht auf das Beenden.", file=sys.stderr)
    return False


def stop_existing(url: str, pidfile: Path, root: Path, port: int, wanted_lan: bool) -> int:
    """Stop verified old helpers; return nonzero for a foreign/occupied port."""
    root = root.resolve()
    identified, actual_lan, http_pid = identify(url)
    if identified and actual_lan is not None and actual_lan != wanted_lan:
        mode = "LAN" if actual_lan else "lokal"
        print(f"Auf Port {port} läuft der Tuner bereits im {mode}-Modus. "
              "Für einen Moduswechsel zuerst den alten Helfer manuell beenden.", file=sys.stderr)
        return 1
    hints = [pid for pid in (http_pid, _recorded_pid(pidfile)) if pid is not None]
    processes = matching_processes(root, port, hints)
    for info in processes:
        args = [str(argument) for argument in info.get("args") or []]
        if ("--lan" in args) != wanted_lan:
            print(f"Der Tuner-Prozess {info['pid']} auf Port {port} hat einen anderen Modus. "
                  "Er wurde nicht beendet.", file=sys.stderr)
            return 1
    if processes:
        print(f"Der bisherige Tuner auf Port {port} wird beendet und danach neu gestartet.")
        for info in processes:
            if not _terminate(info, root, port):
                return 1
        # A shell wrapper can have a child which appeared after the first scan.
        # Recheck only processes that still match this exact installation.
        remaining = matching_processes(root, port, [int(info["pid"]) for info in processes])
        for info in remaining:
            if not _terminate(info, root, port):
                return 1
    if not port_free(port):
        if processes or identified:
            print(f"Port {port} ist nach dem Beenden des Tuners noch belegt; nichts wurde weiter gestoppt.",
                  file=sys.stderr)
        else:
            print(f"Auf Port {port} läuft ein fremder Server. Er bleibt unverändert; "
                  "bitte einen freien Port verwenden.", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--pidfile", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--lan", action="store_true")
    args = parser.parse_args()
    return stop_existing(args.url, args.pidfile, args.root, args.port, args.lan)


if __name__ == "__main__":
    sys.exit(main())
