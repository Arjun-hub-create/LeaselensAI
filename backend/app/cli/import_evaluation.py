"""Save an evaluation report (JSON) in the database so the Evaluation page can show it.

Run from the backend folder:
    python -m app.cli.import_evaluation                      the newest report in storage/evaluations
    python -m app.cli.import_evaluation path\\to\\eval-....json
Importing the same report twice changes nothing the second time.
"""

import argparse
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.cli.seed import WORKSPACE_SLUG
from app.core.config import settings
from app.db.session import get_session_factory
from app.evaluation.store import ReportError, import_report, load_report
from app.models import Workspace


def newest_report() -> Path | None:
    directory = Path(settings.storage_root) / "evaluations"
    reports = sorted(directory.glob("eval-*.json")) if directory.is_dir() else []
    return reports[-1] if reports else None


def import_path(path: Path, workspace_slug: str = WORKSPACE_SLUG) -> str:
    """Save one report and return a message for a person. Raises ReportError if it cannot."""
    report = load_report(path)
    with get_session_factory()() as db:
        workspace = db.execute(
            select(Workspace).where(Workspace.slug == workspace_slug)
        ).scalar_one_or_none()
        if workspace is None:
            raise ReportError(
                f"The workspace '{workspace_slug}' does not exist. Run the seed command first."
            )
        run, created = import_report(db, workspace, report)
        db.commit()
        summary = run.summary_json
        return (
            f"{'Saved' if created else 'Already saved'} evaluation run {run.id}: "
            f"dataset {run.dataset_version}, {summary['cases']} documents, "
            f"{summary['perfect_cases']} fully correct."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Save an evaluation report in the database")
    parser.add_argument("path", nargs="?", type=Path, help="a report file (default: the newest)")
    parser.add_argument("--workspace-slug", default=WORKSPACE_SLUG)
    args = parser.parse_args()

    path = args.path or newest_report()
    if path is None:
        print("No report found. Run: python -m app.cli.run_evaluation")
        return
    try:
        print(import_path(path, args.workspace_slug))
    except ReportError as error:
        print(f"Not saved: {error}")
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"Not saved ({type(error).__name__}). Is the database container running?")


if __name__ == "__main__":
    main()