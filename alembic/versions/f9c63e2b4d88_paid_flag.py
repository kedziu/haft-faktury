"""flaga opłacona zamiast historii płatności

Revision ID: f9c63e2b4d88
Revises: e8b52d1a3c77
Create Date: 2026-11-30 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f9c63e2b4d88'
down_revision: Union[str, Sequence[str], None] = 'e8b52d1a3c77'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('invoices', schema=None) as b:
        b.add_column(sa.Column('paid', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.execute(
        "UPDATE invoices SET paid = 1 WHERE total_gross > 0 AND "
        "(SELECT COALESCE(SUM(amount), 0) FROM payments WHERE payments.invoice_id = invoices.id) >= total_gross")
    op.drop_table('payments')


def downgrade() -> None:
    op.create_table(
        'payments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('invoice_id', sa.Integer(), sa.ForeignKey('invoices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('paid_on', sa.Date(), nullable=False),
        sa.Column('amount', sa.Numeric(14, 2), nullable=False),
        sa.Column('method', sa.String(20), nullable=False, server_default='przelew'),
        sa.Column('note', sa.String(255), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(), server_default=sa.func.now()),
    )
    with op.batch_alter_table('invoices', schema=None) as b:
        b.drop_column('paid')
