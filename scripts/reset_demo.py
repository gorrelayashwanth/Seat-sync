"""Reset the demo: empty database, demo staff accounts and rooms 201-205.

    python scripts/reset_demo.py                 # registrations arrive later via the simulator
    python scripts/reset_demo.py --registrations # also load the 150 demo registrations now
"""
import argparse

import _paths  # noqa: F401

from app.config import get_settings  # noqa: E402
from app.demo import reset_demo  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registrations", action="store_true", help="load the 150 demo registrations directly")
    args = parser.parse_args()
    result = reset_demo(with_registrations=args.registrations)
    s = get_settings()
    print("Demo reset.")
    print(f"  Rooms: {result['rooms']} (201-205, 40 seats each; 201 and 202 on the ground floor)")
    print(f"  Registrations loaded: {result['registrations']}")
    print(f"  Exam cell login:  {s.examcell_email}")
    print(f"  Controller login: {s.controller_email}")
    print("  Passwords are the EXAMCELL_PASSWORD / CONTROLLER_PASSWORD values in backend/.env")


if __name__ == "__main__":
    main()
