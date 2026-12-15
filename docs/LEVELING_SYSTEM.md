# Community progression

Chat and voice XP start **off** in every server. Enabling one leaves the other unchanged. No past Discord activity is imported. Start with `/level settings` in a private staff channel. The slash reply is private. A prefix response is visible in its channel.

## Quick start

1. Choose the server's IANA timezone with `/level setup`. The fallback is the worker's `DEFAULT_TIMEZONE`, normally `Asia/Kolkata`. For example, `!level setup Europe/London 100 quadratic true weekly 10`.
2. Use `/level exclude` to exclude staff-only channels, a category, a voice lobby or roles that should earn no XP. A thread follows its parent and category. Choose **include** to remove an exclusion or **clear** and confirm to remove all exclusions.
3. Run `!level chat true 10 20 60 4 300 100` and `!level voice true 300 20 2 100` to enable both with the standard settings. Alternatively use the named options of `/level chat` and `/level voice`. Omitted numeric options keep their current values.
4. Optionally select a text channel with `/level announce`. For example, `!level announce #milestones {member} reached {track} level {level} with {xp} XP!`. Text can be up to 500 characters. Mentions do not ping. Running the command without a channel turns announcements off.
5. Review `/level settings`. Use `!level chat false` or `!level voice false` to pause earning while keeping scores. Replace `!` with the configured prefix.

These settings require Manage Server. Reward rules and leaderboard resets require Administrator. The [command policy](COMMAND_PERMISSIONS.md) also applies. See the [registered arguments](COMMANDS.md#community-progression).

## Member commands

| Slash | Prefix example | Result |
| --- | --- | --- |
| `/level profile` | `!level` or `!rank @Member` | Lifetime chat and voice XP, levels, credited voice seconds and optional combined level |
| `/leaderboard` | `!leaderboard chat weekly` | Chat ranking for the current week |
| `/leaderboard` | `!leaderboard voice monthly` | Voice ranking for the current month |
| `/leaderboard` | `!leaderboard combined all-time` | Lifetime chat plus voice ranking |

Choose any enabled track and period combination. Defaults are chat and the server's selected period. **Previous** and **Next** are available to the requester for three minutes on multi-page results. Each row shows rank, current display name or a member ID if uncached, XP earned in the selected period and the **current lifetime level** on that track. Ties sort by ascending member ID. Members with zero XP on the selected board are omitted. Leaving the server does not remove scores.

## Earning rules

| Setting | Default | Limits |
| --- | --- | --- |
| Chat minimum and maximum XP | 10 to 20 | 1 to 1,000 each, inclusive |
| Chat cooldown | 60 seconds | 5 to 3,600 |
| Minimum normalized message length | 4 characters | 1 to 200 |
| Repeat delay | 300 seconds | 0 to 86,400 |
| Voice interval and XP | 300 seconds, 20 XP | 30 to 3,600 seconds, 1 to 1,000 XP |
| Eligible participants in the same room | 2 | 2 to 25 |
| Multiplier per track | 100% | 1% to 1,000%, rounded down with at least 1 XP per award |
| Level base and curve | 100, quadratic | 1 to 100,000, quadratic or linear |
| Combined display | On | On or off |
| Board period and page size | Weekly, 10 | Weekly, monthly or all-time, 3 to 20 rows |

**Chat.** Only new guild member messages qualify. Bots, webhooks, system messages, empty or short content, the active command prefix, recognized setup shortcuts and slash-prefixed text are ignored. The cooldown is per member across the server. Comparison with the last rewarded message ignores capitalization and whitespace differences. The bot keeps a SHA-256 digest, last rewarded message ID and timestamp for this check. Duplicate and older IDs do not earn XP. Edits never earn extra XP. Deletion does not revoke an award. Message Content intent is required.

**Voice.** The bot observes ordinary voice channels on relevant state changes and about every 15 seconds. Bots, AFK channels, AFK members, self-deafened and server-deafened users and excluded members do not count toward the minimum. Muted listeners can participate. This measures presence without recording audio. The bot credits full eligible intervals in one room. Moving, losing eligibility, changing participation rules, a disconnect or restart can discard a partial interval. There is no offline catch-up. See [voice recovery](VOICE_RECOVERY.md) for the independent room lifecycle.

## Levels, roles and storage

Level zero starts at zero XP. For level N the quadratic threshold is `base × N²` and the linear threshold is `base × N`. With the default curve levels 1, 2 and 3 require 100, 400 and 900 XP. Combined uses the sum of both XP totals. Turning it off hides the combined profile and board and stops combined rewards and notices. Changing the formula recalculates existing levels without retroactive announcements or role assignments.

Use `/level reward` with a track, level and a dedicated ordinary role. For example, `!level reward chat 5 @Contributor`. Omit the role and confirm to remove that rule. Removing a rule leaves previously granted roles in place. Keep reward roles separate from staff roles and private access. The bot checks hierarchy, Manage Roles, dangerous guild and channel permissions, configured command roles, ticket and voice staff and moderation exemptions. It rechecks eligibility on delivery and pauses role grants in emergency mode. A member above the bot or the server owner cannot receive an automatic grant. Review existing role holders before repurposing any reward role.

The bot saves XP before attempting Discord delivery. Each crossed reward threshold is considered once. A single award can announce both the track and combined level. Failed role grants and failed sends are best effort and do not roll back XP. Inspect `level_reward_skipped` and `level_announcement_failed` and correct missed grants manually after reviewing access.

Weekly scores begin Monday at local midnight. Monthly scores begin at local midnight on the first. The local calendar date of the week or month start identifies the bucket. Chat uses message creation time and voice uses the sample time. Changing timezone affects future allocation and the board being displayed without moving historical credits. **Reset** with `/level reset` and confirm to clear all tracks of the selected current week or month. The other period and lifetime totals remain intact.

Schema 10 adds `member_progress` keyed by guild and member, plus `xp_periods` keyed by guild, member, period and start date with an indexed lookup. A transaction updates the lifetime and both period records together. Awards prune buckets starting more than 65 days before the corresponding period start. Guild settings use the existing `leveling/config` setting. Run one worker per database. [Staging and rollback](DEPLOYMENT_READINESS.md#milestone-7-release-checklist)
