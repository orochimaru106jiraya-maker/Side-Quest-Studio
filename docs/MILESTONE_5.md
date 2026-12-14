# Milestone 5 unified command access

The work started at Milestone 4 revision `a33ef13`. The baseline passed 87 tests, including the complete registry’s prefix and slash dispatch. The prefix audit found support for the configured prefix, the `.config` shortcut, and the established utility and information aliases. The requested `.role setup` route and `timeout` alias were absent. The permission audit found persistent per-command role assignments and parent checks. Category permissions, channel policies, interface settings, and reusable role sets were missing.

## Delivered

| Group | Changes |
| --- | --- |
| Prefix and registry | Added the literal `.role setup` shortcut alongside the configured-prefix equivalent. Added `timeout` as a prefix alias of `mute`. The alias uses the same permission rule, argument conversion, target checks, and callback. All 294 previous paths remain. |
| Permissions and SQLite | Added category role fallback and per-scope allow and block lists. Prefix and slash restrictions are evaluated by the existing manager. Restrictions apply consistently through groups, delegated callbacks, and matching channels or threads. Existing policy rows migrate to schema 7. |
| Discord setup | Extended the existing permission editor with a category selector, reusable role sets, channel selectors, and interface controls. The same editor opens through `/role setup`, `.role setup`, and `/commandrole menu`. Role sets copy validated Discord role IDs when applied. |
| Security review | Native permission checks, command authority, role hierarchy, bot permissions, ticket staff, confirmations, and owner recovery remain enforced. The bot-level 2FA prerequisite was absent from the checkout and its history, so phase 5.1 required no implementation. |

## Verification

**Offline result.** All 98 tests passed, including the 87-test baseline. The candidate has 295 command paths in 77 slash roots. Schema 7 preflight, lint, formatting, compilation, and dependency checks passed.

The tests use the real discord.py registry, converters, and SQLite storage with synthetic Discord transport. They cover every registered command via prefix and slash and check every slash path against an unmet role rule. Additional cases exercise registered aliases, category role fallback, parent role inheritance, command overrides, channel conflicts, inaccessible threads, interface restrictions, the Discord editor’s selectors, ticket staff, native permissions, reusable role sets, and schema-6 backup and migration.

Live Discord verification remains pending in the dedicated test guild. Interface exclusions are enforced at runtime, so the Discord command picker may still display a slash invocation that the bot denies.

## Changed files

| Area | Files |
| --- | --- |
| Runtime and permissions | `main.py`, `core/permissions.py`, `core/storage.py` |
| Discord interface | `cogs/command_permissions.py`, `cogs/management.py`, `cogs/help.py` |
| Command integration | `cogs/moderation.py`, `cogs/tickets.py`, `cogs/giveaways.py` |
| Tests | `tests/execution/harness.py`, `tests/execution/inventory.txt`, `tests/execution/test_prefix.py`, `tests/test_unified_access.py` |
| Documentation | `README.md`, `docs/COMMANDS.md`, `docs/COMMAND_PERMISSIONS.md`, `docs/DEPLOYMENT_READINESS.md`, `docs/MILESTONE_5.md` |
