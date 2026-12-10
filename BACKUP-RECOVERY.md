# Back up, restore, and check

Use PostgreSQL tooling compatible with the server version. A backup contains the project's text, references and request history; restrict it as you would the database itself. Use your local password prompt or an approved PostgreSQL credential mechanism, not a password on the command line.

```sh
umask 077
pg_dump -W -h 127.0.0.1 -p "$METIS_DB_PORT" -U "$METIS_DB_USER" \
  -Fc --no-owner -f metis-local.dump "$METIS_DB_NAME"
```

Under the local database administrator, create a separate empty UTF-8 database owned by the intended dedicated login. Restore into that **new** database, never onto the source:

```sh
pg_restore -W -h 127.0.0.1 -p "$METIS_DB_PORT" -U "$METIS_DB_USER" \
  --no-owner --exit-on-error --dbname=metis_restore_check metis-local.dump
```

Use a clean subprocess with `METIS_DB_NAME=metis_restore_check` and the same local role and connection inputs. Run `metis-core init`; it should apply no migration. Check known explicit versions, current project state and attached references. In an isolated restore rehearsal, retry a known accepted write using its original operation, UUID and unchanged input and confirm that it returns the accepted IDs and `replayed: true` rather than a second change.

The backup is a consistent snapshot, not a recovery guarantee for subsequent writes. The bounded qualification covered a normal PostgreSQL restart, reply delivery failure, rollback before receipt storage, and restore of a synthetic snapshot. It does not cover power loss, unrelated storage corruption, availability targets, or production recovery.
