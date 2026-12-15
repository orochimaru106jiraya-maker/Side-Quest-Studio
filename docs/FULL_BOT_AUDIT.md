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
