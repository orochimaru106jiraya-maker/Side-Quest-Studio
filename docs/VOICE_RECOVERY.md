# Midnight voice recovery

Applies to schemas 9 and 10 with one worker per bot. See the [audit at 3496225](VOICE_RELIABILITY_AUDIT.md), [control guide](VOICE_CONTROL_PANEL.md) and [staging checklist](DEPLOYMENT_READINESS.md#milestone-65-voice-recovery).

## Open the staff report

Run `/voice setup` or the server's prefix followed by `voice setup` with no arguments. Select **Inspect voice recovery**. Manage Server and the configured command rules apply. The prefix reply only shows a launcher. The report and recovery prompts are private to its requester. Open the report again to refresh it.

| Finding | Meaning | What to do |
| --- | --- | --- |
| Healthy | A tracked room has a known owner and no detected mismatch. The owner may be away. | Leave the room alone or use Claim if eligible. |
| Recoverable | Verification or cleanup is pending. | Wait for the next eligible sweep. Review the operation key and attempt count before retrying. |
| Staff | Evidence is incomplete, settings conflict or retries stopped. | Inspect the room, Discord audit log and report. Resolve the specific cause before confirming any action. |

A staff finding can send a generic DM to the guild owner at most once per hour. DMs can be unavailable. Also monitor the report and worker events `voice_recovery`, `voice_maintenance_failed` and `voice_alert_unavailable`. A diagnostic includes operation type, guild and error type or Discord code. Never paste private settings or database contents into a public channel.

## Ownership and permission changes

Claim, Transfer and the transfer command ask for confirmation. The room owner stays recorded on departure. An eligible occupant can claim only after the previous owner has left. Configured staff with native Manage Channels or an administrator can join and confirm Claim when ordinary claiming is disabled. Staff can use Transfer to hand the room to another eligible occupant. Room bans and guild voice restrictions still apply. A missing member cache entry alone cannot remove an owner who still appears in the room's voice states.

The bot serializes operations for each guild. A confirmation or delayed selector is tied to the room revision, and a published panel must still be the recorded message. Permission changes record the old owner, intended owner, revision, control state and before/after access bits in SQLite before contacting Discord. The bot reads back Discord, updates only the expected owner and revision, verifies SQLite, and closes the operation with an audit entry. Public transfers can have identical overwrite snapshots. In that case the SQLite revision determines whether the transfer completed.

Discord and SQLite commit independently. While a change remains unresolved, room mutations are blocked. Recovery compares current Connect, View Channel and Send Messages overwrites with both snapshots. Matching the intended change allows SQLite to catch up. Matching the original state with the old revision closes the attempt unchanged. After a partial or conflicting change the bot stops and leaves Discord untouched.

1. Look up the operation key, for example `room:123456789012345678`. Review the affected role or member IDs. The report uses True for Allow, False for Deny and None for neutral.
2. Check the server audit log for later moderator edits. Restore a consistent approved state in Discord only if authorized. Preserve unrelated changes. If in doubt, retain the operation and ask the server owner to review the saved snapshots privately.
3. Choose **Retry operation**, enter the key and confirm. This verifies the state without replaying a permission change. Refresh the report and check the recorded owner. If the old state was retained, initiate a fresh confirmed transfer as needed.

## Creation and orphaned rooms

One creation slot covers each guild, lobby and member. Discord receives a unique audit reason. The returned channel ID is saved before inserting the room and its creation receipt together. Movement checks current membership, lobby settings, native access and command policy again. An interrupted move is retried only while the member is still eligible and in the original lobby. A room left empty follows its configured cleanup policy. After a Discord creation cooldown expires, rejoin the lobby.

- A saved channel ID allows registration to resume. When the response itself was lost, optional View Audit Log lets the bot search the latest 50 matching channel creation events for a unique reason and the bot's own user ID. No automatic second create request is sent.
- For an unknown result, compare the lobby, member and Discord audit log. Grant View Audit Log if appropriate and use **Retry operation**. If proof is unavailable, review any unregistered channel manually. **Dismiss uncertainty** only releases an unknown creation or publication after confirmation. Check that no unresolved duplicate remains first. This action neither adopts nor removes a channel or message.
- A receipt without a room record needs staff review. Restore verified records from a consistent backup on a separate path if needed. A name match or shared category is insufficient proof. A channel with no receipt, registration, pending intent or audit evidence cannot reliably be distinguished from a normal server channel.
- Replace missing categories, triggers or waiting channels through setup. Existing rooms retain their original snapshot. Turn Waiting off there if its channel vanished. A trigger confirmed deleted loses its lobby and panel mapping. Members in surviving rooms can still use `/voice panel`.

## Empty rooms and failed cleanup

Only registered rooms with matching creation receipts qualify for deletion. The bot checks members and raw voice states, scheduled events, AFK, trigger and waiting use, category changes, emergency mode and bot permission. It fetches the channel and checks occupancy again before deleting. Regular cleanup honors automatic deletion settings. A confirmed delete or Discord reporting the channel gone allows removal of the room, receipt and associated work.

For a failed deletion, check Manage Channels and code 50013, review occupants and restore any required permissions. **Delete empty room** requires Manage Channels, a tracked room ID and fresh confirmation. It can remove an empty room retained by its auto-delete setting. It cannot override occupancy, protection or missing provenance. Interrupted manual deletion requires renewed confirmation if the room still exists.

## Panels and maintenance

The bot restores the same 16 persistent controls on startup. It validates the published message, author and component IDs during inspection. Restore View Channel and Read Message History if inspection fails. A known publication ID can be verified and recorded on retry. Check the configured text channel for an uncertain publication before dismissing it. Remove an invalid message manually after review and run `/voice publish` for that lobby. Existing valid panels are reused. The worker never publishes a replacement automatically.

One loop runs after gateway readiness every two minutes. It handles up to 20 due operations per guild per pass, with backoff of at least two and then four minutes, respecting longer Discord retry delays. Automatic retries stop at three recorded failures or immediately for ambiguous conflicts. A deeper inspection runs every 30 minutes. Cancellations leave durable work for the next worker. Keep one worker active and retain the [database backup](MIGRATION_BETWEEN_HOSTS.md).

Discord provides no atomic empty-only delete or compare-and-swap permission edit. A join or external change can race the final API call. Gateway state may lag. An admission can grant access before the move fails. Check actual room access before repeating a request. Per-worker duplicate interaction IDs are bounded to the latest 2,048 executions. Expired dialogs must be reopened. Automated results use simulated Discord traffic.

## Restart checks with progression

Schema 10 adds XP tables alongside the schema 9 room records and operation journal. It leaves the ownership and cleanup rules intact. First inspect the room and pending operations through `/voice setup`. Separately compare `/level profile` and `/leaderboard` before and after restart. Previously credited voice seconds, XP and levels persist. The bot starts a fresh observation interval after restart or disconnect. A pending award cannot reattach a cleared session. An incomplete interval does not require a recovery operation.

Use the [Milestone 7 release checklist](DEPLOYMENT_READINESS.md#milestone-7-release-checklist) for backup, rollback and isolated testing.
