#!/usr/bin/env python3
"""Redirect the NETFLIX remote button on a Samsung Tizen TV to Plex.

Polls the TV's local REST API; when Netflix becomes the visible app it
launches Plex, waits until Plex is on screen, then closes Netflix.

Configuration (environment variables):
  TV_IP          TV address (required)
  TV_TOKEN       pairing token; if unset, the app pairs once (accept the
                 prompt on the TV), logs the token and keeps running
  TV_PORT        websocket port (default 8002)
  TV_NAME        name shown on the TV's device list (default NetflixToPlex)
  NETFLIX_IDS    comma-separated Netflix app IDs (default covers known IDs)
  PLEX_ID        Plex app ID (default 3201512006963)
  POLL_SECONDS   poll interval (default 0.7)
  LOG_LEVEL      DEBUG/INFO/WARNING (default INFO)
"""
import logging
import os
import sys
import time

import urllib3
from samsungtvws import SamsungTVWS

# The TV uses a self-signed certificate on port 8002.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def env_list(name, default):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


TV_IP = os.environ.get("TV_IP", "")
TV_TOKEN = os.environ.get("TV_TOKEN") or None
TV_PORT = int(os.environ.get("TV_PORT", "8002"))
TV_NAME = os.environ.get("TV_NAME", "NetflixToPlex")
# Netflix uses different IDs depending on model/firmware, so watch all of them.
NETFLIX_IDS = env_list("NETFLIX_IDS", "3201907018807,11101200001")
PLEX_ID = os.environ.get("PLEX_ID", "3201512006963")
POLL_SECONDS = float(os.environ.get("POLL_SECONDS", "0.7"))

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("netflix_to_plex")


def netflix_visible(tv):
    # Unknown IDs return a 404 payload (no "visible" key), not an exception.
    # Exceptions mean the TV is unreachable and propagate to the main loop.
    for app_id in NETFLIX_IDS:
        status = tv.rest_app_status(app_id)
        if status and status.get("visible"):
            return app_id
    return None


def plex_visible(tv):
    try:
        status = tv.rest_app_status(PLEX_ID)
        return bool(status and status.get("visible"))
    except Exception:
        return False


def reset_ws(tv):
    # The websocket dies when the TV restarts/sleeps, and samsungtvws doesn't
    # reconnect on its own (sends fail with "Broken pipe"). Drop it so the
    # next command opens a fresh connection with the token.
    try:
        tv.close()
    except Exception:
        pass
    tv.connection = None


def switch_to_plex(tv, netflix_id):
    # Launch Plex FIRST and confirm it's on screen before closing Netflix.
    # Closing Netflix first leaves nothing in front, and the TV falls back to
    # its last HDMI input (e.g. a Chromecast).
    for attempt in range(1, 4):
        reset_ws(tv)  # always use a fresh connection; the old one may be dead
        try:
            tv.run_app(PLEX_ID)
        except Exception as e:
            log.warning("Plex launch attempt %d failed: %s", attempt, e)
        for _ in range(24):  # wait up to ~12s (cold Plex start takes ~9s)
            time.sleep(0.5)
            if plex_visible(tv):
                log.info("Plex is on screen (attempt %d)", attempt)
                try:
                    tv.rest_app_close(netflix_id)  # tidy up the background Netflix
                except Exception as e:
                    log.warning("Closing Netflix failed (harmless): %s", e)
                return True
    log.error("Plex never became visible after 3 attempts")
    return False


def pair(tv):
    log.warning("TV_TOKEN not set: pairing now, accept the prompt on the TV...")
    normal_timeout, tv.timeout = tv.timeout, 60  # time to press Allow
    while True:
        try:
            tv.open()
            log.warning("Paired. Set this as TV_TOKEN to skip pairing next time: %s", tv.token)
            reset_ws(tv)
            tv.timeout = normal_timeout
            return
        except Exception as e:
            log.warning("Pairing failed (%s), retrying in 15s", e)
            time.sleep(15)


def main():
    if not TV_IP:
        log.error("TV_IP is required")
        sys.exit(1)

    tv = SamsungTVWS(host=TV_IP, port=TV_PORT, token=TV_TOKEN, name=TV_NAME, timeout=10)
    if not TV_TOKEN:
        pair(tv)

    log.info("Watching %s for Netflix (ids: %s) -> Plex %s", TV_IP, ",".join(NETFLIX_IDS), PLEX_ID)
    tv_down = False
    while True:
        try:
            app_id = netflix_visible(tv)
            if tv_down:
                log.info("TV reachable again")
                tv_down = False
            if app_id:
                log.info("Netflix opened -> switching to Plex")
                switch_to_plex(tv, app_id)
                time.sleep(2)
        except Exception as e:
            # TV off / asleep / network blip: just wait and keep trying
            if not tv_down:
                log.warning("TV not reachable: %s", e)
                tv_down = True
            time.sleep(10)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
