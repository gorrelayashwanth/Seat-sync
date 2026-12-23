"""Full demo rehearsal against a running backend. Prints measured numbers only.

Run on a fresh demo:  python scripts/reset_demo.py  (then start the backend)
                      python scripts/rehearse_demo.py
"""
import argparse
import subprocess
import sys
import time

import _paths  # noqa: F401

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.demo import DEMO_EXAM_DATE, DEMO_SESSION, demo_registrations  # noqa: E402

EXAM = {"exam_date": DEMO_EXAM_DATE, "exam_session": DEMO_SESSION}


def login(base: str, path: str, body: dict) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=120)
    r = c.post(path, json=body)
    r.raise_for_status()
    c.headers["X-CSRF-Token"] = c.cookies.get("seatsync_csrf")
    return c


def check(label: str, ok: bool, detail: str = "") -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}{(': ' + detail) if detail else ''}")
    return ok


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://127.0.0.1:8000")
    args = p.parse_args()
    s = get_settings()
    results = []
    ex = login(args.url, "/api/auth/staff/login", {"email": s.examcell_email, "password": s.examcell_password})
    ct = login(args.url, "/api/auth/staff/login", {"email": s.controller_email, "password": s.controller_password})

    print("1. Registrations from the portal simulator (signed webhooks)")
    subprocess.run([sys.executable, str(_paths.ROOT / "scripts" / "simulate_portal.py"), "send", "--delay", "0",
                    "--url", args.url], check=True, capture_output=True)
    st = ex.get("/api/integrations/status").json()
    results.append(check("150 confirmed registrations", st["confirmed_registrations"] == 150,
                         str(st["confirmed_registrations"])))

    print("2. Plan: spread evenly")
    t = time.perf_counter()
    g = ex.post("/api/plans/generate", json={**EXAM, "mode": "spread"}).json()
    results.append(check("plan generated", g.get("ok", False), f"{time.perf_counter() - t:.2f} s wall time"))
    results.append(check("verifier violations = 0", g.get("violations") == 0, str(g.get("violations"))))
    print("     students per room:", g.get("stats", {}).get("per_room"))
    pid = g["plan_id"]
    results.append(check("exam cell cannot approve", ex.post(f"/api/plans/{pid}/approve", json={}).status_code == 403))
    ex.post(f"/api/plans/{pid}/submit").raise_for_status()
    ct.post(f"/api/plans/{pid}/approve", json={"comment": "rehearsal"}).raise_for_status()

    before = {a["roll_number"]: (a["room"], a["row"], a["col"]) for a in ex.get(f"/api/plans/{pid}").json()["assignments"]}
    in_204 = sorted(r for r, seat in before.items() if seat[0] == "204")
    roll = in_204[0]
    dob = next(r["date_of_birth"] for r in demo_registrations() if r["roll_number"] == roll)
    student = login(args.url, "/api/auth/student/login", {"roll_number": roll, "date_of_birth": dob})
    seat = student.get("/api/student/me").json()["exams"][0]["seat"]
    results.append(check(f"student {roll} sees own published seat", seat is not None and seat["room"] == "204", str(seat)))
    results.append(check("student gets 403 on a staff API", student.get("/api/dashboard").status_code == 403))

    print("3. Re-plan: \"Room 204 has no power\"")
    run = ex.post("/api/agent/runs", json={"text": "Room 204 has no power", **EXAM}).json()
    print(f"     understood ({'offline mode' if run['offline'] else 'Claude'}): {run['change'].get('summary')}")
    run = ex.post(f"/api/agent/runs/{run['id']}/confirm").json()
    for _ in range(240):
        run = ex.get(f"/api/agent/runs/{run['id']}").json()
        if run["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    for step in run["steps"]:
        print(f"     - {step['step']}: {step['message']}")
    results.append(check("agent run finished", run["status"] == "done", run["status"]))
    new = ex.get(f"/api/plans/{run['plan_id']}").json()
    after = {a["roll_number"]: (a["room"], a["row"], a["col"]) for a in new["assignments"]}
    measured = sum(1 for r in before if before[r] != after.get(r))
    reported = new["plan"]["stats"]["moved"]
    results.append(check("nobody left in Room 204", not any(v[0] == "204" for v in after.values())))
    results.append(check("reported moved = measured moved", reported == measured, f"{reported} reported, {measured} measured"))
    results.append(check("violations after re-plan = 0", new["plan"]["violation_count"] == 0,
                         str(new["plan"]["violation_count"])))
    ct.post(f"/api/plans/{run['plan_id']}/approve", json={"comment": "power cut"}).raise_for_status()
    me = student.get("/api/student/me").json()["exams"][0]
    results.append(check(f"{roll} sees 'Your seat has changed'", me["changed"], str(me["seat"])))

    print(f"\n{sum(results)}/{len(results)} checks passed.")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
