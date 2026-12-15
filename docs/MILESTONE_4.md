# Milestone 4 feature and verification report

This milestone preserves the 285 paths from `796b6a3` and adds nine paths for temporary voice rooms, giveaways, and additional welcome destinations. All existing command names and aliases remain registered. [Baseline quality audit](COMMAND_QUALITY_AUDIT.md) · [Current command reference](COMMANDS.md)

## Changes by feature

| Feature | Existing behavior | Milestone 4 changes |
| --- | --- | --- |
| Moderation | Native permissions, hierarchy, member actions, warnings, audit history and confirmations. | `/audit` filters to active warnings, moderation actions, or command events and accepts a result limit. Entries show an ID, actor, target, timestamp and reason. |
| Server management | Role and channel configuration, role timers, presets and member lookup. | Role information reports hierarchy and assignability, channel permissions distinguish effective grants from guild grants, and bulk role results report permission skips and Discord failures. |
| Tickets | Categories, panel buttons or select menus, staff claims, logs, stats, transcripts and confirmed delete. | Close and lock deny text and thread posting for ordinary participants. Reopen and unlock restore saved permission bits. Add and remove controls use a member selector. A welcome message failure still yields the ticket link and recovery command. Exports stay private and oversized files are retained on the host. |
| Welcome and goodbye | Independent settings, template fields, previews, styling and images. | Multi-field changes are atomic, new image settings require HTTP(S) URLs, and each server can configure additional welcome destinations with their own text. |
| AutoMod, media and security | Configurable evidence thresholds, actions, exemptions, anti-nuke and emergency recovery. | Invite allow-list matching preserves code case, unused lists and detectors can be skipped, and timeout reports explain skipped administrators. Emergency recovery attempts the remaining channels and retains failed snapshots for retry. Media and anti-bot listeners report rejected Discord operations. |
| Role assignment | Multiple persistent reaction role panels, join roles and presence rules. | Spotify and custom-status roles now use the existing tracked-grant model. The role listener preserves untracked grants and handles missing members and rejected requests. |
| Discovery and responses | Registry-backed help, configuration dashboard, shared private slash replies, and confirmation views. | Help matches slash fallbacks and prefix aliases, uses a guild permission snapshot per render, and preserves long entries in paginated lists. |
| Voice | Voice info, logging and staff restrictions. | Join-to-create, persistent room ownership, name and limit settings, privacy, transfer and empty-room cleanup. |
| Giveaways and notifications | Twitch and YouTube announcements. | Twitch refreshes a rejected token, YouTube processes a bounded backlog oldest first, and polling shares provider results per account per cycle. Free-entry giveaways use persistent entry controls, timed draws, publication retries and rerolls. |
| Deployment | Read-only registration verification by default, health preflight and migration backups. | Scheduled workers drain on shutdown, and Discord command/event tasks have a bounded period to finish in-flight work before SQLite closes. |

## Configure the workflows

### Temporary voice rooms

Create a permanent voice lobby and a destination category. The bot needs Manage Channels, Move Members, and Connect in the destination, plus Move Members in the lobby. To support private rooms, give it Manage Permissions in the generated channel. Run `/voice setup` with the lobby and category.

Join the lobby, then use `/voice edit` in the server to name the room, set the limit from 0 to 99, or switch privacy. Zero means unlimited. Rooms start with the destination’s permissions. Private rooms deny ordinary new connections and visibility except for the room owner. Existing occupants stay connected and Discord administrators retain their native access. Use `/voice transfer` while the next owner is in the channel. Empty tracked channels are cleaned up on leave or by a periodic sweep after startup. Use `enabled:false` in `/voice setup` to stop creating rooms.

### Free-entry giveaways

Use `/giveaway start` with a text channel, prize, duration and winner count. The bot posts an **Enter giveaway** button and returns an announcement ID. Each server member can enter once. An automatic draw closes at the end of the duration. Use `/giveaway end` to close early and `/giveaway reroll` to draw from entrants who have never won that giveaway. Winners are selected without replacement using the system random source. Use `/giveaway status` with the announcement ID to see the current result.

### Welcome and ticket configuration

Use `/welcome setup` for the main welcome destination and `/welcome destination` with `save`, `preview`, or `remove` for additional destinations. Additional destinations inherit the main embed style and its message when you omit a custom template. `/welcome disable` pauses delivery to all welcome destinations. The goodbye destination remains independently configurable.

Run `/ticket setup` with a saved label, private staff role and Discord category. Then select the saved category from `/ticket panel`. An optional category ID or mention resolves when it uniquely identifies a saved category. Staff can repost buttons with `/ticket controls`. Close a ticket before using Delete. Delete requires confirmation and a saved transcript. The staff role can still reply while a ticket is closed or locked.

### Notifications and moderation

Use `/setnotif twitch` with the Twitch login or `/setnotif youtube` with the YouTube channel’s UC ID. The host uses the existing provider environment variables. The first YouTube poll records a baseline. Subsequent polls process newer entries. Where an old invite allow-list entry was saved in lowercase, re-save any mixed-case invite using its exact code or full invite URL.

Use `/audit category:warnings` for active warnings and `/audit category:moderation` for logged moderation actions. Use `/clearwarns` to clear active warnings while retaining moderation history. Configure automatic punishments in `/automod` and their log destination in `/logchannel`.

## Database and rollout

Schema 6 adds `voice_rooms`, `giveaways`, `giveaway_entries`, and a warning-history index. Additional greetings, ticket permission snapshots and voice lobby config use existing guild settings storage. Giveaway draw state is committed before publication. If publishing fails temporarily, the worker retries editing the same announcement using the same saved draw.

A schema-5 database is backed up before migration. The upgrade is atomic for the schema version. To roll back, restore the schema-5 snapshot to a separate path, keep the migrated database, and point the earlier worker at the restored copy. Back up the adjacent `transcripts/` directory separately. The Discord deployment process uses the existing [readiness and staging runbook](DEPLOYMENT_READINESS.md).

## Verification and limitations

**Offline result.** All 87 tests passed, including the 74-test baseline. The 294 command paths each passed the prefix, slash, and configured role-denial matrices. Lint, formatting, bytecode compilation, dependency checks, and schema-6 SQLite preflight passed.

The baseline, expanded command matrices, and focused tests use a temporary SQLite database and synthetic Discord transport. Every path has one positive prefix case, one positive slash case, and one negative slash role-policy case. Focused tests cover state across restarts, duplicate giveaway entries, announcement publication retries, welcome fanout, voice ownership and empty-room cleanup, ticket permission restoration, partial emergency recovery, permission-aware help, and event task shutdown. The local checks do not establish live gateway delivery, external provider behavior or the state of production registrations.

- YouTube polling inspects the ten most recent uploads. It may miss older items after a long outage or a burst exceeding that window.
- Giveaways use saved entries. There is no membership recheck at draw time. If the announcement is deleted, the draw remains in SQLite.
- Private temporary rooms use Discord overwrites. Role changes made directly by a server administrator can affect access. Voice transport and audio playback are outside this feature.
- Transcripts exceeding Discord’s limit remain on the host. Exports contain message text and attachment filenames. The bot does not copy attachment files.
- The public bot API still does not expose invoices or private billing history. The existing `list invoice` route continues to explain that limitation.

## Changed files

| Area | Files |
| --- | --- |
| Cogs | `administration.py`, `antibot.py`, `assignment.py`, `filters.py`, `giveaways.py`, `greetings.py`, `help.py`, `management.py`, `media.py`, `moderation.py`, `notifications.py`, `security.py`, `tickets.py`, `utilities.py`, `voice.py` |
| Core and worker | `main.py`, `core/health.py`, `core/interactions.py`, `core/permissions.py`, `core/storage.py`, `core/ui.py` |
| Tests | Execution fixture and inventory, command permissions, dashboard, deployment, greetings, security, notifications, lifecycle recovery, tickets, and Milestone 4 workflows. |
| Reference and rollout | `docs/COMMANDS.md`, `docs/COMMAND_PERMISSIONS.md`, `docs/COMMAND_QUALITY_AUDIT.md`, `docs/DEPLOYMENT_READINESS.md`, `docs/MILESTONE_4.md` |

The current voice controls and lobby configuration are documented in the [Milestone 6 Midnight Interface guide](VOICE_CONTROL_PANEL.md).
