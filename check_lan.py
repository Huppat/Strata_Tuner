#!/usr/bin/env python3
"""Check the reduced LAN mode without starting or stopping a model.

The test uses a temporary config and a loopback HTTP server.  All Strata
operations are replaced by recorders, so it is safe to run on a machine with a
running model.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

os.environ["STRATA_TUNER_PRUEFUNG"] = "1"

import lan_discovery
import tuner


DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request(port: int, path: str, method: str = "GET", payload: dict | None = None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
    if data is not None:
        req.add_header("content-type", "application/json")
    try:
        with DIRECT.open(req, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


@contextmanager
def lan_http_server():
    old_mode = tuner.LAN_MODE
    tuner.LAN_MODE = True
    server = ThreadingHTTPServer(("127.0.0.1", 0), tuner.Treatment)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        tuner.LAN_MODE = old_mode


def discovery_checks_only_real_strata() -> list[str]:
    findings: list[str] = []
    with patch.object(lan_discovery, "_json_get", return_value={
            "status": "ok", "model": "test-model", "loaded": True, "service": "strata"}):
        health = lan_discovery.strata_health("192.0.2.10")
        if not health or health["host"] != "192.0.2.10":
            findings.append("a valid Strata /health answer was not accepted")
    with patch.object(lan_discovery, "_json_get", return_value={"status": "ok", "other": True}):
        if lan_discovery.strata_health("192.0.2.10") is not None:
            findings.append("a foreign HTTP service was accepted as Strata")
    with patch.object(lan_discovery, "_json_get", return_value={"lan_modus": True}) as get:
        if not lan_discovery.tuner_reachable("192.0.2.10") or get.call_args.args[2] != "/api/lan/ping":
            findings.append("the tuner discovery does not use the lightweight ping route")
    with patch.object(lan_discovery, "strata_health", return_value={
            "host": "192.0.2.10", "port": 8080, "name": "test-model", "model": "test-model",
            "family": "test", "loaded": True}), \
            patch.object(lan_discovery, "tuner_reachable", return_value=True):
        result = lan_discovery.discover(candidates=["127.0.0.1", "not-an-ip", "192.0.2.10"])
    if result.get("geprueft") != 1 or len(result.get("server") or []) != 1:
        findings.append(f"candidate filtering returned the wrong result: {result}")
    elif result["server"][0].get("tuner_url") != "http://192.0.2.10:8790/":
        findings.append(f"the click target is wrong: {result['server'][0]}")
    return findings


def lan_api_is_read_and_restart_only() -> list[str]:
    findings: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "strata-test.json"
        path.write_text(json.dumps({
            "args": [], "model_name": "test-model", "port": 8080,
            "api_key": "do-not-publish", "env": {"TOKEN": "do-not-publish"},
            "sampling": {"temperature": 0},
        }), encoding="utf-8")
        calls: list[dict] = []

        def record_start(profil=None, config=None, port=None, *, force=False, reporter=None):
            calls.append({"profil": profil, "config": config, "port": port, "force": force})
            return {"ok": True}

        other = Path(folder) / "strata-other.json"
        other.write_text(json.dumps({"args": [], "model_name": "other", "port": 8080}),
                         encoding="utf-8")
        entries = [{"pfad": str(path), "schreibbar": True},
                   {"pfad": str(other), "schreibbar": True}]
        with patch.object(tuner, "_lan_config_entries", return_value=entries), \
                patch.object(tuner, "_profil_for", return_value="test-profile"), \
                patch.object(tuner.strata_io, "config_on_port", return_value=str(path)), \
                patch.object(tuner.strata_io, "new_start", record_start), \
                patch.object(tuner, "options_for", side_effect=AssertionError("options_for called")), \
                patch.object(tuner, "lan_state", return_value={"lan_modus": True, "strata_lokal": False}), \
                patch.object(tuner.lan_discovery, "discover", return_value={
                    "ok": True, "server": [{"host": "192.0.2.10", "name": "test-model"}],
                    "geprueft": 1}):
            with lan_http_server() as port:
                code, body = request(port, "/")
                if code != 200 or "Strata Tuner" not in body:
                    findings.append(f"the LAN page is not served: {code} {body[:100]}")
                code, body = request(port, "/api/lan/ping")
                if code != 200 or json.loads(body).get("lan_modus") is not True:
                    findings.append(f"the lightweight LAN ping is missing: {code} {body}")
                for route in ("/api/beginning", "/api/options", "/api/run", "/api/update"):
                    code, _body = request(port, route)
                    if code != 403:
                        findings.append(f"old GET route {route} was not rejected: {code}")
                code, body = request(port, f"/api/config?pfad={path}")
                payload = json.loads(body)
                if code != 200 or payload.get("config", {}).get("api_key") != "***":
                    findings.append(f"the known config was not read safely: {code} {payload}")
                if payload.get("config", {}).get("env") != "***":
                    findings.append("environment credentials were not redacted")
                code, _body = request(port, f"/api/config?pfad={Path(folder) / 'unknown.json'}")
                if code != 403:
                    findings.append(f"an unknown config path was not rejected: {code}")
                for route in ("/api/apply", "/api/live", "/api/measure", "/api/sweep",
                              "/api/auto", "/api/update", "/api/engine"):
                    code, _body = request(port, route, "POST", {"pfad": str(path)})
                    if code != 403:
                        findings.append(f"old POST route {route} was not rejected: {code}")
                code, _body = request(port, "/api/lan/restart", "POST",
                                      {"aktion": "stop", "pfad": str(path)})
                if code != 403 or calls:
                    findings.append("a stop action was allowed in LAN mode")
                code, body = request(port, "/api/lan/restart", "POST",
                                     {"aktion": "neu_starten", "pfad": str(path)})
                if code != 200 or not calls or calls[0]["config"] != str(path) \
                        or calls[0]["port"] != 8080 or calls[0]["force"] is not True:
                    findings.append(f"the known restart did not use the config: {code} {body} {calls}")
                code, _body = request(port, "/api/lan/restart", "POST",
                                      {"aktion": "neu_starten", "pfad": str(other)})
                if code != 403 or len(calls) != 1:
                    findings.append("a known but non-running config could be started")
                code, body = request(port, "/api/lan/suchen", "POST", {})
                if code != 200 or not json.loads(body).get("server"):
                    findings.append(f"the LAN search route did not answer: {code} {body}")
    return findings


def main() -> int:
    findings = discovery_checks_only_real_strata() + lan_api_is_read_and_restart_only()
    for finding in findings:
        print(f"Fund: {finding}")
    print(f"LAN-Prüfung: {len(findings)} Fundstellen")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
