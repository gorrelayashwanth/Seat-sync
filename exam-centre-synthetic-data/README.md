# Exam Centre Synthetic Dataset

Synthetic dataset generated for an exam centre with:
- **15 Rooms** (`R-101` to `R-105` Ground Floor, `R-201` to `R-205` First Floor, `R-301` to `R-305` Second Floor)
- **600 Students** (exact **40 per room**, seats `1`–`40`)
- **30 Faculty Invigilators** (exact **2 per room**: 1 Primary + 1 Assistant)

> **Privacy Note:** All names, emails, phone numbers, and government ID numbers (including masked Aadhaar values formatted as `XXXX-XXXX-NNNN` and `SYN-*` IDs) are purely synthetic dummy values.

## Files

| File | Description |
| --- | --- |
| [students.csv](students.csv) | 600 student rows with all exam, identity, PwD/scribe, location, and room/seat assignment fields |
| [students.json](students.json) | Same 600 student records in JSON format |
| [rooms.csv](rooms.csv) | 15 exam rooms linked to capacity, PwD accessibility, PwD/scribe counts, and assigned invigilators |
| [faculty.csv](faculty.csv) | 30 faculty invigilators assigned 2 per room |
| [exam_centre_summary.json](exam_centre_summary.json) | Aggregate counts and distributions |
| [generate_exam_data.py](generate_exam_data.py) | Reproducible generator script (`SEED = 20261223`) |

## Key Constraints Enforced

- Single session (`Shift 1 - Morning (09:30 AM - 12:30 PM)`) so all 600 students fill the 15 × 40 centre capacity simultaneously.
- All **42 PwD candidates** (including **28 requiring a scribe**) are placed in PwD-accessible **Ground Floor** rooms (`R-101`–`R-105`), assigned to front seats for ease of access and invigilation.
- Non-PwD students always have `requires_scribe = No`, `scribe_needs = N/A`, and `extra_time_minutes = 0`.
- `hall_ticket_number`, `roll_number`, `application_id`, and `gov_id_number` are unique across all 600 students.

## Re-running

```bash
python3 generate_exam_data.py
```
