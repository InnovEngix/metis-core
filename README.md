# METIS Core

A local, versioned record of project decisions, notes and evidence references. Write from the command line, then recover the same project state in a new coding-client session over MCP. You provide a dedicated PostgreSQL database. The store does not require an AI account or hosted service.

- Keep immutable document versions with exact text, lineage and attached source references.
- Search or list current project records, or retrieve a particular version and its history.
- Archive a document without deleting its versions. If a write reply is lost, retry with the same request ID and unchanged input.
- Use the same nine operations through the CLI or an MCP stdio client.

**Start here:** [Install](INSTALL.md) · [First project](FIRST-PROJECT.md) · [Backup and restore](BACKUP-RECOVERY.md) · [Security and limitations](SECURITY.md).

The initial release is for one trusted developer on a fresh dedicated PostgreSQL installation. Verified on Linux x86-64 with CPython 3.11.17 and PostgreSQL 16.15. The native Codex configuration was exercised with Codex 0.171.0. Claude Code has a documented stdio template, not a verified native-client claim. No migration from earlier private installations is supported.
