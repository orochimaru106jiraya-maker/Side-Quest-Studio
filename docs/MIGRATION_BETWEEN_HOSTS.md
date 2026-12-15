# Switch hosts or recover a database

1. Record the current database path, bot application ID, provider configuration, and enabled intents. The new host needs the same Discord bot identity to use the existing panels. Enter its token through the new host’s private settings.
2. Stop the old worker for the final cutover. An online SQLite backup is consistent, but later writes on the old worker would belong to a different history.
3. On the old host, run `python -m core.backup export /path/to/cosmic.db /private/transfer/cosmic-export.db`. Select a new export filename each time. The command includes committed WAL data, checks SQLite integrity and refuses to overwrite an existing destination.
4. Transfer that snapshot and the database’s sibling `transcripts/` directory privately. Compare file checksums on both hosts. Keep the old host and its backup available until verification is complete.
5. On the new host, run `python -m core.backup import /private/transfer/cosmic-export.db /persistent/new-cosmic.db`. Put transcripts in `/persistent/transcripts/`. Point `DATABASE_PATH` at the new file. The importer accepts a fresh destination. It preserves existing databases.
6. Start one worker. On startup it opens the database, applies any pending migrations, and registers stored interactive panels. Before a schema upgrade it creates a snapshot in the adjacent `backups/` directory. A newer unsupported schema stops startup.
7. Verify a saved prefix, active warnings, staff restrictions, an existing ticket panel, ticket statistics and the configured logging destination. Export and read one transcript. If recovery is needed, stop the new worker, retain its database for inspection and restart the old one or select a verified backup on its own fresh path.

A database backup captures bot records and stored permission snapshots. Discord owns live channel contents. Export ticket transcripts before deleting channels. Copying only a live SQLite main file can lose transactions still in its WAL.

## Voice storage in schema 9

Take a private snapshot of schema 8 before upgrading. The worker also saves a pre-migration backup and applies the additive migration and version bump in a single transaction. A failed migration rolls back and can be retried. Run the local preflight on the migrated copy. Keep one worker and the same Discord application. To roll back, stop the worker and restore the schema 8 snapshot to a new path with the old worker. Review Discord changes made since that snapshot before resuming cleanup.

- `voice_rooms.revision` starts at zero. Existing owners, lobby IDs, privacy baselines, configuration and controls remain intact.
- `settings` holds the existing lobby and panel mappings. The new `voice_receipts` section records guild, channel, lobby and initial owner for JTC provenance. The migration trusts the previous JTC-only room inventory. Check that inventory against Discord before deploying a restored or manually modified database. The current owner always comes from `voice_rooms`.
- `voice_operations` stores a unique token, guild and operation key, kind, returned Discord ID, JSON intent, attempt count, retry deadline, creation time and error. For publication the returned ID identifies the message. Other work refers to a room. Completing a change records history and removes its journal entry together. The SQLite-only transactions use an isolated connection so unrelated async commands cannot join them.
- Keep the complete database, including pending operations and settings. Discord calls occur outside SQLite transactions. Review [voice recovery](VOICE_RECOVERY.md) after a restore.
