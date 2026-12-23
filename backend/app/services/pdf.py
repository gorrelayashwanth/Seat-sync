"""Room chart and hall ticket PDFs (ReportLab)."""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

DARK = colors.HexColor("#0B4A32")
GREEN = colors.HexColor("#16834E")
ORANGE = colors.HexColor("#E2641A")


def room_charts(plan, rooms: list, assignments: list, title: str) -> bytes:
    buf = io.BytesIO()
    page = landscape(A4)
    c = canvas.Canvas(buf, pagesize=page)
    w, h = page
    by_room = {}
    for a in assignments:
        by_room.setdefault(a.room_name, {})[(a.row, a.col)] = a
    for room in rooms:
        seats = by_room.get(room.name, {})
        if not seats and room.closed:
            continue
        c.setFillColor(DARK)
        c.setFont("Helvetica-Bold", 20)
        c.drawString(15 * mm, h - 18 * mm, f"Room {room.name}  ·  {plan.exam_date} {plan.exam_session}")
        c.setFont("Helvetica", 11)
        c.setFillColor(colors.black)
        status = "PUBLISHED" if plan.status == "published" else f"{plan.status.upper().replace('_', ' ')} (not final)"
        c.drawString(15 * mm, h - 25 * mm, f"{title}  ·  Plan v{plan.version}  ·  {status}  ·  "
                                           f"{len(seats)} students  ·  Front of room is at the top")
        top, left = h - 35 * mm, 15 * mm
        cw = min(32 * mm, (w - 30 * mm) / max(1, room.cols))
        ch = min(22 * mm, (h - 55 * mm) / max(1, room.rows))
        c.setFillColor(DARK)
        c.rect(left, top + 2 * mm, cw * room.cols, 4 * mm, fill=1, stroke=0)
        broken = {tuple(map(int, b)) for b in (room.broken_seats or [])}
        index = 0
        for r in range(1, room.rows + 1):
            for col in range(1, room.cols + 1):
                index += 1
                x = left + (col - 1) * cw
                y = top - r * ch
                exists = index <= room.capacity
                a = seats.get((r, col))
                c.setStrokeColor(colors.grey)
                if not exists:
                    continue
                if (r, col) in broken:
                    c.setFillColor(colors.HexColor("#FDE7DA"))
                elif a is not None:
                    c.setFillColor(colors.white)
                else:
                    c.setFillColor(colors.HexColor("#F3F4F6"))
                c.rect(x + 1, y + 1, cw - 2, ch - 2, fill=1, stroke=1)
                c.setFillColor(colors.black)
                c.setFont("Helvetica", 7)
                c.drawString(x + 3, y + ch - 9, f"R{r} S{col}")
                if (r, col) in broken:
                    c.setFillColor(ORANGE)
                    c.setFont("Helvetica-Bold", 9)
                    c.drawString(x + 3, y + ch / 2 - 3, "BROKEN")
                elif a is not None:
                    c.setFont("Helvetica-Bold", 11)
                    c.drawString(x + 3, y + ch / 2 - 2, a.roll_number)
                    c.setFont("Helvetica", 8)
                    c.setFillColor(GREEN)
                    c.drawString(x + 3, y + 4, a.course_code + ("  ACCESSIBLE" if a.accessible else ""))
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.grey)
        c.drawString(15 * mm, 8 * mm, "SeatSync · Demo data · Generated from the stored plan")
        c.showPage()
    c.save()
    return buf.getvalue()


def hall_ticket(student, registration, assignment, plan) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColor(DARK)
    c.rect(0, h - 30 * mm, w, 30 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(20 * mm, h - 19 * mm, "Hall Ticket")
    c.setFont("Helvetica", 11)
    c.drawString(20 * mm, h - 25 * mm, "SeatSync · Demo data — not a real hall ticket")
    y = h - 50 * mm
    rows = [
        ("Name", student.full_name), ("Roll number", student.roll_number),
        ("Course", f"{registration.course_code} — {registration.course_name}"),
        ("Exam date", registration.exam_date), ("Session", "Forenoon (FN)" if registration.exam_session == "FN"
                                                else "Afternoon (AN)"),
        ("Room", assignment.room_name), ("Row", str(assignment.row)), ("Seat", str(assignment.col)),
        ("Plan version", f"v{plan.version}"),
    ]
    for label, value in rows:
        c.setFillColor(colors.grey)
        c.setFont("Helvetica", 11)
        c.drawString(20 * mm, y, label)
        c.setFillColor(colors.black)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(65 * mm, y, value)
        y -= 11 * mm
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.grey)
    c.drawString(20 * mm, 15 * mm, "Carry a photo ID. Seats are final only when published by the controller.")
    c.showPage()
    c.save()
    return buf.getvalue()
