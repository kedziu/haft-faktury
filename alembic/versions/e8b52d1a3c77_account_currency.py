"""waluta rachunków bankowych firmy

Revision ID: e8b52d1a3c77
Revises: d7a41c0e9b12
Create Date: 2026-11-30 20:00:00

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e8b52d1a3c77'
down_revision: Union[str, Sequence[str], None] = 'd7a41c0e9b12'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SUFFIX = re.compile(r"\s*\[([A-Za-z]{3})\]\s*$")


def upgrade() -> None:
    with op.batch_alter_table('company', schema=None) as b:
        b.add_column(sa.Column('bank_currency', sa.String(length=3), server_default='', nullable=False))
        b.add_column(sa.Column('vat_bank_currency', sa.String(length=3), server_default='', nullable=False))
    conn = op.get_bind()
    for row in conn.execute(sa.text("SELECT id, bank_account, vat_bank_account FROM company")).fetchall():
        vals = {"id": row[0]}
        for key, raw in (("bank", row[1] or ""), ("vat", row[2] or "")):
            m = _SUFFIX.search(raw)
            vals[key + "_acc"] = _SUFFIX.sub("", raw) if m else raw
            vals[key + "_cur"] = m.group(1).upper() if m else ""
        conn.execute(sa.text(
            "UPDATE company SET bank_account=:bank_acc, bank_currency=:bank_cur, "
            "vat_bank_account=:vat_acc, vat_bank_currency=:vat_cur WHERE id=:id"), vals)


def downgrade() -> None:
    with op.batch_alter_table('company', schema=None) as b:
        b.drop_column('vat_bank_currency')
        b.drop_column('bank_currency')
