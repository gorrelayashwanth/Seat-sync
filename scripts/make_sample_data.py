"""Write the sample files in sample_data/ (template, 150 demo rows, a file with mistakes)."""
import _paths  # noqa: F401

import pandas as pd  # noqa: E402

from app.demo import demo_registrations  # noqa: E402
from app.routers.uploads import COLUMNS, template_frame  # noqa: E402

OUT = _paths.ROOT / "sample_data"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    with pd.ExcelWriter(OUT / "registrations_template.xlsx", engine="openpyxl") as w:
        template_frame().to_excel(w, index=False, sheet_name="registrations")
    rows = demo_registrations()
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["needs_accessible_seat"] = df["needs_accessible_seat"].map({True: "yes", False: "no"})
    df.to_csv(OUT / "registrations_150.csv", index=False)
    bad = df.head(6).copy()
    bad.loc[1, "email"] = "not-an-email"
    bad.loc[2, "exam_session"] = "EVENING"
    bad.loc[3, "registration_id"] = bad.loc[0, "registration_id"]  # duplicate in file
    bad.loc[4, "date_of_birth"] = "31/02/2006"
    bad.to_csv(OUT / "registrations_with_mistakes.csv", index=False)
    print("Wrote", ", ".join(p.name for p in sorted(OUT.iterdir())))


if __name__ == "__main__":
    main()
