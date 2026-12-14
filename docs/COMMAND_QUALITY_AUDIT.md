# Milestone 4 command quality audit

Baseline `796b6a3` on clean branch `work`. All 74 offline tests passed. The command dispatch, permission and SQLite harnesses use local objects and temporary databases. Discord gateway delivery, deployed roles, external provider credentials and live registrations were outside this baseline.

## Priorities

| Priority | Area | Implementation and quality findings |
| --- | --- | --- |
| P0 | Tickets | Category setup and posting use separate Discord/category configuration. Persistent close/delete controls exist. Lock and close only revoke the opener’s message permission, leaving added members and thread access. A Discord send failure after channel creation can leave an open ticket without its controls. Transcript generation holds a lock across tickets. |
| P0 | Shutdown and storage | The 74-test run passed while a scheduled command completion reported `Cannot operate on a closed database`. The bot closes SQLite while dispatched event handlers can still run. Settings written one key at a time can be partially committed. Migration backups, data checks and startup registration safeguards already exist. |
| P0 | Security | Anti-nuke aggregates fresh audit entries and excludes authorized actors. Emergency applies and restores Discord overwrites sequentially, can abort halfway, and the restore can retain snapshots of deleted channels. Anti-bot kicks may produce unhandled HTTP errors. Owner-only gates and native hierarchy checks are present and must remain. |
| P1 | Command discovery and configuration | Help uses the real registry, checks permissions and has category controls. It repeatedly queries SQLite for individual routes and does not match every slash fallback or prefix alias. Long list rows lose text. Administration already offers a configuration dashboard, an execution modal, application and role gates and categorized logging. |
| P1 | AutoMod and media | Word matches use a regular expression and threshold punishments are configurable. Invite matching lowercases exact codes. Lists are loaded even when their filters are off. Media filtering and keyword reactions handle ordinary Discord content and can perform network operations per message. |
| P1 | Notifications | Twitch access tokens and stream IDs are persisted or cached as appropriate. A cached credential rejected early is reused until expiry. YouTube polls only the newest item, so multiple releases between polls can be missed. A subscription can be removed while a request is in flight. |
| P1 | Role assignment | Activity-generated roles already track grants, but Spotify and vanity removal can take a role added manually. Malformed or deleted reaction-role mappings fail closed, but Discord request errors can leave an event unhandled. Existing safety requires assignable roles and blocklists of elevated capabilities. |
| P1 | Moderation and staff | Moderation validates targets, records reasons, issues timeouts through Discord and confirms large purges and owner-only operations. Audit mixes commands and actions with only a member filter. Server management tracks role timers, uses hierarchy guards and validates channel types. Bulk role updates may skip results with limited diagnostics. Staff restriction commands preserve channel snapshots. |
| P2 | Welcome and goodbye | Both support a channel, templates and previews. Multi-key updates lack atomicity. Image fields accept unchecked strings. One welcome and one goodbye destination per guild are supported. |
| P2 | Utilities and info | Arithmetic uses a bounded evaluator, timers are persistent, polls and member lookups use Discord options. Unsupported private billing is documented, and the public flags used for badges constrain account information. Timer delivery can keep retrying unavailable destinations. |
| P2 | Missing features | Voice has staff bans, voice state logs and info. It has no join-to-create or temporary room owner controls. Neither the registry nor schema provides persistent giveaways. |

Prioritize ticket correctness and shutdown, then shared discovery and moderation configuration, then voice and giveaways. Preserve prefixes, aliases and central permission checks. No production commands will be run during offline verification.

## Route-by-route review

The registry was loaded against a temporary copy of the schema. The table preserves each documented route and captures its concrete callback, converters and native or additional guard. Database and Discord columns describe references directly visible in that callback, including module-specific helper names where the operation is delegated. Review those together with the module findings above for response behavior, external dependencies and performance. Dispatch coverage is offline and includes mocked Discord behavior, so route presence and coverage cannot establish live usability.

| Slash path | Implementation | Validation inputs | Guard | Database references | Discord/response references |
| --- | --- | --- | --- | --- | --- | --- |
| `/antinuke status` | `cogs/security.py:147` | — | administrator | entries, items | listing |
| `/antinuke config` | `cogs/security.py:173` | <threshold> <seconds> <"alert"\|"timeout"\|"strip"\|"ban"> <channel> | administrator, server owner or extra owner | put | confirmed, reply, trusted |
| `/antinuke disable` | `cogs/security.py:210` | — | administrator, server owner or extra owner | put | reply, trusted |
| `/antinuke enable` | `cogs/security.py:203` | — | administrator, server owner or extra owner | put | reply, trusted |
| `/antinuke rule` | `cogs/security.py:157` | <action> <threshold> <seconds> | administrator, server owner or extra owner | put | reply, trusted |
| `/extraowner list` | `cogs/security.py:266` | — | administrator | entries, keys | listing |
| `/extraowner reset` | `cogs/security.py:291` | — | administrator, server owner | clear | confirmed, owner, reply |
| `/extraowner set` | `cogs/security.py:279` | <member> | administrator, server owner | put | confirmed, owner, reply |
| `/extraowner view` | `cogs/security.py:274` | — | administrator | — | delegated |
| `/nightmode status` | `cogs/security.py:195` | — | administrator | get | reply |
| `/nightmode disable` | `cogs/security.py:224` | — | administrator, server owner or extra owner | put | reply, trusted |
| `/nightmode enable` | `cogs/security.py:217` | — | administrator, server owner or extra owner | put | reply, trusted |
| `/unwhitelist` | `cogs/security.py:239` | <member> | administrator, server owner | drop | owner, reply |
| `/whitelist` | `cogs/security.py:231` | <member> | administrator, server owner | put | owner, reply |
| `/whitelisted` | `cogs/security.py:247` | — | administrator | entries, keys | listing |
| `/whitelistreset` | `cogs/security.py:257` | — | administrator, server owner | clear | confirmed, owner, reply |
| `/activityrole list` | `cogs/assignment.py:205` | — | administrator | entries | listing |
| `/activityrole remove` | `cogs/assignment.py:236` | <role> | administrator | drop | reply |
| `/activityrole set` | `cogs/assignment.py:220` | <role> <"playing"\|"streaming"\|"listening"\|"watching"\|"competing"\|"custom"> [text] | administrator | put | check_activity_role, reply |
| `/autorole status` | `cogs/assignment.py:79` | — | administrator | — | summary |
| `/autorole bots status` | `cogs/assignment.py:97` | — | administrator | — | summary |
| `/autorole bots add` | `cogs/assignment.py:102` | <role> | administrator | put | reply |
| `/autorole bots remove` | `cogs/assignment.py:110` | <role> | administrator | drop | reply |
| `/autorole config` | `cogs/assignment.py:92` | — | administrator | — | summary |
| `/autorole humans status` | `cogs/assignment.py:116` | — | administrator | — | summary |
| `/autorole humans add` | `cogs/assignment.py:121` | <role> | administrator | put | reply |
| `/autorole humans remove` | `cogs/assignment.py:129` | <role> | administrator | drop | reply |
| `/autorole reset status` | `cogs/assignment.py:159` | — | administrator | — | summary |
| `/autorole reset all` | `cogs/assignment.py:164` | — | administrator | clear | confirmed, reply |
| `/autorole reset bots` | `cogs/assignment.py:171` | — | administrator | clear | confirmed, reply |
| `/autorole reset humans` | `cogs/assignment.py:178` | — | administrator | clear | confirmed, reply |
| `/autorole spotify status` | `cogs/assignment.py:135` | — | administrator | — | summary |
| `/autorole spotify remove` | `cogs/assignment.py:153` | — | administrator | drop | reply |
| `/autorole spotify set` | `cogs/assignment.py:140` | <role> | administrator | put | check_activity_role, reply |
| `/automod status` | `cogs/filters.py:50` | — | manage_guild | — | config |
| `/automod allow entries` | `cogs/filters.py:147` | — | manage_guild | — | config |
| `/automod allow invite` | `cogs/filters.py:250` | <value> [allowed=True] | manage_guild | put | reply |
| `/automod allow link` | `cogs/filters.py:243` | <value> [allowed=True] | manage_guild | put | reply |
| `/automod badwords entries` | `cogs/filters.py:142` | — | manage_guild | — | config |
| `/automod badwords add` | `cogs/filters.py:197` | <word> | manage_guild | put | reply |
| `/automod badwords list` | `cogs/filters.py:216` | — | manage_guild | — | config |
| `/automod badwords remove` | `cogs/filters.py:204` | <word> | manage_guild | drop | reply |
| `/automod badwords reset` | `cogs/filters.py:211` | — | manage_guild | — | reset |
| `/automod config` | `cogs/filters.py:66` | — | manage_guild | — | config |
| `/automod disable` | `cogs/filters.py:61` | — | manage_guild | — | save |
| `/automod duration` | `cogs/filters.py:86` | <minutes> | manage_guild | — | save |
| `/automod enable` | `cogs/filters.py:56` | — | manage_guild | — | save |
| `/automod ignore entries` | `cogs/filters.py:96` | — | manage_guild | — | config |
| `/automod ignore channel` | `cogs/filters.py:101` | <target> | manage_guild | put | reply |
| `/automod ignore reset` | `cogs/filters.py:157` | — | manage_guild | — | reset |
| `/automod ignore role` | `cogs/filters.py:107` | <target> | manage_guild | put | reply |
| `/automod ignore show` | `cogs/filters.py:152` | — | manage_guild | — | config |
| `/automod ignore user` | `cogs/filters.py:113` | <target> | manage_guild | put | reply |
| `/automod logging` | `cogs/filters.py:91` | <channel> | manage_guild | — | save |
| `/automod punishment` | `cogs/filters.py:81` | <"log"\|"delete"\|"timeout"> | manage_guild | — | save |
| `/automod threshold` | `cogs/filters.py:76` | <"flood"\|"duplicate"\|"mentions"\|"massmention"\|"link"\|"invite"\|"emoji"\|"attachment"\|"word"> <hits> | manage_guild | — | save |
| `/automod toggle` | `cogs/filters.py:71` | <"flood"\|"duplicate"\|"mentions"\|"massmention"\|"link"\|"invite"\|"emoji"\|"attachment"\|"word"> <enabled> | manage_guild | — | save |
| `/automod unignore entries` | `cogs/filters.py:119` | — | manage_guild | — | config |
| `/automod unignore channel` | `cogs/filters.py:124` | <target> | manage_guild | drop | reply |
| `/automod unignore role` | `cogs/filters.py:130` | <target> | manage_guild | drop | reply |
| `/automod unignore user` | `cogs/filters.py:136` | <target> | manage_guild | drop | reply |
| `/blacklistword list` | `cogs/filters.py:167` | — | manage_guild | — | config |
| `/blacklistword add` | `cogs/filters.py:173` | <word> | manage_guild | put | reply |
| `/blacklistword bypass list` | `cogs/filters.py:221` | — | manage_guild | — | config |
| `/blacklistword bypass add` | `cogs/filters.py:226` | <target> | manage_guild | put | reply |
| `/blacklistword bypass remove` | `cogs/filters.py:232` | <target> | manage_guild | drop | reply |
| `/blacklistword bypass show` | `cogs/filters.py:238` | — | manage_guild | — | config |
| `/blacklistword config` | `cogs/filters.py:192` | — | manage_guild | — | config |
| `/blacklistword remove` | `cogs/filters.py:180` | <word> | manage_guild | drop | reply |
| `/blacklistword reset` | `cogs/filters.py:187` | — | manage_guild | — | reset |
| `/automation list` | `cogs/administration.py:250` | — | manage_guild | entries, items | listing |
| `/automation remove` | `cogs/administration.py:279` | <event> | manage_guild | drop | reply |
| `/automation set` | `cogs/administration.py:263` | <event> <channel> <message> | manage_guild | put | reply |
| `/logchannel` | `cogs/administration.py:221` | ["members"\|"messages"\|"roles"\|"channels"\|"permissions"\|"voice"\|"moderation"\|"tickets"\|"security"\|"automod"\|"media"\|"reports"] [channel] [clear=False] | manage_guild | drop, entries, put | listing, reply |
| `/react status` | `cogs/media.py:81` | — | manage_guild | — | delegated |
| `/react add` | `cogs/media.py:89` | <channel> <keyword> <emoji> [enabled=True] | manage_guild | put | reply |
| `/react list` | `cogs/media.py:115` | — | manage_guild | entries, items | listing |
| `/react remove` | `cogs/media.py:109` | <channel> <keyword> | manage_guild | drop | reply |
| `/react reset` | `cogs/media.py:124` | — | manage_guild | clear | confirmed, reply |
| `/commandrole menu` | `cogs/command_permissions.py:282` | [command] [role] [restricted=True] | administrator | — | change, check, reply, resolve, show |
| `/commandrole add` | `cogs/command_permissions.py:329` | <command> <role> [second] [third] | administrator | — | change |
| `/commandrole defaults` | `cogs/command_permissions.py:388` | ["native"\|"roles"\|"administrator"\|"owner"] [role] [second] [third] [admin_bypass] [reset=False] | administrator, server owner | — | change, show |
| `/commandrole disable` | `cogs/command_permissions.py:376` | <command> | administrator | — | change |
| `/commandrole enable` | `cogs/command_permissions.py:382` | <command> | administrator | — | change |
| `/commandrole list` | `cogs/command_permissions.py:361` | [configured_only=True] | administrator | — | listing, rules |
| `/commandrole remove` | `cogs/command_permissions.py:342` | <command> <role> [second] [third] | administrator | — | change |
| `/commandrole reset` | `cogs/command_permissions.py:355` | <command> | administrator | — | change |
| `/commandrole set` | `cogs/command_permissions.py:307` | <command> [role] [second] [third] ["native"\|"roles"\|"administrator"\|"owner"=roles] [admin_bypass] | administrator | — | change |
| `/commandrole view` | `cogs/command_permissions.py:301` | <command> | administrator | — | resolve, show |
| `/config` | `cogs/administration.py:199` | — | administrator | — | configuration_menu |
| `/dashboard` | `cogs/administration.py:193` | — | administrator | — | configuration_menu |
| `/prefix` | `cogs/help.py:95` | <prefix> | manage_guild | put | reply |
| `/help` | `cogs/help.py:81` | [search] | Member | get | reply |
| `/media status` | `cogs/media.py:13` | — | manage_guild | — | delegated |
| `/media bypass list` | `cogs/media.py:57` | — | manage_guild | — | delegated |
| `/media bypass add` | `cogs/media.py:69` | <target> | manage_guild | put | reply |
| `/media bypass remove` | `cogs/media.py:75` | <target> | manage_guild | drop | reply |
| `/media bypass show` | `cogs/media.py:62` | — | manage_guild | entries, keys | listing |
| `/media config` | `cogs/media.py:45` | — | manage_guild | entries, items | listing |
| `/media remove` | `cogs/media.py:39` | <channel> | manage_guild | drop | reply |
| `/media setup` | `cogs/media.py:19` | <channel> [types=image,video] [message=Please include an allowed attachment.] | manage_guild | put | reply |
| `/audit` | `cogs/moderation.py:169` | [member] | view_audit_log | rows | listing |
| `/ban` | `cogs/moderation.py:70` | <member> <reason> | ban_members | — | ban, confirmed, record, reply |
| `/chatban` | `cogs/staff.py:89` | <member> <reason> | administrator | — | restriction |
| `/chatbanlist` | `cogs/staff.py:111` | — | moderate_members | entries, items | listing |
| `/clear recent` | `cogs/moderation.py:208` | <amount> | manage_messages | — | — |
| `/clear contains` | `cogs/moderation.py:239` | <amount> <text> | manage_messages | — | — |
| `/clear embeds` | `cogs/moderation.py:214` | <amount> | manage_messages | — | — |
| `/clear files` | `cogs/moderation.py:219` | <amount> | manage_messages | — | — |
| `/clear images` | `cogs/moderation.py:224` | <amount> | manage_messages | — | — |
| `/clear reactions` | `cogs/moderation.py:234` | <amount> | manage_messages | — | — |
| `/clearwarns` | `cogs/moderation.py:157` | <member> <reason> | moderate_members | execute | confirmed, record, reply |
| `/delemoji` | `cogs/staff.py:161` | <emoji> <reason> | manage_expressions | — | confirmed, record, reply |
| `/delsticker` | `cogs/staff.py:171` | <sticker> <reason> | manage_expressions | — | confirmed, record, reply |
| `/editsnipe` | `cogs/moderation.py:276` | — | manage_messages | — | reply |
| `/kick` | `cogs/moderation.py:81` | <member> <reason> | kick_members | — | confirmed, kick, record, reply |
| `/mute` | `cogs/moderation.py:92` | <member> <minutes> <reason> | moderate_members | — | record, reply, timeout |
| `/nick` | `cogs/moderation.py:197` | <member> <nickname> <reason> | manage_nicknames | — | edit, record, reply |
| `/nuke` | `cogs/staff.py:124` | <reason> | administrator, server owner | — | confirmed, record, reply |
| `/purgebots` | `cogs/moderation.py:251` | <amount> | manage_messages | — | — |
| `/purgeuser` | `cogs/moderation.py:244` | <member> <amount> | manage_messages | — | — |
| `/snipe` | `cogs/moderation.py:276` | — | manage_messages | — | reply |
| `/unban` | `cogs/moderation.py:115` | <user_id> <reason> | ban_members | — | record, reply, unban |
| `/unbanall` | `cogs/moderation.py:130` | <reason> | administrator, server owner | — | bans, confirmed, record, reply, unban |
| `/unchatban` | `cogs/staff.py:95` | <member> <reason> | administrator | — | restriction |
| `/unmute` | `cogs/moderation.py:106` | <member> <reason> | moderate_members | — | record, reply, timeout |
| `/vcban` | `cogs/staff.py:77` | <member> <reason> | administrator | — | restriction |
| `/vcbanlist` | `cogs/staff.py:101` | — | moderate_members | entries, items | listing |
| `/vcunban` | `cogs/staff.py:83` | <member> <reason> | administrator | — | restriction |
| `/warn` | `cogs/moderation.py:142` | <member> <reason> | moderate_members | execute | record, reply |
| `/setnotif config` | `cogs/notifications.py:40` | — | manage_guild | — | delegated |
| `/setnotif list` | `cogs/notifications.py:86` | — | manage_guild | entries, items | listing |
| `/setnotif reset` | `cogs/notifications.py:98` | — | manage_guild | clear | confirmed, reply |
| `/setnotif twitch` | `cogs/notifications.py:62` | <account> <channel> [title=Now live] [color=#9b59b6] | manage_guild | — | save |
| `/setnotif youtube` | `cogs/notifications.py:74` | <account> <channel> [title=New upload] [color=#9b59b6] | manage_guild | — | save |
| `/rr config` | `cogs/assignment.py:374` | — | administrator | — | panels |
| `/rr add` | `cogs/assignment.py:402` | <channel> <role> <emoji> ["buttons"\|"select"\|"reactions"=buttons] [message_id] | administrator | get, put | edit_panel, fetch_message, reply, send |
| `/rr clear` | `cogs/assignment.py:471` | <message_id> | administrator | drop | confirmed, reply |
| `/rr list` | `cogs/assignment.py:397` | — | administrator | — | panels |
| `/rr mode` | `cogs/assignment.py:447` | <message_id> <"toggle"\|"persistent"\|"exclusive"> | administrator | get, put | reply |
| `/rr remove` | `cogs/assignment.py:459` | <message_id> <role> | administrator | get, put | edit_panel, fetch_message, get_channel, reply |
| `/rr reset` | `cogs/assignment.py:478` | — | administrator | clear | confirmed, reply |
| `/give` | `cogs/staff.py:143` | <member> <role> [reason=Role assignment] | manage_roles | — | reply |
| `/removerole info` | `cogs/management.py:277` | <member> <role> <reason> | administrator | — | reply |
| `/removerole all` | `cogs/management.py:341` | <role> | administrator | — | bulk |
| `/removerole bots` | `cogs/management.py:353` | <role> | administrator | — | bulk |
| `/removerole humans` | `cogs/management.py:347` | <role> | administrator | — | bulk |
| `/role info` | `cogs/management.py:83` | <role> | manage_roles | — | listing |
| `/role add` | `cogs/management.py:98` | <member> <role> [reason=Role assignment] | manage_roles | — | command, reply |
| `/role all` | `cogs/management.py:317` | <role> | administrator, manage_roles | — | bulk, command |
| `/role bots` | `cogs/management.py:329` | <role> | administrator, manage_roles | — | bulk, command |
| `/role compare` | `cogs/management.py:264` | <first> <second> | manage_roles | — | command, listing |
| `/role config` | `cogs/management.py:161` | <role> | manage_roles | — | command, listing |
| `/role create` | `cogs/management.py:126` | <name> | manage_roles | — | command, create_role, reply |
| `/role delete` | `cogs/management.py:132` | <role> | manage_roles | — | command, confirmed, delete, reply |
| `/role edit` | `cogs/management.py:141` | <role> <name> <color> <position> | manage_roles | — | command, edit, reply |
| `/role humans` | `cogs/management.py:323` | <role> | administrator, manage_roles | — | bulk, command |
| `/role permission` | `cogs/management.py:186` | <role> <permission> <enabled> | manage_roles | — | command, confirmed, edit, fetch_role, record, reply |
| `/role preset` | `cogs/management.py:220` | <role> <"reader"\|"participant"\|"voice"\|"general"\|"moderator"> | manage_roles | — | command, confirmed, edit, fetch_role, record, reply |
| `/role remove` | `cogs/management.py:106` | <member> <role> <reason> | manage_roles | — | command, reply |
| `/role temp` | `cogs/management.py:112` | <member> <role> <minutes> <reason> | manage_roles | — | command, reply |
| `/role unverified` | `cogs/management.py:335` | <role> | administrator, manage_roles | — | bulk, command |
| `/roleicon` | `cogs/staff.py:152` | <role> <emoji> | manage_roles | — | edit, reply |
| `/topcheck check` | `cogs/staff.py:181` | <member> | manage_roles | get | reply |
| `/topcheck disable` | `cogs/staff.py:203` | — | manage_roles | get, put | reply |
| `/topcheck enable` | `cogs/staff.py:194` | — | manage_roles | get, put | reply |
| `/topcheck status` | `cogs/staff.py:212` | — | manage_roles | get | reply |
| `/vanityroles config` | `cogs/assignment.py:315` | — | administrator | entries, items | listing |
| `/vanityroles reset` | `cogs/assignment.py:345` | — | administrator | clear | confirmed, reply |
| `/vanityroles setup` | `cogs/assignment.py:327` | <role> <phrase> | administrator | put | check_activity_role, reply |
| `/vanityroles show` | `cogs/assignment.py:352` | — | administrator | — | delegated |
| `/vanityroles stats` | `cogs/assignment.py:367` | — | administrator | get | get_role, reply |
| `/vanityroles test` | `cogs/assignment.py:357` | <member> | administrator | entries | matches, reply |
| `/vanityroles toggle` | `cogs/assignment.py:339` | <enabled> | administrator | put | reply |
| `/antibot config` | `cogs/antibot.py:13` | ["log"\|"kick"\|"off"] | administrator | get, put | confirmed, reply |
| `/antibot list` | `cogs/antibot.py:59` | — | administrator | entries | listing |
| `/antibot remove` | `cogs/antibot.py:25` | — | administrator | drop | reply |
| `/antibot reset` | `cogs/antibot.py:73` | — | administrator | clear | confirmed, reply |
| `/antibot unwelcomebypass` | `cogs/antibot.py:52` | <bot_id> | administrator | drop | reply |
| `/antibot unwhitelist` | `cogs/antibot.py:38` | <bot_id> | administrator | drop | reply |
| `/antibot welcomebypass` | `cogs/antibot.py:45` | <bot_id> | administrator | put | reply |
| `/antibot whitelist` | `cogs/antibot.py:31` | <bot_id> | administrator | put | reply |
| `/emergency status` | `cogs/security.py:299` | — | administrator | get | reply |
| `/emergency authorise` | `cogs/security.py:329` | <member> <allow> | administrator, server owner | put | owner, reply |
| `/emergency disable` | `cogs/security.py:388` | — | administrator, emergency authority | — | recover |
| `/emergency enable` | `cogs/security.py:357` | <reason> | administrator, emergency authority | get, put | confirmed, emergency_access, reply, report |
| `/emergency policy` | `cogs/security.py:336` | <permissions> [channel] | administrator, server owner | put | owner, reply |
| `/emergency role` | `cogs/security.py:322` | <role> | administrator, server owner | put | owner, reply |
| `/emergencyrestore` | `cogs/security.py:418` | — | administrator, emergency authority | — | recover |
| `/emergencysituation` | `cogs/security.py:424` | — | administrator | — | delegated |
| `/channel inspect` | `cogs/management.py:462` | <channel> | manage_channels | — | reply |
| `/channel create` | `cogs/management.py:471` | <name> | manage_channels | — | command, create_text_channel, reply |
| `/channel delete` | `cogs/management.py:502` | <channel> <reason> | administrator, manage_channels | — | command, confirmed, delete, record, reply |
| `/channel permission` | `cogs/management.py:479` | <channel> <role> <permission> <value> | administrator, manage_channels | — | command, confirmed, overwrites_for, reply, set_permissions |
| `/clone` | `cogs/management.py:451` | — | manage_channels | — | reply |
| `/hide` | `cogs/management.py:401` | <reason> | manage_roles | — | channels |
| `/hideall` | `cogs/management.py:425` | <reason> | administrator | — | channels |
| `/lock` | `cogs/management.py:389` | <reason> | manage_roles | — | channels |
| `/lockall` | `cogs/management.py:413` | <reason> | administrator | — | channels |
| `/slowmode` | `cogs/management.py:437` | <seconds> | manage_channels | — | reply |
| `/unhide` | `cogs/management.py:407` | <reason> | manage_roles | — | channels |
| `/unhideall` | `cogs/management.py:431` | <reason> | administrator | — | channels |
| `/unlock` | `cogs/management.py:395` | <reason> | manage_roles | — | channels |
| `/unlockall` | `cogs/management.py:419` | <reason> | administrator | — | channels |
| `/unslowmode` | `cogs/management.py:444` | — | manage_channels | — | reply |
| `/ticket status` | `cogs/tickets.py:253` | — | Member | — | find, reply |
| `/ticket add` | `cogs/tickets.py:688` | <member> | ticket staff | — | act, reply |
| `/ticket categories` | `cogs/tickets.py:302` | — | administrator | — | listing, saved_categories |
| `/ticket claim` | `cogs/tickets.py:652` | — | ticket staff | — | act, reply |
| `/ticket close` | `cogs/tickets.py:676` | <value> | opener or ticket staff | — | act, reply |
| `/ticket controls` | `cogs/tickets.py:724` | — | ticket staff | — | find, reply |
| `/ticket delete` | `cogs/tickets.py:715` | — | ticket staff | — | act, check_delete, confirmed, reply |
| `/ticket lock` | `cogs/tickets.py:658` | — | ticket staff | — | act, reply |
| `/ticket panel` | `cogs/tickets.py:314` | <channel> <title> <description> [categories] ["buttons"\|"select"=buttons] [color=#9b59b6] [thumbnail] [image] [footer=Cosmic ki baddie] | administrator | execute | reply, saved_categories, send |
| `/ticket remove` | `cogs/tickets.py:694` | <member> | ticket staff | — | act, reply |
| `/ticket rename` | `cogs/tickets.py:682` | <value> | ticket staff | — | act, reply |
| `/ticket reopen` | `cogs/tickets.py:670` | — | ticket staff | — | act, reply |
| `/ticket setup` | `cogs/tickets.py:267` | <name> <staff_role> <parent> [one_open=True] [welcome=Describe how the team can help.] | administrator | execute | reply |
| `/ticket stats` | `cogs/tickets.py:734` | — | manage_guild | rows | listing |
| `/ticket transcript` | `cogs/tickets.py:700` | — | ticket staff | — | act, reply |
| `/ticket unlock` | `cogs/tickets.py:664` | — | ticket staff | — | act, reply |
| `/banner show` | `cogs/utilities.py:212` | [member] | Member | — | reply |
| `/banner user` | `cogs/utilities.py:218` | <member> | Member | — | delegated |
| `/info summary` | `cogs/utilities.py:194` | — | Member | — | delegated |
| `/info avatar` | `cogs/utilities.py:207` | [member] | Member | — | reply |
| `/info boostcount` | `cogs/utilities.py:282` | — | Member | — | reply |
| `/info botinfo` | `cogs/utilities.py:235` | — | Member | — | reply |
| `/info channelinfo` | `cogs/utilities.py:319` | [channel] | Member | — | reply |
| `/info github` | `cogs/utilities.py:306` | — | Member | — | reply |
| `/info joined-at` | `cogs/utilities.py:290` | [member] | Member | — | reply |
| `/info membercount` | `cogs/utilities.py:199` | — | Member | — | reply |
| `/info permissions` | `cogs/utilities.py:325` | [member] | Member | — | listing |
| `/info ping` | `cogs/utilities.py:296` | — | Member | — | reply |
| `/info roleinfo` | `cogs/utilities.py:274` | <role> | Member | — | reply |
| `/info serverbanner` | `cogs/utilities.py:229` | — | Member | — | reply |
| `/info servericon` | `cogs/utilities.py:223` | — | Member | — | reply |
| `/info serverinfo` | `cogs/utilities.py:250` | — | Member | — | reply |
| `/info stats` | `cogs/utilities.py:243` | — | Member | — | reply |
| `/info uptime` | `cogs/utilities.py:301` | — | Member | — | reply |
| `/info userinfo` | `cogs/utilities.py:262` | [member] | Member | — | reply |
| `/info vcinfo` | `cogs/utilities.py:311` | <channel> | Member | — | reply |
| `/list summary` | `cogs/utilities.py:333` | — | Member | — | available, listing |
| `/list activedeveloper` | `cogs/utilities.py:386` | — | Member | — | listing |
| `/list admins` | `cogs/utilities.py:342` | — | Member | — | listing |
| `/list bans` | `cogs/utilities.py:449` | — | ban_members | — | bans, listing |
| `/list boosters` | `cogs/utilities.py:351` | — | Member | — | listing |
| `/list bots` | `cogs/utilities.py:356` | — | Member | — | listing |
| `/list createdat` | `cogs/utilities.py:404` | — | Member | — | listing |
| `/list createpos` | `cogs/utilities.py:419` | — | Member | — | listing |
| `/list early` | `cogs/utilities.py:379` | — | Member | — | listing |
| `/list emojis` | `cogs/utilities.py:462` | — | Member | — | listing |
| `/list inrole` | `cogs/utilities.py:399` | <role> | Member | — | listing |
| `/list joinedat` | `cogs/utilities.py:434` | — | Member | — | listing |
| `/list moderators` | `cogs/utilities.py:366` | — | Member | — | listing |
| `/list muted` | `cogs/utilities.py:361` | — | Member | — | listing |
| `/list roles` | `cogs/utilities.py:457` | — | Member | — | listing |
| `/utility summary` | `cogs/utilities.py:43` | — | Member | — | available, listing |
| `/utility afk` | `cogs/utilities.py:68` | [reason=Away] | Member | put | reply |
| `/utility calc` | `cogs/utilities.py:58` | <expression> | Member | — | reply |
| `/utility embed` | `cogs/utilities.py:149` | <title> <description> | manage_messages | — | reply |
| `/utility enlarge` | `cogs/utilities.py:178` | <emoji> | Member | — | reply |
| `/utility hash` | `cogs/utilities.py:63` | <text> | Member | — | reply |
| `/utility invite` | `cogs/utilities.py:167` | — | Member | — | reply |
| `/utility poll` | `cogs/utilities.py:113` | <question> <options> | Member | — | reply |
| `/utility report` | `cogs/utilities.py:129` | <member> <reason> | Member | get | get_channel, reply |
| `/utility rickroll` | `cogs/utilities.py:141` | — | Member | — | reply |
| `/utility steal` | `cogs/utilities.py:184` | <emoji> <name> | manage_expressions | — | create_custom_emoji, reply |
| `/utility timer` | `cogs/utilities.py:95` | <minutes> <text> | Member | put | reply |
| `/utility tts` | `cogs/utilities.py:156` | <text> | send_tts_messages | — | reply |
| `/goodbye status` | `cogs/greetings.py:153` | — | manage_guild | entries | reply |
| `/goodbye channel` | `cogs/greetings.py:178` | <channel> | manage_guild | put | reply |
| `/goodbye disable` | `cogs/greetings.py:221` | — | manage_guild | put | reply |
| `/goodbye embed` | `cogs/greetings.py:184` | <enabled> [color=#9b59b6] [image] [thumbnail] [footer=Cosmic ki baddie] | manage_guild | put | reply |
| `/goodbye enable` | `cogs/greetings.py:215` | — | manage_guild | put | reply |
| `/goodbye message` | `cogs/greetings.py:171` | <message> | manage_guild | put | reply |
| `/goodbye preview` | `cogs/greetings.py:205` | [draft] | manage_guild | entries | reply |
| `/goodbye setup` | `cogs/greetings.py:161` | <channel> <message> | manage_guild | put | reply |
| `/welcome status` | `cogs/greetings.py:79` | — | manage_guild | entries | reply |
| `/welcome channel` | `cogs/greetings.py:104` | <channel> | manage_guild | put | reply |
| `/welcome disable` | `cogs/greetings.py:147` | — | manage_guild | put | reply |
| `/welcome embed` | `cogs/greetings.py:110` | <enabled> [color=#9b59b6] [image] [thumbnail] [footer=Cosmic ki baddie] | manage_guild | put | reply |
| `/welcome enable` | `cogs/greetings.py:141` | — | manage_guild | put | reply |
| `/welcome message` | `cogs/greetings.py:97` | <message> | manage_guild | put | reply |
| `/welcome preview` | `cogs/greetings.py:131` | [draft] | manage_guild | entries | reply |
| `/welcome setup` | `cogs/greetings.py:87` | <channel> <message> | manage_guild | put | reply |
