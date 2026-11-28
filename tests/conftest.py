import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth import hash_password  # noqa: E402

os.environ["INVOICE_ADMIN_PASSWORD_HASH"] = hash_password("test-pass")
os.environ["INVOICE_ADMIN_USER"] = "admin"


@pytest.fixture
def db(tmp_path, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from app import db as dbmod
    from app.db import Base, make_engine
    import app.models  # noqa: F401

    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(dbmod, "SessionLocal", Session)
    session = Session()
    yield session
    session.close()


@pytest.fixture
def company(db):
    from app.services.invoices import get_company
    c = get_company(db)
    c.name, c.nip, c.street, c.postal_code, c.city = "TEST HAFT", "6221473941", "ul. Testowa 1", "63-440", "Radłów"
    c.bank_name, c.bank_account, c.issuer_name = "mBank", "09114020040000350281297628", "Jan Test"
    c.place_of_issue = "Radłów"
    db.commit()
    return c


@pytest.fixture
def buyer(db):
    from app.models import Contractor
    b = Contractor(name="West Frost sp. z o.o.", nip="6222697335", street="Krotoszyńska 161",
                   postal_code="63-400", city="Ostrów Wlkp")
    db.add(b)
    db.commit()
    return b


@pytest.fixture
def client(db, company):
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.db import get_db
    from app.main import app

    settings.admin_password_hash = os.environ["INVOICE_ADMIN_PASSWORD_HASH"]

    def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def logged_in(client):
    r = client.post("/login", data={"username": "admin", "password": "test-pass", "next": "/"}, follow_redirects=False)
    assert r.status_code == 303
    return client
