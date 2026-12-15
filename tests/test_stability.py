import tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import discord

from cogs.administration import Administration, Dashboard
from cogs.management import Management
from cogs.notifications import Notifications
from cogs.tickets import Tickets
from cogs.utilities import Utility
from core.permissions import PermissionManager, Rule
from core.storage import Store
from core.ui import card
from tests.execution.harness import GuildFixture


class Stability(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.f = f = GuildFixture(42)
        self.db = await Store(Path(tmp) / "jobs.db").open()
        self.addAsyncCleanup(self.db.close)
        self.bot = NS(db=self.db, guilds=[f.guild])
        self.denied = discord.Forbidden(NS(status=403, reason="Denied"), "permission")
        self.gone = discord.NotFound(NS(status=404, reason="Gone"), "gone")

    async def test_ticket_cache_miss_requires_confirmed_deletion(self):
        tickets = Tickets(self.bot)
        await self.db.execute(
            "INSERT INTO tickets(guild,channel,creator,staff,category,status) VALUES(42,20,3,4,'help','open')"
        )
        self.f.guild.fetch_channel.side_effect = [self.denied, self.f.channel, self.gone]
        for expected in ("open", "open", "deleted"):
            await tickets.on_ready()
            row = await self.db.one("SELECT status FROM tickets")
            self.assertEqual(row["status"], expected)

    async def test_expiry_fetches_missing_member_and_preserves_failed_grants(self):
        f = self.f
        key = f"{f.target.id}/{f.selected_role.id}"
        await self.db.put(42, "temp_roles", key, 0)
        f.guild.get_member.side_effect = lambda _: None
        f.guild.fetch_member.side_effect = [self.denied, f.target]
        management = Management(self.bot)
        await management.expiry()
        self.assertEqual(await self.db.get(42, "temp_roles", key), 0)
        await management.expiry()
        f.target.remove_roles.assert_awaited_once()
        self.assertIsNone(await self.db.get(42, "temp_roles", key))

    async def test_grant_renewal_during_fetch_preserved(self):
        f = self.f
        key = f"{f.target.id}/{f.selected_role.id}"
        await self.db.put(42, "temp_roles", key, 0)
        f.guild.get_member.side_effect = lambda _: None

        async def renewed(mid):
            await self.db.put(42, "temp_roles", key, 4000000000)
            return f.target

        f.guild.fetch_member.side_effect = renewed
        await Management(self.bot).expiry()
        f.target.remove_roles.assert_not_awaited()
        self.assertEqual(await self.db.get(42, "temp_roles", key), 4000000000)

    async def test_timer_invalid_jobs_and_missing_channel(self):
        await self.db.execute("INSERT INTO settings VALUES(42,'timers','bad','invalid')")
        await self.db.put_many(
            42, "timers", {"missing": {}, "good": dict(channel=77, user=3, text="remember", due=0)}
        )
        self.f.guild.fetch_channel.side_effect = [self.denied, self.f.destination]
        utility = Utility(self.bot)
        await utility.timers()
        self.assertIsNotNone(await self.db.get(42, "timers", "good"))
        await utility.timers()
        self.f.destination.send.assert_awaited_once()
        self.assertIsNone(await self.db.get(42, "timers", "good"))

    async def test_broken_subscription_does_not_stop_polling(self):
        await self.db.put_many(
            42, "notifications", {"bad": {}, "twitch/ok": {"channel": self.f.channel.id}}
        )
        job = Notifications(self.bot)
        job.recent = AsyncMock(return_value=[])
        with patch.dict("os.environ", TWITCH_CLIENT_ID="test", TWITCH_CLIENT_SECRET="fixture"):
            await job.poll()
        job.recent.assert_awaited_once_with("twitch", "ok")

    async def test_announcement_failure_preserves_audit(self):
        self.bot.dispatch = lambda *args: None
        await self.db.put(
            42, "automation", "join", {"channel": self.f.destination.id, "message": "hello"}
        )
        self.f.destination.send.side_effect = self.denied
        with self.assertLogs("cogs.administration", level="WARNING"):
            await Administration(self.bot).event(self.f.guild, "members", "join", "someone")
        self.assertEqual((await self.db.one("SELECT action FROM history"))[0], "join")

    async def test_dashboard_rechecks_changed_channel_policy(self):
        self.bot.permissions = PermissionManager(self.bot)
        f = self.f
        cog = Administration(self.bot)
        cog.config.cog = cog
        ctx = NS(command=cog.config, bot=self.bot, author=f.author, interaction=None)
        menu = Dashboard(ctx, {"Moderation": [card("Moderation")]})
        event = NS(guild=f.guild, user=f.author, channel=f.channel, response=AsyncMock())
        self.assertTrue(await menu.interaction_check(event))
        await self.bot.permissions.save(42, "config", Rule(denied_channels=(f.channel.id,)), 1)
        self.assertFalse(await menu.interaction_check(event))
        event.response.send_message.assert_awaited_once()
