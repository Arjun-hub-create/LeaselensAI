from app.workflows.engine import WorkflowDefinition
from app.workflows.expiry_review import EXPIRY_REVIEW
from app.workflows.reminders import REMINDER_DRAFT

WORKFLOWS: dict[str, WorkflowDefinition] = {
    definition.code: definition for definition in (EXPIRY_REVIEW, REMINDER_DRAFT)
}