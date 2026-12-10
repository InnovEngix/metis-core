# Save and recover a project decision

Start with the fresh local install in [INSTALL.md]. The following UUIDs make the examples repeatable in that test database. Use fresh UUIDs for unrelated writes; never reuse an already accepted ID for different input.

```sh
metis-core call create_project --json '{"project_id":"build-notes","name":"Build notes","request_id":"c211b603-1640-4e1f-baa6-1b359563b738"}'
metis-core call create_document --json '{"project_id":"build-notes","title":"Build retry policy","doc_type":"decision","content":"Retry only if the build queue reports a transient failure.","source_refs":[{"reference":"local:synthetic/build-transient-example"}],"request_id":"579e622c-d140-4460-8a55-984aaaf0ec8f"}'
metis-core call list_documents --json '{"project_id":"build-notes"}'
```

Record the returned `document_id` and `version_id`. From a new connected native MCP client, call `list_documents` for `build-notes`, then `get_document` with that project ID and logical document ID. Confirm the exact text, version ID and reference match the CLI write. `metis-core schema get_document` lists the input fields. For a revision, call `revise_document` with the existing document ID, the current `version_id` passed as `parent_version_id`, new content and a fresh request UUID. `get_history` and an explicit `get_document` version expose the original version. Use test data for first use.

An archived document is hidden from default current lookup, list and search, but its history is retained and can remain visible in historical retrieval. The source reference is text you provided, not proof that METIS visited or verified it.
