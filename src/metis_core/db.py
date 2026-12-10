"""Local PostgreSQL connection and versioned schema bootstrap."""

import os

import psycopg
from psycopg.rows import dict_row

from .interface import rejected

SCHEMA = "metis_core"
GENERATION = "metis-core/initial/1"
INIT_LOCK = 0x4D45544953000001
WRITE_LOCK = 0x4D45544953000002
TABLES = ("schema_history", "projects", "documents", "versions", "receipts")

DDL = (
    "CREATE SCHEMA metis_core",
    """CREATE TABLE metis_core.schema_history (
           version integer PRIMARY KEY CHECK (version > 0),
           generation text NOT NULL
       )""",
    """CREATE TABLE metis_core.projects (
           project_id text COLLATE "C" PRIMARY KEY
             CHECK (project_id ~ '^[a-z0-9][a-z0-9_-]{0,127}$'),
           name text NOT NULL,
           created_at timestamptz NOT NULL DEFAULT clock_timestamp()
       )""",
    """CREATE TABLE metis_core.documents (
           project_id text COLLATE "C" NOT NULL REFERENCES metis_core.projects,
           document_id uuid NOT NULL UNIQUE,
           title text COLLATE "C" NOT NULL,
           title_key text COLLATE "C" GENERATED ALWAYS AS
             (translate(title, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')) STORED,
           doc_type text COLLATE "C" NOT NULL CHECK (doc_type IN
             ('architecture','decision','spec','config','schema','transfer','runbook','reference','other')),
           current_version_id uuid NOT NULL,
           archived_at timestamptz,
           PRIMARY KEY (project_id, document_id)
       )""",
    """CREATE TABLE metis_core.versions (
           project_id text COLLATE "C" NOT NULL,
           document_id uuid NOT NULL,
           version_id uuid NOT NULL UNIQUE,
           parent_version_id uuid,
           version_number bigint NOT NULL CHECK (version_number > 0),
           content text COLLATE "C" NOT NULL,
           source_refs jsonb NOT NULL CHECK
             (jsonb_typeof(source_refs) = 'array' AND jsonb_array_length(source_refs) <= 32),
           created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
           PRIMARY KEY (project_id, document_id, version_id),
           UNIQUE (project_id, document_id, version_number),
           UNIQUE (project_id, document_id, parent_version_id),
           CHECK ((version_number = 1) = (parent_version_id IS NULL)),
           FOREIGN KEY (project_id, document_id)
             REFERENCES metis_core.documents (project_id, document_id),
           FOREIGN KEY (project_id, document_id, parent_version_id)
             REFERENCES metis_core.versions (project_id, document_id, version_id)
       )""",
    """ALTER TABLE metis_core.documents ADD CONSTRAINT documents_current_version
           FOREIGN KEY (project_id, document_id, current_version_id)
             REFERENCES metis_core.versions (project_id, document_id, version_id)
             DEFERRABLE INITIALLY DEFERRED""",
    "CREATE INDEX documents_filter ON metis_core.documents (project_id, doc_type)",
    """CREATE TABLE metis_core.receipts (
           request_id uuid PRIMARY KEY,
           operation text NOT NULL,
           payload text COLLATE "C" NOT NULL,
           result jsonb NOT NULL,
           created_at timestamptz NOT NULL DEFAULT clock_timestamp()
       )""",
)


def connection_parameters(env=None):
    env = os.environ if env is None else env
    if "PGSERVICE" in env:
        rejected("invalid_configuration", "Unset PGSERVICE before using this store.")
    names = ("METIS_DB_PORT", "METIS_DB_NAME", "METIS_DB_USER", "METIS_DB_PASSWORD")
    values = []
    for name in names:
        value = env.get(name)
        if not value or "\x00" in value:
            rejected("invalid_configuration", f"Set {name} to a nonempty value without NUL.")
        values.append(value)
    port, name, user, password = values
    if len(port) > 5 or not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        rejected("invalid_configuration", "METIS_DB_PORT must be an integer from 1 to 65535.")
    return {"host": "127.0.0.1", "hostaddr": "127.0.0.1", "port": str(int(port)),
            "dbname": name, "user": user, "password": password, "connect_timeout": 5,
            "application_name": "metis-core", "client_encoding": "UTF8",
            "sslmode": "disable", "gssencmode": "disable",
            "options": "-c search_path=pg_catalog -c TimeZone=UTC -c synchronous_commit=on"}


def connect():
    return psycopg.connect(**connection_parameters(), row_factory=dict_row)


def begin_write(conn, lock):
    conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED READ WRITE")
    conn.execute("SET LOCAL synchronous_commit = on")
    if conn.execute("SHOW fsync").fetchone()["fsync"] != "on":
        rejected("unsafe_database", "The dedicated database must have fsync enabled.")
    conn.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (lock,))


def check_schema(conn):
    exists = conn.execute("SELECT to_regnamespace(%s) IS NOT NULL AS present", (SCHEMA,)).fetchone()
    if not exists["present"]:
        rejected("not_initialized", "Run metis-core init against the dedicated database.")
    rows = conn.execute(
        """SELECT relname, relpersistence FROM pg_class
             WHERE relnamespace = to_regnamespace(%s) AND relkind = 'r'""", (SCHEMA,)
    ).fetchall()
    if {row["relname"]: row["relpersistence"] for row in rows} != {table: "p" for table in TABLES}:
        rejected("incompatible_schema", "The store schema is occupied or inconsistent.")
    try:
        history = conn.execute(
            "SELECT version, generation FROM metis_core.schema_history ORDER BY version"
        ).fetchall()
    except psycopg.Error:
        rejected("incompatible_schema", "The store migration history is unreadable.")
    if history != [{"version": 1, "generation": GENERATION}]:
        rejected("incompatible_schema", "The store migration history is not recognized.")


def init():
    try:
        with connect() as conn:
            begin_write(conn, INIT_LOCK)
            if conn.execute("SHOW server_encoding").fetchone()["server_encoding"] != "UTF8":
                rejected("unsafe_database", "The dedicated database must use UTF8 encoding.")
            exists = conn.execute(
                "SELECT to_regnamespace(%s) IS NOT NULL AS present", (SCHEMA,)
            ).fetchone()["present"]
            if not exists:
                for stmt in DDL:
                    conn.execute(stmt)
                conn.execute("INSERT INTO metis_core.schema_history VALUES (1, %s)", (GENERATION,))
            check_schema(conn)
        return {"applied_now": [] if exists else [GENERATION], "schema_version": 1}
    except (psycopg.Error, ValueError):
        rejected("database_error", "The local PostgreSQL schema could not be initialized.")
