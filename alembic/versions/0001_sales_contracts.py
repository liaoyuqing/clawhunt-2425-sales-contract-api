"""sales_contracts, attachments, numbering counter and funnel outbox

Revision ID: 0001_sales_contracts
Revises:
Create Date: 2026-12-09
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_sales_contracts"
down_revision = None
branch_labels = None
depends_on = None

CONTRACT_STATUSES = ("draft", "signing", "signed", "rejected", "expired", "cancelled", "void")
ATTACHMENT_TYPES = ("contract_pdf", "signed_pdf", "approval_record", "quote_pdf", "other")
ATTACHMENT_VISIBILITIES = ("internal", "signing_package")


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join("'" + value + "'" for value in values)


def upgrade() -> None:
    op.create_table(
        "org_sites",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("tz_offset_minutes", sa.Integer(), nullable=False, server_default="480"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("org_id", "code", name="uq_org_sites_org_code"),
    )
    op.create_index("ix_org_sites_org_id", "org_sites", ["org_id"])

    op.create_table(
        "sales_leads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False, server_default="quoting"),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("uscc", sa.String(32), nullable=False),
        sa.Column("signer_name", sa.String(80), nullable=False),
        sa.Column("signer_title", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("stage IN ('quoting', 'contracting', 'signed')", name="ck_sales_leads_stage"),
    )
    op.create_index("ix_sales_leads_org_id", "sales_leads", ["org_id"])
    op.create_index("ix_sales_leads_site_id", "sales_leads", ["site_id"])

    op.create_table(
        "sales_quotes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("quote_no", sa.String(40), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("calc_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'approved', 'accepted', 'rejected', 'expired')",
            name="ck_sales_quotes_status",
        ),
    )
    op.create_index("ix_sales_quotes_org_id", "sales_quotes", ["org_id"])
    op.create_index("ix_sales_quotes_site_id", "sales_quotes", ["site_id"])
    op.create_index("ix_sales_quotes_lead_id", "sales_quotes", ["lead_id"])

    op.create_table(
        "sales_contracts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("contract_no", sa.String(40), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("quote_id", sa.Uuid(), sa.ForeignKey("sales_quotes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quote_revision", sa.Integer(), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("uscc", sa.String(32), nullable=False),
        sa.Column("signer_name", sa.String(80), nullable=False),
        sa.Column("signer_title", sa.String(80), nullable=False),
        sa.Column("signer_mobile_enc", sa.Text(), nullable=True),
        sa.Column("unit_ids", sa.JSON(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("payment_cycle", sa.String(16), nullable=False),
        sa.Column("final_monthly_cents", sa.Integer(), nullable=False),
        sa.Column("free_days", sa.Integer(), nullable=False),
        sa.Column("contract_total_cents", sa.Integer(), nullable=False),
        sa.Column("first_year_amount_cents", sa.Integer(), nullable=False),
        sa.Column("deposit_cents", sa.Integer(), nullable=False),
        sa.Column("template_id", sa.String(64), nullable=False),
        sa.Column("template_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("esign_flow_id", sa.String(128), nullable=True),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("void_reason", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("org_id", "contract_no", name="uq_sales_contracts_org_no"),
        sa.CheckConstraint("status IN (" + _in_list(CONTRACT_STATUSES) + ")", name="ck_sales_contracts_status"),
        sa.CheckConstraint("term_months > 0", name="ck_sales_contracts_term"),
        sa.CheckConstraint(
            "final_monthly_cents >= 0 AND free_days >= 0 AND contract_total_cents >= 0 "
            "AND first_year_amount_cents >= 0 AND deposit_cents >= 0",
            name="ck_sales_contracts_amounts",
        ),
        sa.CheckConstraint(
            "status <> 'void' OR (void_reason IS NOT NULL AND length(trim(void_reason)) >= 2)",
            name="ck_sales_contracts_void_reason",
        ),
    )
    op.create_index("ix_sales_contracts_org_id", "sales_contracts", ["org_id"])
    op.create_index("ix_sales_contracts_site_id", "sales_contracts", ["site_id"])
    op.create_index("ix_sales_contracts_lead_id", "sales_contracts", ["lead_id"])
    op.create_index("ix_sales_contracts_site_status", "sales_contracts", ["site_id", "status"])
    op.create_index(
        "uq_sales_contracts_quote_active",
        "sales_contracts",
        ["quote_id"],
        unique=True,
        postgresql_where=sa.text("status <> 'void' AND deleted_at IS NULL"),
        sqlite_where=sa.text("status <> 'void' AND deleted_at IS NULL"),
    )

    op.create_table(
        "sales_contract_attachments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("contract_id", sa.Uuid(), sa.ForeignKey("sales_contracts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(24), nullable=False),
        sa.Column("visibility", sa.String(24), nullable=False),
        sa.Column("file_key", sa.String(512), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("contract_id", "type", "version", name="uq_attachments_contract_type_version"),
        sa.CheckConstraint("type IN (" + _in_list(ATTACHMENT_TYPES) + ")", name="ck_attachments_type"),
        sa.CheckConstraint(
            "visibility IN (" + _in_list(ATTACHMENT_VISIBILITIES) + ")",
            name="ck_attachments_visibility",
        ),
        sa.CheckConstraint("length(sha256) = 64", name="ck_attachments_sha256_len"),
        sa.CheckConstraint("version >= 1", name="ck_attachments_version"),
    )
    op.create_index("ix_sales_contract_attachments_org_id", "sales_contract_attachments", ["org_id"])
    op.create_index("ix_sales_contract_attachments_site_id", "sales_contract_attachments", ["site_id"])
    op.create_index("ix_sales_contract_attachments_contract_id", "sales_contract_attachments", ["contract_id"])

    op.create_table(
        "site_month_counters",
        sa.Column("site_id", sa.Uuid(), primary_key=True),
        sa.Column("yyyymm", sa.String(6), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("last_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("last_seq >= 0", name="ck_site_month_counters_seq"),
    )

    op.create_table(
        "funnel_outbox",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(48), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'done', 'failed')", name="ck_funnel_outbox_status"),
    )
    op.create_index("ix_funnel_outbox_org_id", "funnel_outbox", ["org_id"])
    op.create_index("ix_funnel_outbox_contract_id", "funnel_outbox", ["contract_id"])


def downgrade() -> None:
    op.drop_table("funnel_outbox")
    op.drop_table("site_month_counters")
    op.drop_table("sales_contract_attachments")
    op.drop_index("uq_sales_contracts_quote_active", table_name="sales_contracts")
    op.drop_table("sales_contracts")
    op.drop_table("sales_quotes")
    op.drop_table("sales_leads")
    op.drop_table("org_sites")
