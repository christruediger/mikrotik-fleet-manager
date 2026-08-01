#!/usr/bin/env python3
"""Supervisor für den cloudflared-Sidecar (siehe ARCHITECTURE.md, Abschnitt
"Cloudflare-Tunnel"). Pollt periodisch das Backend nach dem gewünschten
Zustand (an/aus + Token) und startet/stoppt den `cloudflared`-Prozess selbst
— genau wie im bestehenden "Mächtigen Monitoring" per Settings-Toggle in der
Web-UI steuerbar, ganz ohne Docker-Socket-Zugriff für das Backend.

Konfiguration ausschließlich über Umgebungsvariablen (siehe docker-compose.yml):
  BACKEND_URL          z.B. http://backend:8000
  INTERNAL_API_TOKEN   gemeinsamer Token mit dem Backend
  POLL_INTERVAL_SECONDS  Default 15
"""

from __future__ import annotations

import logging
import os
import subprocess
import time

import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("cloudflared-supervisor")

BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8000")
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "")
POLL_INTERVAL_SECONDS = float(os.environ.get("POLL_INTERVAL_SECONDS", "15"))

_headers = {"X-Internal-Token": INTERNAL_API_TOKEN}

current_process: subprocess.Popen | None = None
current_token: str | None = None


def fetch_desired_state() -> dict | None:
    try:
        r = httpx.get(f"{BACKEND_URL}/api/internal/cloudflared/desired-state", headers=_headers, timeout=10)
        r.raise_for_status()
        return r.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Konnte Zielzustand nicht laden: %s", exc)
        return None


def report_status(running: bool, last_error: str = "") -> None:
    try:
        httpx.post(
            f"{BACKEND_URL}/api/internal/cloudflared/status",
            json={"running": running, "last_error": last_error},
            headers=_headers,
            timeout=10,
        )
    except Exception:  # noqa: BLE001
        logger.warning("Konnte Status nicht ans Backend melden", exc_info=True)


def stop_tunnel() -> None:
    global current_process, current_token
    if current_process and current_process.poll() is None:
        logger.info("Stoppe cloudflared-Tunnel...")
        current_process.terminate()
        try:
            current_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            current_process.kill()
    current_process = None
    current_token = None


def start_tunnel(token: str) -> str:
    global current_process, current_token
    stop_tunnel()
    logger.info("Starte cloudflared-Tunnel...")
    current_process = subprocess.Popen(
        ["cloudflared", "tunnel", "--no-autoupdate", "run", "--token", token],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    current_token = token
    return ""


def main() -> None:
    if not INTERNAL_API_TOKEN:
        logger.error("INTERNAL_API_TOKEN ist nicht gesetzt — Supervisor kann sich nicht beim Backend authentifizieren.")

    while True:
        state = fetch_desired_state()
        if state is not None:
            want_enabled = state.get("enabled", False)
            token = state.get("tunnel_token")

            if want_enabled and token:
                if current_process is None or current_process.poll() is not None or current_token != token:
                    error = ""
                    try:
                        start_tunnel(token)
                    except Exception as exc:  # noqa: BLE001
                        error = str(exc)
                        logger.exception("Konnte cloudflared nicht starten")
                    report_status(running=current_process is not None and current_process.poll() is None, last_error=error)
                else:
                    # Läuft bereits mit dem richtigen Token — nur Status melden,
                    # falls der Prozess zwischenzeitlich abgestürzt ist.
                    still_running = current_process.poll() is None
                    if not still_running:
                        report_status(running=False, last_error="cloudflared-Prozess unerwartet beendet")
                    else:
                        report_status(running=True)
            elif not want_enabled and current_process is not None:
                stop_tunnel()
                report_status(running=False)

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
