"""Discord fault injection with real SQLite commits and worker restarts."""

import asyncio
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands

from cogs.voice import Voice
from core.health import database_health
from core.storage import MIGRATIONS, Store
from core.voice_panel import Panel, ROWS
from core.voice_recovery import MAX_ATTEMPTS
from core.voice_staff import RecoveryInput, StaffLauncher
from tests.test_voice_panel import VoiceFixture


def missing():
    return discord.NotFound(NS(status=404, reason="gone"), {"code": 10003, "message": "gone"})


class RecoveryTests(VoiceFixture):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.g = self.f.guild
        self.r = self.f.voice
        self.lobby = self.f.voice_lobby
        self.f.target.voice = NS(channel=self.r)
        self.f.target.guild_permissions = discord.Permissions.none()
        self.f.author.send = AsyncMock()
        self.slot = f"room:{self.r.id}"
        self.creation = f"create:{self.lobby.id}:{self.f.author.id}"
        await self.db.put(
            self.g.id,
            "voice_receipts",
            self.r.id,
            {"lobby": self.lobby.id, "owner": self.f.author.id},
        )
        self.interaction.response = NS(
            send_message=AsyncMock(),
            defer=AsyncMock(),
            send_modal=AsyncMock(),
            is_done=lambda: False,
        )

    async def row(self):
        return await self.cog.room(self.g, self.r)

    async def pending(self):
        return await self.cog.operation(self.g, self.slot)

    async def restart(self):
        await self.db.close()
        await self.db.open()
        self.cog = Voice(self.bot)
        await self.db.execute("UPDATE voice_operations SET retry_at=0")
        await self.cog.sweep()

    async def test_interrupted_public_transfer_without_sql_proof_keeps_owner(self):
        with patch.object(self.cog, "commit_change", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.apply("Transfer", self.f.target)
        await self.restart()
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.assertIsNone(await self.pending())

    async def test_delayed_gateway_membership_after_recovered_move(self):
        await self.prep_creation()
        self.r.members = []
        self.f.author.move_to.side_effect = [OSError(), None]
        await self.join()
        await self.restart()
        self.assertEqual(self.f.author.move_to.await_count, 2)
        self.r.delete.assert_not_awaited()
        self.r.voice_states = {self.f.author.id: NS()}
        await self.cog.sweep()
        self.r.delete.assert_not_awaited()

    async def test_stale_ownership_prompt_cannot_override_new_owner(self):
        panel = Panel(self.cog, user=self.f.author.id)
        self.f.target.voice = NS(channel=self.r)

        async def changed(*args):
            await self.apply("Lock")
            return self.interaction

        with patch("core.voice_panel.confirmation", side_effect=changed) as prompt:
            await panel.run(
                self.interaction, "Transfer", None, self.f.target, room=(self.r.id, 0, None)
            )
            prompt.assert_awaited_once()
        self.assertIn("settings changed", self.interaction.response.send_message.await_args.args[0])
        self.assertEqual((await self.row())["owner"], self.f.author.id)

    async def test_moderator_resolves_conflict_restoring_previous_state(self):
        with patch.object(self.cog, "commit_change", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.apply("Hide")
        self.r.overwrites[self.g.default_role].view_channel = True
        await self.restart()
        self.assertIn("view_channel None → False", " ".join(await self.cog.findings(self.g)))
        self.r.overwrites = {}
        launcher = StaffLauncher(self.cog, self.f.author.id, "slash")
        modal = RecoveryInput(launcher, "Retry operation")
        modal.key._value = self.slot
        with patch("core.voice_staff.confirmation", return_value=self.interaction):
            await modal.on_submit(self.interaction)
        self.assertIsNone(await self.pending())
        self.assertEqual((await self.row())["revision"], 0)
        self.r.edit.assert_awaited_once()

    async def test_removed_owner_overwrite_does_not_block_staff_claim(self):
        await self.apply("Lock")
        await self.apply("Transfer", self.f.target)
        self.g.get_member.side_effect = {
            self.f.author.id: self.f.author,
            self.g.me.id: self.g.me,
        }.get
        self.r.overwrites.pop(self.f.target)
        await self.apply("Claim")
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.assertTrue(self.r.overwrites[self.f.author].connect)

    async def test_failed_permission_write_does_not_update_owner(self):
        await self.apply("Lock")
        self.r.edit.side_effect = OSError("service unavailable")
        with self.assertRaises(OSError):
            await self.apply("Transfer", self.f.target)
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.assertEqual((await self.pending())["kind"], "owner")
        with self.assertRaisesRegex(commands.CheckFailure, "unfinished"):
            await self.apply("Rename", "wrong")
        await self.restart()
        self.assertIsNone(await self.pending())
        self.assertEqual((await self.row())["owner"], self.f.author.id)

    async def test_sqlite_failure_after_discord_recovers_without_replay(self):
        await self.apply("Lock")
        await self.db.execute(
            "CREATE TRIGGER fail BEFORE UPDATE ON voice_rooms BEGIN SELECT RAISE(ABORT,'fault'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            await self.apply("Transfer", self.f.target)
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.assertTrue(self.r.overwrites[self.f.target].connect)
        await self.db.execute("DROP TRIGGER fail")
        await self.restart()
        self.assertEqual((await self.row())["owner"], self.f.target.id)
        self.assertFalse(self.r.overwrites[self.f.author].connect)
        self.assertIsNone(await self.pending())
        self.assertEqual(self.r.edit.await_count, 2)

    async def test_interrupted_verification_recovers_and_keeps_unrelated_edits(self):
        with patch.object(self.cog, "commit_change", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.apply("Hide")
        self.r.overwrites[self.g.default_role].speak = False
        await self.restart()
        self.assertTrue(json.loads((await self.row())["controls"])["hidden"])
        self.assertFalse(self.r.overwrites[self.g.default_role].speak)
        self.assertIsNone(await self.pending())

    async def test_interrupted_finalization_is_idempotent(self):
        with patch.object(self.cog, "finish", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.apply("Transfer", self.f.target)
        await self.restart()
        self.assertEqual((await self.row())["revision"], 1)
        self.assertEqual((await self.row())["owner"], self.f.target.id)
        self.assertIsNone(await self.pending())

    async def test_permission_conflict_stops_and_notifies_once(self):
        with patch.object(self.cog, "commit_change", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.apply("Lock")
        self.r.overwrites[self.g.default_role].connect = True
        await self.restart()
        await self.cog.sweep()
        self.assertEqual((await self.pending())["attempts"], MAX_ATTEMPTS)
        self.f.author.send.assert_awaited_once()
        self.r.edit.assert_awaited_once()
        self.assertTrue(self.r.overwrites[self.g.default_role].connect)

    async def test_concurrent_transfers_use_one_revision(self):
        expected = (self.r.id, 0, None)
        results = await asyncio.gather(
            *[
                self.cog.execute_control(
                    self.interaction, "Transfer", self.f.target, expected_room=expected
                )
                for _ in range(2)
            ],
            return_exceptions=True,
        )
        self.assertEqual(sum(isinstance(x, commands.CheckFailure) for x in results), 1)
        self.assertEqual((await self.row())["revision"], 1)

    async def test_invalid_member_and_native_permission_denials(self):
        self.f.target.voice = None
        with self.assertRaises(commands.CheckFailure):
            await self.apply("Transfer", self.f.target)
        self.f.target.voice = NS(channel=self.r)
        await self.db.put(self.g.id, "vcban", self.f.target.id, True)
        with self.assertRaisesRegex(commands.CheckFailure, "restricted"):
            await self.apply("Transfer", self.f.target)
        await self.db.drop(self.g.id, "vcban", self.f.target.id)
        self.g.me.guild_permissions = discord.Permissions.none()
        with self.assertRaisesRegex(commands.CheckFailure, "Manage Channels"):
            await self.apply("Transfer", self.f.target)
        self.assertIsNone(await self.pending())

    async def test_deleted_owner_and_staff_claim(self):
        await self.db.execute(
            "UPDATE voice_rooms SET owner=999,configuration=?", json.dumps({"claim": False})
        )
        self.assertIn("invalid owner", " ".join(await self.cog.findings(self.g)))
        await self.apply("Claim")
        self.assertEqual((await self.row())["owner"], self.f.author.id)

    async def test_unavailable_member_does_not_allow_claim_while_connected(self):
        await self.db.execute("UPDATE voice_rooms SET owner=999")
        self.r.voice_states = {999: NS(channel=self.r)}
        with self.assertRaisesRegex(commands.CheckFailure, "still in"):
            await self.apply("Claim")

    async def test_drift_and_stale_waiting_panel_and_orphan(self):
        await self.apply("Lock")
        self.r.overwrites[self.g.default_role].connect = True
        self.g.get_channel.side_effect = {
            self.r.id: self.r,
            self.f.destination.id: self.f.destination,
        }.get
        await self.db.put(
            self.g.id, "voice_lobbies", self.lobby.id, self.cfg | {"panel": self.f.destination.id}
        )
        report = " ".join(await self.cog.findings(self.g))
        for issue in (
            "permission mismatch",
            "missing waiting",
            "missing category",
            "needs /voice publish",
        ):
            self.assertIn(issue, report)
        with self.assertRaisesRegex(commands.CheckFailure, "permissions changed"):
            await self.apply("Unlock")
        await self.db.execute("DELETE FROM voice_rooms")
        self.assertIn("without room record", " ".join(await self.cog.findings(self.g)))
        await self.cog.sweep()
        self.r.delete.assert_not_awaited()

    async def prep_creation(self):
        await self.cog.forget(self.g, self.r.id)
        self.cfg.update(waiting=None, privacy="normal")
        await self.db.put(self.g.id, "voice_lobbies", self.lobby.id, self.cfg)
        self.f.author.voice = NS(channel=self.lobby)
        self.g.create_voice_channel.return_value = self.r

    async def join(self):
        await self.cog.on_voice_state_update(
            self.f.author, NS(channel=None), NS(channel=self.lobby)
        )

    async def test_lost_create_response_matches_bot_audit_reason_only(self):
        await self.prep_creation()
        self.g.create_voice_channel.side_effect = asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.join()
        await self.join()
        self.g.create_voice_channel.assert_awaited_once()
        reason = self.g.create_voice_channel.await_args.kwargs["reason"]
        self.g.audit_logs.return_value.__aiter__.return_value = [
            NS(user_id=self.f.author.id, target=self.lobby, reason=reason),
            NS(user_id=self.g.me.id, target=self.r, reason=reason),
        ]
        await self.restart()
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.f.author.move_to.assert_awaited_once()
        self.assertIsNone(await self.cog.operation(self.g, self.creation))

    async def test_unknown_creation_is_bounded_and_never_reissued(self):
        await self.prep_creation()
        self.g.create_voice_channel.side_effect = OSError()
        await self.join()
        for _ in range(5):
            await self.db.execute("UPDATE voice_operations SET retry_at=0")
            await self.cog.sweep()
            await self.join()
        self.g.create_voice_channel.assert_awaited_once()
        self.assertEqual(
            (await self.cog.operation(self.g, self.creation))["attempts"], MAX_ATTEMPTS
        )
        self.assertEqual(self.g.audit_logs.call_count, MAX_ATTEMPTS - 1)
        self.r.delete.assert_not_awaited()

    async def test_registration_failure_is_recovered_without_delete(self):
        await self.prep_creation()
        with patch.object(self.db, "transaction", side_effect=sqlite3.OperationalError()):
            await self.join()
        self.assertIsNone(await self.row())
        self.assertEqual((await self.cog.operation(self.g, self.creation))["channel"], self.r.id)
        self.r.delete.assert_not_awaited()
        await self.restart()
        self.assertEqual((await self.row())["owner"], self.f.author.id)
        self.g.create_voice_channel.assert_awaited_once()

    async def test_member_leaves_during_creation(self):
        await self.prep_creation()

        async def leave(*args, **kwargs):
            self.f.author.voice = None
            self.r.members = []
            return self.r

        self.g.create_voice_channel.side_effect = leave
        await self.join()
        self.f.author.move_to.assert_not_awaited()
        await self.cog.sweep()
        self.r.delete.assert_awaited_once()
        self.assertIsNone(await self.row())

    async def test_rate_limited_creation_only_reopens_on_new_join_after_cooldown(self):
        await self.prep_creation()
        self.g.create_voice_channel.side_effect = [discord.RateLimited(300), self.r]
        await self.join()
        await self.join()
        await self.cog.sweep()
        self.g.create_voice_channel.assert_awaited_once()
        self.assertEqual((await self.cog.operation(self.g, self.creation))["kind"], "cooldown")
        await self.restart()
        self.g.create_voice_channel.assert_awaited_once()
        await self.join()
        self.assertEqual((await self.row())["owner"], self.f.author.id)

    async def test_deleted_trigger_during_downtime_requires_rest_confirmation(self):
        await self.db.put(self.g.id, "voice_lobbies", self.lobby.id, self.cfg)
        self.g.get_channel.side_effect = {
            self.r.id: self.r,
            self.f.category.id: self.f.category,
        }.get
        self.g.fetch_channel.side_effect = discord.Forbidden(
            NS(status=403, reason="denied"), "denied"
        )
        await self.cog.sweep()
        self.assertEqual(await self.db.get(self.g.id, "voice_lobbies", self.lobby.id), self.cfg)
        self.g.fetch_channel.side_effect = missing()
        await self.restart()
        self.assertIsNone(await self.db.get(self.g.id, "voice_lobbies", self.lobby.id))
        self.assertIsNotNone(await self.row())

    async def test_rate_limited_move_rechecks_eligibility(self):
        await self.prep_creation()
        self.f.author.move_to.side_effect = discord.RateLimited(400)
        await self.join()
        await self.join()
        await self.cog.sweep()
        self.f.author.move_to.assert_awaited_once()
        self.g.create_voice_channel.assert_awaited_once()
        await self.db.put(self.g.id, "vcban", self.f.author.id, True)
        await self.restart()
        self.f.author.move_to.assert_awaited_once()
        self.assertIsNone(await self.cog.operation(self.g, self.creation))

    async def test_missing_channel_confirmed_by_rest(self):
        self.g.get_channel.side_effect = lambda cid: None
        self.g.fetch_channel.side_effect = missing()
        await self.cog.sweep()
        self.assertIsNone(await self.row())
        self.assertIsNone(await self.db.get(self.g.id, "voice_receipts", self.r.id))
        self.r.delete.assert_not_awaited()

    async def test_gateway_loss_before_final_empty_check(self):
        self.r.members = []

        async def interrupt(cid):
            await self.cog.on_disconnect()
            return self.r

        self.g.fetch_channel.side_effect = interrupt
        await self.cog.sweep()
        self.r.delete.assert_not_awaited()
        self.g.fetch_channel.side_effect = self.g.get_channel.side_effect
        await self.cog.sweep()
        self.r.delete.assert_not_awaited()
        await self.cog.on_resumed()
        await self.cog.sweep()
        self.r.delete.assert_awaited_once()

    async def test_normal_and_protected_channels(self):
        self.r.members = []
        self.assertFalse(await self.cog.retire(self.g, self.lobby.id))
        self.lobby.delete.assert_not_awaited()
        self.r.voice_states = {111: NS()}
        self.assertFalse(await self.cog.retire(self.g, self.r.id))
        self.r.voice_states = {}
        self.r.scheduled_events = [NS()]
        self.assertFalse(await self.cog.retire(self.g, self.r.id))
        self.r.scheduled_events = []
        self.g.afk_channel = self.r
        self.assertFalse(await self.cog.retire(self.g, self.r.id))
        self.g.afk_channel = None
        await self.db.put(
            self.g.id, "voice_lobbies", self.lobby.id, self.cfg | {"waiting": self.r.id}
        )
        self.assertFalse(await self.cog.retire(self.g, self.r.id))
        await self.db.drop(self.g.id, "voice_lobbies", self.lobby.id)
        await self.db.drop(self.g.id, "voice_receipts", self.r.id)
        self.assertFalse(await self.cog.retire(self.g, self.r.id))
        self.r.delete.assert_not_awaited()

    async def test_failed_cleanup_backoff_and_concurrent_retry(self):
        self.r.members = []
        self.r.delete.side_effect = discord.Forbidden(
            NS(status=403, reason="denied"), {"code": 50013}
        )
        await self.cog.sweep()
        await self.cog.sweep()
        self.r.delete.assert_awaited_once()
        self.assertIsNotNone(await self.row())
        self.assertIn("50013", (await self.pending())["error"])
        self.r.delete.side_effect = None
        await self.db.execute("UPDATE voice_operations SET retry_at=0")
        await asyncio.gather(self.cog.sweep(), self.cog.sweep())
        self.assertEqual(self.r.delete.await_count, 2)
        self.assertIsNone(await self.row())

    async def test_published_panel_deleted_and_duplicate_publication_blocked(self):
        ctx = NS(guild=self.g, author=self.f.author, send=AsyncMock(), interaction=None)
        self.cog.persistent_panel = Panel(self.cog)
        await self.db.put(
            self.g.id, "voice_lobbies", self.lobby.id, self.cfg | {"panel": self.f.destination.id}
        )
        with patch.object(self.cog, "record_panel", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.cog.publish.callback(self.cog, ctx, self.lobby)
        with self.assertRaises(commands.CheckFailure):
            await self.cog.publish.callback(self.cog, ctx, self.lobby)
        message = self.f.destination.fetch_message.return_value
        message.author = self.g.me
        message.components = [NS(children=self.cog.persistent_panel.children)]
        await self.restart()
        self.assertEqual(
            (await self.db.get(self.g.id, "voice_panel_messages", self.lobby.id))["message"],
            message.id,
        )
        self.f.destination.fetch_message.side_effect = missing()
        self.assertIn("deleted panel", " ".join(await self.cog.findings(self.g)))
        self.f.destination.send.assert_awaited_once()

    async def test_all_sixteen_buttons_reject_wrong_member_after_restart(self):
        self.interaction.user = self.f.target
        self.f.target.guild_permissions = discord.Permissions(view_channel=True, connect=True)
        self.interaction.message = NS(id=17)
        await self.db.put(
            self.g.id,
            "voice_panel_messages",
            self.lobby.id,
            {"message": 17, "channel": self.f.destination.id},
        )
        panel = Panel(Voice(self.bot))
        self.assertEqual(
            {b.custom_id for b in panel.children},
            {f"voice:midnight:{a.lower()}" for group in ROWS for a in group},
        )
        for button in panel.children:
            if button.label == "Claim":
                with patch("core.voice_panel.confirmation", return_value=self.interaction):
                    await button.callback(self.interaction)
            else:
                await button.callback(self.interaction)
        self.assertEqual(self.interaction.response.send_message.await_count, 16)
        self.r.edit.assert_not_awaited()
        self.assertEqual((await self.row())["revision"], 0)

    async def test_duplicate_delivery_stale_dialog_deleted_room_and_member(self):
        self.interaction.id = 7
        results = await asyncio.gather(
            self.apply("Lock"), self.apply("Lock"), return_exceptions=True
        )
        self.assertEqual(sum(isinstance(r, commands.CheckFailure) for r in results), 1)
        self.r.edit.assert_awaited_once()
        self.interaction.id = 8
        with self.assertRaisesRegex(commands.CheckFailure, "settings changed"):
            await self.cog.execute_control(
                self.interaction, "Hide", expected_room=(self.r.id, 0, None)
            )
        self.g.get_member.side_effect = {self.f.author.id: self.f.author}.get
        self.interaction.id = 9
        with self.assertRaisesRegex(commands.CheckFailure, "no longer available"):
            await self.apply("Transfer", self.f.target)
        self.g.get_channel.side_effect = lambda _: None
        with self.assertRaisesRegex(commands.CheckFailure, "no longer available"):
            await self.apply("Lock")

    async def test_staff_view_is_private_and_rechecks_before_deletion(self):
        launcher = StaffLauncher(self.cog, self.f.author.id, "prefix")
        await launcher.inspect_rooms.callback(self.interaction)
        self.assertTrue(self.interaction.followup.send.await_args.kwargs["ephemeral"])
        self.r.members = []
        modal = RecoveryInput(launcher, "Delete empty room")
        modal.key._value = str(self.r.id)

        async def revoke(*args):
            self.f.author.guild_permissions = discord.Permissions.none()
            return self.interaction

        with patch("core.voice_staff.confirmation", side_effect=revoke):
            await modal.on_submit(self.interaction)
        self.r.delete.assert_not_awaited()
        self.f.author.guild_permissions = discord.Permissions.all()
        with patch("core.voice_staff.confirmation", return_value=self.interaction):
            await modal.on_submit(self.interaction)
        self.r.delete.assert_awaited_once()

    async def test_loop_fault_isolated_and_cancellation_propagates(self):
        with patch.object(self.db, "rows", side_effect=sqlite3.OperationalError()):
            await self.cog.sweep()
        with patch.object(self.db, "rows", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.cog.sweep()
        self.bot.add_view = lambda _: None
        self.bot.wait_until_ready = AsyncMock()
        await self.cog.cog_load()
        task = self.cog.sweep.get_task()
        await self.cog.cog_load()
        self.assertIs(task, self.cog.sweep.get_task())
        await self.cog.cog_unload()
        self.assertTrue(task.done())


class VoiceMigration(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_8_backup_reopen_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            conn = sqlite3.connect(path)
            conn.executescript("\n".join(MIGRATIONS[:8]) + "PRAGMA user_version=8;")
            conn.execute("INSERT INTO voice_rooms(guild,channel,owner,lobby) VALUES(1,2,3,4)")
            conn.execute("""INSERT INTO settings VALUES(1,'voice_lobbies','4','{"channel":4}')""")
            conn.commit()
            conn.close()
            for _ in range(2):
                db = await Store(path).open()
                try:
                    self.assertEqual((await db.one("SELECT owner FROM voice_rooms"))[0], 3)
                    self.assertEqual((await db.get(1, "voice_lobbies", 4))["channel"], 4)
                    self.assertEqual((await db.get(1, "voice_receipts", 2))["lobby"], 4)
                    with self.assertRaises(sqlite3.IntegrityError):
                        await db.transaction(
                            ("DELETE FROM voice_rooms",),
                            ("INSERT INTO voice_rooms(guild) VALUES(1)",),
                        )
                    self.assertEqual((await db.one("SELECT count(*) FROM voice_rooms"))[0], 1)
                finally:
                    await db.close()
            self.assertEqual(len(list(path.parent.glob("backups/*.db"))), 1)
            self.assertEqual(
                database_health(path, allow_new=False), {"status": "ok", "version": len(MIGRATIONS)}
            )
