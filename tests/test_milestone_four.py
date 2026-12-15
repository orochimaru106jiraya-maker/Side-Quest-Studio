import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.ext import commands

from cogs.assignment import Assignment
from cogs.giveaways import GiveawayEntry, Giveaways, timestamp
from cogs.greetings import Greetings
from cogs.notifications import Notifications
from cogs.voice import Voice
from core.storage import Store
from tests.execution.harness import GuildFixture


class MilestoneFour(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.db = await Store(self.path).open()
        self.addAsyncCleanup(self.db.close)

    async def test_voice_creation_transfer_privacy_and_cleanup(self):
        fixture = GuildFixture(42)
        guild, room, lobby = fixture.guild, fixture.voice, fixture.voice_lobby
        user, successor = fixture.author, fixture.target
        await self.db.put(
            guild.id,
            "voice",
            "lobby",
            {
                "channel": lobby.id,
                "category": fixture.category.id,
            },
        )
        guild.create_voice_channel.return_value = room
        user.voice = NS(channel=lobby)
        cog = Voice(NS(db=self.db, get_guild=lambda _: guild, permissions=NS(check=AsyncMock())))
        await cog.on_voice_state_update(user, NS(channel=None), user.voice)
        user.move_to.assert_awaited_once()
        self.assertEqual((await cog.room(guild, room))["owner"], user.id)
        user.voice = successor.voice = NS(channel=room)
        ctx = NS(guild=guild, author=user, interaction=None, send=AsyncMock())

        async def edit(**fields):
            if "overwrites" in fields:
                room.overwrites = fields["overwrites"]

        room.edit.side_effect = edit
        room.overwrites = {guild.default_role: discord.PermissionOverwrite(connect=True)}
        await cog.edit.callback(cog, ctx, limit=4, private=True)
        self.assertFalse(room.overwrites[guild.default_role].connect)
        self.assertTrue(room.overwrites[user].connect)
        self.assertEqual(room.edit.await_args.kwargs["user_limit"], 4)
        await cog.transfer.callback(cog, ctx, successor)
        self.assertFalse(room.overwrites[user].connect)
        self.assertTrue(room.overwrites[successor].connect)
        ctx.author = user
        with self.assertRaisesRegex(commands.CheckFailure, "room owner"):
            await cog.edit.callback(cog, ctx, limit=8)
        ctx.author = successor
        await cog.edit.callback(cog, ctx, private=False)
        self.assertTrue(room.overwrites[guild.default_role].connect)
        self.assertNotIn(successor, room.overwrites)
        self.assertEqual((await cog.room(guild, room))["owner"], successor.id)
        room.members = [successor]
        await cog.sweep()
        room.delete.assert_not_awaited()
        room.members = []
        await Voice(cog.bot).sweep()
        room.delete.assert_awaited_once()
        self.assertIsNone(await cog.room(guild, room))

    async def test_giveaway_component_and_scheduled_draw_survive_restart(self):
        fixture = GuildFixture(42)
        guild, channel = fixture.guild, fixture.destination
        message = channel.send.return_value
        bot = NS(db=self.db, get_guild=lambda _: guild, permissions=NS(check=AsyncMock()))
        cog = Giveaways(bot)
        view = GiveawayEntry(cog)
        self.assertTrue(view.is_persistent())
        await self.db.execute(
            "INSERT INTO giveaways(message,guild,channel,host,prize,ends,winner_count) "
            "VALUES(?,?,?,?,?,?,?)",
            message.id,
            guild.id,
            channel.id,
            fixture.author.id,
            "Game art",
            timestamp() + 60,
            1,
        )
        interaction = NS(
            guild=guild,
            user=fixture.author,
            channel=channel,
            channel_id=channel.id,
            message=message,
            response=AsyncMock(),
            followup=AsyncMock(),
        )
        await view.children[0].callback(interaction)
        interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
        interaction.followup.send.assert_awaited_once_with("Entry saved.", ephemeral=True)
        self.assertFalse(await cog.enter(interaction))
        interaction.user = fixture.target
        self.assertTrue(await cog.enter(interaction))
        interaction.channel_id += 1
        with self.assertRaisesRegex(commands.CheckFailure, "announcement"):
            await cog.enter(interaction)
        interaction.channel_id = channel.id
        await self.db.execute("UPDATE giveaways SET ends=1 WHERE message=?", message.id)

        reopened = await Store(self.path).open()
        self.addAsyncCleanup(reopened.close)
        bot.db = reopened
        cog = Giveaways(bot)
        refused = discord.Forbidden(NS(status=403, reason="Forbidden"), "Missing permissions")
        message.edit.side_effect = [refused, None, None]
        with self.assertLogs("cosmic", level="WARNING"):
            await cog.finish_due()
        row = await cog.find(guild.id, message.id)
        first = json.loads(row["draws"])[0][0]
        self.assertIsNotNone(row["publish_after"])
        with self.assertRaisesRegex(commands.CheckFailure, "ended"):
            await cog.enter(interaction)
        await self.db.execute("UPDATE giveaways SET publish_after=1 WHERE message=?", message.id)
        await cog.finish_due()
        self.assertEqual(json.loads((await cog.find(guild.id, message.id))["draws"]), [[first]])
        await cog.draw(guild.id, message.id, reroll=True)
        draws = json.loads((await cog.find(guild.id, message.id))["draws"])
        self.assertEqual({draws[0][0], draws[1][0]}, {fixture.author.id, fixture.target.id})
        with self.assertRaisesRegex(commands.CheckFailure, "No entrants"):
            await cog.draw(guild.id, message.id, reroll=True)

    async def test_youtube_burst_and_subscription_changes(self):
        cog = Notifications(NS(db=self.db))
        channel = NS(send=AsyncMock())
        key, cfg = "youtube/test", {"title": "Upload", "color": 8, "channel": 8}
        await self.db.put(5, "notifications", key, cfg)
        url = "https://www.youtube.com/watch?v="
        await cog.deliver(5, key, cfg, channel, "youtube", [("old", "Old", url + "old")])
        channel.send.assert_not_awaited()
        items = [(id_, id_, url + id_) for id_ in ("third", "second", "old")]
        await cog.deliver(5, key, cfg, channel, "youtube", items)
        self.assertEqual(
            [c.kwargs["embed"].url for c in channel.send.await_args_list],
            [url + "second", url + "third"],
        )
        await self.db.drop(5, "notifications", key)
        await cog.deliver(5, key, cfg, channel, "youtube", [("new", "New", url + "new")])
        self.assertEqual(channel.send.await_count, 2)

    async def test_additional_greetings_use_channel_templates_without_duplicates(self):
        fixture = GuildFixture(42)
        member = fixture.target
        await self.db.put_many(
            member.guild.id,
            "welcome",
            {
                "enabled": True,
                "channel": fixture.channel.id,
                "message": "Welcome",
                "embed": False,
            },
        )
        await self.db.put(
            member.guild.id,
            "welcome_destinations",
            fixture.destination.id,
            {"message": "Welcome to {server}"},
        )
        await self.db.put(member.guild.id, "welcome_destinations", fixture.channel.id, {})
        await Greetings(NS(db=self.db)).send_greeting(member, "welcome")
        fixture.channel.send.assert_awaited_once_with(content="Welcome")
        fixture.destination.send.assert_awaited_once_with(content="Welcome to Test guild")

    async def test_presence_refresh_preserves_manually_granted_roles(self):
        fixture = GuildFixture(42)
        member, configured = fixture.target, fixture.selected_role
        member.status = discord.Status.online
        member.activities = [discord.CustomActivity(name="Studio")]
        await self.db.put_many(
            member.guild.id,
            "vanity",
            {
                "enabled": True,
                "role": configured.id,
                "phrase": "Studio",
            },
        )
        cog = Assignment(NS(db=self.db, dispatch=MagicMock()))
        member.roles = [configured]
        await cog.sync_activity_roles(member)
        member.activities = []
        await cog.sync_activity_roles(member)
        member.remove_roles.assert_not_awaited()
        member.roles = []
        member.activities = [discord.CustomActivity(name="Studio")]
        await cog.sync_activity_roles(member)
        member.add_roles.assert_awaited_once()
        member.roles = [configured]
        member.activities = []
        await cog.sync_activity_roles(member)
        member.remove_roles.assert_awaited_once()

    async def test_shutdown_drains_dispatched_database_write(self):
        import asyncio

        from main import Cosmic

        path = self.path.parent / "worker.db"
        async with Cosmic(path) as bot:
            await bot.load_project()
            entered = asyncio.Event()

            async def write(interaction):
                entered.set()
                await asyncio.sleep(0.01)
                await bot.db.put(42, "general", "prefix", "?")

            bot.tree._invoke = write
            bot.tree._from_interaction(NS())
            await entered.wait()
        async with Cosmic(path) as bot:
            await bot.load_project()
            self.assertEqual(await bot.db.get(42, "general", "prefix"), "?")

    async def test_keyword_reactions_deduplicate_overlapping_rules(self):
        from cogs.media import Media

        fixture = GuildFixture(42)
        channel, member = fixture.channel, fixture.target
        for keyword in ("studio", "test"):
            await self.db.put(
                42,
                "react",
                f"{channel.id}/{keyword}",
                {
                    "emojis": ["👍"],
                    "enabled": True,
                },
            )
        message = NS(
            guild=fixture.guild,
            author=member,
            channel=channel,
            content="studio test",
            add_reaction=AsyncMock(),
        )
        await Media(NS(db=self.db)).on_message(message)
        message.add_reaction.assert_awaited_once_with("👍")
