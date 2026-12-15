# Voice reliability audit at 3496225

Inspected the voice cog, controls, view, storage through migration 8, permission manager, worker lifecycle, setup guide, dispatch fixtures and voice tests. The clean baseline passed all 104 offline tests. No live API calls were made.

| Priority | Failure window | Recovery needed |
| --- | --- | --- |
| Critical | Transfer and Claim, including staff recovery, write overwrites before ownership. Public rooms skip Discord validation entirely. Two old prompts can refer to the same room after its owner changes. | Validate fresh channel and occupants, persist old/new intent, serialize changes, verify Discord and conditionally commit a revision. |
| Critical | Lock, Hide, Chat, Waiting, admission, ban, invite, permit, template application and private edits share an unchecked overwrite replacement. An edit can succeed without saving the restore snapshot. | Keep before/after evidence. Avoid replaying permissions over moderator edits. Admission movement can fail after access is granted. |
| Critical | A create response can be lost before registration. Registration failure immediately deletes a channel without checking occupancy. Failure to move leaves no retry record. | Persist an identifier before creation, verify bot provenance for uncertain outcomes and track the move separately. |
| High | Cleanup checks cached members only. No protected-channel check, failure record or backoff. A successful deletion can precede a failed database delete. | Require provenance, gateway occupancy and protection checks, retry only confirmed safe work and retain errors. |
| High | The sweep can terminate on storage, malformed state or transport errors. It cannot detect missing owners, drift, lost rows or stale lobby, waiting and panel settings. | Isolate failures and run bounded reconciliation in the existing loop. |
| High | Publish sends before saving the message ID. Deleted messages, old selectors and repeated deliveries can cause duplicate panels or mutations. | Persist publication intent, validate the current message and room revision on completion and reject duplicate deliveries. |
| Medium | Setup writes a profile separately from legacy retirement. Channel deletion performs several independent deletes. | Reconcile stale references, preserve room snapshots and retire legacy settings safely. |
| Medium | Name, region, bitrate and limit are Discord-only. Template saves are SQLite-only. Audit and interaction responses can fail after a successful change. | Do not retry a mutation merely because acknowledgement failed. Verify current state before repeating it. |

There is no reliable way to identify an arbitrary voice channel by name or category alone. Unknown channels must stay outside automatic deletion. Discord API calls cannot be rolled back by SQLite.

## Verification by implementation group

| Group | Changed files | Offline check and remaining limit |
| --- | --- | --- |
| Ownership | `core/storage.py`, `core/health.py`, `core/voice_controls.py`, `core/voice_recovery.py` | 13 focused tests passed. A conflicting external edit requires staff judgment. |
| Reconciliation | `cogs/voice.py`, `core/voice_recovery.py` | 13 focused tests passed. Gateway caches and audit history can be incomplete. |
| Creation and cleanup | `cogs/voice.py`, `core/voice_recovery.py`, `core/storage.py`, `tests/execution/harness.py` | 13 focused tests passed after each change. No adoption by channel name. Occupancy can change during a REST call. |
| Panel and confirmations | `core/voice_panel.py`, `core/voice_controls.py`, `core/voice_recovery.py`, `cogs/voice.py` | 15 tests passed including both command dispatch matrices. Unknown publication outcomes require review. |
| Staff recovery | `core/voice_staff.py`, `cogs/voice.py` | 13 focused tests and lint passed. Private delivery depends on Discord. |
| Fault injection and gateway checks | `tests/test_voice_panel.py`, `tests/test_voice_recovery.py`, prefix and slash execution tests, `main.py` | SQLite upgrade, backup, rollback, interrupted writes, restart reconciliation, moderation conflicts, duplicate deliveries, gateway loss, protected rooms and bounded retries use real storage and simulated Discord. |

See the [staff guide](VOICE_RECOVERY.md) and [dedicated guild checklist](DEPLOYMENT_READINESS.md#milestone-65-voice-recovery). Live Discord testing remains pending.

Final offline run of `python -m unittest discover -q` passed all 136 tests, including the original 104 and 32 additional cases. The registry loaded 17 extensions, 297 command paths, 77 serialized slash roots and 16 persistent Midnight controls. SQLite schema 9 passed local preflight, integrity and foreign-key checks. Compilation, dependency checks, Ruff lint and formatting checks for the changed Python files passed.
