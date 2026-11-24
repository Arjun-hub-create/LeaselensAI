"""Write a small FICTIONAL insurance certificate PDF, to try the upload flow without real documents.

Run from the backend folder:
    python -m app.cli.make_sample_pdf
    python -m app.cli.make_sample_pdf --policy POL-DEMO-2 --expires-in-days 30

With --expires-in-days the cover starts 90 days ago and ends that many days from today.
Different options make a different file, so it is not rejected as a duplicate upload.
"""

import argparse
import re
from datetime import date, timedelta
from pathlib import Path

import pymupdf

from app.core.config import settings


def long_date(value: date) -> str:
    return f"{value.day} {value.strftime('%B %Y')}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a fictional insurance certificate PDF")
    parser.add_argument("--policy", default="POL-2027-0042", help="the fictional policy number")
    parser.add_argument(
        "--expires-in-days", type=int, default=None, help="expire this many days from today"
    )
    args = parser.parse_args()

    if args.expires_in_days is None:
        start_text, end_text = "1 July 2026", "30 June 2027"
    else:
        today = date.today()
        start_text = long_date(today - timedelta(days=90))
        end_text = long_date(today + timedelta(days=args.expires_in_days))

    pages = [
        (
            "FICTIONAL SAMPLE INSURANCE CERTIFICATE\n"
            f"Policy number: {args.policy}\n"
            "Insurer: Example Mutual Insurance\n"
            "Property: Greenwood Residency, Unit 4B"
        ),
        (
            f"Coverage start date: {start_text}\n"
            f"Policy expiry date: {end_text}\n"
            "Coverage: Buildings and contents up to INR 5,000,000.\n"
            "This certificate is a fictional sample."
        ),
    ]

    safe = re.sub(r"[^A-Za-z0-9-]", "", args.policy)
    name = "fictional-insurance.pdf" if args.policy == "POL-2027-0042" else f"fictional-insurance-{safe}.pdf"
    target = Path(settings.storage_root) / "samples" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text, fontsize=12)
    document.save(str(target))
    document.close()
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()