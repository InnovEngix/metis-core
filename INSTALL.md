# Install METIS Core

## 1. Prepare a dedicated database

Use the local PostgreSQL installation you administer. The qualified setup used PostgreSQL 16.15, an ordinary non-superuser login that owns one empty UTF-8 database, and SCRAM password authentication on IPv4 loopback. The role does not need to create roles or databases. Keep fsync enabled. Do not reuse an existing B1, client, production, or shared application database.

Using your normal local PostgreSQL administrator connection, for example:

```sh
createuser --pwprompt --no-superuser --no-createdb --no-createrole metis_owner
createdb --owner=metis_owner --encoding=UTF8 --template=template0 metis_local
```

Use your existing trusted local administrative connection settings for those two commands. Set a unique password when prompted and restrict access to the intended owner. Confirm PostgreSQL listens on `127.0.0.1` at the chosen port. Do not open a non-loopback listener for METIS.

## 2. Install from the source directory

On Linux x86-64 with Python 3.11, from the directory containing `pyproject.toml`:

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r requirements-linux-py311.lock
python -m pip install --no-build-isolation --no-deps .
python -m pip check
```

The two-step install matches qualification. It uses the 34 hashed distributions for the tested Python/platform; the release archive contains the lock, not wheels. Use an approved package index, or an independently held wheelhouse with `--no-index --find-links /absolute/path/to/wheelhouse` for offline installation. Other Python/platform combinations and unlocked installs are not claimed qualified.

## 3. Initialize and connect

```bash
export METIS_DB_PORT=5432 METIS_DB_NAME=metis_local METIS_DB_USER=metis_owner
read -rs -p 'Local METIS password: ' METIS_DB_PASSWORD; printf '\n'
export METIS_DB_PASSWORD
metis-core init
metis-core init
metis-core call list_projects --json '{}'
```

The second initialization should apply no schema changes. Do not clear an incompatible migration ledger to force initialization. Use a new dedicated database instead. Never commit a password or set one in a project config file. The process needs the four variables above; an already-running GUI may not inherit a terminal's environment.

- **Codex:** Copy [the TOML section](examples/codex-config.toml) into the intended project's `.codex/config.toml`, replacing the absolute command path. Follow the normal project trust flow. Use the local installation on the same host as the client.
- **Claude Code:** Copy or merge [the JSON template](examples/claude-mcp.json) into the intended project's `.mcp.json`. Confirm its path and environment, then follow normal interactive approval. This is a supported configuration format, not a native Claude execution result for METIS.

No HTTP service, vector store, API key, or model inference is part of METIS. A client configured with this MCP server receives the trusted owner's application access, including writes. See [security limits](SECURITY.md) before enabling access.
