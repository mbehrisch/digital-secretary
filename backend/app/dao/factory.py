"""Picks the store from the settings. The only place that names an implementation."""

from __future__ import annotations

from app.config import Settings


def build_store(settings: Settings):
    if settings.store == "neo4j":
        from app.dao.neo4j.store import Neo4jDatabase

        db = Neo4jDatabase(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_secret())
        db.ensure_schema()
        return db
    from app.dao.memory.store import MemoryDatabase

    return MemoryDatabase()
