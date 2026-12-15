# Midnight Interface and Join-to-Create

Milestone 5 already had one join-to-create lobby per guild in `/voice setup`, persisted temporary ownership and empty-room cleanup, and `/voice edit` and `/voice transfer`. Milestone 6 extends that workflow with lobby profiles and persistent Discord controls. Existing lobbies and room records continue to work.

## Configure a lobby

1. Create a permanent voice lobby and a destination category. Grant the bot View Channel, Connect, Manage Channels and Move Members there, plus Move Members in the lobby. Grant Manage Permissions in generated rooms for access controls. If using a public control panel, give the bot Send Messages and Embed Links in its text channel.
2. Run `/voice setup` with the lobby and category. Set the name, member limit, privacy, automatic deletion, panel channel, up to two staff roles, and claim or transfer policies in the same command. The name can use `{user}` for the member's display name. Normal privacy uses category permissions, locked denies ordinary new connections, and hidden also hides the room.
3. Choose a separate permanent waiting voice channel if needed. Joining it signals that a member is waiting to be admitted. It cannot also be a creation lobby.
4. Run `/voice publish` with the lobby to post or reuse its persistent panel. Members can also open their own controls with `/voice panel`. Prefix equivalents use the configured server prefix, for example `!voice setup`.
5. Repeat setup with another trigger to add another lobby. Use `enabled:false` to disable the selected trigger. Existing rooms keep the settings they received when created. Profiles and messages are scoped to the selected guild and trigger.

## Use the controls

| Control | Effect |
| --- | --- |
| Lock and Unlock | Restrict joining and restore the underlying access bits. |
| Hide and Unhide | Hide or restore visibility independently of joining. |
| Limit and Rename | Set a limit from 0 to 99, or enter a channel name. Zero means unlimited. |
| Invite | Give a selected eligible member an exception to the room's privacy controls. |
| Ban and Permit | Add or remove a room-specific connection denial. Permit restores normal eligibility. Ban leaves existing occupants connected. |
| Bitrate | Set a bitrate in kbps within the server's Discord limit. |
| Region | Enter a supported Discord region ID or `auto`. Invalid choices return the supported IDs. |
| Template | Save or apply one reusable preset per member per guild. It stores name, limit and privacy. |
| Chat | Close or reopen messaging in the voice channel's built-in text chat. |
| Waiting | Enable or disable room waiting mode, or select an eligible member in the configured waiting channel to admit. Waiting mode uses the same access rules as Lock. |
| Claim | Take ownership after the previous owner leaves, subject to the lobby's claim setting. Authorized staff in the room can recover it when the owner is absent. |
| Transfer | Give ownership to another eligible person already in the room. |

The Join-to-Create event checks the existing `voice` permission rule in the lobby. Components check `voice panel` and `voice edit` or `voice transfer` in the interaction channel. Configure those permissions through `/role setup`. Control changes are restricted to the room owner, or staff and administrators who have native Manage Channels in that room. Claim eligibility and target hierarchy checks are evaluated separately. The bot logs completed room controls in guild audit history.

## Restart and recovery

SQLite schema 8 adds the lobby ID, a configuration snapshot and control state to the existing `voice_rooms` table. Startup restores the persistent view. Cleanup sweeps tracked channel IDs only and removes stale database records when Discord confirms deletion. Rooms with automatic deletion disabled remain available for their owner. If a destination category is deleted, its lobby stops creating rooms until reconfigured.

Discord administrators retain their native ability to bypass channel overwrites. A room ban can prevent rejoining but does not kick a current occupant. The SQLite state and Discord permission updates use separate services, so administrators should check both after an interrupted ownership update. Automated tests use mocked Discord traffic. Use the dedicated test guild to verify Discord-facing behavior before production use. [Deployment runbook](DEPLOYMENT_READINESS.md)
