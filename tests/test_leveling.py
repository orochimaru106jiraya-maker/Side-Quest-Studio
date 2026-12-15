import asyncio
import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands

from cogs.leveling import Leveling, board_pages
from core.permissions import Rule
from core.progression import Progression, buckets, level_for, reward_allowed
from core.storage import Store
from main import Cosmic
from tests.execution.harness import GuildFixture


class Levels(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "test.db"
        self.bot = await self.enterAsyncContext(Cosmic(self.path))
        await self.bot.load_project()
        self.db = self.bot.db
        self.cog = self.bot.get_cog("Community Progression")
        self.p = self.cog.progress
        self.f = f = GuildFixture(42)
        self.g = f.guild
        self.now = datetime(2025, 12, 31, 18, 29, tzinfo=UTC)
        self.ctx = NS(
            guild=self.g, author=f.author, interaction=None, send=AsyncMock(), bot=self.bot
        )
        self.cfg = await self.p.configure(
            42,
            1,
            chat_enabled=True,
            minimum=10,
            maximum=10,
            voice_enabled=True,
            step=10,
            interval=30,
            timezone="Asia/Kolkata",
        )
        f.voice.members = [f.author, f.target]
        self.g.afk_channel = None
        for m in f.voice.members:
            m.voice = NS(channel=f.voice, self_deaf=False, deaf=False, afk=False)

    def message(self, seq=1, text="hello world", seconds=0):
        m = self.f.message(self.bot, text)
        m.id, m.author = seq, self.f.target
        m.created_at = self.now + timedelta(seconds=seconds)
        m.webhook_id = None
        m.is_system.return_value = False
        return m

    async def row(self):
        return await self.db.one(
            "SELECT * FROM member_progress WHERE guild=42 AND member=?", self.f.target.id
        )

    async def sample(self, seconds):
        await self.p.sample(self.g, seconds, self.now + timedelta(seconds=seconds))

    async def test_chat_cooldown_duplicate_delivery_edits_and_restart(self):
        await asyncio.gather(*(self.cog.on_message(self.message()) for _ in range(5)))
        await self.cog.on_message(self.message(2, "different", 20))
        await self.cog.on_message(self.message(3, " HELLO    WORLD ", 65))
        p = Progression(self.bot)
        await p.chat(self.message(1, "edited", 120))
        self.assertEqual((await self.row())["chat"], 10)
        await p.chat(self.message(4, "different", 120))
        db = await Store(self.path).open()
        self.addAsyncCleanup(db.close)
        row = await db.one("SELECT * FROM member_progress WHERE guild=42")
        self.assertEqual((row["chat"], row["chat_level"]), (20, 1))
        self.assertNotIn("different", row["digest"])

    async def test_bot_webhook_short_and_commands_ineligible(self):
        await self.db.put(42, "general", "prefix", "?")
        for text in ("?rank", "?ban @member", ".config", ".role setup", "/level", "hi", "   "):
            await self.cog.on_message(self.message(text=text))
        m = self.message()
        m.webhook_id = 9
        await self.cog.on_message(m)
        m = self.message()
        m.author = self.g.me
        await self.cog.on_message(m)
        self.assertIsNone(await self.row())

    async def test_exclusions_and_multipliers(self):
        await self.p.configure(
            42, 1, roles=[self.f.selected_role.id], chat_multiplier=200, voice_multiplier=150
        )
        self.f.target.roles = [self.f.selected_role]
        await self.sample(0)
        await self.sample(30)
        await self.cog.on_message(self.message())
        self.assertIsNone(await self.row())
        self.f.target.roles = []
        await self.sample(60)
        await self.sample(90)
        await self.cog.on_message(self.message(seconds=90))
        row = await self.row()
        self.assertEqual((row["voice"], row["chat"]), (30, 20))
        await self.p.configure(42, 1, channels=[self.f.category.id, self.f.channel.id])
        await self.sample(120)
        await self.sample(150)
        await self.cog.on_message(self.message(2, "another", 200))
        self.assertEqual(dict(await self.row()), dict(row))

    async def test_voice_duplicates_deaf_afk_solo_bot(self):
        await self.sample(0)
        await asyncio.gather(*(self.sample(30) for _ in range(5)))
        self.assertEqual((await self.row())["voice_seconds"], 30)
        f = self.f
        f.author.voice.self_deaf = True
        await self.sample(60)
        f.author.voice.self_deaf = False
        f.target.voice.deaf = True
        await self.sample(90)
        f.target.voice.deaf = False
        self.g.afk_channel = f.voice
        await self.sample(120)
        self.g.afk_channel = None
        f.voice.members = [f.target, self.g.me]
        await self.sample(150)
        await self.sample(180)
        self.assertEqual((await self.row())["voice"], 20)
        self.assertEqual((await self.db.one("SELECT count(*) FROM member_progress"))[0], 2)

    async def test_voice_reconnect_and_restart_no_offline_time(self):
        await self.sample(0)
        await self.cog.on_disconnect()
        await self.cog.on_resumed()
        await self.sample(1200)
        self.assertIsNone(await self.row())
        await self.sample(1230)
        await Leveling(self.bot).progress.sample(self.g, 9000, self.now + timedelta(seconds=9000))
        self.assertEqual((await self.row())["voice_seconds"], 30)

    async def test_disconnect_during_voice_write_cannot_restore_a_stale_session(self):
        await self.sample(0)
        write = self.db.transaction

        async def disconnect(*statements):
            await self.cog.on_disconnect()
            await write(*statements)

        with patch.object(self.db, "transaction", side_effect=disconnect):
            await self.sample(30)
        self.assertNotIn(self.g.id, self.p.sessions)
        await self.cog.on_resumed()
        await self.sample(3600)
        self.assertEqual((await self.row())["voice_seconds"], 30)
        await self.sample(3630)
        self.assertEqual((await self.row())["voice_seconds"], 60)

    async def test_period_boundaries_and_independent_reset(self):
        await self.sample(0)
        await self.sample(30)
        await self.cog.on_message(self.message())
        await self.cog.on_message(self.message(2, "after midnight", 60))
        now = self.now + timedelta(seconds=60)
        self.assertEqual(buckets(now, self.cfg), {"weekly": "2025-12-29", "monthly": "2026-01-01"})
        self.assertEqual(buckets(now + timedelta(days=4), self.cfg)["weekly"], "2026-01-05")

        async def points(track, period):
            rows = await self.p.rankings(42, track, period, now, self.cfg)
            return next((r["xp"] for r in rows if r["member"] == self.f.target.id), 0)

        self.assertEqual(await points("combined", "weekly"), 40)
        self.assertEqual(await points("chat", "monthly"), 10)
        self.assertEqual(await points("voice", "monthly"), 0)
        self.assertEqual(await points("voice", "all-time"), 20)
        with (
            patch("cogs.leveling.confirmed", AsyncMock()),
            patch("discord.utils.utcnow", return_value=now),
        ):
            await self.cog.reset.callback(self.cog, self.ctx, "monthly")
        self.assertEqual(await points("combined", "monthly"), 0)
        self.assertEqual(await points("combined", "weekly"), 40)
        self.assertEqual(await points("combined", "all-time"), 40)
        self.assertEqual(await self.p.rankings(43, "combined", "all-time", now, self.cfg), [])

    async def test_late_event_does_not_replace_newer_period(self):
        await self.sample(40)
        await self.sample(70)
        await self.cog.on_message(self.message())
        rows = await self.p.rankings(
            42, "combined", "monthly", self.now + timedelta(seconds=70), self.cfg
        )
        self.assertEqual([row["xp"] for row in rows], [20, 20])

    async def test_curve_recalculation_and_invalid_settings(self):
        self.assertEqual([level_for(x, self.cfg) for x in (9, 10, 39, 40)], [0, 1, 1, 2])
        await self.cog.on_message(self.message())
        await self.p.configure(42, 1, curve="linear", step=2)
        self.assertEqual((await self.row())["combined_level"], 5)
        with self.assertRaises(commands.CheckFailure):
            await self.p.configure(42, 1, minimum=50)
        with self.assertRaises(commands.BadArgument):
            await self.cog.setup_levels.callback(self.cog, self.ctx, timezone="Bad/Zone")
        self.assertEqual((await self.p.config(42))["minimum"], 10)

    async def test_reward_notifications_and_revalidation(self):
        f = self.f
        await self.cog.reward.callback(self.cog, self.ctx, "chat", 1, f.selected_role)
        await self.p.configure(
            42,
            1,
            combined=False,
            announce=f.destination.id,
            message="{member} {track} {level} {xp}",
        )
        await self.cog.on_message(self.message())
        f.target.add_roles.assert_awaited_once_with(f.selected_role, reason="chat level 1")
        self.assertEqual(f.destination.send.await_args.args[0], f"{f.target.mention} chat 1 10")
        await self.cog.reward.callback(self.cog, self.ctx, "chat", 2, f.second_role)
        f.second_role.permissions = discord.Permissions(manage_roles=True)
        await self.cog.on_message(self.message(2, "more messages", 65))
        await self.cog.on_message(self.message(3, "more messages again", 130))
        with self.assertLogs("cosmic", level="WARNING"):
            await self.cog.on_message(self.message(4, "different", 195))
        f.target.add_roles.assert_awaited_once()
        self.assertEqual((await self.row())["chat_level"], 2)

    async def test_rewards_block_staff_managed_higher_and_command_roles(self):
        r = self.f.selected_role
        r.position = 22
        with self.assertRaises(commands.CheckFailure):
            await reward_allowed(self.db, r)
        r.position = 2
        r.managed = True
        with self.assertRaises(commands.CheckFailure):
            await reward_allowed(self.db, r)
        r.managed = False
        await self.bot.permissions.save(42, "ban", Rule("roles", (r.id,)), 1)
        with self.assertRaises(commands.CheckFailure):
            await reward_allowed(self.db, r)
        await self.db.execute(
            "INSERT INTO ticket_categories VALUES(42,'Test',?,2,'hello',1)", self.f.second_role.id
        )
        with self.assertRaises(commands.CheckFailure):
            await reward_allowed(self.db, self.f.second_role)

    async def test_atomic_period_failure_rolls_back_lifetime(self):
        await self.db.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON xp_periods BEGIN SELECT RAISE(ABORT,'fault'); END"
        )
        with self.assertRaises(sqlite3.IntegrityError):
            await self.cog.on_message(self.message())
        self.assertIsNone(await self.row())

    async def test_pagination_and_tie_order(self):
        for mid in range(7):
            await self.db.execute(
                "INSERT INTO member_progress(guild,member,chat) VALUES(42,?,10)", mid + 1
            )
        rows = await self.p.rankings(42, "chat", "all-time", self.now, self.cfg)
        pages = board_pages(self.g, rows, "chat", "all-time", self.cfg | {"page_size": 3}, self.now)
        self.assertEqual(len(pages), 3)
        self.assertIn("**7.** Member 7", pages[-1].description)
