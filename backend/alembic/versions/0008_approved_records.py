"""approved records: leases, insurance policies, compliance records

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "leases",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=True),
        sa.Column("source_document_id", sa.Uuid(), nullable=False),
        sa.Column("lease_reference", sa.String(length=120), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("notice_period_days", sa.Integer(), nullable=True),
        sa.Column("rent_amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name=op.f("ck_leases_dates_in_order")),
        sa.CheckConstraint("rent_amount > 0", name=op.f("ck_leases_rent_positive")),
        sa.CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name=op.f("ck_leases_currency_format")),
        sa.CheckConstraint(
            "notice_period_days IS NULL OR (notice_period_days >= 0 AND notice_period_days <= 3650)",
            name=op.f("ck_leases_notice_period_range"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
            name=op.f("fk_leases_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
            name=op.f("fk_leases_source_document_id_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], name=op.f("fk_leases_workspace_id_workspaces")
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name=op.f("fk_leases_approved_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leases")),
        sa.UniqueConstraint("source_document_id", name=op.f("uq_leases_source_document_id")),
    )
    op.create_index(
        op.f("ix_leases_workspace_id_end_date"), "leases", ["workspace_id", "end_date"], unique=False
    )
    op.create_index(
        op.f("ix_leases_workspace_id_property_id"),
        "leases",
        ["workspace_id", "property_id"],
        unique=False,
    )

    op.create_table(
        "insurance_policies",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=True),
        sa.Column("source_document_id", sa.Uuid(), nullable=False),
        sa.Column("policy_number", sa.String(length=120), nullable=False),
        sa.Column("provider_name", sa.String(length=160), nullable=False),
        sa.Column("coverage_start_date", sa.Date(), nullable=False),
        sa.Column("coverage_end_date", sa.Date(), nullable=False),
        sa.Column("coverage_summary", sa.Text(), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "coverage_end_date >= coverage_start_date",
            name=op.f("ck_insurance_policies_dates_in_order"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
            name=op.f("fk_insurance_policies_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
            name=op.f("fk_insurance_policies_source_document_id_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_insurance_policies_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name=op.f("fk_insurance_policies_approved_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_insurance_policies")),
        sa.UniqueConstraint(
            "source_document_id", name=op.f("uq_insurance_policies_source_document_id")
        ),
    )
    op.create_index(
        op.f("ix_insurance_policies_workspace_id_coverage_end_date"),
        "insurance_policies",
        ["workspace_id", "coverage_end_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_insurance_policies_workspace_id_property_id"),
        "insurance_policies",
        ["workspace_id", "property_id"],
        unique=False,
    )

    op.create_table(
        "compliance_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=True),
        sa.Column("source_document_id", sa.Uuid(), nullable=False),
        sa.Column("record_type", sa.String(length=160), nullable=False),
        sa.Column("reference_number", sa.String(length=120), nullable=False),
        sa.Column("issued_at", sa.Date(), nullable=False),
        sa.Column("expires_at", sa.Date(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "expires_at >= issued_at", name=op.f("ck_compliance_records_dates_in_order")
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
            name=op.f("fk_compliance_records_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
            name=op.f("fk_compliance_records_source_document_id_documents"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_compliance_records_workspace_id_workspaces"),
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name=op.f("fk_compliance_records_approved_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_compliance_records")),
        sa.UniqueConstraint(
            "source_document_id", name=op.f("uq_compliance_records_source_document_id")
        ),
    )
    op.create_index(
        op.f("ix_compliance_records_workspace_id_expires_at"),
        "compliance_records",
        ["workspace_id", "expires_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_compliance_records_workspace_id_property_id"),
        "compliance_records",
        ["workspace_id", "property_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_compliance_records_workspace_id_property_id"), table_name="compliance_records")
    op.drop_index(op.f("ix_compliance_records_workspace_id_expires_at"), table_name="compliance_records")
    op.drop_table("compliance_records")
    op.drop_index(op.f("ix_insurance_policies_workspace_id_property_id"), table_name="insurance_policies")
    op.drop_index(
        op.f("ix_insurance_policies_workspace_id_coverage_end_date"), table_name="insurance_policies"
    )
    op.drop_table("insurance_policies")
    op.drop_index(op.f("ix_leases_workspace_id_property_id"), table_name="leases")
    op.drop_index(op.f("ix_leases_workspace_id_end_date"), table_name="leases")
    op.drop_table("leases")