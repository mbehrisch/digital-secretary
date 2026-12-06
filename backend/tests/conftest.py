import os
import uuid

import pytest

from app.dao.memory.store import MemoryDatabase

NEO4J_URI = os.environ.get("NEO4J_TEST_URI")


def _neo4j_db():
    from app.dao.neo4j.store import Neo4jDatabase

    db = Neo4jDatabase(
        NEO4J_URI,
        os.environ.get("NEO4J_TEST_USER", "neo4j"),
        os.environ.get("NEO4J_TEST_PASSWORD", "test-password"),
    )
    with db.driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n").consume()
    db.ensure_schema()
    return db


@pytest.fixture(
    params=[
        "memory",
        pytest.param(
            "neo4j",
            marks=[
                pytest.mark.neo4j,
                pytest.mark.skipif(not NEO4J_URI, reason="NEO4J_TEST_URI not set"),
            ],
        ),
    ]
)
def db(request):
    if request.param == "memory":
        yield MemoryDatabase()
    else:
        database = _neo4j_db()
        yield database
        database.close()


@pytest.fixture
def unique():
    return lambda: uuid.uuid4().hex[:8]
