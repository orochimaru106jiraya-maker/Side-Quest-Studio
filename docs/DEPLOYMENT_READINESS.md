# Milestone 2.5 production outage and deployment readiness

## Findings

| Area | Verified | Production evidence still needed |
| --- | --- | --- |
| Worker and dependencies | The Procfile and Railway config both start `python -u main.py`. The worker uses Discord Gateway and SQLite. Local checks ran on Linux with Python 3.12.14, discord.py 2.6.4, aiosqlite 0.21.0, python-dotenv 1.1.1, and aiohttp 3.14.5. | Active hosting provider, deployed revision, actual start command, and installed dependency versions. The historical traceback shows Python 3.12 under `/app/.venv`, which alone cannot identify the provider or package versions. |
| Configuration | Host variables take precedence over the optional checkout-root `.env`. Startup validates the sync mode, ID format, prefix, timezone, log level, presence flag, and database path when Railway supplies a volume mount. | Host variable names and presence only. The worker logs a revision if the host supplies a Git SHA. Compare that with the release. |
| Discord | The worker requests Guilds, Guild Members, and Message Content, plus feature intents. Presences are opt-in. Startup checks the authenticated application ID when configured and flags a configured Interactions Endpoint URL. | Application ID, installed guild, Developer Portal switches, Guild Install scopes, and effective permissions and role hierarchy in the intended guild. |
| SQLite and storage | Schema migrations, SQLite backup and restore, integrity checks, and a lock held through managed shutdown are covered offline. The read-only preflight checks schema, tables, integrity and foreign keys. | Actual database path, persistent volume mount, write access, backup location, and retention across a host restart. |
| Registration | The previous worker always bulk-synced globally in `setup_hook`. The updated default reads the remote inventory and compares command roots and option shapes. Writes require an explicit scope and application ID. | The production application’s current global and guild inventories, stale entries, and command visibility in Discord. |

The earlier console excerpt reported a login, 73 synchronized application command roots, a gateway connection, and zero guilds. In that excerpt, `ticket panel` subsequently reached its Python callback and raised `Unknown category: 789`. The failing line and message match `e52011a:cogs/tickets.py:256`, before the category fix in `b7f3631`. The traceback establishes a rejected category lookup and demonstrates that a slash callback executed at least once. The zero-guild message is a separate signal to check installation and application identity.

The historical excerpt has no deployment ID or timestamps linking those events to the later report that every command was failing. The production build and runtime logs, Developer Portal settings, and installed-guild list were unavailable here. The root cause of the broader outage remains unresolved. The production token and a dedicated test application were unavailable in the development environment. No Discord login, command sync, guild mutation, or production deploy was performed for this milestone.

### Read the next host log

| Observed signal | What to check |
| --- | --- |
| Missing token or login rejection | The host’s private token setting and which Discord application it belongs to. |
| Privileged intent rejection or gateway close 4014 | Server Members and Message Content in the Developer Portal. Check Presence if the worker requests it. |
| Login and `event=no_guilds` | The authenticated application ID and Guild Install in the target server. |
| Prefix works, slash interactions are missing | The Interactions Endpoint URL, app installation, registered scope, and member/channel app command access. |
| Slash works, prefix is silent | Message Content Intent in the portal, the persisted per-guild prefix, and View Channel and Send Messages in the test channel. |
| `event=command_read_failed`, forbidden sync, or stale roots | Compare the app ID, intended scope, installation, and local and remote inventory. Stale client routes can also persist during command propagation. |
| The bot replies with a permission denial | Check the caller’s guild permissions, channel overrides, and configured command roles. For role actions, check the bot’s Manage Roles permission and highest-role position. |
| Earlier settings disappeared | Compare the effective `DATABASE_PATH` and volume mount to the last known working deployment. Inventory backups before restoring anything. |

## Dedicated test guild

1. Create a separate private Discord application and bot. Install it only in a dedicated test guild you administer. Use Guild Install with both `bot` and `applications.commands`. Leave the Interactions Endpoint URL empty so the Gateway receives interactions.
2. Enable Server Members and Message Content Intent in the Discord Developer Portal. Enable Presence Intent only if launching with `ENABLE_PRESENCES=true`. Create a test text channel and a regular test role. Give the app View Channel, Send Messages, Embed Links, and Read Message History in that channel. Give the tester Use Application Commands. Add additional bot permissions only for the capability being tested. Manage Roles and a higher bot role are needed for role administration.
3. Deploy the candidate revision to a separate worker with an empty persistent test database. Set `DISCORD_TOKEN` privately to the test bot token, `EXPECTED_APPLICATION_ID` to the test app ID, `TEST_GUILD_ID` to the test guild ID, and `COMMAND_SYNC_MODE=guild`. Optionally set `DEPLOY_REVISION` to the exact Git SHA if the platform does not provide it. Keep one worker per bot token.
4. Run `python -m core.health --allow-new-database` before first startup. This checks local prerequisites and reports whether the token is configured. It makes zero Discord requests. Start `python -u main.py`. Review `event=discord_application`, `event=extensions_loaded`, `event=command_inventory`, and `event=gateway_ready`. The worker checks that the test app belongs to exactly the named test guild before allowing it to sync there.
5. Run `python -m core.health` after startup. Expect `database.status=ok` and the current schema version. This check reads the configured SQLite database and calls out missing, old, or damaged storage. It does not initialize or migrate a database. Gateway readiness comes from the running worker and a command response.

### Live checklist

Record the candidate SHA, test app ID, test guild ID, worker version, pass or fail, and relevant log lines. Keep tokens and private message contents out of the report.

| Check | Action | Pass condition |
| --- | --- | --- |
| Login and installation | Inspect the startup log and the test guild’s member list. | Expected app ID, exactly one guild, gateway ready event. |
| Guild slash sync | Open the picker and run `/info ping`, then `/help`. | Both commands come from the test app and return one private response each. One sync writes only the guild scope. An unchanged second launch skips the write. |
| Prefix | Run `!calc 6*7` using the test guild’s prefix. | The bot replies with `42` in the test channel. |
| Invalid input | Run `/utility calc expression:1/0`. | A private validation error replaces the deferred response. |
| Permission denial | As an ordinary member, run the read-only `!role @TestRole` or invoke a read-only command restricted by `/commandrole` in staging. | The built-in or configured permission denial is shown. A command hidden by Discord’s native permissions is recorded separately. |
| SQLite | Change the test guild prefix with `/prefix`, restart the test worker, and use the new prefix. | The change survives restart, preflight still passes, and `event=shutdown_complete` appears for a graceful stop. Restore the original test prefix with `/prefix`. |
| Backup and recovery | Export the test database to a new filename, restore it to a second new path, and run the preflight against that restored database. | The SQLite snapshot passes integrity checks and the saved test setting is present. |

Keep automated checks to read-only Discord commands and disposable settings. Destructive moderation, nuke, emergency lockdown, ticket deletion, and mass role changes are outside this live checklist.

## Registration and release controls

- **`verify`** is the default. It reads the global inventory, or the test-guild inventory when `TEST_GUILD_ID` is set. It reports missing, unrecognized, and stale roots. A read failure logs the HTTP status and Discord code while leaving prefix startup available.
- **`guild`** writes only the guarded test-guild scope. Use a separate test app and avoid globally registering it. A guild registration can shadow a global route of the same name for that app. Guild registration removes global propagation time from the staging test.
- **`global`** is an explicitly authorized production registration operation. It requires `EXPECTED_APPLICATION_ID` and an unset `TEST_GUILD_ID`. If the populated inventory has unfamiliar root names or command types, the worker stops before the bulk write. Review those commands in Discord with the application owner. When all roots and invocation shapes already match, the worker skips the write. A sync may update recognized roots and their nested routes. Global clients can display an older command definition during propagation.
- Check the guild’s Integrations page for command visibility, overrides, and other installed applications. Native command permission visibility and runtime permission enforcement apply independently of the inventory comparison.

For release, keep the candidate in the test guild until the checklist passes. Confirm the production host is running the intended revision and back up the production database and the adjoining `transcripts/` directory privately before cutover. Use SQLite’s online backup command from the existing [backup and recovery guide](MIGRATION_BETWEEN_HOSTS.md). Restore any backup to a new path and verify it before switching the worker. Keep a retained baseline copy outside the worker volume. Stop the previous worker before the new one starts with the same token. Start in `verify` to inspect the production registration inventory. Any production global sync needs a deliberate approval after that review. After an approved sync, leave normal worker startup in `verify`.

## Local result

All 62 automated tests passed, including the existing prefix and slash execution matrix. The dependency check, Python compilation, and lint also passed. The new tests cover validated configuration, identity and test-guild membership gates, read-only startup verification, matching and unknown remote roots, the guild-only sync boundary, endpoint and scope failures, database preflight, and SIGTERM cleanup with the lock held until the database and client close. These are offline tests. The Milestone 2 [command matrix](COMMAND_EXECUTION.md) continues to record live paths as blocked.

## Milestone 4 rollout

The candidate loads 17 extensions and 77 slash command roots with SQLite schema version 6. Keep the worker in `verify` pending a deployment decision. Use the dedicated app and scoped test guild above to test the new command shapes. A production release still requires separate authorization for global registration changes.

| Staging workflow | What to verify |
| --- | --- |
| Tickets | Publish an existing saved category, open a disposable ticket, add a second member, and confirm that closing blocks ordinary messages and thread posts. Reopen and confirm original member permissions are restored. Use the transcript action with test text and inspect its private delivery. |
| Voice | Supply a permanent lobby and bot access to the destination category. Join it with two disposable test accounts, adjust room size, make the room private, and transfer ownership between occupants. Allow the tracked room to empty and check cleanup. |
| Giveaways | Use a low-stakes free-entry test prize. Verify duplicate clicks make one entry, restart the staging worker, wait for expiry, and check the recorded draw. Reroll with extra entrants and confirm previous winners are excluded. |
| Notification providers | Use staging credentials and one test subscription per provider. Confirm a Twitch stream or new YouTube upload sends one announcement in the selected channel. |
| Migration | Back up the policy and ticket database, migrate a staging copy, run preflight, and verify existing policies against prefix and slash commands. Retain the schema-5 backup for rollback to Milestone 3. |

See the [Milestone 4 configuration guide](MILESTONE_4.md) for permission requirements, storage and workflow limitations.

## Milestone 5 rollout

SQLite preflight expects schema version 7. Verify the candidate against a staging copy of the schema-6 database and keep its backup for rollback. Use the dedicated, scoped test app from this runbook for slash command registration.

1. Run `.role setup` under the default prefix and `/role setup`. The prefix command opens a button to launch a private editor. Check that earlier `/commandrole` assignments are present.
2. Use a disposable role and a read-only command such as `/info ping`. Compare role access, category fallback, and command overrides through prefix and slash dispatch.
3. Use two disposable text channels and a thread. Confirm that allow lists operate across inherited scopes, a block entry wins, and the interface exclusions affect the intended invocation.
4. Confirm that an owner can reopen the editor and clear the test overrides. Restart the staging worker and verify that any deliberately retained test rule persists.

[Role and channel configuration guide](COMMAND_PERMISSIONS.md)

## Milestone 6 voice staging

Run preflight against schema 8 after migrating a staging copy. Retain the schema-7 snapshot for rollback. In the dedicated test guild, configure two disposable lobbies, publish one Midnight panel for each, and join both lobbies. Check room defaults, duplicated voice events, ownership transfer, independent lock and hide settings, waiting admission, panel recovery after restart, and cleanup limited to empty tracked rooms. Exercise the click, selector and modal responses with test users who have different roles. [Voice setup and permissions](VOICE_CONTROL_PANEL.md)

## Milestone 6.5 voice recovery

Use the dedicated staging application above. Back up a schema 8 copy, migrate it to schema 9, check database health and review the old room inventory before connecting a worker. Rehearse on disposable test rooms only. The worker subscribes to the standard Guild Scheduled Events gateway intent so cleanup can protect rooms used by an event. It pauses cleanup on gateway disconnect. The setup arguments are now optional for staff inspection. Keep production registration in read-only `verify` mode. No global synchronization is part of verification.

| Dedicated test guild check | Expected result |
| --- | --- |
| Run prefix and slash voice setup without options as a manager and as an ordinary member. | Only authorized staff can open the private report. Check that revoking access before confirmation stops recovery. |
| Configure two lobbies. Join, disconnect and rejoin. Restart the single staging worker. | Each eligible user gets one room per trigger. Owners and panel references survive. No replacement messages appear. |
| Exercise all 16 buttons with disposable accounts. Cancel and confirm transfers, let the owner leave and try Claim. | Confirmations precede ownership changes. Old dialogs and unauthorized users are rejected. Discord access agrees with the displayed owner. |
| Change an access bit on a test room and inspect the report. Restore the approved bit and refresh. | The discrepancy appears without an automatic overwrite. Other role settings remain intact. |
| Withhold Manage Channels in a disposable room, empty it and inspect cleanup. Restore permission and retry. | The failed room remains recorded. Only the verified empty room is removed. A nearby ordinary voice channel remains unchanged. |
| Remove a disposable panel message, restart, inspect and run voice publish twice. | The report flags the missing message. A deliberate publication restores it once. |

Record worker SHA, guild ID, test outcome and sanitized logs. The [staff guide](VOICE_RECOVERY.md) describes ambiguous requests and recovery limits. Offline fault injection does not establish live Discord behavior.
