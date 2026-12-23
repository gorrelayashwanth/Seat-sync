"""The repo's exam-centre dataset maps cleanly onto the registration contract."""
import importlib.util
from pathlib import Path

from app.services.validation import validate_registration

ROOT = Path(__file__).resolve().parents[2]


def _loader():
    spec = importlib.util.spec_from_file_location("load_exam_centre_data", ROOT / "scripts" / "load_exam_centre_data.py")
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_dataset_row_is_a_valid_registration():
    loader = _loader()
    regs = loader.registrations("2027-04-17")
    assert len(regs) == 600
    for r in regs:
        data, errors = validate_registration({k: v for k, v in r.items() if not k.startswith("_")})
        assert not errors, (r["registration_id"], errors)
    assert len({r["roll_number"] for r in regs}) == 600
    assert sum(r["needs_accessible_seat"] for r in regs) == 42
    assert {r["exam_session"] for r in regs} == {"FN"}
    assert all(r["email"].endswith("@example.com") for r in regs)
    # Synthetic dates of birth are stable, so student logins do not change between loads.
    assert loader.synthetic_dob("24EEE042") == loader.synthetic_dob("24EEE042")
