#!/usr/bin/env python3
"""Generate realistic, internally consistent synthetic data for an exam centre.

Constraints:
- 15 rooms, 40 students per room = 600 students total
- 30 faculty members, 2 invigilators per room (1 Primary + 1 Assistant)
- Ground-floor rooms (R-101 to R-105) are PwD-accessible; all PwD and scribe
  candidates are assigned exclusively to ground-floor rooms.
- Government ID numbers are strictly synthetic / masked dummy values.
"""

from __future__ import annotations

import csv
import json
import os
import random
from collections import Counter

SEED = 20261223
OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))

EXAM_SHIFT = "Shift 1 - Morning (09:30 AM - 12:30 PM)"
EXAM_NAME = "State University Combined Semester Examination - Dec 2026"
EXAM_CENTRE_CODE = "EC-HYD-015"
EXAM_CENTRE_NAME = "Deccan Institute of Technology - Main Exam Block"

ROOMS_CONFIG = [
    ("R-101", "Block A", "Ground Floor", 40, "Yes"),
    ("R-102", "Block A", "Ground Floor", 40, "Yes"),
    ("R-103", "Block A", "Ground Floor", 40, "Yes"),
    ("R-104", "Block A", "Ground Floor", 40, "Yes"),
    ("R-105", "Block A", "Ground Floor", 40, "Yes"),
    ("R-201", "Block A", "First Floor", 40, "No"),
    ("R-202", "Block A", "First Floor", 40, "No"),
    ("R-203", "Block A", "First Floor", 40, "No"),
    ("R-204", "Block A", "First Floor", 40, "No"),
    ("R-205", "Block A", "First Floor", 40, "No"),
    ("R-301", "Block B", "Second Floor", 40, "No"),
    ("R-302", "Block B", "Second Floor", 40, "No"),
    ("R-303", "Block B", "Second Floor", 40, "No"),
    ("R-304", "Block B", "Second Floor", 40, "No"),
    ("R-305", "Block B", "Second Floor", 40, "No"),
]

COLLEGES = [
    ("CLG-101", "Deccan Institute of Technology"),
    ("CLG-102", "Vindhya College of Engineering"),
    ("CLG-103", "Godavari Engineering College"),
    ("CLG-104", "Charminar Institute of Science & Tech"),
    ("CLG-105", "Nagarjuna College of Engineering"),
]

DEPARTMENTS = [
    {
        "department": "Computer Science & Engineering",
        "branch": "CSE",
        "subjects": [
            ("Data Structures & Algorithms", "CS301", "BTECH-CSE-301"),
            ("Database Management Systems", "CS302", "BTECH-CSE-302"),
            ("Operating Systems", "CS303", "BTECH-CSE-303"),
        ],
    },
    {
        "department": "Electronics & Communication",
        "branch": "ECE",
        "subjects": [
            ("Digital Signal Processing", "EC301", "BTECH-ECE-301"),
            ("Analog & Digital Communications", "EC302", "BTECH-ECE-302"),
        ],
    },
    {
        "department": "Electrical & Electronics",
        "branch": "EEE",
        "subjects": [
            ("Power Systems Analysis", "EE301", "BTECH-EEE-301"),
            ("Control Systems Engineering", "EE302", "BTECH-EEE-302"),
        ],
    },
    {
        "department": "Mechanical Engineering",
        "branch": "ME",
        "subjects": [
            ("Thermodynamics & Heat Transfer", "ME301", "BTECH-ME-301"),
            ("Kinematics of Machinery", "ME302", "BTECH-ME-302"),
        ],
    },
    {
        "department": "Civil Engineering",
        "branch": "CE",
        "subjects": [
            ("Structural Analysis", "CE301", "BTECH-CE-301"),
            ("Geotechnical Engineering", "CE302", "BTECH-CE-302"),
        ],
    },
    {
        "department": "Information Technology",
        "branch": "IT",
        "subjects": [
            ("Computer Networks", "IT301", "BTECH-IT-301"),
            ("Web Technologies", "IT302", "BTECH-IT-302"),
        ],
    },
    {
        "department": "AI & Data Science",
        "branch": "AIDS",
        "subjects": [
            ("Machine Learning Fundamentals", "AD301", "BTECH-AIDS-301"),
            ("Probability & Statistics for AI", "AD302", "BTECH-AIDS-302"),
        ],
    },
]

PAPER_CODES = ["SET-A", "SET-B", "SET-C", "SET-D"]

MEDIUM_WEIGHTS = [
    ("English", 0.65),
    ("Hindi", 0.14),
    ("Telugu", 0.13),
    ("Tamil", 0.04),
    ("Kannada", 0.04),
]

LOCATIONS = [
    ("Hyderabad", "Hyderabad", "Telangana", ["500001", "500016", "500028", "500034", "500081"]),
    ("Secunderabad", "Hyderabad", "Telangana", ["500003", "500009", "500015", "500025"]),
    ("Warangal", "Hanumakonda", "Telangana", ["506001", "506002", "506004"]),
    ("Karimnagar", "Karimnagar", "Telangana", ["505001", "505002"]),
    ("Nizamabad", "Nizamabad", "Telangana", ["503001", "503002"]),
    ("Khammam", "Khammam", "Telangana", ["507001", "507002"]),
    ("Nalgonda", "Nalgonda", "Telangana", ["508001", "508002"]),
    ("Mahbubnagar", "Mahbubnagar", "Telangana", ["509001", "509002"]),
    ("Vijayawada", "NTR", "Andhra Pradesh", ["520001", "520008", "520010"]),
    ("Guntur", "Guntur", "Andhra Pradesh", ["522001", "522002", "522006"]),
    ("Visakhapatnam", "Visakhapatnam", "Andhra Pradesh", ["530001", "530016", "530017"]),
    ("Tirupati", "Tirupati", "Andhra Pradesh", ["517501", "517502"]),
    ("Kurnool", "Kurnool", "Andhra Pradesh", ["518001", "518002"]),
    ("Bengaluru", "Bengaluru Urban", "Karnataka", ["560001", "560034", "560078"]),
    ("Chennai", "Chennai", "Tamil Nadu", ["600001", "600020", "600040"]),
    ("Pune", "Pune", "Maharashtra", ["411001", "411014", "411038"]),
    ("Nagpur", "Nagpur", "Maharashtra", ["440001", "440010"]),
]

EXAM_CITIES = [
    "Hyderabad",
    "Warangal",
    "Karimnagar",
    "Vijayawada",
    "Visakhapatnam",
    "Guntur",
    "Tirupati",
    "Bengaluru",
    "Chennai",
    "Pune",
    "Khammam",
    "Nizamabad",
]

MALE_FIRST_NAMES = [
    "Aarav", "Aditya", "Akash", "Anirudh", "Arjun", "Arvind", "Ashwin", "Bharath",
    "Chaitanya", "Darshan", "Deepak", "Dev", "Dinesh", "Gaurav", "Gopal", "Harish",
    "Harshvardhan", "Ishaan", "Karthik", "Kiran", "Krishna", "Mahesh", "Manish",
    "Manoj", "Nikhil", "Nitin", "Pavan", "Pranav", "Prashanth", "Rahul", "Rajesh",
    "Rakesh", "Rohan", "Rohit", "Sai", "Sandeep", "Sanjay", "Santosh", "Sathvik",
    "Shashank", "Shiva", "Siddharth", "Srinivas", "Surya", "Tarun", "Teja",
    "Varun", "Venkat", "Vignesh", "Vijay", "Vikram", "Vishal", "Yash", "Zaheer",
]

FEMALE_FIRST_NAMES = [
    "Aadhya", "Aishwarya", "Akshara", "Ananya", "Anjali", "Aparna", "Archana",
    "Bhavana", "Deepika", "Divya", "Gayathri", "Harika", "Ishita", "Janani",
    "Kavya", "Keerthi", "Lakshmi", "Lavanya", "Madhuri", "Manasa", "Meghana",
    "Mounika", "Nandini", "Navya", "Neha", "Niharika", "Padma", "Pallavi",
    "Pooja", "Pragya", "Priya", "Priyanka", "Rhea", "Roshni", "Sahithi", "Sakshi",
    "Sandhya", "Shalini", "Shruti", "Sindhu", "Sneha", "Soumya", "Sravani",
    "Sreeja", "Swathi", "Tanvi", "Tejaswini", "Vaishnavi", "Varsha", "Vidya",
    "Yamini", "Zoya",
]

NEUTRAL_FIRST_NAMES = [
    "Alex", "Aryan", "Kiran", "Pari", "Rivu", "Sam", "Shashi", "Soni", "Tej",
]

LAST_NAMES = [
    "Reddy", "Rao", "Sharma", "Verma", "Nair", "Iyer", "Patel", "Kulkarni",
    "Deshmukh", "Joshi", "Gupta", "Agarwal", "Singh", "Kumar", "Naidu", "Choudhary",
    "Bhat", "Menon", "Subramanian", "Krishnan", "Mishra", "Tiwari", "Yadav",
    "Goud", "Varma", "Shetty", "Pawar", "Jain", "Chatterjee", "Banerjee",
    "Bose", "Das", "Khan", "Syed", "Shaik", "Pillai", "Prasad", "Murthy",
    "Sastry", "Venkatesh", "Rathod", "Bansal", "Malhotra", "Mehta",
]

# PwD profile distribution (total = 42 out of 600 = 7.0%)
PWD_PROFILES = [
    {
        "category": "Visual Impairment (Blindness)",
        "count": 8,
        "scribe_prob": 1.0,
        "scribe_options": [
            "Certified Scribe (same medium) + Reader + Braille/Audio Paper + Extra Time (60 min)",
            "Certified Scribe (same medium) + Screen Reader System + Extra Time (60 min)",
            "Certified Scribe + Large-Font/Braille Question Booklet + Extra Time (60 min)",
        ],
        "extra_time": 60,
    },
    {
        "category": "Low Vision",
        "count": 8,
        "scribe_prob": 0.65,
        "scribe_options": [
            "Certified Scribe + Large Print Question Paper (18pt+) + Extra Time (60 min)",
            "Scribe + Magnifier Lamp & Desk Lighting + Extra Time (60 min)",
        ],
        "extra_time": 60,
    },
    {
        "category": "Cerebral Palsy / Upper Limb",
        "count": 7,
        "scribe_prob": 1.0,
        "scribe_options": [
            "Certified Scribe (Dictation) + Extra Time (60 min) + Adjustable Desk",
            "Certified Scribe + Ground Floor Accessible Desk + Extra Time (60 min)",
        ],
        "extra_time": 60,
    },
    {
        "category": "Locomotor Disability",
        "count": 9,
        "scribe_prob": 0.25,
        "scribe_options": [
            "Certified Scribe + Wheelchair Accessible Desk + Extra Time (60 min)",
        ],
        "extra_time": 0,  # overridden to 60 if requires_scribe == Yes
    },
    {
        "category": "Specific Learning Disability (Dyslexia)",
        "count": 6,
        "scribe_prob": 0.75,
        "scribe_options": [
            "Certified Scribe / Reader + Extra Time (60 min) + Quiet Front Seating",
            "Certified Scribe (English/Medium-matched) + Extra Time (60 min)",
        ],
        "extra_time": 60,
    },
    {
        "category": "Hearing Impairment",
        "count": 4,
        "scribe_prob": 0.0,
        "scribe_options": [],
        "extra_time": 0,
    },
]

FACULTY_DESIGNATIONS = [
    "Professor",
    "Associate Professor",
    "Assistant Professor",
    "Senior Lecturer",
]


def weighted_choice(rng: random.Random, options: list[tuple[str, float]]) -> str:
    r = rng.random()
    acc = 0.0
    for val, w in options:
        acc += w
        if r <= acc:
            return val
    return options[-1][0]


def make_name(rng: random.Random, gender: str) -> str:
    if gender == "Male":
        first = rng.choice(MALE_FIRST_NAMES)
    elif gender == "Female":
        first = rng.choice(FEMALE_FIRST_NAMES)
    else:
        first = rng.choice(NEUTRAL_FIRST_NAMES)
    last = rng.choice(LAST_NAMES)
    return f"{first} {last}"


def generate_gov_ids(rng: random.Random, count: int) -> list[tuple[str, str]]:
    id_types = [
        ("Aadhaar", 0.70),
        ("Voter ID", 0.10),
        ("Passport", 0.08),
        ("Driving License", 0.07),
        ("PAN Card", 0.05),
    ]
    used_aadhaar_tails: set[str] = set()
    used_ids: set[str] = set()
    results = []
    counters = {"Voter ID": 100001, "Passport": 200001, "Driving License": 300001, "PAN Card": 400001}

    for _ in range(count):
        id_type = weighted_choice(rng, id_types)
        if id_type == "Aadhaar":
            while True:
                tail = f"{rng.randint(0, 9999):04d}"
                if tail not in used_aadhaar_tails:
                    used_aadhaar_tails.add(tail)
                    break
            # Masked synthetic Aadhaar format (never a real 12-digit UID)
            id_num = f"XXXX-XXXX-{tail}"
        elif id_type == "Voter ID":
            id_num = f"SYN-VID-{counters[id_type]}"
            counters[id_type] += 1
        elif id_type == "Passport":
            id_num = f"SYN-PPT-{counters[id_type]}"
            counters[id_type] += 1
        elif id_type == "Driving License":
            id_num = f"SYN-DL-{counters[id_type]}"
            counters[id_type] += 1
        else:
            id_num = f"SYN-PAN-{counters[id_type]}"
            counters[id_type] += 1
        assert id_num not in used_ids
        used_ids.add(id_num)
        results.append((id_type, id_num))
    return results


def build_pwd_flags(rng: random.Random, total: int) -> list[dict]:
    flags = []
    for profile in PWD_PROFILES:
        for _ in range(profile["count"]):
            req_scribe = rng.random() < profile["scribe_prob"] and bool(profile["scribe_options"])
            scribe_needs = rng.choice(profile["scribe_options"]) if req_scribe else "N/A"
            extra_time = 60 if (req_scribe or profile["extra_time"] > 0) else 0
            flags.append(
                {
                    "is_pwd": "Yes",
                    "pwd_category": profile["category"],
                    "requires_scribe": "Yes" if req_scribe else "No",
                    "scribe_needs": scribe_needs,
                    "extra_time_minutes": extra_time,
                }
            )
    while len(flags) < total:
        flags.append(
            {
                "is_pwd": "No",
                "pwd_category": "None",
                "requires_scribe": "No",
                "scribe_needs": "N/A",
                "extra_time_minutes": 0,
            }
        )
    rng.shuffle(flags)
    return flags


def assign_rooms_and_seats(rng: random.Random, students: list[dict]) -> None:
    ground_rooms = [r for r in ROOMS_CONFIG if r[2] == "Ground Floor"]
    upper_rooms = [r for r in ROOMS_CONFIG if r[2] != "Ground Floor"]

    pwd_students = [s for s in students if s["is_pwd"] == "Yes"]
    non_pwd_students = [s for s in students if s["is_pwd"] == "No"]
    rng.shuffle(pwd_students)
    rng.shuffle(non_pwd_students)

    # Track seats per room (1..40)
    room_buckets: dict[str, list[dict]] = {r[0]: [] for r in ROOMS_CONFIG}

    # Spread PwD students evenly across the 5 ground-floor accessible rooms
    for idx, s in enumerate(pwd_students):
        room_num = ground_rooms[idx % len(ground_rooms)][0]
        room_buckets[room_num].append(s)

    # Fill remaining ground-floor seats first, then upper-floor rooms
    cursor = 0
    for room_num, _block, _floor, cap, _acc in ground_rooms:
        need = cap - len(room_buckets[room_num])
        room_buckets[room_num].extend(non_pwd_students[cursor : cursor + need])
        cursor += need

    for room_num, _block, _floor, cap, _acc in upper_rooms:
        room_buckets[room_num].extend(non_pwd_students[cursor : cursor + cap])
        cursor += cap

    assert cursor == len(non_pwd_students), "Seat assignment mismatch!"

    floor_lookup = {r[0]: (r[1], r[2]) for r in ROOMS_CONFIG}

    for room_num, occupants in room_buckets.items():
        assert len(occupants) == 40
        # Put PwD/scribe students at front seats (1..N) for easy access & monitoring
        pwd_occ = [s for s in occupants if s["is_pwd"] == "Yes"]
        reg_occ = [s for s in occupants if s["is_pwd"] == "No"]
        rng.shuffle(reg_occ)
        ordered = pwd_occ + reg_occ
        block, floor = floor_lookup[room_num]
        for seat_idx, s in enumerate(ordered, start=1):
            s["room_number"] = room_num
            s["block"] = block
            s["floor"] = floor
            s["seat_number"] = seat_idx


def generate_faculty(rng: random.Random) -> list[dict]:
    faculty = []
    dept_names = [d["department"] for d in DEPARTMENTS]
    used_names: set[str] = set()

    fid = 1
    for room_num, block, floor, _cap, _acc in ROOMS_CONFIG:
        for role in ("Primary Invigilator", "Assistant Invigilator"):
            gender = rng.choice(["Male", "Female"])
            while True:
                name = make_name(rng, gender)
                if name not in used_names:
                    used_names.add(name)
                    break
            dept = dept_names[(fid - 1) % len(dept_names)]
            desig = (
                rng.choice(["Professor", "Associate Professor"])
                if role == "Primary Invigilator"
                else rng.choice(["Assistant Professor", "Senior Lecturer"])
            )
            slug = name.lower().replace(" ", ".")
            faculty.append(
                {
                    "faculty_id": f"FAC{fid:03d}",
                    "name": f"Dr. {name}" if desig in ("Professor", "Associate Professor") else name,
                    "gender": gender,
                    "designation": desig,
                    "department": dept,
                    "role": role,
                    "assigned_room": room_num,
                    "block": block,
                    "floor": floor,
                    "exam_shift": EXAM_SHIFT,
                    "email": f"{slug}.{fid:03d}@example.edu",
                    "phone_synthetic": f"+91-90000-{fid:05d}",
                }
            )
            fid += 1
    return faculty


def write_csv(path: str, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    rng = random.Random(SEED)
    total_students = 600

    gov_ids = generate_gov_ids(rng, total_students)
    pwd_flags = build_pwd_flags(rng, total_students)

    branch_counters: Counter[str] = Counter()
    students: list[dict] = []

    for i in range(1, total_students + 1):
        gender = weighted_choice(rng, [("Male", 0.52), ("Female", 0.46), ("Other", 0.02)])
        name = make_name(rng, gender)

        dept_info = rng.choices(
            DEPARTMENTS,
            weights=[26, 16, 12, 12, 10, 12, 12],
            k=1,
        )[0]
        dept_name = dept_info["department"]
        branch = dept_info["branch"]
        subject, subject_code, course_code = rng.choice(dept_info["subjects"])
        paper_code = rng.choice(PAPER_CODES)

        college_code, college_name = rng.choice(COLLEGES)
        branch_counters[branch] += 1
        roll_number = f"24{branch}{branch_counters[branch]:03d}"
        clg_digits = college_code.split("-")[1]
        hall_ticket = f"HT2026{clg_digits}{i:04d}"
        application_id = f"APP2026{i:06d}"

        medium = weighted_choice(rng, MEDIUM_WEIGHTS)
        # Keep preferred cities realistic: Hyderabad is almost always among top 3 choices
        other_cities = [c for c in EXAM_CITIES if c != "Hyderabad"]
        city_loc, district, state, pins = rng.choice(LOCATIONS)
        pin_code = rng.choice(pins)

        if rng.random() < 0.85:
            extras = rng.sample(other_cities, 2)
            pref_list = ["Hyderabad"] + extras
            if rng.random() < 0.25:
                pref_list[0], pref_list[1] = pref_list[1], pref_list[0]
        else:
            pref_list = rng.sample(other_cities, 3)

        id_type, id_num = gov_ids[i - 1]
        pwd = pwd_flags[i - 1]

        students.append(
            {
                "student_id": f"STU{i:04d}",
                "name": name,
                "gender": gender,
                "hall_ticket_number": hall_ticket,
                "roll_number": roll_number,
                "application_id": application_id,
                "college_code": college_code,
                "college_name": college_name,
                "department": dept_name,
                "branch": branch,
                "subject": subject,
                "subject_code": subject_code,
                "course_code": course_code,
                "paper_code": paper_code,
                "exam_shift": EXAM_SHIFT,
                "paper_medium": medium,
                "is_pwd": pwd["is_pwd"],
                "pwd_category": pwd["pwd_category"],
                "requires_scribe": pwd["requires_scribe"],
                "scribe_needs": pwd["scribe_needs"],
                "extra_time_minutes": pwd["extra_time_minutes"],
                "preferred_exam_cities": ", ".join(pref_list),
                "current_city": city_loc,
                "district": district,
                "state": state,
                "pin_code": pin_code,
                "gov_id_type": id_type,
                "gov_id_number": id_num,
                "room_number": "",
                "block": "",
                "floor": "",
                "seat_number": 0,
            }
        )

    assign_rooms_and_seats(rng, students)
    students.sort(key=lambda s: (s["room_number"], s["seat_number"]))

    faculty = generate_faculty(rng)

    # Build rooms table linked to both students and faculty
    rooms: list[dict] = []
    for room_num, block, floor, cap, acc in ROOMS_CONFIG:
        occ = [s for s in students if s["room_number"] == room_num]
        fac = [f for f in faculty if f["assigned_room"] == room_num]
        primary = next(f for f in fac if f["role"] == "Primary Invigilator")
        assistant = next(f for f in fac if f["role"] == "Assistant Invigilator")
        rooms.append(
            {
                "room_number": room_num,
                "block": block,
                "floor": floor,
                "capacity": cap,
                "assigned_students": len(occ),
                "pwd_accessible": acc,
                "pwd_students_count": sum(1 for s in occ if s["is_pwd"] == "Yes"),
                "scribe_students_count": sum(1 for s in occ if s["requires_scribe"] == "Yes"),
                "exam_shift": EXAM_SHIFT,
                "invigilator_count": len(fac),
                "primary_invigilator_id": primary["faculty_id"],
                "primary_invigilator_name": primary["name"],
                "assistant_invigilator_id": assistant["faculty_id"],
                "assistant_invigilator_name": assistant["name"],
            }
        )

    # Sanity assertions
    assert len(students) == 600
    assert len(rooms) == 15
    assert len(faculty) == 30
    assert len({s["hall_ticket_number"] for s in students}) == 600
    assert len({s["roll_number"] for s in students}) == 600
    assert len({s["application_id"] for s in students}) == 600
    assert len({s["gov_id_number"] for s in students}) == 600
    assert all(r["assigned_students"] == 40 for r in rooms)
    assert all(r["invigilator_count"] == 2 for r in rooms)
    assert all(
        s["floor"] == "Ground Floor" for s in students if s["is_pwd"] == "Yes"
    )
    assert all(
        s["requires_scribe"] == "No" and s["scribe_needs"] == "N/A"
        for s in students
        if s["is_pwd"] == "No"
    )

    write_csv(os.path.join(OUTPUT_DIR, "students.csv"), students)
    write_csv(os.path.join(OUTPUT_DIR, "rooms.csv"), rooms)
    write_csv(os.path.join(OUTPUT_DIR, "faculty.csv"), faculty)

    with open(os.path.join(OUTPUT_DIR, "students.json"), "w", encoding="utf-8") as f:
        json.dump(students, f, indent=2, ensure_ascii=False)

    summary = {
        "exam_name": EXAM_NAME,
        "exam_centre_code": EXAM_CENTRE_CODE,
        "exam_centre_name": EXAM_CENTRE_NAME,
        "exam_shift": EXAM_SHIFT,
        "total_rooms": len(rooms),
        "capacity_per_room": 40,
        "total_students": len(students),
        "total_faculty": len(faculty),
        "faculty_per_room": 2,
        "pwd_students": sum(1 for s in students if s["is_pwd"] == "Yes"),
        "scribe_required_students": sum(1 for s in students if s["requires_scribe"] == "Yes"),
        "extra_time_students": sum(1 for s in students if s["extra_time_minutes"] > 0),
        "gender_distribution": dict(Counter(s["gender"] for s in students)),
        "branch_distribution": dict(Counter(s["branch"] for s in students)),
        "college_distribution": dict(Counter(s["college_code"] for s in students)),
        "paper_medium_distribution": dict(Counter(s["paper_medium"] for s in students)),
        "gov_id_type_distribution": dict(Counter(s["gov_id_type"] for s in students)),
        "pwd_category_distribution": dict(
            Counter(s["pwd_category"] for s in students if s["is_pwd"] == "Yes")
        ),
        "pwd_rooms": sorted({s["room_number"] for s in students if s["is_pwd"] == "Yes"}),
        "data_note": "All records, names, phone numbers, emails, and government IDs are synthetic/masked dummy data.",
    }

    with open(os.path.join(OUTPUT_DIR, "exam_centre_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
