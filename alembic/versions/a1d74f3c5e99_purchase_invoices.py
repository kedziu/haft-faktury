"""faktury zakupowe z KSeF

Revision ID: a1d74f3c5e99
Revises: f9c63e2b4d88
Create Date: 2026-11-30 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a1d74f3c5e99'
down_revision: Union[str, Sequence[str], None] = 'f9c63e2b4d88'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'purchase_invoices',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ksef_number', sa.String(64), nullable=False),
        sa.Column('number', sa.String(100), nullable=False, server_default=''),
        sa.Column('kind', sa.String(20), nullable=False, server_default='VAT'),
        sa.Column('issue_date', sa.Date(), nullable=False),
        sa.Column('sale_date', sa.Date()),
        sa.Column('due_date', sa.Date()),
        sa.Column('currency', sa.String(3), nullable=False, server_default='PLN'),
        sa.Column('seller_name', sa.String(255), nullable=False, server_default=''),
        sa.Column('seller_nip', sa.String(20), nullable=False, server_default=''),
        sa.Column('seller_country', sa.String(2), nullable=False, server_default='PL'),
        sa.Column('seller_address', sa.String(255), nullable=False, server_default=''),
        sa.Column('total_net', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('total_vat', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('total_gross', sa.Numeric(14, 2), nullable=False, server_default='0'),
        sa.Column('split_payment', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('bank_account', sa.String(64), nullable=False, server_default=''),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('items_json', sa.Text(), nullable=False, server_default='[]'),
        sa.Column('ksef_xml', sa.Text(), nullable=False, server_default=''),
        sa.Column('paid', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('imported_at', sa.DateTime(), server_default=sa.func.now()),
    )
    op.create_index('ix_purchase_invoices_ksef_number', 'purchase_invoices', ['ksef_number'], unique=True)
    op.create_index('ix_purchase_invoices_issue_date', 'purchase_invoices', ['issue_date'])


def downgrade() -> None:
    op.drop_table('purchase_invoices')
