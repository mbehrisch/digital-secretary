"""All Cypher used by the app lives in this file. Labels and relationship types
cannot be query parameters, so they are filled in from the fixed tables in
app/dao/schema.py, never from user input."""

from __future__ import annotations

from app.dao.schema import LABELS, REL_FIELDS, Rel
from app.domain.models import Node


def _pattern(rel: Rel, other: str) -> str:
    if rel.outgoing:
        return f"(n)-[:{rel.type}]->({other}:{rel.target})"
    return f"({other}:{rel.target})-[:{rel.type}]->(n)"


def projection(model: type[Node]) -> str:
    """n {.*, thread_id: head([(n)-[:IN_THREAD]->(t:Thread) | t.id]), ...}"""
    parts = [".*"]
    for field, rel in REL_FIELDS.get(model, {}).items():
        parts.append(f"{field}: head([{_pattern(rel, 't')} | t.id])")
    return "n {" + ", ".join(parts) + "}"


def constraints() -> list[str]:
    return [
        f"CREATE CONSTRAINT {label.lower()}_id IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE"
        for label in LABELS.values()
    ] + [
        "CREATE INDEX deadline_due IF NOT EXISTS FOR (n:Deadline) ON (n.due)",
        "CREATE INDEX document_sha IF NOT EXISTS FOR (n:Document) ON (n.sha256)",
        "CREATE INDEX reference_value IF NOT EXISTS FOR (n:Reference) ON (n.kind, n.value)",
        "CREATE INDEX item_status IF NOT EXISTS FOR (n:Item) ON (n.status)",
        "CREATE INDEX item_external IF NOT EXISTS FOR (n:Item) ON (n.source, n.external_id)",
        "CREATE INDEX model_run_created IF NOT EXISTS FOR (n:ModelRun) ON (n.created_at)",
        # One deadline per rule, entity and period, even if the API and the worker
        # apply the rules at the same moment: the second transaction fails and the
        # next run finds the deadline there.
        "CREATE CONSTRAINT deadline_rule_key IF NOT EXISTS "
        "FOR (n:Deadline) REQUIRE n.rule_key IS UNIQUE",
    ]


def create(model: type[Node]) -> str:
    return f"CREATE (n:{LABELS[model]}) SET n = $props"


def exists_any() -> str:
    return "MATCH (n {id: $id}) RETURN count(n) AS c"


def get(model: type[Node]) -> str:
    return f"MATCH (n:{LABELS[model]} {{id: $id}}) RETURN {projection(model)} AS n"


def replace_props(model: type[Node]) -> str:
    return f"MATCH (n:{LABELS[model]} {{id: $id}}) SET n = $props RETURN count(n) AS c"


def clear_rel(model: type[Node], rel: Rel) -> str:
    if rel.outgoing:
        pat = f"(n)-[r:{rel.type}]->(:{rel.target})"
    else:
        pat = f"(:{rel.target})-[r:{rel.type}]->(n)"
    return f"MATCH (n:{LABELS[model]} {{id: $id}}) MATCH {pat} DELETE r"


def set_rel(model: type[Node], rel: Rel) -> str:
    edge = f"(n)-[:{rel.type}]->(t)" if rel.outgoing else f"(t)-[:{rel.type}]->(n)"
    return (
        f"MATCH (n:{LABELS[model]} {{id: $id}}) MATCH (t:{rel.target} {{id: $target}}) "
        f"MERGE {edge} RETURN count(t) AS c"
    )


def delete(model: type[Node]) -> str:
    return f"MATCH (n:{LABELS[model]} {{id: $id}}) DETACH DELETE n RETURN count(*) AS c"


def list_(model: type[Node], filters: dict[str, object]) -> tuple[str, dict[str, object]]:
    rels = REL_FIELDS.get(model, {})
    where: list[str] = []
    params: dict[str, object] = {}
    for i, (field, value) in enumerate(sorted(filters.items())):
        p = f"f{i}"
        if field in rels:
            rel = rels[field]
            if value is None:
                where.append(f"NOT EXISTS {{ {_pattern(rel, 't')} }}")
            else:
                where.append(f"EXISTS {{ MATCH {_pattern(rel, 't')} WHERE t.id = ${p} }}")
                params[p] = value
        elif value is None:
            where.append(f"n.`{field}` IS NULL")
        else:
            where.append(f"n.`{field}` = ${p}")
            params[p] = value
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    q = (
        f"MATCH (n:{LABELS[model]}){clause} "
        f"RETURN {projection(model)} AS n ORDER BY n.created_at, n.id"
    )
    return q, params


def link(from_label: str, rel: Rel) -> str:
    return (
        f"MATCH (a:{from_label} {{id: $a}}) MATCH (b:{rel.target} {{id: $b}}) "
        f"MERGE (a)-[:{rel.type}]->(b) RETURN count(b) AS c"
    )


def linked(from_label: str, rel: Rel, model: type[Node]) -> str:
    return (
        f"MATCH (:{from_label} {{id: $a}})-[:{rel.type}]->(n:{rel.target}) "
        f"RETURN {projection(model)} AS n ORDER BY n.created_at, n.id"
    )


def documents_for_thread(doc_model: type[Node]) -> str:
    return (
        "MATCH (n:Document)-[:PART_OF]->(:Item)-[:IN_THREAD]->(:Thread {id: $thread_id}) "
        f"RETURN {projection(doc_model)} AS n ORDER BY n.created_at, n.id"
    )


def references_for_thread(ref_model: type[Node]) -> str:
    return (
        "MATCH (n:Reference)-[:IDENTIFIES]->(:Document)-[:PART_OF]->(:Item)"
        "-[:IN_THREAD]->(:Thread {id: $thread_id}) "
        f"WITH DISTINCT n RETURN {projection(ref_model)} AS n ORDER BY n.created_at, n.id"
    )


def deadlines_between(model: type[Node], with_status: bool) -> str:
    status = " AND n.status = $status" if with_status else ""
    return (
        f"MATCH (n:Deadline) WHERE n.due >= $start AND n.due <= $end{status} "
        f"RETURN {projection(model)} AS n ORDER BY n.due, n.created_at, n.id"
    )


def model_usage_between() -> str:
    return (
        "MATCH (n:ModelRun) WHERE n.created_at >= $start AND n.created_at < $end "
        "RETURN count(n) AS runs, coalesce(sum(n.input_tokens), 0) AS input_tokens, "
        "coalesce(sum(n.output_tokens), 0) AS output_tokens, "
        "coalesce(sum(n.cost_usd), 0.0) AS cost_usd"
    )
