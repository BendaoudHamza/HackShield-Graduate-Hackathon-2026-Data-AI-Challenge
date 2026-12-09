import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from claimshield.api import app
from claimshield.db import session


@pytest.fixture
def intake_db():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a migrated test database")
    engine = create_engine(url)
    with engine.connect() as connection, connection.begin() as transaction:
        def test_session():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db
        app.dependency_overrides[session] = test_session
        try:
            yield TestClient(app,headers={"Authorization":"Bearer local-regression-fixture"}), connection
        finally:
            app.dependency_overrides.pop(session)
            transaction.rollback()
    engine.dispose()

@pytest.fixture(scope="session",autouse=True)
def synthetic_grant():
    import hashlib, json
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("INVESTIGATOR_GRANTS_JSON",json.dumps({"regression":{"sha256":hashlib.sha256(b"local-regression-fixture").hexdigest(),"claims":["*"],"reviewer":True}}))
        yield
