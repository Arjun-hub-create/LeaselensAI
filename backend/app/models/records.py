"""Trusted records. A row here exists only because a person approved the values it holds."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Lease(Base):
    __tablename__ = "leases"
    __table_args__ = (
        # Both of these keep the record inside one workspace. A NULL property_id is allowed.
        ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
        ),
        UniqueConstraint("source_document_id"),  # one record per document
        CheckConstraint("end_date >= start_date", name="dates_in_order"),
        CheckConstraint("rent_amount > 0", name="rent_positive"),
        CheckConstraint("currency_code ~ '^[A-Z]{3}$'", name="currency_format"),
        CheckConstraint(
            "notice_period_days IS NULL OR (notice_period_days >= 0 AND notice_period_days <= 3650)",
            name="notice_period_range",
        ),
        Index("ix_leases_workspace_id_end_date", "workspace_id", "end_date"),
        Index("ix_leases_workspace_id_property_id", "workspace_id", "property_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    property_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source_document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    lease_reference: Mapped[str] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    notice_period_days: Mapped[int | None] = mapped_column(Integer)
    rent_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency_code: Mapped[str] = mapped_column(CHAR(3))
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class InsurancePolicy(Base):
    __tablename__ = "insurance_policies"
    __table_args__ = (
        ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
        ),
        UniqueConstraint("source_document_id"),
        CheckConstraint("coverage_end_date >= coverage_start_date", name="dates_in_order"),
        Index(
            "ix_insurance_policies_workspace_id_coverage_end_date",
            "workspace_id",
            "coverage_end_date",
        ),
        Index("ix_insurance_policies_workspace_id_property_id", "workspace_id", "property_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    property_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source_document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    policy_number: Mapped[str] = mapped_column(String(120))
    provider_name: Mapped[str] = mapped_column(String(160))
    coverage_start_date: Mapped[date] = mapped_column(Date)
    coverage_end_date: Mapped[date] = mapped_column(Date)
    coverage_summary: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ComplianceRecord(Base):
    __tablename__ = "compliance_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["property_id", "workspace_id"],
            ["properties.id", "properties.workspace_id"],
        ),
        ForeignKeyConstraint(
            ["source_document_id", "workspace_id"],
            ["documents.id", "documents.workspace_id"],
        ),
        UniqueConstraint("source_document_id"),
        CheckConstraint("expires_at >= issued_at", name="dates_in_order"),
        Index("ix_compliance_records_workspace_id_expires_at", "workspace_id", "expires_at"),
        Index("ix_compliance_records_workspace_id_property_id", "workspace_id", "property_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id"))
    property_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    source_document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    record_type: Mapped[str] = mapped_column(String(160))
    reference_number: Mapped[str] = mapped_column(String(120))
    issued_at: Mapped[date] = mapped_column(Date)
    expires_at: Mapped[date] = mapped_column(Date)
    approved_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )