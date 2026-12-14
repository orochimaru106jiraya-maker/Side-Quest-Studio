# Milestone 2 command execution report

Audited against milestone 1 revision `11405d4` using Python 3.12.14 and discord.py 2.6.4. Fourteen extensions load and the registry contains 75 global application command roots and 276 executable command paths on each surface.

## Findings and repairs

- The old slash path acknowledged the interaction from a before-invoke hook. Authorization and argument conversion therefore ran inside Discord’s initial response window. The command tree now acknowledges slash requests before lookup, checks and conversion. Autocomplete keeps its separate response.
- A stale slash command could log an error without a reply. The tree now returns a private message and handles expired tokens and acknowledgement failures. If Discord rejects the initial acknowledgement, the callback stays unexecuted. Private command replies no longer fall back to a public channel when the interaction expires.
- The command error handler attempted to write an audit entry before sending feedback. If that write failed, users got no explanation. Feedback is now attempted first and audit errors are logged independently. Invalid slash targets also get validation feedback.
- `/nuke` and `/channel delete` can now send a follow-up after deleting the invoking channel. Channel clone and permission commands explain why they cannot run inside a thread.
- `unban` validates a Discord user ID before dispatch. `mute` explains Discord’s Administrator timeout restriction. Poll creation validates a blank question before sending it.
- Startup records the extension and command counts, the command count returned by Discord, and an explicit zero-guild warning. It reports token rejection, privileged intent rejection, and forbidden synchronization separately.

## How the commands were tested

- The prefix harness sends valid input through Discord.py’s command lookup and argument parsing. The slash harness constructs a Discord interaction payload, uses real command tree routing and parameter conversion, and checks the ephemeral acknowledgement and follow-up.
- Every listed command runs its own callback in each harness. Discord network calls and submitted member, role and channel fixtures are simulated. Confirmation-required commands retain their normal authorization recheck. The generic tests feed a simulated confirmation. Existing ticket and recovery tests also exercise specific component and persistence flows.
- The suite tests every slash route’s configured role denial, then samples allowed roles, owner bypass, required Discord permissions, bot hierarchy, missing arguments, unresolved targets, missing configuration, stale routes, expired interactions, and SQLite audit failures. Each invocation uses temporary data. Existing migration and backup tests and the SQLite integrity and foreign key checks passed. Milestone 2 adds no migrations.
- The module table counts direct command fixes in **Fixed**. The shared interaction and error repairs apply across the registry. **Automated Tests** counts paths with both a passing prefix case and a passing slash case.

## Live verification

The selected development environment has no Discord token. The real worker stops at its token check, so login, installation scopes, gateway intents, synchronization on Discord, effective bot permissions, and live response delivery remain unverified. A test bot and authorized test guild are needed. Confirm the deployed application ID, Guild Install scopes, required privileged intents, and bot role hierarchy there. Verify representative read-only commands and run state-changing cases only on disposable test resources. The earlier deployment’s zero-guild log remains a lead for investigating the reported outage.

## Module results

| Module | Total Commands | Fixed | Automated Tests | Live Verified |
|---|---:|---:|---:|---:|
| `cogs.administration` | 6 | 0 | 6 | 0 |
| `cogs.antibot` | 8 | 0 | 8 | 0 |
| `cogs.assignment` | 32 | 0 | 32 | 0 |
| `cogs.filters` | 36 | 0 | 36 | 0 |
| `cogs.greetings` | 16 | 0 | 16 | 0 |
| `cogs.help` | 2 | 0 | 2 | 0 |
| `cogs.management` | 34 | 6 | 34 | 0 |
| `cogs.media` | 13 | 0 | 13 | 0 |
| `cogs.moderation` | 20 | 2 | 20 | 0 |
| `cogs.notifications` | 5 | 0 | 5 | 0 |
| `cogs.security` | 24 | 0 | 24 | 0 |
| `cogs.staff` | 16 | 1 | 16 | 0 |
| `cogs.tickets` | 16 | 0 | 16 | 0 |
| `cogs.utilities` | 48 | 1 | 48 | 0 |
| **Total** | **276** | **10** | **276** | **0** |

## Command results

A passing automated case verifies the exercised paths under the fixtures. Every live case is blocked by the missing Discord test environment.

| Prefix command | Slash command | Registration | Automated execution | Live status |
| --- | --- | --- | --- | --- |
| `!activityrole` | `/activityrole list` | Registered | Passed on both surfaces | Blocked |
| `!activityrole remove` | `/activityrole remove` | Registered | Passed on both surfaces | Blocked |
| `!activityrole set` | `/activityrole set` | Registered | Passed on both surfaces | Blocked |
| `!antibot` | `/antibot config` | Registered | Passed on both surfaces | Blocked |
| `!antibot list` | `/antibot list` | Registered | Passed on both surfaces | Blocked |
| `!antibot remove` | `/antibot remove` | Registered | Passed on both surfaces | Blocked |
| `!antibot reset` | `/antibot reset` | Registered | Passed on both surfaces | Blocked |
| `!antibot unwelcomebypass` | `/antibot unwelcomebypass` | Registered | Passed on both surfaces | Blocked |
| `!antibot unwhitelist` | `/antibot unwhitelist` | Registered | Passed on both surfaces | Blocked |
| `!antibot welcomebypass` | `/antibot welcomebypass` | Registered | Passed on both surfaces | Blocked |
| `!antibot whitelist` | `/antibot whitelist` | Registered | Passed on both surfaces | Blocked |
| `!antinuke` | `/antinuke status` | Registered | Passed on both surfaces | Blocked |
| `!antinuke config` | `/antinuke config` | Registered | Passed on both surfaces | Blocked |
| `!antinuke disable` | `/antinuke disable` | Registered | Passed on both surfaces | Blocked |
| `!antinuke enable` | `/antinuke enable` | Registered | Passed on both surfaces | Blocked |
| `!antinuke rule` | `/antinuke rule` | Registered | Passed on both surfaces | Blocked |
| `!audit` | `/audit` | Registered | Passed on both surfaces | Blocked |
| `!automation` | `/automation list` | Registered | Passed on both surfaces | Blocked |
| `!automation remove` | `/automation remove` | Registered | Passed on both surfaces | Blocked |
| `!automation set` | `/automation set` | Registered | Passed on both surfaces | Blocked |
| `!automod` | `/automod status` | Registered | Passed on both surfaces | Blocked |
| `!automod allow` | `/automod allow entries` | Registered | Passed on both surfaces | Blocked |
| `!automod allow invite` | `/automod allow invite` | Registered | Passed on both surfaces | Blocked |
| `!automod allow link` | `/automod allow link` | Registered | Passed on both surfaces | Blocked |
| `!automod badwords` | `/automod badwords entries` | Registered | Passed on both surfaces | Blocked |
| `!automod badwords add` | `/automod badwords add` | Registered | Passed on both surfaces | Blocked |
| `!automod badwords list` | `/automod badwords list` | Registered | Passed on both surfaces | Blocked |
| `!automod badwords remove` | `/automod badwords remove` | Registered | Passed on both surfaces | Blocked |
| `!automod badwords reset` | `/automod badwords reset` | Registered | Passed on both surfaces | Blocked |
| `!automod config` | `/automod config` | Registered | Passed on both surfaces | Blocked |
| `!automod disable` | `/automod disable` | Registered | Passed on both surfaces | Blocked |
| `!automod duration` | `/automod duration` | Registered | Passed on both surfaces | Blocked |
| `!automod enable` | `/automod enable` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore` | `/automod ignore entries` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore channel` | `/automod ignore channel` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore reset` | `/automod ignore reset` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore role` | `/automod ignore role` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore show` | `/automod ignore show` | Registered | Passed on both surfaces | Blocked |
| `!automod ignore user` | `/automod ignore user` | Registered | Passed on both surfaces | Blocked |
| `!automod logging` | `/automod logging` | Registered | Passed on both surfaces | Blocked |
| `!automod punishment` | `/automod punishment` | Registered | Passed on both surfaces | Blocked |
| `!automod threshold` | `/automod threshold` | Registered | Passed on both surfaces | Blocked |
| `!automod toggle` | `/automod toggle` | Registered | Passed on both surfaces | Blocked |
| `!automod unignore` | `/automod unignore entries` | Registered | Passed on both surfaces | Blocked |
| `!automod unignore channel` | `/automod unignore channel` | Registered | Passed on both surfaces | Blocked |
| `!automod unignore role` | `/automod unignore role` | Registered | Passed on both surfaces | Blocked |
| `!automod unignore user` | `/automod unignore user` | Registered | Passed on both surfaces | Blocked |
| `!autorole` | `/autorole status` | Registered | Passed on both surfaces | Blocked |
| `!autorole bots` | `/autorole bots status` | Registered | Passed on both surfaces | Blocked |
| `!autorole bots add` | `/autorole bots add` | Registered | Passed on both surfaces | Blocked |
| `!autorole bots remove` | `/autorole bots remove` | Registered | Passed on both surfaces | Blocked |
| `!autorole config` | `/autorole config` | Registered | Passed on both surfaces | Blocked |
| `!autorole humans` | `/autorole humans status` | Registered | Passed on both surfaces | Blocked |
| `!autorole humans add` | `/autorole humans add` | Registered | Passed on both surfaces | Blocked |
| `!autorole humans remove` | `/autorole humans remove` | Registered | Passed on both surfaces | Blocked |
| `!autorole reset` | `/autorole reset status` | Registered | Passed on both surfaces | Blocked |
| `!autorole reset all` | `/autorole reset all` | Registered | Passed on both surfaces | Blocked |
| `!autorole reset bots` | `/autorole reset bots` | Registered | Passed on both surfaces | Blocked |
| `!autorole reset humans` | `/autorole reset humans` | Registered | Passed on both surfaces | Blocked |
| `!autorole spotify` | `/autorole spotify status` | Registered | Passed on both surfaces | Blocked |
| `!autorole spotify remove` | `/autorole spotify remove` | Registered | Passed on both surfaces | Blocked |
| `!autorole spotify set` | `/autorole spotify set` | Registered | Passed on both surfaces | Blocked |
| `!ban` | `/ban` | Registered | Passed on both surfaces | Blocked |
| `!banner` | `/banner show` | Registered | Passed on both surfaces | Blocked |
| `!banner user` | `/banner user` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword` | `/blacklistword list` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword add` | `/blacklistword add` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword bypass` | `/blacklistword bypass list` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword bypass add` | `/blacklistword bypass add` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword bypass remove` | `/blacklistword bypass remove` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword bypass show` | `/blacklistword bypass show` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword config` | `/blacklistword config` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword remove` | `/blacklistword remove` | Registered | Passed on both surfaces | Blocked |
| `!blacklistword reset` | `/blacklistword reset` | Registered | Passed on both surfaces | Blocked |
| `!channel` | `/channel inspect` | Registered | Passed on both surfaces | Blocked |
| `!channel create` | `/channel create` | Registered | Passed on both surfaces | Blocked |
| `!channel delete` | `/channel delete` | Registered | Passed on both surfaces | Blocked |
| `!channel permission` | `/channel permission` | Registered | Passed on both surfaces | Blocked |
| `!chatban` | `/chatban` | Registered | Passed on both surfaces | Blocked |
| `!chatbanlist` | `/chatbanlist` | Registered | Passed on both surfaces | Blocked |
| `!clear` | `/clear recent` | Registered | Passed on both surfaces | Blocked |
| `!clear contains` | `/clear contains` | Registered | Passed on both surfaces | Blocked |
| `!clear embeds` | `/clear embeds` | Registered | Passed on both surfaces | Blocked |
| `!clear files` | `/clear files` | Registered | Passed on both surfaces | Blocked |
| `!clear images` | `/clear images` | Registered | Passed on both surfaces | Blocked |
| `!clear reactions` | `/clear reactions` | Registered | Passed on both surfaces | Blocked |
| `!clearwarns` | `/clearwarns` | Registered | Passed on both surfaces | Blocked |
| `!clone` | `/clone` | Registered | Passed on both surfaces | Blocked |
| `!commandrole` | `/commandrole` | Registered | Passed on both surfaces | Blocked |
| `!config` | `/config` | Registered | Passed on both surfaces | Blocked |
| `!dashboard` | `/dashboard` | Registered | Passed on both surfaces | Blocked |
| `!delemoji` | `/delemoji` | Registered | Passed on both surfaces | Blocked |
| `!delsticker` | `/delsticker` | Registered | Passed on both surfaces | Blocked |
| `!editsnipe` | `/editsnipe` | Registered | Passed on both surfaces | Blocked |
| `!emergency` | `/emergency status` | Registered | Passed on both surfaces | Blocked |
| `!emergency authorise` | `/emergency authorise` | Registered | Passed on both surfaces | Blocked |
| `!emergency disable` | `/emergency disable` | Registered | Passed on both surfaces | Blocked |
| `!emergency enable` | `/emergency enable` | Registered | Passed on both surfaces | Blocked |
| `!emergency policy` | `/emergency policy` | Registered | Passed on both surfaces | Blocked |
| `!emergency role` | `/emergency role` | Registered | Passed on both surfaces | Blocked |
| `!emergencyrestore` | `/emergencyrestore` | Registered | Passed on both surfaces | Blocked |
| `!emergencysituation` | `/emergencysituation` | Registered | Passed on both surfaces | Blocked |
| `!extraowner` | `/extraowner list` | Registered | Passed on both surfaces | Blocked |
| `!extraowner reset` | `/extraowner reset` | Registered | Passed on both surfaces | Blocked |
| `!extraowner set` | `/extraowner set` | Registered | Passed on both surfaces | Blocked |
| `!extraowner view` | `/extraowner view` | Registered | Passed on both surfaces | Blocked |
| `!give` | `/give` | Registered | Passed on both surfaces | Blocked |
| `!goodbye` | `/goodbye status` | Registered | Passed on both surfaces | Blocked |
| `!goodbye channel` | `/goodbye channel` | Registered | Passed on both surfaces | Blocked |
| `!goodbye disable` | `/goodbye disable` | Registered | Passed on both surfaces | Blocked |
| `!goodbye embed` | `/goodbye embed` | Registered | Passed on both surfaces | Blocked |
| `!goodbye enable` | `/goodbye enable` | Registered | Passed on both surfaces | Blocked |
| `!goodbye message` | `/goodbye message` | Registered | Passed on both surfaces | Blocked |
| `!goodbye preview` | `/goodbye preview` | Registered | Passed on both surfaces | Blocked |
| `!goodbye setup` | `/goodbye setup` | Registered | Passed on both surfaces | Blocked |
| `!help` | `/help` | Registered | Passed on both surfaces | Blocked |
| `!hide` | `/hide` | Registered | Passed on both surfaces | Blocked |
| `!hideall` | `/hideall` | Registered | Passed on both surfaces | Blocked |
| `!info` | `/info summary` | Registered | Passed on both surfaces | Blocked |
| `!info avatar` | `/info avatar` | Registered | Passed on both surfaces | Blocked |
| `!info boostcount` | `/info boostcount` | Registered | Passed on both surfaces | Blocked |
| `!info botinfo` | `/info botinfo` | Registered | Passed on both surfaces | Blocked |
| `!info channelinfo` | `/info channelinfo` | Registered | Passed on both surfaces | Blocked |
| `!info github` | `/info github` | Registered | Passed on both surfaces | Blocked |
| `!info joined-at` | `/info joined-at` | Registered | Passed on both surfaces | Blocked |
| `!info membercount` | `/info membercount` | Registered | Passed on both surfaces | Blocked |
| `!info permissions` | `/info permissions` | Registered | Passed on both surfaces | Blocked |
| `!info ping` | `/info ping` | Registered | Passed on both surfaces | Blocked |
| `!info roleinfo` | `/info roleinfo` | Registered | Passed on both surfaces | Blocked |
| `!info serverbanner` | `/info serverbanner` | Registered | Passed on both surfaces | Blocked |
| `!info servericon` | `/info servericon` | Registered | Passed on both surfaces | Blocked |
| `!info serverinfo` | `/info serverinfo` | Registered | Passed on both surfaces | Blocked |
| `!info stats` | `/info stats` | Registered | Passed on both surfaces | Blocked |
| `!info uptime` | `/info uptime` | Registered | Passed on both surfaces | Blocked |
| `!info userinfo` | `/info userinfo` | Registered | Passed on both surfaces | Blocked |
| `!info vcinfo` | `/info vcinfo` | Registered | Passed on both surfaces | Blocked |
| `!kick` | `/kick` | Registered | Passed on both surfaces | Blocked |
| `!list` | `/list summary` | Registered | Passed on both surfaces | Blocked |
| `!list activedeveloper` | `/list activedeveloper` | Registered | Passed on both surfaces | Blocked |
| `!list admins` | `/list admins` | Registered | Passed on both surfaces | Blocked |
| `!list bans` | `/list bans` | Registered | Passed on both surfaces | Blocked |
| `!list boosters` | `/list boosters` | Registered | Passed on both surfaces | Blocked |
| `!list bots` | `/list bots` | Registered | Passed on both surfaces | Blocked |
| `!list createdat` | `/list createdat` | Registered | Passed on both surfaces | Blocked |
| `!list createpos` | `/list createpos` | Registered | Passed on both surfaces | Blocked |
| `!list early` | `/list early` | Registered | Passed on both surfaces | Blocked |
| `!list emojis` | `/list emojis` | Registered | Passed on both surfaces | Blocked |
| `!list inrole` | `/list inrole` | Registered | Passed on both surfaces | Blocked |
| `!list joinedat` | `/list joinedat` | Registered | Passed on both surfaces | Blocked |
| `!list moderators` | `/list moderators` | Registered | Passed on both surfaces | Blocked |
| `!list muted` | `/list muted` | Registered | Passed on both surfaces | Blocked |
| `!list roles` | `/list roles` | Registered | Passed on both surfaces | Blocked |
| `!lock` | `/lock` | Registered | Passed on both surfaces | Blocked |
| `!lockall` | `/lockall` | Registered | Passed on both surfaces | Blocked |
| `!logchannel` | `/logchannel` | Registered | Passed on both surfaces | Blocked |
| `!media` | `/media status` | Registered | Passed on both surfaces | Blocked |
| `!media bypass` | `/media bypass list` | Registered | Passed on both surfaces | Blocked |
| `!media bypass add` | `/media bypass add` | Registered | Passed on both surfaces | Blocked |
| `!media bypass remove` | `/media bypass remove` | Registered | Passed on both surfaces | Blocked |
| `!media bypass show` | `/media bypass show` | Registered | Passed on both surfaces | Blocked |
| `!media config` | `/media config` | Registered | Passed on both surfaces | Blocked |
| `!media remove` | `/media remove` | Registered | Passed on both surfaces | Blocked |
| `!media setup` | `/media setup` | Registered | Passed on both surfaces | Blocked |
| `!mute` | `/mute` | Registered | Passed on both surfaces | Blocked |
| `!nick` | `/nick` | Registered | Passed on both surfaces | Blocked |
| `!nightmode` | `/nightmode status` | Registered | Passed on both surfaces | Blocked |
| `!nightmode disable` | `/nightmode disable` | Registered | Passed on both surfaces | Blocked |
| `!nightmode enable` | `/nightmode enable` | Registered | Passed on both surfaces | Blocked |
| `!nuke` | `/nuke` | Registered | Passed on both surfaces | Blocked |
| `!prefix` | `/prefix` | Registered | Passed on both surfaces | Blocked |
| `!purgebots` | `/purgebots` | Registered | Passed on both surfaces | Blocked |
| `!purgeuser` | `/purgeuser` | Registered | Passed on both surfaces | Blocked |
| `!react` | `/react status` | Registered | Passed on both surfaces | Blocked |
| `!react add` | `/react add` | Registered | Passed on both surfaces | Blocked |
| `!react list` | `/react list` | Registered | Passed on both surfaces | Blocked |
| `!react remove` | `/react remove` | Registered | Passed on both surfaces | Blocked |
| `!react reset` | `/react reset` | Registered | Passed on both surfaces | Blocked |
| `!removerole` | `/removerole info` | Registered | Passed on both surfaces | Blocked |
| `!removerole all` | `/removerole all` | Registered | Passed on both surfaces | Blocked |
| `!removerole bots` | `/removerole bots` | Registered | Passed on both surfaces | Blocked |
| `!removerole humans` | `/removerole humans` | Registered | Passed on both surfaces | Blocked |
| `!role` | `/role info` | Registered | Passed on both surfaces | Blocked |
| `!role add` | `/role add` | Registered | Passed on both surfaces | Blocked |
| `!role all` | `/role all` | Registered | Passed on both surfaces | Blocked |
| `!role bots` | `/role bots` | Registered | Passed on both surfaces | Blocked |
| `!role compare` | `/role compare` | Registered | Passed on both surfaces | Blocked |
| `!role config` | `/role config` | Registered | Passed on both surfaces | Blocked |
| `!role create` | `/role create` | Registered | Passed on both surfaces | Blocked |
| `!role delete` | `/role delete` | Registered | Passed on both surfaces | Blocked |
| `!role edit` | `/role edit` | Registered | Passed on both surfaces | Blocked |
| `!role humans` | `/role humans` | Registered | Passed on both surfaces | Blocked |
| `!role permission` | `/role permission` | Registered | Passed on both surfaces | Blocked |
| `!role preset` | `/role preset` | Registered | Passed on both surfaces | Blocked |
| `!role remove` | `/role remove` | Registered | Passed on both surfaces | Blocked |
| `!role temp` | `/role temp` | Registered | Passed on both surfaces | Blocked |
| `!role unverified` | `/role unverified` | Registered | Passed on both surfaces | Blocked |
| `!roleicon` | `/roleicon` | Registered | Passed on both surfaces | Blocked |
| `!rr` | `/rr config` | Registered | Passed on both surfaces | Blocked |
| `!rr add` | `/rr add` | Registered | Passed on both surfaces | Blocked |
| `!rr clear` | `/rr clear` | Registered | Passed on both surfaces | Blocked |
| `!rr list` | `/rr list` | Registered | Passed on both surfaces | Blocked |
| `!rr mode` | `/rr mode` | Registered | Passed on both surfaces | Blocked |
| `!rr remove` | `/rr remove` | Registered | Passed on both surfaces | Blocked |
| `!rr reset` | `/rr reset` | Registered | Passed on both surfaces | Blocked |
| `!setnotif` | `/setnotif config` | Registered | Passed on both surfaces | Blocked |
| `!setnotif list` | `/setnotif list` | Registered | Passed on both surfaces | Blocked |
| `!setnotif reset` | `/setnotif reset` | Registered | Passed on both surfaces | Blocked |
| `!setnotif twitch` | `/setnotif twitch` | Registered | Passed on both surfaces | Blocked |
| `!setnotif youtube` | `/setnotif youtube` | Registered | Passed on both surfaces | Blocked |
| `!slowmode` | `/slowmode` | Registered | Passed on both surfaces | Blocked |
| `!snipe` | `/snipe` | Registered | Passed on both surfaces | Blocked |
| `!ticket` | `/ticket status` | Registered | Passed on both surfaces | Blocked |
| `!ticket add` | `/ticket add` | Registered | Passed on both surfaces | Blocked |
| `!ticket categories` | `/ticket categories` | Registered | Passed on both surfaces | Blocked |
| `!ticket claim` | `/ticket claim` | Registered | Passed on both surfaces | Blocked |
| `!ticket close` | `/ticket close` | Registered | Passed on both surfaces | Blocked |
| `!ticket controls` | `/ticket controls` | Registered | Passed on both surfaces | Blocked |
| `!ticket delete` | `/ticket delete` | Registered | Passed on both surfaces | Blocked |
| `!ticket lock` | `/ticket lock` | Registered | Passed on both surfaces | Blocked |
| `!ticket panel` | `/ticket panel` | Registered | Passed on both surfaces | Blocked |
| `!ticket remove` | `/ticket remove` | Registered | Passed on both surfaces | Blocked |
| `!ticket rename` | `/ticket rename` | Registered | Passed on both surfaces | Blocked |
| `!ticket reopen` | `/ticket reopen` | Registered | Passed on both surfaces | Blocked |
| `!ticket setup` | `/ticket setup` | Registered | Passed on both surfaces | Blocked |
| `!ticket stats` | `/ticket stats` | Registered | Passed on both surfaces | Blocked |
| `!ticket transcript` | `/ticket transcript` | Registered | Passed on both surfaces | Blocked |
| `!ticket unlock` | `/ticket unlock` | Registered | Passed on both surfaces | Blocked |
| `!topcheck` | `/topcheck check` | Registered | Passed on both surfaces | Blocked |
| `!topcheck disable` | `/topcheck disable` | Registered | Passed on both surfaces | Blocked |
| `!topcheck enable` | `/topcheck enable` | Registered | Passed on both surfaces | Blocked |
| `!topcheck status` | `/topcheck status` | Registered | Passed on both surfaces | Blocked |
| `!unban` | `/unban` | Registered | Passed on both surfaces | Blocked |
| `!unbanall` | `/unbanall` | Registered | Passed on both surfaces | Blocked |
| `!unchatban` | `/unchatban` | Registered | Passed on both surfaces | Blocked |
| `!unhide` | `/unhide` | Registered | Passed on both surfaces | Blocked |
| `!unhideall` | `/unhideall` | Registered | Passed on both surfaces | Blocked |
| `!unlock` | `/unlock` | Registered | Passed on both surfaces | Blocked |
| `!unlockall` | `/unlockall` | Registered | Passed on both surfaces | Blocked |
| `!unmute` | `/unmute` | Registered | Passed on both surfaces | Blocked |
| `!unslowmode` | `/unslowmode` | Registered | Passed on both surfaces | Blocked |
| `!unwhitelist` | `/unwhitelist` | Registered | Passed on both surfaces | Blocked |
| `!utility` | `/utility summary` | Registered | Passed on both surfaces | Blocked |
| `!utility afk` | `/utility afk` | Registered | Passed on both surfaces | Blocked |
| `!utility calc` | `/utility calc` | Registered | Passed on both surfaces | Blocked |
| `!utility embed` | `/utility embed` | Registered | Passed on both surfaces | Blocked |
| `!utility enlarge` | `/utility enlarge` | Registered | Passed on both surfaces | Blocked |
| `!utility hash` | `/utility hash` | Registered | Passed on both surfaces | Blocked |
| `!utility invite` | `/utility invite` | Registered | Passed on both surfaces | Blocked |
| `!utility poll` | `/utility poll` | Registered | Passed on both surfaces | Blocked |
| `!utility report` | `/utility report` | Registered | Passed on both surfaces | Blocked |
| `!utility rickroll` | `/utility rickroll` | Registered | Passed on both surfaces | Blocked |
| `!utility steal` | `/utility steal` | Registered | Passed on both surfaces | Blocked |
| `!utility timer` | `/utility timer` | Registered | Passed on both surfaces | Blocked |
| `!utility tts` | `/utility tts` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles` | `/vanityroles config` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles reset` | `/vanityroles reset` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles setup` | `/vanityroles setup` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles show` | `/vanityroles show` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles stats` | `/vanityroles stats` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles test` | `/vanityroles test` | Registered | Passed on both surfaces | Blocked |
| `!vanityroles toggle` | `/vanityroles toggle` | Registered | Passed on both surfaces | Blocked |
| `!vcban` | `/vcban` | Registered | Passed on both surfaces | Blocked |
| `!vcbanlist` | `/vcbanlist` | Registered | Passed on both surfaces | Blocked |
| `!vcunban` | `/vcunban` | Registered | Passed on both surfaces | Blocked |
| `!warn` | `/warn` | Registered | Passed on both surfaces | Blocked |
| `!welcome` | `/welcome status` | Registered | Passed on both surfaces | Blocked |
| `!welcome channel` | `/welcome channel` | Registered | Passed on both surfaces | Blocked |
| `!welcome disable` | `/welcome disable` | Registered | Passed on both surfaces | Blocked |
| `!welcome embed` | `/welcome embed` | Registered | Passed on both surfaces | Blocked |
| `!welcome enable` | `/welcome enable` | Registered | Passed on both surfaces | Blocked |
| `!welcome message` | `/welcome message` | Registered | Passed on both surfaces | Blocked |
| `!welcome preview` | `/welcome preview` | Registered | Passed on both surfaces | Blocked |
| `!welcome setup` | `/welcome setup` | Registered | Passed on both surfaces | Blocked |
| `!whitelist` | `/whitelist` | Registered | Passed on both surfaces | Blocked |
| `!whitelisted` | `/whitelisted` | Registered | Passed on both surfaces | Blocked |
| `!whitelistreset` | `/whitelistreset` | Registered | Passed on both surfaces | Blocked |
