#!/usr/bin/env python3
"""Find Strata servers in the local LAN without asking for an IP address.

The search is deliberately small and explicit: it uses the neighbour table and,
for small local /24-or-smaller networks, a bounded set of HTTP health checks.
No nmap installation and no root rights are needed.  Only a Strata /health
answer is accepted; an open port alone is not enough.
"""
from __future__ import annotations

import concurrent.futures
import http.client
import ipaddress
import json
import re
import subprocess
import urllib.error
import urllib.request

STRATA_PORT = 8080
TUNER_PORT = 8790
MAX_CANDIDATES = 254
_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
# A LAN address must never go through a HTTP proxy from the environment.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _json_get(host: str, port: int, path: str, timeout: float) -> dict | None:
    """Read one JSON response, or return None for an unreachable/foreign service."""
    try:
        ipaddress.ip_address(host)
        port = int(port)
    except (TypeError, ValueError):
        return None
    request = urllib.request.Request(
        f"http://{host}:{port}{path}", headers={"Accept": "application/json"})
    try:
        with _DIRECT.open(request, timeout=timeout) as response:
            if getattr(response, "status", 200) != 200:
                return None
            data = json.loads(response.read().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException):
        return None


def strata_health(host: str, port: int = STRATA_PORT, timeout: float = 0.35) -> dict | None:
    """Return Strata's health data only when this is really a Strata server."""
    data = _json_get(host, port, "/health", timeout)
    if not data:
        return None
    # Current Strata names itself explicitly.  The second form keeps older
    # versions usable without accepting an arbitrary HTTP service.
    if data.get("service") != "strata" and not (
            data.get("status") == "ok" and ("model" in data or "loaded" in data)):
        return None
    return {
        "host": host,
        "port": int(port),
        "name": str(data.get("model") or host),
        "model": str(data.get("model") or ""),
        "family": str(data.get("family") or ""),
        "loaded": bool(data.get("loaded")),
    }


def tuner_reachable(host: str, timeout: float = 0.35) -> bool:
    """The click target must be a LAN-mode tuner, not just any HTTP server.

    Use the small ping route here.  The full state route also reads the config
    overview and can take much longer than a discovery timeout.
    """
    data = _json_get(host, TUNER_PORT, "/api/lan/ping", timeout)
    return bool(data and data.get("lan_modus") is True)


def _run(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=2, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout


def local_interfaces() -> list[tuple[str, int | None]]:
    """Return local IPv4 addresses and, when available, their prefix lengths."""
    found: list[tuple[str, int | None]] = []
    output = _run(["ip", "-4", "-o", "addr", "show", "scope", "global"])
    for line in output.splitlines():
        match = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)(?:/(\d+))?", line)
        if match:
            found.append((match.group(1), int(match.group(2)) if match.group(2) else None))
    if not found:
        for address in _run(["hostname", "-I"]).split():
            if _IPV4.fullmatch(address):
                found.append((address, None))
    # Keep the order stable and remove duplicates.
    return list(dict.fromkeys(found))


def local_ipv4() -> list[str]:
    """Addresses for the URLs printed by the LAN-mode helper."""
    return [address for address, _prefix in local_interfaces()
            if not ipaddress.ip_address(address).is_loopback]


def arp_addresses() -> list[str]:
    """Known neighbours are useful candidates, but are not treated as Strata."""
    found: set[str] = set()
    for command in (["ip", "neigh", "show"], ["arp", "-an"]):
        for value in _IPV4.findall(_run(command)):
            try:
                address = ipaddress.ip_address(value)
            except ValueError:
                continue
            if not address.is_loopback and not address.is_unspecified:
                found.add(str(address))
    return sorted(found)


def candidate_addresses() -> list[str]:
    """Build a bounded candidate list from neighbours and small local subnets."""
    found = list(arp_addresses())
    local = {address for address, _prefix in local_interfaces()}
    for address, prefix in local_interfaces():
        # A large network is not scanned wholesale.  Its known neighbours are
        # still checked; a typical home /24 is covered completely.
        prefix = 24 if prefix is None else prefix
        if prefix < 24 or prefix > 30:
            continue
        try:
            network = ipaddress.ip_network(f"{address}/{prefix}", strict=False)
        except ValueError:
            continue
        for host in network.hosts():
            if host.is_loopback or host.is_unspecified or str(host) in local:
                continue
            found.append(str(host))
            if len(found) >= MAX_CANDIDATES:
                break
        if len(found) >= MAX_CANDIDATES:
            break
    return list(dict.fromkeys(found))[:MAX_CANDIDATES]


def discover(candidates: list[str] | None = None, timeout: float = 0.25,
             workers: int = 24) -> dict:
    """Check candidates concurrently and return only verified Strata servers.

    ``candidates`` is injectable for tests.  The normal caller uses the local
    neighbour/subnet list.  A server is listed even when its tuner is not
    reachable; the UI then explains why the open button is disabled.
    """
    if candidates is None:
        candidates = candidate_addresses()
    valid: list[str] = []
    for candidate in candidates:
        try:
            address = ipaddress.ip_address(str(candidate))
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified:
            continue
        valid.append(str(address))
    valid = list(dict.fromkeys(valid))[:MAX_CANDIDATES]
    if not valid:
        return {"ok": True, "server": [], "geprueft": 0}

    def one(host: str) -> dict | None:
        try:
            health = strata_health(host, timeout=timeout)
            if not health:
                return None
            reachable = tuner_reachable(host, timeout=timeout)
            return {**health, "tuner_url": f"http://{host}:{TUNER_PORT}/",
                    "tuner_reachable": reachable}
        except Exception:  # a single bad candidate must not abort the search
            return None

    with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, min(workers, len(valid)))) as pool:
        found = [item for item in pool.map(one, valid) if item]
    found.sort(key=lambda item: item["host"])
    return {"ok": True, "server": found, "geprueft": len(valid)}
