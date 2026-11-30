from alembic.config import Config
from alembic.script import ScriptDirectory


def test_single_alembic_head():
    heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
    assert len(heads) == 1, heads
