#!/usr/bin/env python3
"""Remap app buttons (NETFLIX, Prime Video, ...) on a Samsung Tizen TV remote.

Polls the TV's local REST API; when a remapped app (e.g. Netflix) becomes the
visible app it launches the target app (e.g. Plex), waits until the target is
on screen, then closes the original app.

Configuration (environment variables):
  TV_IP          TV address (required)
  TV_TOKEN       pairing token; if unset, the app pairs once (accept the
                 prompt on the TV), logs the token and keeps running
  REMAP          comma-separated source=target rules (default netflix=plex).
                 Each side is a known app name (see APPS) or a raw app ID,
                 e.g. "netflix=plex,prime=plex" or "prime=<jellyfin app ID>"
  TV_PORT        websocket port (default 8002)
  TV_NAME        name shown on the TV's device list (default NetflixToPlex,
                 kept so existing tokens stay valid)
  POLL_SECONDS   poll interval (default 0.7)
  METRICS_PORT   port for /metrics (Prometheus) and /healthz (default 9090,
                 0 disables)
  LOG_LEVEL      DEBUG/INFO/WARNING (default INFO)
"""
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from wsgiref.simple_server import WSGIRequestHandler, make_server

import urllib3
from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    disable_created_metrics,
    make_wsgi_app,
)
from samsungtvws import SamsungTVWS

# The TV uses a self-signed certificate on port 8002.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Known app IDs. An app can have several IDs depending on model/firmware; as a
# remap source every ID is watched, as a target the first one is launched.
# Only IDs confirmed on real TVs are listed: anything else can be given as a
# raw ID in REMAP.
APPS = {
    "netflix": ["3201907018807", "11101200001"],
    "prime": ["3201512006785"],
    "disney": ["3201901017640"],
    "youtube": ["111299001912"],
    "plex": ["3201512006963"],
}
APP_ALIASES = {"primevideo": "prime", "prime-video": "prime", "disneyplus": "disney"}


@dataclass(frozen=True)
class Rule:
    source: str  # display name
    source_ids: tuple
    target: str  # display name
    target_id: str


def resolve(name):
    """Return (display name, [app IDs]) for a known app name or a raw ID."""
    key = APP_ALIASES.get(name.lower(), name.lower())
    if key in APPS:
        return key, APPS[key]
    return name, [name]  # raw app ID, used as-is


def parse_remap(spec):
    rules = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if part.count("=") != 1:
            raise ValueError(f"bad REMAP rule {part!r}, expected source=target")
        src, dst = (s.strip() for s in part.split("="))
        if not src or not dst:
            raise ValueError(f"bad REMAP rule {part!r}, expected source=target")
        source, source_ids = resolve(src)
        target, target_ids = resolve(dst)
        if set(source_ids) & set(target_ids):
            raise ValueError(f"REMAP rule {part!r} maps an app to itself")
        rules.append(Rule(source, tuple(source_ids), target, target_ids[0]))
    if not rules:
        raise ValueError("REMAP has no rules")
    sources = [i for r in rules for i in r.source_ids]
    if len(sources) != len(set(sources)):
        raise ValueError("REMAP remaps the same app more than once")
    return rules


TV_IP = os.environ.get("TV_IP", "")
TV_TOKEN = os.environ.get("TV_TOKEN") or None
TV_PORT = int(os.environ.get("TV_PORT", "8002"))
TV_NAME = os.environ.get("TV_NAME", "NetflixToPlex")
REMAP = os.environ.get("REMAP", "netflix=plex")
POLL_SECONDS = float(os.environ.get("POLL_SECONDS", "0.7"))
METRICS_PORT = int(os.environ.get("METRICS_PORT", "9090"))
# /healthz fails if the poll loop hasn't completed an iteration in this long.
# Worst case for one iteration is a full switch (3 attempts x ~22s).
HEALTH_MAX_AGE_SECONDS = 120

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("samsung_remote_remap")

disable_created_metrics()  # skip the noisy *_created series

REDIRECTS = Counter(
    "samsung_remote_remap_redirects_total",
    "Remapped app openings handled, by rule and outcome",
    ["source", "target", "result"],
)
LAUNCH_ATTEMPTS = Counter(
    "samsung_remote_remap_launch_attempts_total",
    "Target app launch commands sent (more than redirects means retries)",
    ["source", "target"],
)
SWITCH_DURATION = Histogram(
    "samsung_remote_remap_switch_duration_seconds",
    "Time from detecting the source app until the target is on screen",
    ["source", "target"],
    buckets=(1, 2, 3, 5, 8, 12, 20, 30, 45, 60),
)
TV_REACHABLE = Gauge(
    "samsung_remote_remap_tv_reachable",
    "1 if the TV's API answered the last poll, else 0",
)
LAST_POLL = Gauge(
    "samsung_remote_remap_last_poll_timestamp_seconds",
    "Unix time the poll loop last completed an iteration",
)

_last_poll = time.time()


def mark_poll():
    global _last_poll
    _last_poll = time.time()
    LAST_POLL.set(_last_poll)


def init_metrics(rules):
    # Export every rule's series at 0 from the start, so rate() and alerts work
    # before the first button press.
    for rule in rules:
        for result in ("success", "failure"):
            REDIRECTS.labels(rule.source, rule.target, result)
        LAUNCH_ATTEMPTS.labels(rule.source, rule.target)
        SWITCH_DURATION.labels(rule.source, rule.target)


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):  # don't log every scrape / probe
        pass


def serve_metrics(port):
    metrics_app = make_wsgi_app()

    def app(environ, start_response):
        if environ.get("PATH_INFO") == "/healthz":
            age = time.time() - _last_poll
            healthy = age < HEALTH_MAX_AGE_SECONDS
            start_response(
                "200 OK" if healthy else "503 Service Unavailable",
                [("Content-Type", "text/plain")],
            )
            return [f"{'ok' if healthy else 'stale'}: last poll {age:.0f}s ago\n".encode()]
        return metrics_app(environ, start_response)

    server = make_server("", port, app, handler_class=_QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("Serving /metrics and /healthz on :%d", port)


def visible_source(tv, rules):
    # Unknown IDs return a 404 payload (no "visible" key), not an exception.
    # Exceptions mean the TV is unreachable and propagate to the main loop.
    for rule in rules:
        for app_id in rule.source_ids:
            status = tv.rest_app_status(app_id)
            if status and status.get("visible"):
                return rule, app_id
    return None, None


def app_visible(tv, app_id):
    try:
        status = tv.rest_app_status(app_id)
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


def switch(tv, rule, source_id):
    # Launch the target FIRST and confirm it's on screen before closing the
    # source. Closing the source first leaves nothing in front, and the TV
    # falls back to its last HDMI input (e.g. a Chromecast).
    labels = (rule.source, rule.target)
    started = time.monotonic()
    for attempt in range(1, 4):
        reset_ws(tv)  # always use a fresh connection; the old one may be dead
        LAUNCH_ATTEMPTS.labels(*labels).inc()
        try:
            tv.run_app(rule.target_id)
        except Exception as e:
            log.warning("%s launch attempt %d failed: %s", rule.target, attempt, e)
        for _ in range(24):  # wait up to ~12s (a cold app start takes ~9s)
            time.sleep(0.5)
            if app_visible(tv, rule.target_id):
                SWITCH_DURATION.labels(*labels).observe(time.monotonic() - started)
                REDIRECTS.labels(*labels, "success").inc()
                log.info("%s is on screen (attempt %d)", rule.target, attempt)
                try:
                    tv.rest_app_close(source_id)  # tidy up the background source app
                except Exception as e:
                    log.warning("Closing %s failed (harmless): %s", rule.source, e)
                return True
    REDIRECTS.labels(*labels, "failure").inc()
    log.error("%s never became visible after 3 attempts", rule.target)
    return False


def pair(tv):
    log.warning("TV_TOKEN not set: pairing now, accept the prompt on the TV...")
    normal_timeout, tv.timeout = tv.timeout, 60  # time to press Allow
    while True:
        mark_poll()  # pairing is progress, keep /healthz green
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
    try:
        rules = parse_remap(REMAP)
    except ValueError as e:
        log.error("%s", e)
        sys.exit(1)

    init_metrics(rules)
    mark_poll()
    if METRICS_PORT:
        serve_metrics(METRICS_PORT)

    tv = SamsungTVWS(host=TV_IP, port=TV_PORT, token=TV_TOKEN, name=TV_NAME, timeout=10)
    if not TV_TOKEN:
        pair(tv)

    for rule in rules:
        log.info("Remapping %s (%s) -> %s (%s)", rule.source, ",".join(rule.source_ids), rule.target, rule.target_id)
    log.info("Watching %s", TV_IP)
    tv_down = False
    while True:
        try:
            rule, source_id = visible_source(tv, rules)
            TV_REACHABLE.set(1)
            if tv_down:
                log.info("TV reachable again")
                tv_down = False
            if rule:
                log.info("%s opened -> switching to %s", rule.source, rule.target)
                switch(tv, rule, source_id)
                time.sleep(2)
        except Exception as e:
            # TV off / asleep / network blip: just wait and keep trying
            TV_REACHABLE.set(0)
            if not tv_down:
                log.warning("TV not reachable: %s", e)
                tv_down = True
            time.sleep(10)
        mark_poll()
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
