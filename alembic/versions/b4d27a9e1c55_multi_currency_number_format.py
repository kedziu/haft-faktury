"""number_format, vat_bank_account, fx_rate, fx_note

Revision ID: b4d27a9e1c55
Revises: a3c91f5b7e10
Create Date: 2026-11-30 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b4d27a9e1c55'
down_revision: Union[str, Sequence[str], None] = 'a3c91f5b7e10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('company', schema=None) as b:
        b.add_column(sa.Column('number_format', sa.String(length=50), server_default='{prefix} {seq}/{year}', nullable=False))
        b.add_column(sa.Column('vat_bank_account', sa.String(length=64), server_default='', nullable=False))
    with op.batch_alter_table('contractors', schema=None) as b:
        b.add_column(sa.Column('vat_ue', sa.String(length=20), server_default='', nullable=False))
    with op.batch_alter_table('invoices', schema=None) as b:
        b.add_column(sa.Column('fx_rate', sa.Numeric(10, 4), nullable=True))
        b.add_column(sa.Column('fx_note', sa.String(length=200), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('contractors', schema=None) as b:
        b.drop_column('vat_ue')
    with op.batch_alter_table('invoices', schema=None) as b:
        b.drop_column('fx_note')
        b.drop_column('fx_rate')
    with op.batch_alter_table('company', schema=None) as b:
        b.drop_column('vat_bank_account')
        b.drop_column('number_format')
