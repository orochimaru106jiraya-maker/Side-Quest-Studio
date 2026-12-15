# Command permissions

For the staff dashboard, see [Administration setup](ADMINISTRATION_SETUP.md). Earlier milestone counts below are historical. The [current command inventory](COMMANDS.md) includes the access gate for each command.

## Configure command access

Use `/commandrole menu` or `!commandrole` to open the editor. Search by command name or page through the command selector. Choose a command, then use **Set roles**, **Add roles**, or **Remove roles** to open a role selector. Use **View** to refresh the displayed rule and **Reset**, **Enable**, or **Disable** to change its state.

| Command | Purpose |
| --- | --- |
| `/commandrole view command:ticket claim` | Show the existing Discord gate, the selected rule, applicable parent rules, and the guild default. |
| `/commandrole set command:ticket claim role:@Support` | Replace the rule. Optional second and third role arguments add more roles. For larger role lists, use the editor. |
| `/commandrole add` and `/commandrole remove` | Change roles without clearing the enabled state. Removing the last role from a roles policy leaves that policy in force. |
| `/commandrole list` | Browse configured rules. Set `configured_only:false` to list all command paths. |
| `/commandrole disable` and `/commandrole enable` | Set or clear the explicit disabled state. Enabling a child leaves any disabled ancestor in effect. |
| `/commandrole reset` | Delete the rule for one command. Its ancestors and the server default still apply. |
| `/commandrole defaults` | View, set, or reset the guild default. Changes require the server owner. |

Discord groups require a subcommand, so the slash editor entry point is `/commandrole menu`. The legacy prefix syntax still accepts one command and role, and the menu fallback accepts those options too. Prefix commands use the guild prefix. The examples here use the stock prefix `!`.

A policy can be `native`, `roles`, `administrator`, or `owner`. The initial server default is `native`, with administrator role-list bypass off. A `roles` rule requires any one listed role. Explicit rules on a parent and a subcommand both apply. Where neither the command nor an ancestor has an explicit policy, the server default applies. Setting `policy:native` on a command opts it out of the guild default while preserving explicit parent rules. A disabled rule takes precedence over role matching, including administrator bypass.

Administrator bypass applies to role lists when explicitly enabled by the server owner on the guild default or a command rule. The owner retains the existing role-list bypass and can always use the permission management and emergency recovery commands. Other disabled commands stay disabled for the owner. Discord’s built-in member and channel permissions, owner/extra-owner authority, ticket checks, role hierarchy, and destructive-action confirmations still run. Granting bot command access never changes a member’s Discord permissions or the bot’s role.

An administrator can edit ordinary command rules they can use under the current rule without relying on administrator bypass. They can delegate only to unmanaged roles below their own highest role. When a rule affects a group, the administrator must be authorized across its descendants. The server owner controls protected command groups, guild defaults, recovery settings, owner policy, and bypass. A non-owner Administrator cannot reset an explicit bypass. A role must be an existing role in this guild and cannot be `@everyone`. If a configured role is deleted, it stops matching. Replace the role list or reset the rule to remove stale IDs.

## Architecture and database migration

Both prefix and slash commands enter the same `PermissionManager` through the bot access check. The manager resolves command names, aliases, and slash fallbacks to the canonical hybrid path used as the database identifier. The config dashboard, the ticket component path, and existing command callbacks that delegate to other commands also use this check. Native guild permissions are still exposed to Discord through the existing application command defaults. The permission editor revalidates authority during interactions and applies the same manager writes as the commands.

SQLite schema version 5 adds `command_permission_rules`. Its primary key combines guild ID and canonical command path. The empty path stores the guild default. Rows hold the policy, role IDs, enabled override, administrator bypass override, UTC update time, and updating member ID. Updates use bound SQL parameters. A lock serializes read–modify–write operations in the worker, and each write is one atomic SQLite statement.

Startup makes the existing versioned backup before upgrading a database. The migration copies nonempty legacy role lists to `roles` rules and leaves empty lists unrestricted. The legacy settings table is retained for inspection. The upgrade runs inside one migration transaction and raises the schema version only when complete. Older workers refuse the newer schema. Roll back by preserving the upgraded database and pointing the earlier worker at a separately restored version-4 backup. The [backup and recovery guide](MIGRATION_BETWEEN_HOSTS.md) describes export, import, and separate transcript backups.

## Inventory and verification

The generated [command permission inventory](COMMANDS.md) classifies all 285 executable paths, including the original 276 and nine new configuration actions. It lists the inherited Discord gate, authority and recovery classification, and slash equivalent for each command. Per-guild settings are dynamic. Use `/commandrole view` to inspect the effective inputs to a decision, including server defaults and ancestor rules.

The full registry executes through both mocked dispatch paths. The slash denial matrix also checks a missing configured role on every registered path. Focused tests cover role alternatives, role deletion and reset, persistent defaults and disabled state, native permissions, administrator and owner behavior, nested groups, permission delegation, owner recovery, cross-guild role validation, and a v4-to-v5 backup and migration. SQLite and Discord transport are exercised separately. Live Discord permissions, picker rendering, command registration and propagation still require the dedicated test guild in the [deployment runbook](DEPLOYMENT_READINESS.md). The existing deployment default inspects registrations only.

**Offline result.** All 74 tests passed, including the 62-test baseline. The suite covered 285 prefix invocations, 285 slash invocations, and 285 slash role-denial cases. Lint, compilation, and dependency checks also passed.

## Files changed

| Area | Files |
| --- | --- |
| Policy engine and entry points | `core/permissions.py`, `main.py`, `cogs/command_permissions.py`, `cogs/staff.py` |
| Commands that call another callback | `cogs/assignment.py`, `cogs/media.py`, `cogs/notifications.py`, `cogs/security.py`, `cogs/utilities.py` |
| Migration and preflight | `core/storage.py`, `core/health.py` |
| Inventory and documentation | `core/catalog.py`, `docs/COMMANDS.md`, `docs/COMMAND_PERMISSIONS.md`, `README.md` |
| Coverage | `tests/test_command_permissions.py`, `tests/execution/harness.py`, `tests/execution/inventory.txt`, `tests/execution/test_permissions.py`, `tests/test_configuration.py`, `tests/test_dashboard.py`, `tests/test_ticket_panel.py` |

## Milestone 4 coverage

Milestone 4 registered 294 canonical paths. All 285 Milestone 3 paths are retained. The added voice, giveaway, and welcome destination commands use the same guild defaults, parent rules, and per-command restrictions as older commands. The help and configuration menus read a permission snapshot for the current render. Actual command execution checks the current rules.

- **Voice.** `/voice setup` requires Manage Server. `/voice edit` and `/voice transfer` also require that the caller is the recorded owner of the current temporary room. The bot needs the appropriate channel and movement permissions. Discord channel privacy and the command-role rules apply independently.
- **Giveaways.** `/giveaway start`, `/giveaway end`, and `/giveaway reroll` require Manage Server. End and reroll require confirmation. Entering through the persistent button checks the `giveaway` root policy and matches the server, channel, and announcement. Giveaway status requires the ability to view the announcement channel.
- **Welcome.** `/welcome destination` inherits Manage Server and the configured rules on `welcome`.

SQLite schema 6 adds workflow tables and an index without changing existing command policy rows. See the [Milestone 4 feature and verification report](MILESTONE_4.md).

## Milestone 5 role and channel setup

Open `/role setup`, `.role setup`, or `role setup` with the server’s configured prefix. Use the existing `/role config` and `/role permission` commands to inspect or edit a role’s native Discord permissions. With a prefix command, use **Open permission editor** to open the private view. The existing `/commandrole menu` opens the same editor, and the existing `/commandrole` actions still work.

- **Roles.** Choose a category, then choose an individual command or edit the entire category. **Set roles**, **Add roles**, and **Remove roles** accept multiple Discord roles. **View** shows the command’s native gate, its own rule, parent rules, its category rule, and the guild default.
- **Reusable role sets.** Use **More settings → Save a reusable role set** to save a name and one or more existing Discord roles. Select a command or category and use **Apply a reusable role set** to replace its role list with the saved IDs. Editing or deleting a saved set leaves earlier assignments intact. An ordinary role named “Everyone” is eligible. Discord’s built-in `@everyone` role is excluded.
- **Channels.** Use **More settings** to add or remove allowed or blocked channels. Clear both lists using **Clear channel restrictions**. Channels can be selected directly or through a Discord channel category. Threads inherit the parent channel’s restriction. Each allow or block list can contain up to 25 entries.
- **Interfaces.** Choose prefix only, slash only, or allow both interfaces. The last option clears the selected scope’s interface restriction. Ancestor and category restrictions still apply. Discord can display a slash command that the bot denies at runtime.
- **Recovery.** The server owner can use `/role setup`, `/commandrole menu`, and existing emergency recovery commands even if custom restrictions block those routes for other members. Use **Reset** to clear the selected command or category rule. Administrators can delegate only eligible roles and accessible command policies. A scope containing a protected command requires the server owner.

### Evaluation order

1. Check the caller’s Discord guild and applicable channel permissions, followed by the emergency guard. Owner recovery retains its established exceptions and native gates.
2. Apply disabled command, ancestor, and category states. Evaluate explicit role policies on the command and its ancestors. When none exist, use the category role policy, then the guild default. Any listed role satisfies one role policy, while multiple explicit policies in one command path must each be satisfied.
3. Enforce channel lists and interface restrictions on the command, its ancestors and its command category. Any applicable deny wins, and every nonempty allow list must match. A command and its aliases share the same rule. The setup dashboard’s command runner uses prefix restrictions. Ticket and giveaway components use slash-interface restrictions.
4. Check required authority and run the action’s existing safeguards, including hierarchy, ticket staff or ownership, bot permissions and confirmations.

A configured role satisfies the bot’s applicable role rule. This checkout has no optional bot-level 2FA challenge or exemption setting. Discord account security and Discord’s moderation MFA requirement remain in Discord.

### Storage and recovery

Schema 7 adds channel lists and interface flags to the existing command permission table. It preserves existing rows and migrates them with unrestricted channel and interface defaults. Category keys use the category shown in the command reference. Roles and channels use Discord IDs. Reusable role sets use guild-scoped settings. A missing role stops matching, and a deleted channel in an allow list stays in place until removed so access stays restricted. Configuration changes are recorded in the guild audit history.

Use the automatic schema-6 snapshot if rolling back to Milestone 4. Restore it to a separate path and retain the schema-7 database. [Milestone 5 report](MILESTONE_5.md) · [Deployment runbook](DEPLOYMENT_READINESS.md)

## Milestone 6 voice controls

The join-to-create listener applies the `voice` policy in the trigger channel. The Midnight Interface applies both the `voice panel` rule and the action's `voice edit` or `voice transfer` rule to the Discord interaction. Ownership, staff authorization, native bot permissions, emergency state and applicable role hierarchy are checked separately. [Midnight setup and controls](VOICE_CONTROL_PANEL.md)

## Milestone 7 administration

`/admin setup` and `.admin setup` open the staff view of the existing editor. `/admin overview` lists related configuration commands. Administrator and the original command rules are required. The owner can reopen setup for recovery. The editor rechecks the launcher, `commandrole`, `role setup` and the specific action before saving. Restrictions on the original prefix or slash entry still apply to the private editor. The dashboard also rechecks its launch policy on subsequent interactions.

The **Check member** action uses the same permission manager with the selected member, command, guild and channel. It shows separate prefix and slash decisions and an additional staff or opener result for applicable ticket actions. A successful preview cannot guarantee the bot can act on a future target.

All 309 canonical paths use the existing policy system. Schema 10 leaves command policy rows and reusable role sets intact. `level` and `leaderboard` are member commands. Settings require Manage Server, while `level reset` and `level reward` require Administrator. Access to the profile and leaderboard controls their use. Earning XP follows the separate, opt-in [participation settings](LEVELING_SYSTEM.md). Only dedicated ordinary roles should be used as rewards.
