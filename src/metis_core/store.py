"""Atomic project, version, and receipt transactions."""

from datetime import timezone
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from .db import WRITE_LOCK, begin_write, check_schema, connect
from .interface import dumps, normalize, rejected

WRITES = frozenset(("create_project", "create_document", "revise_document", "archive_document"))
VERSION_COLS = """d.project_id, d.document_id, d.title, d.doc_type, d.archived_at,
                 v.version_id, v.parent_version_id, v.version_number, v.created_at, v.source_refs,
                 CASE WHEN d.archived_at IS NOT NULL THEN 'archived'
                      WHEN v.version_id = d.current_version_id THEN 'current'
                      ELSE 'historical' END AS state"""
VERSION_JOIN = """FROM metis_core.documents d JOIN metis_core.versions v
                 ON d.project_id = v.project_id AND d.document_id = v.document_id"""


def json_row(row):
    result = {}
    for key, value in row.items():
        if isinstance(value, UUID):
            value = str(value)
        elif key.endswith("_at") and value is not None:
            value = value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        result[key] = value
    return result


def find_project(c, project_id):
    row = c.execute("SELECT project_id FROM metis_core.projects WHERE project_id=%s",
                    (project_id,)).fetchone()
    if row is None:
        rejected("not_found", "Project not found.")


def find_document(c, project_id, document_id):
    row = c.execute(
        """SELECT project_id, document_id, current_version_id, archived_at
             FROM metis_core.documents WHERE project_id=%s AND document_id=%s""",
        (project_id, UUID(document_id)),
    ).fetchone()
    if row is None:
        rejected("not_found", "Document not found.")
    return row


def fetch_version(c, project_id, document_id, version_id):
    params = [project_id, UUID(document_id)]
    if version_id is None:
        match = "AND v.version_id=d.current_version_id AND d.archived_at IS NULL"
    else:
        match = "AND v.version_id=%s"
        params.append(UUID(version_id))
    row = c.execute(
        f"""SELECT {VERSION_COLS}, v.content {VERSION_JOIN}
              WHERE d.project_id=%s AND d.document_id=%s {match}""", params
    ).fetchone()
    if row is None:
        rejected("not_found", "Document version not found.")
    return json_row(row)


def create_project(c, p):
    row = c.execute(
        """INSERT INTO metis_core.projects (project_id, name) VALUES (%s, %s)
             ON CONFLICT (project_id) DO NOTHING RETURNING project_id, name, created_at""",
        (p["project_id"], p["name"]),
    ).fetchone()
    if row is None:
        rejected("conflict", "Project already exists.")
    return {"project_id": row["project_id"], "outcome": "created", "replayed": False}


def insert_version(c, p, doc, version, parent, number):
    c.execute(
        """INSERT INTO metis_core.versions
             (project_id, document_id, version_id, parent_version_id, version_number, content, source_refs)
             VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (p["project_id"], doc, version, parent, number, p["content"], Jsonb(p["source_refs"])),
    )


def create_document(c, p):
    find_project(c, p["project_id"])
    duplicate = c.execute(
        """SELECT 1 FROM metis_core.documents WHERE project_id=%s AND doc_type=%s
             AND title_key=translate(%s, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')""",
        (p["project_id"], p["doc_type"], p["title"]),
    ).fetchone()
    if duplicate:
        rejected("conflict", "A document of this type already has that title.")
    doc, version = uuid4(), uuid4()
    c.execute(
        """INSERT INTO metis_core.documents (project_id, document_id, title, doc_type, current_version_id)
             VALUES (%s, %s, %s, %s, %s)""",
        (p["project_id"], doc, p["title"], p["doc_type"], version),
    )
    insert_version(c, p, doc, version, None, 1)
    return {"project_id": p["project_id"], "document_id": str(doc), "version_id": str(version), "version_number": 1, "outcome": "created", "replayed": False}


def revise_document(c, p):
    row = find_document(c, p["project_id"], p["document_id"])
    if row["archived_at"] is not None:
        rejected("archived", "An archived document cannot be revised.")
    parent = UUID(p["parent_version_id"])
    if parent != row["current_version_id"]:
        rejected("conflict", "The parent is not the current version of this document.")
    version = uuid4()
    num = c.execute(
        """SELECT version_number FROM metis_core.versions
             WHERE project_id=%s AND document_id=%s AND version_id=%s""",
        (p["project_id"], row["document_id"], parent),
    ).fetchone()["version_number"]
    insert_version(c, p, row["document_id"], version, parent, num + 1)
    c.execute(
        "UPDATE metis_core.documents SET current_version_id=%s WHERE project_id=%s AND document_id=%s",
        (version, p["project_id"], row["document_id"]),
    )
    return {"project_id": p["project_id"], "document_id": p["document_id"], "version_id": str(version), "parent_version_id": str(parent), "version_number": num + 1, "outcome": "revised", "replayed": False}


def archive_document(c, p):
    row = c.execute(
        f"""SELECT d.project_id, d.document_id, d.current_version_id AS head_version_id, d.archived_at
              {VERSION_JOIN} WHERE d.project_id=%s AND v.version_id=%s""",
        (p["project_id"], UUID(p["version_id"])),
    ).fetchone()
    if row is None:
        rejected("not_found", "Document version not found.")
    outcome = "already_archived"
    if row["archived_at"] is None:
        row["archived_at"] = c.execute(
            """UPDATE metis_core.documents SET archived_at=clock_timestamp()
                 WHERE project_id=%s AND document_id=%s RETURNING archived_at""",
            (p["project_id"], row["document_id"]),
        ).fetchone()["archived_at"]
        outcome = "archived"
    return {**json_row(row), "outcome": outcome, "replayed": False}


def get_document(c, p):
    return fetch_version(c, p["project_id"], p["document_id"], p["version_id"])


def list_projects(c, p):
    return [json_row(row) for row in c.execute(
        "SELECT project_id, name, created_at FROM metis_core.projects ORDER BY project_id LIMIT %s OFFSET %s",
        (p["limit"], p["offset"]),
    )]


def get_history(c, p):
    find_document(c, p["project_id"], p["document_id"])
    return [json_row(row) for row in c.execute(
        f"""SELECT {VERSION_COLS}, v.content {VERSION_JOIN}
              WHERE d.project_id=%s AND d.document_id=%s
              ORDER BY v.version_number DESC LIMIT %s OFFSET %s""",
        (p["project_id"], UUID(p["document_id"]), p["limit"], p["offset"]),
    )]


def find_documents(c, p, query=False):
    find_project(c, p["project_id"])
    predicates = ["d.project_id=%s"]
    values = [p["project_id"]]
    if not p.get("include_history", False):
        predicates.extend(("d.archived_at IS NULL", "v.version_id=d.current_version_id"))
    if p["doc_type"] is not None:
        predicates.append("d.doc_type=%s")
        values.append(p["doc_type"])
    if query:
        predicates.append("(strpos(d.title, %s) > 0 OR strpos(v.content, %s) > 0)")
        values.extend((p["query"], p["query"]))
    values.extend((p["limit"], p["offset"]))
    where = " AND ".join(predicates)
    return [json_row(row) for row in c.execute(
        f"""SELECT {VERSION_COLS} {VERSION_JOIN}
              WHERE {where}
              ORDER BY d.title_key, d.document_id, v.version_number DESC, v.version_id
              LIMIT %s OFFSET %s""", values,
    )]


def list_documents(c, p):
    return find_documents(c, p)


def search_documents(c, p):
    return find_documents(c, p, query=True)


HANDLERS = {fn.__name__: fn for fn in (
    create_project, list_projects, create_document, revise_document, get_document,
    list_documents, get_history, search_documents, archive_document,
)}


def run_call(operation, payload):
    p = normalize(operation, payload)
    try:
        with connect() as conn:
            if operation not in WRITES:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                check_schema(conn)
                result = HANDLERS[operation](conn, p)
            else:
                # The single owner write lane makes version/head/archive decisions and
                # request admission linearizable across independent local processes.
                begin_write(conn, WRITE_LOCK)
                check_schema(conn)
                request = UUID(p.pop("request_id"))
                canonical = dumps(p)
                receipt = conn.execute(
                    "SELECT operation, payload, result FROM metis_core.receipts WHERE request_id=%s",
                    (request,),
                ).fetchone()
                if receipt:
                    if receipt["operation"] != operation or receipt["payload"] != canonical:
                        rejected("request_conflict", "The request ID belongs to a different operation or payload.")
                    result = {**receipt["result"], "replayed": True}
                else:
                    result = HANDLERS[operation](conn, p)
                    conn.execute(
                        """INSERT INTO metis_core.receipts (request_id, operation, payload, result)
                             VALUES (%s, %s, %s, %s)""",
                        (request, operation, canonical, Jsonb(result)),
                    )
        return result  # No acknowledged response before the transaction commits.
    except (psycopg.Error, ValueError):
        rejected("database_error", "The local PostgreSQL operation could not be completed.")
