"""podatki: miesięczne obciążenia, stawka PIT i ZUS w ustawieniach

Revision ID: b2e85a4d6f10
Revises: a1d74f3c5e99
Create Date: 2026-11-30 23:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b2e85a4d6f10'
down_revision: Union[str, Sequence[str], None] = 'a1d74f3c5e99'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('company', schema=None) as b:
        b.add_column(sa.Column('pit_rate', sa.Numeric(5, 2), server_default='8.5', nullable=False))
        b.add_column(sa.Column('zus_monthly', sa.Numeric(14, 2), server_default='0', nullable=False))
    op.create_table(
        'tax_periods',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('period', sa.String(7), nullable=False),
        sa.Column('zus', sa.Numeric(14, 2)),
        sa.Column('pit', sa.Numeric(14, 2)),
        sa.Column('vat', sa.Numeric(14, 2)),
        sa.Column('paid', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('note', sa.String(255), nullable=False, server_default=''),
    )
    op.create_index('ix_tax_periods_period', 'tax_periods', ['period'], unique=True)


def downgrade() -> None:
    op.drop_table('tax_periods')
    with op.batch_alter_table('company', schema=None) as b:
        b.drop_column('zus_monthly')
        b.drop_column('pit_rate')
