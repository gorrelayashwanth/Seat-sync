"""Stand-in for the teammate's registration portal.

    python scripts/simulate_portal.py send            # signed webhooks, one at a time
    python scripts/simulate_portal.py send --delay 0.2 --count 20
    python scripts/simulate_portal.py send --bad      # also send a few invalid / badly signed events
    python scripts/simulate_portal.py serve           # GET /api/registrations for the Sync now button

All data is synthetic (invented names, example.com emails).
"""
import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import _paths  # noqa: F401

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.demo import demo_registrations  # noqa: E402
from app.services.signing import sign  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def post_event(client: httpx.Client, url: str, secret: str, event: dict, bad_signature: bool = False,
               old_timestamp: bool = False) -> httpx.Response:
    body = json.dumps(event, separators=(",", ":")).encode()
    ts = str(int(time.time()) - (3600 if old_timestamp else 0))
    sig = sign(secret, ts, body)
    if bad_signature:
        sig = "0" * 64
    return client.post(url, content=body, headers={"Content-Type": "application/json",
                                                   "X-SeatSync-Timestamp": ts, "X-SeatSync-Signature": sig})


def cmd_send(args) -> None:
    s = get_settings()
    url = args.url.rstrip("/") + "/api/integrations/registrations/webhook"
    regs = demo_registrations()
    if args.shuffle:
        random.Random(1).shuffle(regs)
    regs = regs[args.start:args.start + args.count] if args.count else regs[args.start:]
    counts: dict[str, int] = {}
    with httpx.Client(timeout=10) as client:
        for i, data in enumerate(regs, start=1):
            event = {"event_id": f"evt_{data['registration_id'][3:]}_v{data['version']}",
                     "event_type": "registration.created", "occurred_at": now_iso(), "data": data}
            try:
                r = post_event(client, url, s.portal_webhook_secret, event)
            except httpx.HTTPError as exc:
                print(f"Could not reach SeatSync at {args.url}: {exc.__class__.__name__}")
                sys.exit(1)
            counts[str(r.status_code)] = counts.get(str(r.status_code), 0) + 1
            print(f"[{i:3d}/{len(regs)}] {data['registration_id']} {data['roll_number']:6s} {data['course_code']:9s}"
                  f" -> {r.status_code} {r.json().get('status', '')}")
            if args.bad and i in (5, 12):
                bad = dict(event, event_id=f"evt_bad_{i}", data={**data, "exam_session": "XX", "email": "not-an-email"})
                r = post_event(client, url, s.portal_webhook_secret, bad)
                print(f"      invalid event -> {r.status_code}")
                r = post_event(client, url, s.portal_webhook_secret, event)
                print(f"      repeated event_id -> {r.status_code} {r.json().get('status', '')}")
                r = post_event(client, url, s.portal_webhook_secret, event, bad_signature=True)
                print(f"      bad signature -> {r.status_code}")
            time.sleep(args.delay)
    print("Done:", ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))


def cmd_serve(args) -> None:
    s = get_settings()
    regs = demo_registrations()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != "/api/registrations":
                self.send_error(404)
                return
            if self.headers.get("Authorization") != f"Bearer {s.portal_api_key}":
                self.send_response(401)
                self.end_headers()
                return
            q = parse_qs(parsed.query)
            start = int(q.get("cursor", ["0"])[0] or 0)
            limit = max(1, min(int(q.get("limit", ["100"])[0]), 100))
            items = regs[start:start + limit]
            nxt = str(start + limit) if start + limit < len(regs) else None
            body = json.dumps({"items": items, "next_cursor": nxt}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *a):
            print("portal:", fmt % a)

    host, port = "127.0.0.1", args.port
    print(f"Mock portal on http://{host}:{port}/api/registrations ({len(regs)} registrations). Ctrl+C to stop.")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("send", help="send signed webhooks one at a time")
    a.add_argument("--url", default="http://127.0.0.1:8000")
    a.add_argument("--delay", type=float, default=0.6, help="seconds between events")
    a.add_argument("--count", type=int, default=0, help="how many to send (0 = all)")
    a.add_argument("--start", type=int, default=0)
    a.add_argument("--shuffle", action="store_true")
    a.add_argument("--bad", action="store_true", help="also send invalid, repeated and badly signed events")
    a.set_defaults(func=cmd_send)
    b = sub.add_parser("serve", help="serve GET /api/registrations for Sync now")
    b.add_argument("--port", type=int, default=8100)
    b.set_defaults(func=cmd_serve)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
