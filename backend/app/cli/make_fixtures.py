"""Write every fictional evaluation document as a PDF, so you can upload them through the app.

Run from the backend folder:  python -m app.cli.make_fixtures
The files go to storage/fixtures/ (ignored by Git).
"""

from pathlib import Path

from app.core.config import settings
from app.evaluation.fixtures import CASES
from app.evaluation.runner import build_pdf


def main() -> None:
    target = Path(settings.storage_root) / "fixtures"
    target.mkdir(parents=True, exist_ok=True)
    for case in CASES:
        path = target / f"fixture-{case.case_id}.pdf"
        path.write_bytes(build_pdf(case.pages))
        print(f"Wrote {path.name}  ({', '.join(case.tags)})")
    print(f"\nFiles are in {target}")


if __name__ == "__main__":
    main()