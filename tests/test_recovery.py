import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord

from core.overwrites import restore, restrict
from main import Cosmic


class Recovery(unittest.IsolatedAsyncioTestCase):
    async def test_restart_and_overwrite_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            async with Cosmic(path) as bot:
                await bot.load_project()
                await bot.db.execute(
                    """INSERT INTO ticket_panels VALUES(4,9,'[{"name":"Help","label":"Help"}]','buttons')"""
                )
                role = NS(id=9)
                ch = MagicMock(id=2, guild=NS(id=9))
                ow = discord.PermissionOverwrite(send_messages=True, add_reactions=False)
                ch.overwrites_for.return_value = ow
                ch.set_permissions = AsyncMock()
                ch.guild.fetch_channel = AsyncMock(return_value=ch)
                await restrict(
                    bot.db, ch, role, "send_messages", "Emergency", section="emergency_snapshots"
                )
                self.assertFalse(ow.send_messages)
            async with Cosmic(path) as bot:
                await bot.load_project()
                ids = {c.custom_id for v in bot.persistent_views for c in v.children}
                self.assertIn("ticket:open:0", ids)
                self.assertIn("ticket:control:claim", ids)
                self.assertTrue(
                    await restore(
                        bot.db,
                        ch,
                        role,
                        "send_messages",
                        "Recovered",
                        section="emergency_snapshots",
                    )
                )
                self.assertTrue(ow.send_messages)
                self.assertFalse(ow.add_reactions)

    async def test_emergency_retry_retains_only_unrestored_channel_snapshots(self):
        from unittest.mock import patch

        from cogs.security import Security
        from core.storage import Store

        with tempfile.TemporaryDirectory() as tmp:
            db = await Store(Path(tmp) / "test.db").open()
            self.addAsyncCleanup(db.close)
            bot = NS(db=db, dispatch=MagicMock())
            guild = MagicMock(id=9, owner_id=7)
            first, second = NS(id=1), NS(id=2)
            guild.get_channel.side_effect = {1: first, 2: second}.get
            ctx = NS(bot=bot, guild=guild, author=NS(id=7), interaction=None, send=AsyncMock())
            for cid in (1, 2):
                await db.put(9, "emergency_snapshots", f"{cid}/9/send_messages", {"old": True})
            await db.put(9, "security", "emergency", True)
            denied = discord.Forbidden(NS(status=403, reason="Forbidden"), "Missing permissions")

            async def restore_snapshot(store, channel, subject, bits, reason, *, section):
                if channel is first and not recover_first:
                    raise denied
                await store.drop(9, section, f"{channel.id}/9/send_messages")

            recover_first = False
            cog = Security(bot)
            with (
                patch("cogs.security.confirmed", new_callable=AsyncMock),
                patch("cogs.security.restore", side_effect=restore_snapshot) as restore_mock,
            ):
                await cog.recover(ctx)
                self.assertEqual(restore_mock.await_count, 2)
                self.assertTrue(await db.get(9, "security", "emergency"))
                self.assertEqual(
                    list(await db.entries(9, "emergency_snapshots")), ["1/9/send_messages"]
                )
                recover_first = True
                await cog.recover(ctx)
            self.assertFalse(await db.get(9, "security", "emergency"))
            self.assertEqual(await db.entries(9, "emergency_snapshots"), {})
