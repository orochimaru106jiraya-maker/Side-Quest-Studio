# Command reference

Generated from registered hybrid commands. Run `python -m core.catalog` after changing the registry. The prefix shown here is the default. Angle brackets mark required arguments, square brackets mark optional arguments. Quote prefix arguments containing spaces. Use Discord’s slash options for typed inputs.

Utility and info subcommands also accept short prefix forms, including `!calc`, `!avatar` and `!ping`. Command-specific staff role restrictions, channel access, role hierarchy, emergency state and ticket ownership can further limit access. Use `/help` in your server for filtered results.

Discord’s standard bot API does not expose members’ invoices or private billing history. `list invoice` is unsupported. Badge lists use only public flags reported by Discord. `list createpos` ranks current cached members by account creation time, oldest first, breaking ties by ID.


## Anti-Nuke

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!antinuke` | `/antinuke status` | Native permission | administrator | Inspect audit-based protection settings. |
| `!antinuke config <threshold> <seconds> <"alert"\|"timeout"\|"strip"\|"ban"> <channel>` | `/antinuke config` | Authority protected | administrator, server owner or extra owner | Set evidence requirements, response and security alert destination. |
| `!antinuke disable` | `/antinuke disable` | Authority protected | administrator, server owner or extra owner | disable antinuke for this server. |
| `!antinuke enable` | `/antinuke enable` | Authority protected | administrator, server owner or extra owner | enable antinuke for this server. |
| `!antinuke rule <action> <threshold> <seconds>` | `/antinuke rule` | Authority protected | administrator, server owner or extra owner | Set a dedicated detection threshold and time window for one audit action. |
| `!extraowner` | `/extraowner list` | Native permission | administrator | List explicitly delegated senior administrators. |
| `!extraowner reset` | `/extraowner reset` | Authority protected | administrator, server owner | Owner only. Remove all delegated extra owners. |
| `!extraowner set <member>` | `/extraowner set` | Authority protected | administrator, server owner | Owner only. Delegate protection controls to an administrator. |
| `!extraowner view` | `/extraowner view` | Native permission | administrator | View configured extra owners. |
| `!nightmode` | `/nightmode status` | Native permission | administrator | Inspect stricter audit thresholds (one fewer event, minimum two). |
| `!nightmode disable` | `/nightmode disable` | Authority protected | administrator, server owner or extra owner | disable nightmode for this server. |
| `!nightmode enable` | `/nightmode enable` | Authority protected | administrator, server owner or extra owner | enable nightmode for this server. |
| `!unwhitelist <member>` | `/unwhitelist` | Authority protected | administrator, server owner | Remove an anti-nuke exemption. |
| `!whitelist <member>` | `/whitelist` | Authority protected | administrator, server owner | Owner only. Exempt one account from anti-nuke enforcement. |
| `!whitelisted` | `/whitelisted` | Native permission | administrator | List explicit anti-nuke exemptions. |
| `!whitelistreset` | `/whitelistreset` | Authority protected | administrator, server owner | Clear all explicit anti-nuke exemptions. |

## Auto Roles

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!activityrole` | `/activityrole list` | Native permission | administrator | View automatic roles for visible Discord activities. |
| `!activityrole remove <role>` | `/activityrole remove` | Native permission | administrator | Remove an activity rule. Roles assigned by it clear on the next presence update. |
| `!activityrole set <role> <"playing"\|"streaming"\|"listening"\|"watching"\|"competing"\|"custom"> [text]` | `/activityrole set` | Native permission | administrator | Assign a dedicated role for an activity type and optional matching text. |
| `!autorole` | `/autorole status` | Native permission | administrator | Inspect roles assigned automatically on join or Spotify presence. |
| `!autorole bots` | `/autorole bots status` | Native permission | administrator | Inspect bots auto role settings. |
| `!autorole bots add <role>` | `/autorole bots add` | Native permission | administrator | add bots auto role settings. |
| `!autorole bots remove <role>` | `/autorole bots remove` | Native permission | administrator | remove bots auto role settings. |
| `!autorole config` | `/autorole config` | Native permission | administrator | Show the current auto role settings. |
| `!autorole humans` | `/autorole humans status` | Native permission | administrator | Inspect humans auto role settings. |
| `!autorole humans add <role>` | `/autorole humans add` | Native permission | administrator | add humans auto role settings. |
| `!autorole humans remove <role>` | `/autorole humans remove` | Native permission | administrator | remove humans auto role settings. |
| `!autorole reset` | `/autorole reset status` | Native permission | administrator | Inspect reset auto role settings. |
| `!autorole reset all` | `/autorole reset all` | Native permission | administrator | Reset reset auto role settings. |
| `!autorole reset bots` | `/autorole reset bots` | Native permission | administrator | Reset reset auto role settings. |
| `!autorole reset humans` | `/autorole reset humans` | Native permission | administrator | Reset reset auto role settings. |
| `!autorole spotify` | `/autorole spotify status` | Native permission | administrator | Inspect spotify auto role settings. |
| `!autorole spotify remove` | `/autorole spotify remove` | Native permission | administrator | remove spotify auto role settings. |
| `!autorole spotify set <role>` | `/autorole spotify set` | Native permission | administrator | set spotify auto role settings. |

## AutoMod

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!automod` | `/automod status` | Native permission | manage_guild | View configured message filters, thresholds, and actions. |
| `!automod allow` | `/automod allow entries` | Native permission | manage_guild | Inspect allow entries. |
| `!automod allow invite <value> [allowed=True]` | `/automod allow invite` | Native permission | manage_guild | Allow or remove an exact invite code. |
| `!automod allow link <value> [allowed=True]` | `/automod allow link` | Native permission | manage_guild | Allow or remove an exact link hostname. |
| `!automod badwords` | `/automod badwords entries` | Native permission | manage_guild | Inspect badwords entries. |
| `!automod badwords add <word>` | `/automod badwords add` | Native permission | manage_guild | add entries in the whole-word filter. |
| `!automod badwords list` | `/automod badwords list` | Native permission | manage_guild | list entries in the whole-word filter. |
| `!automod badwords remove <word>` | `/automod badwords remove` | Native permission | manage_guild | remove entries in the whole-word filter. |
| `!automod badwords reset` | `/automod badwords reset` | Native permission | manage_guild | reset entries in the whole-word filter. |
| `!automod config` | `/automod config` | Native permission | manage_guild | Inspect AutoMod enforcement. |
| `!automod disable` | `/automod disable` | Native permission | manage_guild | Configure AutoMod enforcement. |
| `!automod duration <minutes>` | `/automod duration` | Native permission | manage_guild | Set AutoMod timeout duration in minutes. |
| `!automod enable` | `/automod enable` | Native permission | manage_guild | Configure AutoMod enforcement. |
| `!automod ignore` | `/automod ignore entries` | Native permission | manage_guild | Inspect ignore entries. |
| `!automod ignore channel <target>` | `/automod ignore channel` | Native permission | manage_guild | Exempt this channel. |
| `!automod ignore reset` | `/automod ignore reset` | Native permission | manage_guild | Clear all filter exemptions. |
| `!automod ignore role <target>` | `/automod ignore role` | Native permission | manage_guild | Exempt this role. |
| `!automod ignore show` | `/automod ignore show` | Native permission | manage_guild | List all configured exemptions. |
| `!automod ignore user <target>` | `/automod ignore user` | Native permission | manage_guild | Exempt this user. |
| `!automod logging <channel>` | `/automod logging` | Native permission | manage_guild | Set the filter log destination. |
| `!automod punishment <"log"\|"delete"\|"timeout">` | `/automod punishment` | Native permission | manage_guild | Choose how confirmed filter matches are handled. |
| `!automod threshold <"flood"\|"duplicate"\|"mentions"\|"massmention"\|"link"\|"invite"\|"emoji"\|"attachment"\|"word"> <hits>` | `/automod threshold` | Native permission | manage_guild | Set the number of matching signals required in 20 seconds. |
| `!automod toggle <"flood"\|"duplicate"\|"mentions"\|"massmention"\|"link"\|"invite"\|"emoji"\|"attachment"\|"word"> <enabled>` | `/automod toggle` | Native permission | manage_guild | Enable or disable one filter. |
| `!automod unignore` | `/automod unignore entries` | Native permission | manage_guild | Inspect ignore entries. |
| `!automod unignore channel <target>` | `/automod unignore channel` | Native permission | manage_guild | Remove exemption for this channel. |
| `!automod unignore role <target>` | `/automod unignore role` | Native permission | manage_guild | Remove exemption for this role. |
| `!automod unignore user <target>` | `/automod unignore user` | Native permission | manage_guild | Remove exemption for this user. |
| `!blacklistword` | `/blacklistword list` | Native permission | manage_guild | List whole words and phrases blocked by the word filter. |
| `!blacklistword add <word>` | `/blacklistword add` | Native permission | manage_guild | add entries in the whole-word filter. |
| `!blacklistword bypass` | `/blacklistword bypass list` | Native permission | manage_guild | Inspect word filter exemptions. |
| `!blacklistword bypass add <target>` | `/blacklistword bypass add` | Native permission | manage_guild | add a user or role exemption for word matching. |
| `!blacklistword bypass remove <target>` | `/blacklistword bypass remove` | Native permission | manage_guild | remove a user or role exemption for word matching. |
| `!blacklistword bypass show` | `/blacklistword bypass show` | Native permission | manage_guild | Show word bypass IDs. |
| `!blacklistword config` | `/blacklistword config` | Native permission | manage_guild | config entries in the whole-word filter. |
| `!blacklistword remove <word>` | `/blacklistword remove` | Native permission | manage_guild | remove entries in the whole-word filter. |
| `!blacklistword reset` | `/blacklistword reset` | Native permission | manage_guild | reset entries in the whole-word filter. |

## Automation

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!automation` | `/automation list` | Native permission | manage_guild | List custom event announcements. |
| `!automation remove <event>` | `/automation remove` | Native permission | manage_guild | Remove a server event announcement. |
| `!automation set <event> <channel> <message>` | `/automation set` | Native permission | manage_guild | Announce a server event. Use {server}, {event}, and {detail}. |
| `!logchannel ["members"\|"messages"\|"roles"\|"channels"\|"permissions"\|"voice"\|"moderation"\|"tickets"\|"security"\|"automod"\|"media"\|"reports"] [channel] [clear=False]` | `/logchannel` | Native permission | manage_guild | View log destinations, set a channel, or clear a destination. |
| `!react` | `/react status` | Native permission | manage_guild | Inspect keyword-triggered automatic reactions. |
| `!react add <channel> <keyword> <emoji> [enabled=True]` | `/react add` | Native permission | manage_guild | React to matching text in a channel using space-separated emoji. |
| `!react list` | `/react list` | Native permission | manage_guild | List keyword reaction rules. |
| `!react remove <channel> <keyword>` | `/react remove` | Native permission | manage_guild | Remove a keyword reaction rule. |
| `!react reset` | `/react reset` | Native permission | manage_guild | Clear automatic reactions for the guild. |

## Community Progression

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!leaderboard ["chat"\|"voice"\|"combined"=chat] ["weekly"\|"monthly"\|"all-time"]` | `/leaderboard` | Guild member | Member | Rank chat, voice or combined XP for this week, this month or all time. |
| `!level [member]` | `/level profile` | Guild member | Member | Show a member's chat, voice and community XP and levels. Prefix aliases: rank. |
| `!level announce [channel] [message]` | `/level announce` | Native permission | manage_guild | Set level-up destination and text. Omit the channel to stop announcements. |
| `!level chat <enabled> [minimum] [maximum] [cooldown] [min_length] [repeat_delay] [multiplier_percent]` | `/level chat` | Native permission | manage_guild | Enable chat XP and configure its range, cooldown seconds, spam limits and multiplier. |
| `!level exclude <"exclude"\|"include"\|"clear"> [channel] [role]` | `/level exclude` | Native permission | manage_guild | Exclude or include a channel, category or role. Clear removes all exclusions. |
| `!level reset <"weekly"\|"monthly">` | `/level reset` | Native permission | administrator | Reset the current weekly or monthly board while keeping lifetime XP and levels. |
| `!level reward <"chat"\|"voice"\|"combined"> <threshold> [role]` | `/level reward` | Native permission | administrator | Assign a safe reward role to a level. Omit the role to clear that threshold. |
| `!level settings` | `/level settings` | Native permission | manage_guild | Inspect leveling, anti-spam, exclusions, announcements and role rewards. |
| `!level setup [timezone] [base_xp] ["linear"\|"quadratic"] [combined] ["weekly"\|"monthly"\|"all-time"] [page_size]` | `/level setup` | Native permission | manage_guild | Set the IANA timezone, level formula, community level and leaderboard defaults. |
| `!level voice <enabled> [interval] [xp] [minimum_people] [multiplier_percent]` | `/level voice` | Native permission | manage_guild | Enable voice XP and configure interval seconds, points, group size and multiplier. |

## Configuration

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!admin` | `/admin overview` | Owner recovery | administrator | Find staff permission, moderation, ticket and voice administration settings. |
| `!admin setup` | `/admin setup` | Owner recovery | administrator | Manage moderation and administration roles, reusable sets and effective command access. |
| `!commandrole [command] [role] [restricted=True]` | `/commandrole menu` | Owner recovery | administrator | Open the command permission editor or use the legacy single-role syntax. |
| `!commandrole add <command> <role> [second] [third]` | `/commandrole add` | Owner recovery | administrator | Add one or more allowed roles and require a listed role. |
| `!commandrole defaults ["native"\|"roles"\|"administrator"\|"owner"] [role] [second] [third] [admin_bypass] [reset=False]` | `/commandrole defaults` | Owner recovery | administrator, server owner | View, set, or reset the guild’s default policy and administrator bypass. |
| `!commandrole disable <command>` | `/commandrole disable` | Owner recovery | administrator | Disable the command and its descendants, while retaining its saved roles. |
| `!commandrole enable <command>` | `/commandrole enable` | Owner recovery | administrator | Remove this command’s disable override. Ancestor restrictions still apply. |
| `!commandrole list [configured_only=True]` | `/commandrole list` | Owner recovery | administrator | Browse saved overrides or list every command. |
| `!commandrole remove <command> <role> [second] [third]` | `/commandrole remove` | Owner recovery | administrator | Remove allowed roles. An empty role rule still restricts access. |
| `!commandrole reset <command>` | `/commandrole reset` | Owner recovery | administrator | Clear the command override and use inherited permissions. |
| `!commandrole set <command> [role] [second] [third] ["native"\|"roles"\|"administrator"\|"owner"=roles] [admin_bypass]` | `/commandrole set` | Owner recovery | administrator | Replace a command’s policy and allowed roles. Use the menu to select more roles. |
| `!commandrole view <command>` | `/commandrole view` | Owner recovery | administrator | View built-in permissions, inherited rules, and server defaults for a command. |
| `!config` | `/config` | Native permission | administrator | Open the server configuration menu for roles, commands, logs, tickets and more. |
| `!dashboard` | `/dashboard` | Native permission | administrator | Browse administration sections and find editable settings by command. |
| `!prefix <prefix>` | `/prefix` | Native permission | manage_guild | Set the server's prefix (1–10 visible characters). |

## General

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!help [search]` | `/help` | Guild member | Member | Browse categories or search by command name, alias, or description. Prefix aliases: commands. |

## Giveaways

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!giveaway [message_id]` | `/giveaway status` | Guild member | Member | View a giveaway by its announcement ID, or show how to enter. |
| `!giveaway end <message_id>` | `/giveaway end` | Native permission | manage_guild | Close a giveaway early and draw winners after confirmation. |
| `!giveaway reroll <message_id>` | `/giveaway reroll` | Native permission | manage_guild | Draw again from entrants who have never won this giveaway. |
| `!giveaway start <channel> <minutes> <winners> <prize>` | `/giveaway start` | Native permission | manage_guild | Post a free-entry giveaway that closes at the selected time. |

## Media

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!media` | `/media status` | Native permission | manage_guild | View attachment-only channel rules. |
| `!media bypass` | `/media bypass list` | Native permission | manage_guild | Show exempt users and roles. |
| `!media bypass add <target>` | `/media bypass add` | Native permission | manage_guild | add a media exemption for a role or user. |
| `!media bypass remove <target>` | `/media bypass remove` | Native permission | manage_guild | remove a media exemption for a role or user. |
| `!media bypass show` | `/media bypass show` | Native permission | manage_guild | Show all media exemption IDs. |
| `!media config` | `/media config` | Native permission | manage_guild | List media channels and accepted attachment types. |
| `!media remove <channel>` | `/media remove` | Native permission | manage_guild | Remove attachment restrictions from a channel. |
| `!media setup <channel> [types=image,video] [message=Please include an allowed attachment.]` | `/media setup` | Native permission | manage_guild | Require attachments of selected MIME types in a channel. |

## Moderation

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!audit [member] ["all"\|"moderation"\|"warnings"\|"commands"=all] [limit=300]` | `/audit` | Native permission | view_audit_log | Browse server history or active warnings. Filter by member and category. |
| `!ban <member> <reason>` | `/ban` | Native permission | ban_members | Ban a lower-ranked member after confirmation. |
| `!chatban <member> <reason>` | `/chatban` | Native permission | administrator | Restrict text permissions across existing channels. |
| `!chatbanlist` | `/chatbanlist` | Native permission | moderate_members | List members with tracked chatban restrictions. |
| `!clear <amount>` | `/clear recent` | Native permission | manage_messages | Delete eligible messages from recent history with confirmation. |
| `!clear contains <amount> <text>` | `/clear contains` | Native permission | manage_messages | Delete recent messages containing the supplied text. |
| `!clear embeds <amount>` | `/clear embeds` | Native permission | manage_messages | Clear embeds from recent matching messages. |
| `!clear files <amount>` | `/clear files` | Native permission | manage_messages | Clear files from recent matching messages. |
| `!clear images <amount>` | `/clear images` | Native permission | manage_messages | Clear images from recent matching messages. |
| `!clear reactions <amount>` | `/clear reactions` | Native permission | manage_messages | Clear reactions from recent matching messages. |
| `!clearwarns <member> <reason>` | `/clearwarns` | Native permission | moderate_members | Clear active warnings while retaining the audit trail. |
| `!delemoji <emoji> <reason>` | `/delemoji` | Native permission | manage_expressions | Delete a custom emoji from this server. |
| `!delsticker <sticker> <reason>` | `/delsticker` | Native permission | manage_expressions | Delete a sticker from this server. |
| `!editsnipe` | `/editsnipe` | Native permission | manage_messages | Inspect the last cached change here within one minute. |
| `!kick <member> <reason>` | `/kick` | Native permission | kick_members | Remove a lower-ranked member from the server. |
| `!mute <member> <minutes> <reason>` | `/mute` | Native permission | moderate_members | Time out a member for up to 28 days. Prefix aliases: timeout. |
| `!nick <member> <nickname> <reason>` | `/nick` | Native permission | manage_nicknames | Set a member's server nickname. |
| `!nuke <reason>` | `/nuke` | Authority protected | administrator, server owner | Owner only. Replace this text channel with an empty clone. |
| `!purgebots <amount>` | `/purgebots` | Native permission | manage_messages | Delete recent bot messages. |
| `!purgeuser <member> <amount>` | `/purgeuser` | Native permission | manage_messages | Delete recent messages by one lower-ranked member. |
| `!snipe` | `/snipe` | Native permission | manage_messages | Inspect the last cached change here within one minute. |
| `!unban <user_id> <reason>` | `/unban` | Native permission | ban_members | Lift a ban by numeric Discord user ID. |
| `!unbanall <reason>` | `/unbanall` | Authority protected | administrator, server owner | Server owner only. Lift all current bans after confirmation. |
| `!unchatban <member> <reason>` | `/unchatban` | Native permission | administrator | Restore saved text permissions across existing channels. |
| `!unmute <member> <reason>` | `/unmute` | Native permission | moderate_members | End a member's timeout. |
| `!vcban <member> <reason>` | `/vcban` | Native permission | administrator | Restrict voice permissions across existing channels. |
| `!vcbanlist` | `/vcbanlist` | Native permission | moderate_members | List members with tracked vcban restrictions. |
| `!vcunban <member> <reason>` | `/vcunban` | Native permission | administrator | Restore saved voice permissions across existing channels. |
| `!warn <member> <reason>` | `/warn` | Native permission | moderate_members | Save a warning to a member's server history. |

## Notifications

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!setnotif` | `/setnotif config` | Native permission | manage_guild | Show configured stream and upload notifications. |
| `!setnotif list` | `/setnotif list` | Native permission | manage_guild | List notification subscriptions and destinations. |
| `!setnotif reset` | `/setnotif reset` | Native permission | manage_guild | Remove the server's notification subscriptions. |
| `!setnotif twitch <account> <channel> [title=Now live] [color=#9b59b6]` | `/setnotif twitch` | Native permission | manage_guild | Subscribe to twitch announcements in a channel. |
| `!setnotif youtube <account> <channel> [title=New upload] [color=#9b59b6]` | `/setnotif youtube` | Native permission | manage_guild | Subscribe to youtube announcements in a channel. |

## Reaction Roles

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!rr` | `/rr config` | Native permission | administrator | Show this server's self-service role panels. Prefix aliases: reactionrole. |
| `!rr add <channel> <role> <emoji> ["buttons"\|"select"\|"reactions"=buttons] [message_id]` | `/rr add` | Native permission | administrator | Create a panel or append a role to an existing bot panel. |
| `!rr clear <message_id>` | `/rr clear` | Native permission | administrator | Deactivate a single role panel. |
| `!rr list` | `/rr list` | Native permission | administrator | List published role panel message IDs. |
| `!rr mode <message_id> <"toggle"\|"persistent"\|"exclusive">` | `/rr mode` | Native permission | administrator | Set toggle, keep-on-removal, or mutually exclusive selection. |
| `!rr remove <message_id> <role>` | `/rr remove` | Native permission | administrator | Remove one role from a published panel. |
| `!rr reset` | `/rr reset` | Native permission | administrator | Deactivate all role panels on this server. |

## Role Management

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!give <member> <role> [reason=Role assignment]` | `/give` | Native permission | manage_roles | Give one eligible member a role. |
| `!removerole <member> <role> <reason>` | `/removerole info` | Native permission | administrator | Remove a role from an eligible member. |
| `!removerole all <role>` | `/removerole all` | Native permission | administrator | Remove a role for eligible all members with confirmation. |
| `!removerole bots <role>` | `/removerole bots` | Native permission | administrator | Remove a role for eligible bots members with confirmation. |
| `!removerole humans <role>` | `/removerole humans` | Native permission | administrator | Remove a role for eligible humans members with confirmation. |
| `!role <role>` | `/role info` | Native permission | manage_roles | Inspect a server role and its permissions. |
| `!role add <member> <role> [reason=Role assignment]` | `/role add` | Native permission | manage_roles | Assign a server role. |
| `!role all <role>` | `/role all` | Native permission | administrator, manage_roles | Assign a role for eligible all members with confirmation. |
| `!role bots <role>` | `/role bots` | Native permission | administrator, manage_roles | Assign a role for eligible bots members with confirmation. |
| `!role compare <first> <second>` | `/role compare` | Native permission | manage_roles | List differences between two roles' base permissions. |
| `!role config <role>` | `/role config` | Native permission | manage_roles | Review general, membership, text, voice and moderation permissions for a role. |
| `!role create <name>` | `/role create` | Native permission | manage_roles | Create an ordinary role with no elevated permissions. |
| `!role delete <role>` | `/role delete` | Native permission | manage_roles | Delete a lower-ranked role after confirmation. |
| `!role edit <role> <name> <color> <position>` | `/role edit` | Native permission | manage_roles | Edit role name, color and rank below both actors. |
| `!role humans <role>` | `/role humans` | Native permission | administrator, manage_roles | Assign a role for eligible humans members with confirmation. |
| `!role permission <role> <permission> <enabled>` | `/role permission` | Native permission | manage_roles | Edit a single role permission. Elevated grants require the server owner. |
| `!role preset <role> <"reader"\|"participant"\|"voice"\|"general"\|"moderator">` | `/role preset` | Native permission | manage_roles | Replace base permissions with a general, moderator, or other preset. |
| `!role remove <member> <role> <reason>` | `/role remove` | Native permission | manage_roles | Remove a server role. |
| `!role setup` | `/role setup` | Owner recovery | administrator, manage_roles | Configure command and category access, channels, interfaces, and reusable roles. |
| `!role temp <member> <role> <minutes> <reason>` | `/role temp` | Native permission | manage_roles | Assign a role until its expiration. |
| `!role unverified <role>` | `/role unverified` | Native permission | administrator, manage_roles | Assign a role for eligible unverified members with confirmation. |
| `!roleicon <role> <emoji>` | `/roleicon` | Native permission | manage_roles | Set a role's Unicode icon on servers supporting role icons. |
| `!topcheck <member>` | `/topcheck check` | Native permission | manage_roles | Check whether both actors outrank a member. |
| `!topcheck disable` | `/topcheck disable` | Native permission | manage_roles | Configure the optional hierarchy inspection command. |
| `!topcheck enable` | `/topcheck enable` | Native permission | manage_roles | Configure the optional hierarchy inspection command. |
| `!topcheck status` | `/topcheck status` | Native permission | manage_roles | Inspect the optional hierarchy inspection command. |
| `!vanityroles` | `/vanityroles config` | Native permission | administrator | Inspect opt-in custom status phrase roles (requires presence intent). |
| `!vanityroles reset` | `/vanityroles reset` | Native permission | administrator | Clear status role settings. Tracked grants reconcile on presence updates. |
| `!vanityroles setup <role> <phrase>` | `/vanityroles setup` | Native permission | administrator | Associate a visible custom status phrase with an ordinary role. |
| `!vanityroles show` | `/vanityroles show` | Native permission | administrator | Show the configured vanity role and phrase. |
| `!vanityroles stats` | `/vanityroles stats` | Native permission | administrator | Count current holders of the configured status role. |
| `!vanityroles test <member>` | `/vanityroles test` | Native permission | administrator | Check a member's currently visible status against the phrase. |
| `!vanityroles toggle <enabled>` | `/vanityroles toggle` | Native permission | administrator | Enable or pause status role changes. |

## Security

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!antibot ["log"\|"kick"\|"off"]` | `/antibot config` | Native permission | administrator | Select how to handle newly joined, untrusted bots. |
| `!antibot list` | `/antibot list` | Native permission | administrator | List trusted bot and welcome bypass IDs. |
| `!antibot remove` | `/antibot remove` | Native permission | administrator | Turn off the bot join restriction. |
| `!antibot reset` | `/antibot reset` | Native permission | administrator | Clear bot join settings and exemptions. |
| `!antibot unwelcomebypass <bot_id>` | `/antibot unwelcomebypass` | Native permission | administrator | Remove a bot ID from welcome bypass settings. |
| `!antibot unwhitelist <bot_id>` | `/antibot unwhitelist` | Native permission | administrator | Remove a bot ID in trusted bot settings. |
| `!antibot welcomebypass <bot_id>` | `/antibot welcomebypass` | Native permission | administrator | Add a bot ID from welcome bypass settings. |
| `!antibot whitelist <bot_id>` | `/antibot whitelist` | Native permission | administrator | Add a bot ID in trusted bot settings. |
| `!emergency` | `/emergency status` | Owner recovery | administrator | Inspect emergency mode and its activation reason. |
| `!emergency authorise <member> <allow>` | `/emergency authorise` | Authority protected | administrator, server owner | Owner only. Grant or revoke emergency authority for an administrator. |
| `!emergency disable` | `/emergency disable` | Owner recovery | administrator, emergency authority | Restore saved emergency overwrites and resume sensitive commands. |
| `!emergency enable <reason>` | `/emergency enable` | Authority protected | administrator, emergency authority | Pause sensitive bot commands and restrict @everyone in text channels. |
| `!emergency policy <permissions> [channel]` | `/emergency policy` | Authority protected | administrator, server owner | Configure restrictive bits, optionally for a single text channel. |
| `!emergency role <role>` | `/emergency role` | Authority protected | administrator, server owner | Owner only. Allow administrators with this role to operate emergency mode. |
| `!emergencyrestore` | `/emergencyrestore` | Owner recovery | administrator, emergency authority | Recover saved emergency permission snapshots. Prefix aliases: emgrestore. |
| `!emergencysituation` | `/emergencysituation` | Owner recovery | administrator | Read the emergency status and reason. |

## Server Management

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!channel <channel>` | `/channel inspect` | Native permission | manage_channels | Inspect a text channel's settings. |
| `!channel create <name>` | `/channel create` | Native permission | manage_channels | Create a text channel. |
| `!channel delete <channel> <reason>` | `/channel delete` | Native permission | administrator, manage_channels | Delete one text channel after confirmation. |
| `!channel permission <channel> <role> <permission> <value>` | `/channel permission` | Native permission | administrator, manage_channels | Set a role overwrite to allow, deny, or inherit in a text channel. |
| `!clone` | `/clone` | Native permission | manage_channels | Clone the settings of this channel. |
| `!hide <reason>` | `/hide` | Native permission | manage_roles | Restrict @everyone visibility in this channel. |
| `!hideall <reason>` | `/hideall` | Native permission | administrator | Restrict @everyone visibility in all text channels. |
| `!lock <reason>` | `/lock` | Native permission | manage_roles | Restrict @everyone sending in this channel. |
| `!lockall <reason>` | `/lockall` | Native permission | administrator | Restrict @everyone sending in all text channels. |
| `!slowmode <seconds>` | `/slowmode` | Native permission | manage_channels | Set the current channel's slowmode delay. |
| `!unhide <reason>` | `/unhide` | Native permission | manage_roles | Restore @everyone visibility in this channel. |
| `!unhideall <reason>` | `/unhideall` | Native permission | administrator | Restore @everyone visibility in all text channels. |
| `!unlock <reason>` | `/unlock` | Native permission | manage_roles | Restore @everyone sending in this channel. |
| `!unlockall <reason>` | `/unlockall` | Native permission | administrator | Restore @everyone sending in all text channels. |
| `!unslowmode` | `/unslowmode` | Native permission | manage_channels | Remove this channel's slowmode delay. |

## Tickets

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!ticket` | `/ticket status` | Guild member | Member | Show the current ticket's number, state and claim. |
| `!ticket add <member>` | `/ticket add` | Ticket access | ticket staff | Give a member access to the current open ticket. |
| `!ticket categories` | `/ticket categories` | Native permission | administrator | List the saved ticket category names and their destination categories. |
| `!ticket claim` | `/ticket claim` | Ticket access | ticket staff | Claim the current ticket. |
| `!ticket close <value>` | `/ticket close` | Ticket access | opener or ticket staff | Close the current ticket. |
| `!ticket controls` | `/ticket controls` | Ticket access | ticket staff | Repost persistent controls in an existing ticket channel. |
| `!ticket delete` | `/ticket delete` | Ticket access | ticket staff | Export and permanently delete a closed ticket after confirmation. |
| `!ticket lock` | `/ticket lock` | Ticket access | ticket staff | Pause posting in the current ticket for participants. |
| `!ticket panel <channel> <title> <description> [categories] ["buttons"\|"select"=buttons] [color=#9b59b6] [thumbnail] [image] [footer=Cosmic ki baddie]` | `/ticket panel` | Native permission | administrator | Publish a panel. Separate categories with \| and optional label, emoji, style with ~. |
| `!ticket remove <member>` | `/ticket remove` | Ticket access | ticket staff | Remove an additional member from the current ticket. |
| `!ticket rename <value>` | `/ticket rename` | Ticket access | ticket staff | Rename the current ticket. |
| `!ticket reopen` | `/ticket reopen` | Ticket access | ticket staff | Reopen the current ticket. |
| `!ticket setup <name> <staff_role> <parent> [one_open=True] [welcome=Describe how the team can help.]` | `/ticket setup` | Native permission | administrator | Save a ticket category, private staff role, channel category and greeting. |
| `!ticket stats` | `/ticket stats` | Native permission | manage_guild | View server ticket counts by status. |
| `!ticket transcript` | `/ticket transcript` | Ticket access | ticket staff | Export the current ticket as a private text transcript. |
| `!ticket unlock` | `/ticket unlock` | Ticket access | ticket staff | Unlock the current ticket. |

## Utility

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!banner [member]` | `/banner show` | Guild member | Member | Fetch the profile banner from Discord. |
| `!banner user <member>` | `/banner user` | Guild member | Member | Fetch a user's Discord profile banner. |
| `!info` | `/info summary` | Guild member | Member | Inspect server and member information. |
| `!info avatar [member]` | `/info avatar` | Guild member | Member | View a member's visible avatar. |
| `!info boostcount` | `/info boostcount` | Guild member | Member | Display server boost count and tier. |
| `!info botinfo` | `/info botinfo` | Guild member | Member | Display bot identity and the installed discord.py version. |
| `!info channelinfo [channel]` | `/info channelinfo` | Guild member | Member | Show channel identity and creation time. |
| `!info github` | `/info github` | Guild member | Member | Show the Side Quest Studio project repository. |
| `!info joined-at [member]` | `/info joined-at` | Guild member | Member | Show the available server join date. |
| `!info membercount` | `/info membercount` | Guild member | Member | Display the server member count. Prefix aliases: users. |
| `!info permissions [member]` | `/info permissions` | Guild member | Member | Display a member's effective permissions in this channel. |
| `!info ping` | `/info ping` | Guild member | Member | Show gateway heartbeat latency. |
| `!info roleinfo <role>` | `/info roleinfo` | Guild member | Member | Show position, color and membership count for a role. |
| `!info serverbanner` | `/info serverbanner` | Guild member | Member | View the server banner. |
| `!info servericon` | `/info servericon` | Guild member | Member | View the server icon. |
| `!info serverinfo` | `/info serverinfo` | Guild member | Member | Show server ID, age, member count and features. |
| `!info stats` | `/info stats` | Guild member | Member | Show connected guild and registered command counts. |
| `!info uptime` | `/info uptime` | Guild member | Member | Show time since this bot process started. |
| `!info userinfo [member]` | `/info userinfo` | Guild member | Member | Show public user and server membership information. |
| `!info vcinfo <channel>` | `/info vcinfo` | Guild member | Member | Show voice channel bitrate, capacity and occupancy. |
| `!list` | `/list summary` | Guild member | Member | Show available server directories. |
| `!list activedeveloper` | `/list activedeveloper` | Guild member | Member | List cached members matching activedeveloper using exposed Discord data. |
| `!list admins` | `/list admins` | Guild member | Member | List cached members matching admins using exposed Discord data. |
| `!list bans` | `/list bans` | Native permission | ban_members | List accounts currently banned in this guild. |
| `!list boosters` | `/list boosters` | Guild member | Member | List cached members matching boosters using exposed Discord data. |
| `!list bots` | `/list bots` | Guild member | Member | List cached members matching bots using exposed Discord data. |
| `!list createdat` | `/list createdat` | Guild member | Member | Rank current members by account creation time, oldest first. |
| `!list createpos` | `/list createpos` | Guild member | Member | Rank current members by account creation time, oldest first. |
| `!list early` | `/list early` | Guild member | Member | List cached members matching early using exposed Discord data. |
| `!list emojis` | `/list emojis` | Guild member | Member | List custom server emojis. |
| `!list inrole <role>` | `/list inrole` | Guild member | Member | List cached members matching inrole using exposed Discord data. |
| `!list joinedat` | `/list joinedat` | Guild member | Member | Rank current members by server join time. |
| `!list moderators` | `/list moderators` | Guild member | Member | List cached members matching moderators using exposed Discord data. Prefix aliases: mods. |
| `!list muted` | `/list muted` | Guild member | Member | List cached members matching muted using exposed Discord data. |
| `!list roles` | `/list roles` | Guild member | Member | List server roles by hierarchy. |
| `!utility` | `/utility summary` | Guild member | Member | Browse everyday server utilities. |
| `!utility afk [reason=Away]` | `/utility afk` | Guild member | Member | Set an AFK message until you next speak. |
| `!utility calc <expression>` | `/utility calc` | Guild member | Member | Calculate a bounded arithmetic expression. Prefix aliases: calculator. |
| `!utility embed <title> <description>` | `/utility embed` | Native permission | manage_messages | Post a branded embed in this channel. |
| `!utility enlarge <emoji>` | `/utility enlarge` | Guild member | Member | Show the full Discord CDN image for a custom emoji. |
| `!utility hash <text>` | `/utility hash` | Guild member | Member | Calculate the SHA-256 digest of text. |
| `!utility invite` | `/utility invite` | Guild member | Member | Get the bot installation URL with basic messaging permissions. |
| `!utility poll <question> <options>` | `/utility poll` | Guild member | Member | Create a 24-hour native poll using 2–10 answers separated by \|. |
| `!utility report <member> <reason>` | `/utility report` | Guild member | Member | Send a member report to the configured staff reporting channel. |
| `!utility rickroll` | `/utility rickroll` | Guild member | Member | Share the official Never Gonna Give You Up music video. |
| `!utility steal <emoji> <name>` | `/utility steal` | Native permission | manage_expressions | Copy a custom Discord emoji you have permission to reuse. |
| `!utility timer <minutes> <text>` | `/utility timer` | Guild member | Member | Save a channel reminder due in up to seven days. |
| `!utility tts <text>` | `/utility tts` | Native permission | send_tts_messages | Send a short Discord text-to-speech message. |

## Voice Management

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!voice` | `/voice status` | Guild member | Member | Find the join-to-create lobby and your temporary room. |
| `!voice edit [name] [limit] [private]` | `/voice edit` | Guild member | Member | Rename your room, set a user limit (0 for unlimited), or change its privacy. |
| `!voice panel` | `/voice panel` | Guild member | Member | Open the Midnight Interface for your temporary room. |
| `!voice publish <lobby>` | `/voice publish` | Native permission | manage_guild | Post a persistent Midnight Interface in the lobby's configured text channel. |
| `!voice setup [lobby] [category] [enabled=True] [name={user}'s room] [limit=0] [panel_channel] [auto_delete=True] ["normal"\|"locked"\|"hidden"=normal] [staff_role] [second_staff_role] [waiting_channel] [allow_claim=True] [allow_transfer=True]` | `/voice setup` | Native permission | manage_guild | Configure a lobby and category, or omit both to open private voice recovery. |
| `!voice transfer <member>` | `/voice transfer` | Guild member | Member | Give control of your temporary room to another member already in it. |

## Welcome & Goodbye

| Prefix usage | Slash path | Classification | Access | Function |
| --- | --- | --- | --- | --- |
| `!goodbye` | `/goodbye status` | Native permission | manage_guild | View the current goodbye template. |
| `!goodbye channel <channel>` | `/goodbye channel` | Native permission | manage_guild | Set the goodbye destination. |
| `!goodbye disable` | `/goodbye disable` | Native permission | manage_guild | disable goodbye delivery. |
| `!goodbye embed <enabled> [color=#9b59b6] [image] [thumbnail] [footer=Cosmic ki baddie]` | `/goodbye embed` | Native permission | manage_guild | Configure embed styling or switch to plain text. |
| `!goodbye enable` | `/goodbye enable` | Native permission | manage_guild | enable goodbye delivery. |
| `!goodbye message <message>` | `/goodbye message` | Native permission | manage_guild | Save the goodbye message template. |
| `!goodbye preview [draft]` | `/goodbye preview` | Native permission | manage_guild | Preview the saved greeting or an unsaved draft. |
| `!goodbye setup <channel> <message>` | `/goodbye setup` | Native permission | manage_guild | Set the goodbye channel and message and enable delivery. |
| `!welcome` | `/welcome status` | Native permission | manage_guild | View the current welcome template. |
| `!welcome channel <channel>` | `/welcome channel` | Native permission | manage_guild | Set the welcome destination. |
| `!welcome destination <channel> ["save"\|"preview"\|"remove"=save] [message]` | `/welcome destination` | Native permission | manage_guild | Save, preview or remove an additional welcome destination. |
| `!welcome disable` | `/welcome disable` | Native permission | manage_guild | disable welcome delivery. |
| `!welcome embed <enabled> [color=#9b59b6] [image] [thumbnail] [footer=Cosmic ki baddie]` | `/welcome embed` | Native permission | manage_guild | Configure embed styling or switch to plain text. |
| `!welcome enable` | `/welcome enable` | Native permission | manage_guild | enable welcome delivery. |
| `!welcome message <message>` | `/welcome message` | Native permission | manage_guild | Save the welcome message template. |
| `!welcome preview [draft]` | `/welcome preview` | Native permission | manage_guild | Preview the saved greeting or an unsaved draft. |
| `!welcome setup <channel> <message>` | `/welcome setup` | Native permission | manage_guild | Set the welcome channel and message and enable delivery. |
