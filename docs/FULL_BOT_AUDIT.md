# Milestone 7 whole-bot audit

The clean starting branch was `work` at `29e392c`. All 136 existing offline tests passed. Milestone 6.5 is present, including schema 9, creation receipts, persistent voice operations, the 16-control Midnight view and staff recovery. Earlier milestone counts in historical reports describe their respective revisions.

## Priorities before implementation

| Priority | Files or subsystem | Finding |
| --- | --- | --- |
| High | `cogs/tickets.py` | On ready, an empty channel cache lookup marks a ticket deleted without asking Discord. A temporary miss can lose active tracking. |
| High | `cogs/management.py` | The expiry loop clears due temporary grants when a member is absent from cache. A missing member can retain a temporary role. |
| High | `cogs/command_permissions.py`, `core/permissions.py`, `cogs/management.py` | Role setup and commandrole share an editor, native gates and guild-scoped rules. There is no staff-focused navigation or member-specific permission preview. Reuse those rules and keep ticket staff, authority, bot access and hierarchy independent. |
| High | `core/storage.py`, command inventory, message and voice listeners | No progression tables, XP, level or leaderboard commands exist. Activity roles track Discord presence. Voice Management owns JTC. Neither measures eligible participation. An ordinary role can itself authorize bot commands or ticket access, so reward validation must include bot-defined authority. |
| Medium | `cogs/notifications.py`, `cogs/utilities.py`, `cogs/administration.py` | Subscription decoding outside the polling error boundary and malformed timer records can interrupt future jobs. An announcement send failure escapes its listener. |
| Medium | `cogs/administration.py`, `cogs/help.py`, `main.py` | The dashboard runs real commands through prefix parsing. Its modal checks Administrator but does not re-evaluate the dashboard entry policy on submission. Discovery uses live categories and aliases. Discord select menus have a 25-option ceiling. |
| Deployment blocker | `core/deployment.py`, `main.py`, host configuration | Python 3.12 worker, read-only registration default, guarded test-guild sync and single-worker SQLite lock are present. No private Discord staging identity, installed test guild or connected deployment account was available at audit time. |

## Review coverage

Inspected the tracked project tree, earlier reports and command inventories, parsed all Python modules and surveyed command dispatch, listeners, jobs and storage. Ran the real extension, command and SQLite harness with simulated Discord. Generated caches and installed dependencies are outside the change set.

- Reviewed prefix resolution, slash acknowledgement and sync, role authority, hierarchy, overwrites, help, dashboard, logging, ticket and voice controls. Multiple message and voice listeners serve separate features. No duplicate command registry is needed.
- Reviewed moderation and staff commands, AntiBot, Anti-Nuke, AutoMod, media, greetings, assignment, notifications, timers, giveaways and their event handlers. Activity-based roles require presence intent. Provider polling depends on private service credentials.
- Reviewed access, backup, catalog, deployment, health, interactions, math, overwrites, permissions, storage, UI and the voice services. Existing migrations are versioned and use pre-upgrade snapshots. SQLite and Discord cannot share an atomic commit.
- Reviewed the dispatch fixtures and test inventories, Python and dependency pins, Procfile, Railway settings, environment template and host guides. Live permissions, event timing, provider responses and registration propagation remain external checks.

## Resolution and changed files

| Severity | Change and files | Evidence and limits |
| --- | --- | --- |
| High | `cogs/tickets.py` now checks Discord on a cache miss and marks deletion only after a missing-channel response. `cogs/management.py` fetches missing temporary role and member references and compares the expiry again after awaiting Discord. | `tests/test_stability.py` covers forbidden, present and missing channels, failed lookups and a concurrent grant renewal. Uncertain state is retained for a later check. |
| High | `core/progression.py`, `cogs/leveling.py`, `core/storage.py` and `core/health.py` implement opt-in XP, lifetime and calendar scores, guarded role rewards, a schema 10 migration and health checks. | `tests/test_leveling.py` covers eligibility, repeated messages, concurrent samples, formulas, calendar boundaries, late events, resets, atomic rollback, rewards and pagination. `tests/test_backup.py` checks each schema and snapshot restore. |
| High | A disconnect during a pending voice XP write could restore the previous session and subsequently credit offline time. The session dictionary is now detached when invalidated. A pending sample cannot put it back. | The new disconnect-during-write regression failed before the fix and passed afterward. Neither ownership nor room cleanup relies on XP state. |
| High | `cogs/administration.py`, `cogs/command_permissions.py`, `core/permissions.py` and `main.py` reuse the existing manager and editor for staff setup. They preserve native gates and owner recovery, add confirmation and show member-specific previews. | `tests/test_admin_setup.py` covers both entry points, role sets, owner and hierarchy controls, stale authority, interface and channel limits and independent ticket staff checks. No existing policy rows are rewritten. |
| Medium | `core/storage.py`, `cogs/notifications.py`, `cogs/utilities.py` and `cogs/management.py` isolate malformed jobs. A timer checks a missing channel with Discord. `cogs/administration.py` logs announcement failures and rechecks the dashboard entry policy. | `tests/test_stability.py` checks that healthy jobs proceed and policy changes take effect. Malformed rows are retained for investigation. Repeated failures can produce repeated warnings. |
| Medium | `cogs/help.py` and dashboard navigation surface setup shortcuts and progression. `tests/execution/inventory.txt`, `tests/test_dashboard.py`, `tests/test_deployment.py` and `tests/test_voice_recovery.py` track the expanded registry and schema. | The generated [command reference](COMMANDS.md) retains all 297 earlier paths. Cross-check the bot's actual slash scope in staging. |

Documentation changes include `README.md`, this audit, [leveling](LEVELING_SYSTEM.md), [administration](ADMINISTRATION_SETUP.md), [permissions](COMMAND_PERMISSIONS.md), [voice controls](VOICE_CONTROL_PANEL.md), [voice recovery](VOICE_RECOVERY.md) and [deployment readiness](DEPLOYMENT_READINESS.md#milestone-7-release-checklist).

## Offline verification

The implementation through `2dad88e` passed **163 tests**, including the original 136 and 27 additional cases. Python 3.12.14 and discord.py 2.6.4 ran the bot with simulated Discord transport and real temporary SQLite files. Earlier development runs caught fixture issues in the admin and dashboard tests and a real voice disconnect race. The final suite includes the corrections.

| Check | Result |
| --- | --- |
| Registration and execution | 18 extensions, 80 serialized slash roots, 309 canonical paths, 8 registered prefix aliases, 19 command categories. The harness exercised every canonical path in both dispatchers and the slash role-denial matrix. No earlier path was removed. The additions are `admin`, `admin setup`, `leaderboard`, `level` and eight level subcommands. |
| UI and authorization | Native gates, role and channel rules, delegation, emergency authority, stale interactions, private responses, argument errors, cooldowns and existing ticket staff checks exercised offline. Local payload inspection checked name and description lengths and limits on choices and options. |
| Voice | Existing lobby, duplicate event, 16-control, ownership, recovery, conflict and cleanup tests passed. Persistent views loaded with 1, 10 and 16 controls. |
| Storage | Fresh initialization, upgrades from schemas 1 through 9, schema 10 reopen, pre-upgrade snapshots, concurrent awards, transaction failure, SQLite integrity and foreign-key checks passed. Restored copies retained both period and lifetime XP. |
| Source and packaging | Compilation, Ruff lint and changed-file formatting, dependency consistency, generated command comparison and whitespace checks passed. A tracked-file credential pattern review flagged the example environment file. The secret fields there are empty. No live secret was identified. No new dependency was added. |

### Operational limits

- Live staging is blocked by missing test Discord identity, guild installation access and a connected deployment target. No production backup, publication, login or command sync was performed. Live verification is still required for gateway timing, native command visibility, role ordering, panel rendering, actual HTTP errors and host persistence.
- XP and SQLite rule updates assume one worker. Discord sends and role grants happen separately after the XP transaction. Delivery is best effort. Missed awards require operator review. Only observed full voice intervals are credited. Leaderboard pages are a snapshot of positive scores, built in memory on request. Measure latency and memory before deploying on very large servers.
- Scheduled tasks retain malformed records and retry recoverable Discord failures. Monitor repeated errors and repair the affected configuration. External notification providers and optional presence events require separate live credentials and intent checks.
- The broader historical production outage remains unproven without deployment and gateway logs. The [release checklist](DEPLOYMENT_READINESS.md#milestone-7-release-checklist) records the remaining evidence, staging procedure, approval and rollback steps.
