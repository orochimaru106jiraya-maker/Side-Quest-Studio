# Cosmic ki baddie

A multi-server Discord administration bot for Side Quest Studio. Python 3.12, discord.py hybrid commands, modular cogs, and guild-scoped SQLite storage. The worker uses Discord’s gateway and needs no public HTTP port.

## Run locally

From the repository root on Linux, use the following commands.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -v
.venv/bin/python main.py
```

The tests run with temporary databases and mocked Discord transport. To connect the worker, set `DISCORD_TOKEN` securely on the host. Local development also supports a private `.env` beside `main.py`. The example file lists the environment keys. Keep the token and database out of Git. The default database is `data/cosmic.db`. Migrations run on startup. Pre-upgrade backups and ticket transcript exports live next to the database.

## Connect Discord

1. Create a bot application in the Discord Developer Portal. Set the bot’s display name to **Cosmic ki baddie**. Put its bot token in the host’s secret settings.
2. On the Bot page, enable **Server Members Intent** for joins, membership, role automation and hierarchy checks. Enable **Message Content Intent** for prefix commands, message filters and transcripts.
3. For Spotify and status phrase roles, enable **Presence Intent** in the portal and set `ENABLE_PRESENCES=true` on the host. The default is off. Discord may require intent approval for larger apps.
4. Under Installation, use Guild Install with the `bot` and `applications.commands` scopes. Grant the permissions needed for the features you plan to operate. Put the bot’s role above the roles and members it will manage.
5. Follow the [deployment readiness runbook](docs/DEPLOYMENT_READINESS.md) to register commands in a dedicated test guild. Normal startup reads existing registrations. Once the bot is ready, try `/help`, `!calc 3*(4+1)` and `/info ping` in that guild.

| Feature | Bot permissions |
| --- | --- |
| Commands, embeds, panels | View Channels, Send Messages, Embed Links, Read Message History |
| Private ticket channels, transcripts | Manage Channels, Manage Roles for overwrites, Attach Files |
| Roles, nicknames, channel settings | Manage Roles, Manage Nicknames, Manage Channels as applicable |
| Moderation | Kick Members, Ban Members, Moderate Members, Manage Messages for the corresponding actions |
| Audit detection | View Audit Log and the permission for the selected response |
| Voice restrictions | Manage Roles to edit overwrites, Move Members to disconnect |
| Emoji, reactions, polls, TTS | Manage Expressions, Add Reactions, Send Polls, Send TTS Messages as applicable |

Use narrow grants. The bot’s install link requests basic messaging permissions. Human command permissions, role positions, command-specific role restrictions, and the bot’s own Discord permissions are checked independently. Administrators can see private ticket rooms under Discord’s standard permission model.

## Configure a server

Admins can use [`/admin setup` or `.admin setup`](docs/ADMINISTRATION_SETUP.md) to configure moderation roles and preview access in the current channel. [Chat and voice leveling](docs/LEVELING_SYSTEM.md) starts off. Review `/level settings`, then enable each track with `/level chat` and `/level voice`. Members can use `/level profile` and `/leaderboard`.

Run `/dashboard` as an administrator. Select a section, read a command’s arguments, then use **Run command** to enter its full name and arguments in prefix syntax. The modal uses the normal converters, authorization, cooldown and confirmation path. `/help` and `!help` support category selection, pagination and search. They display commands available to the caller. The default prefix is `!`. Use `/prefix` to change it per guild.

Use `/role setup` or `.role setup` to manage role assignments, category access, channel restrictions, and prefix or slash availability. The same editor is available from `/commandrole menu`. [Role and channel configuration](docs/COMMAND_PERMISSIONS.md)

**Logging and protection.** Choose private staff destinations with `/logchannel`. Each category has an independent channel. Configure the security destination before enabling anti-nuke. The initial response is an alert. Choose the threshold, window and response with `/antinuke config`, then enable it. Night mode lowers the threshold by one to a minimum of two. Distinct recent audit entry IDs must identify the same actor in the same guild for the same action. Unattributed or stale entries cannot cause punishment. An administrator is exempt only through an explicit authorization or the server owner rule. Actions above the bot’s rank remain outside its reach.

**Emergency recovery.** The owner may configure the restricted permissions and channel scope with `/emergency policy`. Activation persists the reason and individual permission snapshots before applying restrictions. Sending and thread replies in text channels are the defaults. Discord role or member overrides can take precedence over the @everyone overwrite. Recovery restores saved bits, preserves unrelated changes, reports unavailable channels and stops on a conflicting manual permission change. Resolve the conflict before retrying. Channel clones have new IDs. Deleted messages, channels, integrations and invites cannot be reconstructed from these snapshots.

**AutoMod.** Set a logging channel, add whole words or phrases, choose thresholds, then enable the filters. The default action logs findings. Each rule uses a 20-second window scoped to the author and guild and requires signals in at least two messages. A link match means a non-allowlisted hostname. This filter does not assess an external site's reputation. Use `automod allow link` for an exact hostname and `automod allow invite` for an invite code. Use role, user and channel exemptions to tune enforcement.

**Tickets.** Create a staff role, a Discord channel category, and a public text channel for panels. For example, run these prefix commands with the real mentions and channel name on your server.

```text
!ticket setup "General Help" @Support Tickets true Tell us what you need help with.
!ticket setup "File a Complaint" @Reviewers Tickets true Please describe the issue for the review team.
!ticket panel #helpdesk "Contact staff" "Choose a team" "General Help~Ask for help~💬~primary|File a Complaint~Contact reviewers~📨~secondary" buttons
```

In `/ticket panel`, choose a saved ticket category from the **categories** suggestions. If your server has one saved category, you can leave the field blank. To include several, type their names separated by `|`, for example `General Help|File a Complaint`. Use `/ticket setup` first if there are no saved categories. Its **parent** option selects the Discord channel category where new tickets will open.

Publish another panel with `select` for a dropdown. Each category controls its staff role, parent, welcome and one-open-ticket policy. Ticket IDs are stable across restarts. Ordinary users can close their own tickets. Configured staff and Discord administrators can claim, rename, manage participants, lock or unlock the opener’s replies, reopen, export transcripts, and delete closed tickets after confirmation. Closing preserves the channel for review. TXT transcripts include available message text and attachment names. Prefix exports go to the staff member’s DM, and slash exports use an ephemeral attachment. `ticket controls` reposts missing controls. Use `/ticket categories` to see the names and parent channels you can select. A Discord category ID also works if it maps to a single saved ticket category. The **Delete** button requires a closed ticket and staff confirmation. Use `/ticket controls` in older tickets to post the updated buttons. Use `ticket stats` and audit history for staff activity. Keep transcripts on private storage.

**Server configuration.** Open `/config`, `.config`, or `!config` and choose a section. Use `/commandrole menu` to configure which roles can run commands. Group rules also apply to subcommands. Discord permissions and role hierarchy still apply. See the [command permission guide](docs/COMMAND_PERMISSIONS.md) for delegation, defaults and recovery. Use `/logchannel` to view, set, or clear the channel for tickets, moderation, reports and other event types.

**Role configuration.** Use `/role config` to inspect a role’s permissions, `/role permission` to toggle an individual permission, or `/role preset` to replace its base permissions. The Moderator preset adds Manage Messages, Moderate Members and View Audit Log to the General preset. Applying it requires the server owner. Use `/activityrole set` with a dedicated role, an activity type and optional matching text. On presence updates the bot removes a role when its rule stops matching if the bot assigned it. Enable Presence Intent in the Discord Developer Portal and set `ENABLE_PRESENCES=true` on the host.

**Onboarding messages.** Run `welcome preview` or `goodbye preview` with a draft, then save it with `message` or `setup`. Supported placeholders are `{user}`, `{username}`, `{user_id}`, `{server}`, `{membercount}`, `{server_id}`, `{created_at}` and `{joined_at}`. The embed editor accepts a color, image, thumbnail and footer. Discord embeds support a main image. Discord controls the message background.

**Roles and media.** `rr add` creates a button, reaction or select panel. Pass its message ID on later calls to append roles. `rr mode` selects toggle, persistent or exclusive behavior. The bot rechecks role permissions when members use a panel. Human and bot auto roles have separate lists. Vanity roles match a phrase in a publicly visible custom status. Offline or unavailable presence data cannot verify status text or Spotify use. Changing an auto-role rule affects future qualifying events. Media rules allow selected attachment MIME families. Automatic reactions match case-insensitive keywords in a configured channel.

**Notifications.** For Twitch, set `TWITCH_CLIENT_ID` and `TWITCH_CLIENT_SECRET` for your own Twitch developer application. For YouTube, enable YouTube Data API v3 and set `YOUTUBE_API_KEY`. Use `/setnotif twitch` with a login or `/setnotif youtube` with a UC channel ID. Set the announcement channel, embed title and color. The worker polls every five minutes and remembers the last delivered item per subscription. YouTube establishes a baseline on the first poll and announces subsequent observed uploads. Multiple uploads between polls can leave only the latest visible. Provider failures are logged and retried. A process interruption between a Discord send and saving its ID can repeat an announcement.

## Operations

- The SQLite database contains warnings, moderation and command history, active settings, tickets and scheduled work. Restrict host access to the database, snapshots and transcripts.
- `DEFAULT_TIMEZONE` defaults to `Asia/Kolkata` for audit display. SQLite stores timestamps in UTC. Discord-formatted timestamps render in the viewer’s locale.
- Export an integrity-checked database with `python -m core.backup export data/cosmic.db backup.db`. Restore to a **new** path with `python -m core.backup import backup.db restored.db`. Transfer the sibling `transcripts/` directory separately.
- Run one worker per bot token across all hosts. A Linux file lock also prevents duplicate processes using the same local database. Cross-host coordination requires stopping the old worker.
- See the generated command catalog, host guides and migration checklist in `docs/`.

[Command reference](docs/COMMANDS.md) · [Railway](docs/DEPLOY_RAILWAY.md) · [Bot-Hosting.com](docs/DEPLOY_BOT_HOSTING.md) · [Switch hosts or restore a backup](docs/MIGRATION_BETWEEN_HOSTS.md)

