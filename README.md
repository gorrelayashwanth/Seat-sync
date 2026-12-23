# SeatSync

SeatSync is an exam seating agent built as a hackathon prototype. The exam registration portal sends registrations to it live. Exam cell staff enter rooms. SeatSync builds a valid seating plan, a controller approves it, and each student sees only their own seat. When something changes, for example "Room 204 has no power", the agent repairs the plan while moving as few students as possible.

**AI understands. Solver assigns. Code verifies. A human approves.** The language model never assigns seats.

Everything runs on one Windows laptop with two terminal commands. There is no Docker, Redis, vector database or cloud service.

---

## Quick start (Windows)

You need Python 3.11 or newer, and Node.js 20 or newer.

### One-time setup

```powershell
# Backend
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # then edit the passwords and secrets in .env
.venv\Scripts\python ..\scripts\reset_demo.py

# Frontend
cd ..\frontend
npm install
```

### Run (two terminals)

```powershell
# Terminal 1: API on http://127.0.0.1:8000
cd backend
.venv\Scripts\python -m uvicorn app.main:app --port 8000

# Terminal 2: web app on http://localhost:5173
cd frontend
npm run dev
```

Open http://localhost:5173.

### Logins

| Role | Login | Password |
|---|---|---|
| Exam cell | `examcell@example.com` | `EXAMCELL_PASSWORD` in `backend/.env` |
| Controller | `controller@example.com` | `CONTROLLER_PASSWORD` in `backend/.env` |
| Student | Roll number, such as `CS001`, and date of birth | Dates are in `sample_data/registrations_150.csv` |

There is no public sign-up for staff. The reset script creates the two staff accounts from `.env`.

### Reset the demo

```powershell
backend\.venv\Scripts\python scripts\reset_demo.py                  # rooms 201 to 205, no registrations
backend\.venv\Scripts\python scripts\reset_demo.py --registrations  # also load the 150 demo registrations
```

### Use the exam-centre dataset (600 students, 15 rooms)

The repo's `exam-centre-synthetic-data/` folder can replace the 150-student demo. With the backend running:

```powershell
backend\.venv\Scripts\python scripts\load_exam_centre_data.py --check-original
```

The script resets the database and loads rooms R-101 to R-305. R-101 to R-105 are on the ground floor, and every room has 40 seats. It then sends the 600 students through the signed webhook, so they appear on Live transfer. Add `--direct` to write straight to the database without a running server.

The dataset has no email, date of birth or exam date, so the script fills them in:

- **Email:** `<roll>@example.com`.
- **Date of birth:** a fixed synthetic date per roll number. Student logins are written to `sample_data/exam_centre_logins.csv`.
- **Exam date:** `--exam-date`, which defaults to `2027-04-17`. "Shift 1 - Morning" becomes the FN session.

`--check-original` runs the SeatSync verifier on the seating that ships with the dataset and prints its violations.

This dataset fills all 600 seats exactly, so there are no spare seats. Closing a room then gives a "40 seats short" explanation instead of a plan.

---

## Simple usage guide

Log in at the start page. **Staff** tab: email and password. **Student** tab: roll number and date of birth.

| Step | Who | Where | What to press |
|---|---|---|---|
| 1. Get students in | Exam cell | **Live transfer** | **Sync now** pulls from the portal; webhooks arrive on their own and appear live |
| 1b. Or upload a file | Exam cell | **Upload data** | **Download template**, choose the file, **Preview**, then **Import** |
| 2. Check students | Staff | **Students** | Search box; pick the exam session at the top right |
| 3. Rooms | Exam cell | **Rooms** | Set the room count, names and capacity; click a seat to mark it broken; **Save rooms** |
| 4. Rules | Exam cell | **Rules** | Type a rule in plain English, **Understand**, then **Confirm** (or **Edit** / **Discard**) |
| 5. Plan | Exam cell | **Seating plan** | **Generate plan**, check the verifier card, **Send for approval**, **Download room charts (PDF)** |
| 6. Approve | Controller | **Approval** | Pick the plan, look at the changes, **Approve and publish** or **Reject** |
| 7. Students | Student | **My seat** | See the room and seat; **Download hall ticket** |
| 8. Something breaks | Exam cell | **Re-plan** | Type what changed (or press an example), **Understand**, **Confirm and re-plan**; then the controller approves |
| History | Staff | **Change log** | Every change, who made it and why |

### Showing the agent workflow

Open **Re-plan**. At the top, a six-box diagram shows the agent's steps: **Understand**, **You confirm**, **Apply change**, **Re-plan**, **Verify**, **Controller approves**. Type `Room 204 has no power` and press **Understand**. Each box lights up as the backend reports that step live. The agent pauses at box 2 until you press **Confirm and re-plan**. When no valid plan exists, it takes the other branch and explains why instead.

Without an `ANTHROPIC_API_KEY` the agent runs in **Offline mode**. Offline mode understands closed rooms, reopened rooms and broken seats. Add a key in `backend/.env` for free-form sentences.

## Deploying to Cloudflare Pages

The page you open (`https://seatsync-2ny.pages.dev`) is hosted on Cloudflare Pages. Every `/api/...` call goes through a small Pages Function (`frontend/functions/api/[[path]].ts`) to the backend. The backend is Python, OR-Tools and SQLite, so it cannot run on Pages. It runs on the laptop, and a Cloudflare Tunnel connects the two. Because the browser only talks to `pages.dev`, login cookies keep working.

Each time you want the site online:

```powershell
# Terminal 1: backend
cd backend; .venv\Scripts\python -m uvicorn app.main:app --port 8000

# Terminal 2: tunnel. It prints a URL like https://random-words.trycloudflare.com
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:8000

# Terminal 3: tell Pages where the backend is (paste the tunnel URL), then redeploy
cd frontend
npx wrangler pages secret put BACKEND_URL --project-name seatsync
npm run build; npx wrangler pages deploy dist --project-name seatsync --branch main
```

Things to know:

- **The laptop must stay on.** If the backend or the tunnel stops, the site shows "The SeatSync backend is offline".
- **The quick tunnel URL changes every run.** Repeat Terminal 3 each time. For a fixed URL, create a named tunnel in the Cloudflare dashboard.
- **Before sharing the link,** change `SESSION_SECRET` and the staff passwords in `backend/.env`. Five wrong staff passwords lock that account for 5 minutes.
- **Live updates** use streaming. If the tunnel blocks streaming, the page switches by itself to checking every 1.5 seconds.

## Demo script (about 5 minutes)

1. **Reset the demo.** Run `scripts\reset_demo.py`, then start both terminals.
2. **Live transfer.** Log in as exam cell and open **Live transfer**. In a third terminal, run the portal stand-in:
   ```powershell
   backend\.venv\Scripts\python scripts\simulate_portal.py send --bad
   ```
   Each registration travels from "Registration portal" to "SeatSync". Its row shows Received, Validated and Ready, each with the time taken. With `--bad`, the simulator also sends an invalid event, which shows up in **Needs attention**. It also sends a repeated event, which is ignored, and a badly signed event, which gets a 401.
3. **Sync now.** Run `scripts\simulate_portal.py serve` in another terminal, then press **Sync now**. It recovers anything missed while SeatSync was offline.
4. **Rooms.** The bar at the top compares usable seats with registered students. Click a seat to mark it broken, and the count updates as you click.
5. **Seating plan.** Choose **Spread evenly** and press **Generate plan**. The demo puts 30 students in each of the five rooms. The verifier result appears above the maps. Search for a roll number, download the room chart PDFs, then press **Send for approval**.
6. **Approval.** Log in as controller in a private window. Review the plan summary, the verifier result and the changes, then **Approve and publish**.
7. **My seat.** Log in as a student who sits in Room 204, on a phone or a narrow window. The student sees their room, row and seat.
8. **Re-plan.** As exam cell, open **Re-plan** and type `Room 204 has no power`. The agent shows what it understood. Press **Confirm and re-plan** and watch the steps. The page then shows before and after maps with moved students ringed in orange. It also shows the counts of students moved, not moved, and rule violations.
9. **Approve again.** As controller, approve the new version. The Room 204 student now sees **"Your seat has changed"** with the new seat.
10. **Change log.** It shows who did what, when and why.

To check the whole flow from the command line, start from a fresh reset with the backend running:

```powershell
backend\.venv\Scripts\python scripts\rehearse_demo.py
```

It prints measured numbers only, as PASS or FAIL lines.

---

## How it works

```
Registration portal ──webhook / Sync now──▶  Ingest + validation ──▶ SQLite
Excel/CSV upload ─────preview + confirm──▶  (one shared validator)

Rooms + confirmed rules ─▶ CP-SAT solver ─▶ stored plan ─▶ Verifier (independent) ─▶ Controller approval ─▶ My seat
                                  ▲
Staff sentence ─▶ Agent (Claude or offline parser) ─▶ structured change ─▶ staff confirm ─▶ apply ─▶ re-plan
```

| Part | Where | Notes |
|---|---|---|
| API | `backend/app/main.py`, `backend/app/routers/` | FastAPI. Every route declares its allowed roles. |
| Sessions and roles | `backend/app/security.py` | Signed httpOnly SameSite cookie with a 2-hour expiry, double-submit CSRF header, 401 or 403 on the server. |
| Ingest | `backend/app/services/ingest.py`, `validation.py` | The webhook, Sync now and upload all use the same Pydantic validator and tables. |
| Solver | `backend/app/services/solver.py` | OR-Tools CP-SAT with a 20-second limit and a fixed seed. |
| Verifier | `backend/app/services/verifier.py` | Imports nothing from the solver. Re-checks every rule from the stored plan. |
| Planner | `backend/app/services/planner.py` | Generates plans, re-plans in three stages, and explains failures in plain English. |
| Agent | `backend/app/agent/` | A LangGraph graph with the Anthropic SDK and a rule-based offline parser. |
| Frontend | `frontend/src/` | React, Vite, TypeScript and Tailwind. Live updates use Server-Sent Events. |

### Seating rules

These hard rules are always on:

- Every confirmed registration gets exactly one seat, and no seat holds two students.
- No broken seat, closed room or extra student beyond capacity is ever used.
- Two students of the same course never sit directly left and right, or front and back, in the same room.
- Students who need an accessible seat get a ground-floor room.

Goals come in order: use fewer rooms, then keep roll numbers of the same course together. **Spread evenly** balances the rooms instead, for the demo.

A roll number with two exams in the same session is reported as a clash and is not planned.

**Confirmed rules** come from the Rules page. They are: a course avoids rooms, a course uses only certain rooms, a row stays empty, no diagonal neighbours, at most N students per room, and two courses never sit side by side.

**Solver design.** Students of the same course are interchangeable. CP-SAT therefore decides which (course, accessible) group sits in each seat, and the planner fills in students by roll number. An exact lower bound, seats minus maximum matching per room, tells the solver how many rooms each course needs at least. That keeps the 150-student demo at about one second.

**Re-planning.**

1. Keep every unaffected student fixed and place only the affected ones.
2. If that is impossible, allow others to move and minimise the number moved.
3. If that is impossible too, explain why and suggest fixes.

A plan is never forced by breaking a rule. A plan with any verifier violation cannot be sent for approval, approved or published. Every plan is saved as a new version.

### Agent and privacy

- Graph steps: understand, staff confirm, apply, re-plan, verify, retry or explain, then send for approval. Students are notified when the controller approves.
- Supported changes: close a room, reopen a room, mark seats broken, add a room, add a late registration, cancel a registration, add a rule.
- Claude returns structured output, which is validated with Pydantic and then checked against real data. An unknown room or an unclear sentence becomes a question, never a guess.
- **Only the typed sentence, room names and course codes are sent.** Roll numbers, emails and known student names are replaced with `STUDENT_n` placeholders before any API call. Text from the portal and from uploaded files is stored as data and never sent to the model.
- With no `ANTHROPIC_API_KEY`, or no internet, a rule-based parser handles room closed, room reopened and seat broken. The UI shows **Offline mode**.
- The default model is `claude-sonnet-5-5`. Set `ANTHROPIC_MODEL` in `.env` to change it.

---

## Portal integration contract

The contract is shared with the registration-portal team. Do not change it without telling them.

**Webhook:** `POST /api/integrations/registrations/webhook`

| Header | Value |
|---|---|
| `X-SeatSync-Timestamp` | Unix time in seconds |
| `X-SeatSync-Signature` | Hex HMAC-SHA256 of `timestamp + "." + raw body`, keyed with `PORTAL_WEBHOOK_SECRET` |

```json
{
  "event_id": "evt_000123",
  "event_type": "registration.created",
  "occurred_at": "2026-12-23T10:15:00Z",
  "data": {
    "registration_id": "REG000123", "version": 1, "roll_number": "CS001",
    "full_name": "Sample Student", "email": "cs001@example.com", "date_of_birth": "2006-01-01",
    "branch": "CSE", "course_code": "NOC-CS01", "course_name": "Programming in Java",
    "exam_date": "2027-04-17", "exam_session": "FN", "needs_accessible_seat": false, "status": "confirmed"
  }
}
```

| Case | Response |
|---|---|
| Accepted | 202 |
| Repeated `event_id`, or a `version` that is not newer | 200, ignored |
| Invalid fields | 422 with field errors. The event is kept in **Needs attention**. |
| Bad signature, or a timestamp more than 5 minutes old | 401 |

**Sync now:** `GET {PORTAL_BASE_URL}/api/registrations?cursor=<cursor>&limit=100` with `Authorization: Bearer <PORTAL_API_KEY>`. The response is `{"items": [...], "next_cursor": "..." | null}`.

**Upload (backup):** download the template from Live transfer, or use `sample_data/registrations_template.xlsx`. The page shows a preview with errors and duplicates, and nothing is imported until staff confirm. `sample_data/registrations_with_mistakes.csv` shows the error handling.

---

## Permissions

The server checks every route. Hiding a menu item is only a convenience.

| Action | Student | Exam cell | Controller |
|---|---|---|---|
| Own seat and hall ticket | Yes | No | No |
| Dashboard, live feed, student list, plans | No | Yes | Read only |
| Rooms, uploads, Sync now, rules, generate, re-plan | No | Yes | No |
| Approve or reject | No | No | Yes |
| Emergency publish | No | Yes, reason required | Yes |
| Change log | No | Yes | Yes |

- Student endpoints take the student's identity from the session only, never from the URL or the request body.
- Student login uses roll number and date of birth, and locks for 5 minutes after 5 failed tries. **This is for the demo only. A real version should use an OTP or the college single sign-on.**
- Emergency publish is allowed on any day while `DEMO_ALLOW_EMERGENCY_ANY_DAY=true`. Set it to `false` to allow it on the exam day only.
- Notices appear inside the app only. No real email or SMS is sent.

---

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest -q
```

The suite proves the "done means" list from the brief:

- A student gets 403 on every staff route, found from the OpenAPI schema, and cannot see another student's seat.
- Exam cell staff cannot approve, and a request without the CSRF header is rejected.
- A bad signature or an old timestamp gets a 401, and a repeated event does not create a duplicate.
- The 150-student demo plan has 0 violations, checked by the verifier.
- The verifier catches plans broken on purpose: a double-booked seat, same-course neighbours, a missing student, a broken seat, and an accessible student upstairs.
- Closing Room 204 re-seats everyone, and the reported number moved equals the number measured.
- A seat shortage gives a clear explanation and stores no plan.
- A student sees no seat before approval, and sees the change notice after a re-plan is approved.
- The Claude request path is tested through the real SDK with a mocked transport. The tests check that no roll numbers, names or emails are sent, and that a network failure falls back to offline mode.

Frontend checks: `cd frontend && npm run build` type-checks and builds the app.

---

## Configuration (`backend/.env`)

| Variable | Purpose |
|---|---|
| `SESSION_SECRET` | Signs session cookies. Use a long random string. |
| `EXAMCELL_EMAIL`, `EXAMCELL_PASSWORD`, `CONTROLLER_EMAIL`, `CONTROLLER_PASSWORD` | The demo staff accounts. |
| `PORTAL_WEBHOOK_SECRET`, `PORTAL_BASE_URL`, `PORTAL_API_KEY` | The portal integration settings. |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_FALLBACKS` | The agent settings. Leave the key empty for Offline mode. |
| `SOLVER_TIME_LIMIT_SECONDS`, `SOLVER_SEED` | Solver limits. |
| `DEMO_ALLOW_EMERGENCY_ANY_DAY` | Demo switch for emergency publish. |

`.env` is listed in `.gitignore` and must never be committed.

## Data

All demo data is synthetic: invented names and `example.com` emails only. The footer of every page shows a **Demo data** label. The separate `exam-centre-synthetic-data/` folder is an earlier dataset and is not used by SeatSync.

## Known limits

- The agent's paused runs are held in memory. After a backend restart, start the change again.
- SQLite with one process suits one laptop. It is not built for a multi-server deployment.
