"""Run a workflow for the demo workspace from the terminal and print its step timeline.

Run from the backend folder:
    python -m app.cli.run_workflow expiry_review
    python -m app.cli.run_workflow expiry_review --days 120
    python -m app.cli.run_workflow reminder_draft

It needs the database. It saves a run (and its steps) like the API does, as the demo admin user.
reminder_draft saves PENDING approval requests. NOTHING IS EVER SENT. No model is called.
"""

import argparse
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.cli.seed import WORKSPACE_SLUG
from app.db.session import get_session_factory
from app.models import ApprovalRequest, User, WorkflowStepRun, Workspace
from app.workflows.engine import WorkflowParams, run_workflow
from app.workflows.expiry_review import ExpiryReviewParams
from app.workflows.registry import WORKFLOWS

ADMIN_EMAIL = "admin@northstar.example"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a workflow for the demo workspace")
    parser.add_argument("code", choices=sorted(WORKFLOWS))
    parser.add_argument("--days", type=int, default=60, help="the expiry window (1 to 365)")
    args = parser.parse_args()
    if not 1 <= args.days <= 365:
        parser.error("--days must be between 1 and 365")
    definition = WORKFLOWS[args.code]
    params: WorkflowParams = (
        ExpiryReviewParams(within_days=args.days)
        if args.code == "expiry_review"
        else definition.params_model()
    )

    try:
        with get_session_factory()() as db:
            workspace = db.execute(
                select(Workspace).where(Workspace.slug == WORKSPACE_SLUG)
            ).scalar_one_or_none()
            user = db.execute(select(User).where(User.email == ADMIN_EMAIL)).scalar_one_or_none()
            if workspace is None or user is None:
                print("The demo workspace or admin user does not exist. Run the seed command first.")
                return
            run = run_workflow(
                db,
                definition,
                workspace_id=workspace.id,
                user_id=user.id,
                params=params,
                today=date.today(),
            )
            steps = list(
                db.execute(
                    select(WorkflowStepRun)
                    .where(WorkflowStepRun.run_id == run.id)
                    .order_by(WorkflowStepRun.step_order)
                ).scalars()
            )
            print(f"Workflow: {definition.name} (version {run.workflow_version})")
            print(f"Run:      {run.id}")
            print(f"Status:   {run.status}" + (f"  ({run.error_code})" if run.error_code else ""))
            print()
            for step in steps:
                millis = int((step.finished_at - step.started_at).total_seconds() * 1000)
                print(f"  {step.step_order}. {step.step_name}: {step.status} ({millis} ms)")
                if step.output_summary_json:
                    print(f"     {step.output_summary_json}")
                if step.error_summary:
                    print(f"     {step.error_summary}")
            if run.status != "succeeded":
                return

            result = run.output_summary_json
            if args.code == "expiry_review":
                print(f"\nRecords ending within {result['within_days']} days of {result['as_of']}: {result['total']}")
                for group in result["properties"]:
                    print(f"\n  {group['property_name'] or 'No property assigned'}")
                    for item in group["items"]:
                        print(
                            f"    - {item['title']} {item['reference']}: ends {item['expires_on']} "
                            f"({item['days_remaining']} days)"
                        )
                if result["truncated"]:
                    print("\nThe list was cut off at 500 records of one kind.")
            else:
                print(
                    f"\nChecked {result['properties_checked']} active properties: "
                    f"{result['drafts_created']} new drafts, {result['already_pending']} already pending."
                )
                for skipped in result["skipped"]:
                    print(f"  skipped (already pending): {skipped['property_name']}")
                drafts = db.execute(
                    select(ApprovalRequest)
                    .where(ApprovalRequest.workflow_run_id == run.id)
                    .order_by(ApprovalRequest.created_at, ApprovalRequest.id)
                ).scalars()
                for draft in drafts:
                    print(f"\n----- {draft.proposed_payload_json['property_name']} (pending approval) -----")
                    print(f"Subject: {draft.proposed_payload_json['subject']}\n")
                    print(draft.proposed_payload_json["body"])
                print("\nNothing was sent. These drafts wait for a reviewer or admin.")
    except (SQLAlchemyError, RuntimeError) as error:
        print(f"FAILED ({type(error).__name__}). Is the database container running?")


if __name__ == "__main__":
    main()