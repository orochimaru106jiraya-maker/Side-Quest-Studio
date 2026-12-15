import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from cogs.voice import Voice
from core.storage import Store
from core.voice_panel import ROWS, Panel
from main import Cosmic
from tests.execution.harness import GuildFixture


class VoiceFixture(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "voice.db"
        self.db = await Store(self.path).open()
        self.addAsyncCleanup(self.db.close)
        f = self.f = GuildFixture(42)
        self.bot = NS(
            db=self.db,
            get_guild=lambda _: f.guild,
            permissions=NS(check=AsyncMock()),
            http=NS(request=AsyncMock(return_value=[{"id": "india"}])),
        )
        self.cog = Voice(self.bot)
        self.cfg = dict(
            channel=f.voice_lobby.id,
            category=f.category.id,
            name="Room for {user}",
            limit=4,
            privacy="hidden",
            waiting=f.voice_lobby.id,
            auto_delete=True,
        )
        f.voice.category = f.category
        f.guild.bitrate_limit = 96000
        f.author.voice = NS(channel=f.voice)
        f.voice.members = [f.author]

        async def edit(**fields):
            for key, value in fields.items():
                if key in {"overwrites", "name", "user_limit", "bitrate", "rtc_region"}:
                    setattr(f.voice, key, value)

        f.voice.edit.side_effect = edit
        await self.db.execute(
            "INSERT INTO voice_rooms(channel,guild,owner,lobby,configuration) VALUES(?,?,?,?,?)",
            f.voice.id,
            f.guild.id,
            f.author.id,
            f.voice_lobby.id,
            json.dumps(self.cfg),
        )
        self.interaction = NS(
            user=f.author,
            guild=f.guild,
            guild_id=f.guild.id,
            channel=f.destination,
            channel_id=f.destination.id,
            response=AsyncMock(),
            followup=AsyncMock(),
        )

    async def apply(self, action, value=None):
        return await self.cog.execute_control(self.interaction, action, value)


class Midnight(VoiceFixture):
    async def test_privacy_and_member_controls_preserve_original_overwrites(self):
        f = self.f
        f.voice.overwrites[f.selected_role] = discord.PermissionOverwrite(
            connect=True, speak=False, view_channel=True
        )
        await self.apply("Lock")
        await self.apply("Hide")
        self.assertFalse(f.voice.overwrites[f.selected_role].connect)
        self.assertFalse(f.voice.overwrites[f.selected_role].view_channel)
        self.assertTrue(f.voice.overwrites[f.author].connect)
        await self.apply("Invite", f.target)
        self.assertTrue(f.voice.overwrites[f.target].connect)
        f.target.guild_permissions = discord.Permissions.none()
        await self.apply("Ban", f.target)
        self.assertFalse(f.voice.overwrites[f.target].connect)
        f.guild.ban.assert_not_awaited()
        await self.apply("Permit", f.target)
        await self.apply("Unhide")
        self.assertTrue(f.voice.overwrites[f.selected_role].view_channel)
        self.assertFalse(f.voice.overwrites[f.selected_role].connect)
        await self.apply("Unlock")
        self.assertTrue(f.voice.overwrites[f.selected_role].connect)
        self.assertFalse(f.voice.overwrites[f.selected_role].speak)
        self.assertNotIn(f.target, f.voice.overwrites)

    async def test_room_settings_template_region_and_chat(self):
        room = self.f.voice
        await self.apply("Rename", "Studio")
        await self.apply("Limit", "9")
        await self.apply("Save template")
        await self.apply("Rename", "New")
        await self.apply("Limit", "0")
        await self.apply("Apply template")
        self.assertEqual((room.name, room.user_limit), ("Studio", 9))
        await self.apply("Bitrate", "96")
        with self.assertRaisesRegex(commands.CheckFailure, "8–96"):
            await self.apply("Bitrate", "97")
        await self.apply("Region", "india")
        self.assertEqual((room.bitrate, room.rtc_region), (96000, "india"))
        await self.apply("Region", "auto")
        self.assertIsNone(room.rtc_region)
        await self.apply("Close chat")
        self.assertFalse(room.overwrites[self.f.guild.default_role].send_messages)
        await self.apply("Open chat")
        self.assertNotIn(self.f.guild.default_role, room.overwrites)

    async def test_waiting_claim_transfer_and_stale_controls(self):
        f = self.f
        await self.apply("Waiting on")
        f.target.voice = NS(channel=f.voice_lobby)
        await self.apply("Admit", f.target)
        f.target.move_to.assert_awaited_once()
        await self.apply("Waiting off")
        f.target.voice = NS(channel=f.voice)
        await self.apply("Transfer", f.target)
        self.assertEqual((await self.cog.room(f.guild, f.voice))["owner"], f.target.id)
        with self.assertRaisesRegex(commands.CheckFailure, "still in the room"):
            await self.apply("Claim")
        f.target.voice = None
        await self.apply("Claim")
        with self.assertRaisesRegex(commands.CheckFailure, "room changed"):
            await self.cog.execute_control(self.interaction, "Lock", expected_room=1)
        f.guild.me.guild_permissions = discord.Permissions.none()
        with self.assertRaisesRegex(commands.CheckFailure, "Manage Channels"):
            await self.apply("Lock")

    async def test_multiple_configurations_and_duplicate_events(self):
        f = self.f
        await self.db.execute("DELETE FROM voice_rooms")
        second = f.make_channel(discord.VoiceChannel, 20)
        another_room = f.make_channel(discord.VoiceChannel, 21)
        f.guild.get_channel.side_effect = {
            f.voice_lobby.id: f.voice_lobby,
            second.id: second,
            f.voice.id: f.voice,
            another_room.id: another_room,
            f.category.id: f.category,
        }.get
        f.guild.create_voice_channel.side_effect = [f.voice, another_room]
        await self.db.put(f.guild.id, "voice_lobbies", f.voice_lobby.id, self.cfg)
        await self.db.put(
            f.guild.id,
            "voice_lobbies",
            second.id,
            self.cfg | {"channel": second.id, "privacy": "normal", "auto_delete": False},
        )
        f.author.voice = NS(channel=f.voice_lobby)
        f.target.voice = NS(channel=second)
        await asyncio.gather(
            self.cog.on_voice_state_update(f.author, NS(channel=None), f.author.voice),
            self.cog.on_voice_state_update(f.author, NS(channel=None), f.author.voice),
            self.cog.on_voice_state_update(f.target, NS(channel=None), f.target.voice),
        )
        self.assertEqual(f.guild.create_voice_channel.await_count, 2)
        fields = f.guild.create_voice_channel.await_args_list[0].kwargs
        self.assertEqual(fields["user_limit"], 4)
        self.assertFalse(fields["overwrites"][f.guild.default_role].view_channel)
        self.assertEqual((await self.cog.room(f.guild, another_room))["owner"], f.target.id)
        f.target.move_to.assert_awaited_once()
        f.voice.members, another_room.members = [], []
        await Voice(self.bot).sweep()
        f.voice.delete.assert_awaited_once()
        another_room.delete.assert_not_awaited()
        second.delete.assert_not_awaited()
        await self.cog.on_guild_channel_delete(second)
        await self.cog.on_voice_state_update(f.target, NS(channel=None), f.target.voice)
        self.assertEqual(f.guild.create_voice_channel.await_count, 2)
        await self.db.put(
            f.guild.id, "voice_lobbies", second.id, {"channel": second.id, "category": 999}
        )
        await self.cog.on_voice_state_update(f.target, NS(channel=None), f.target.voice)
        self.assertEqual(f.guild.create_voice_channel.await_count, 2)

    async def test_persistent_button_callbacks_after_restart(self):
        f = self.f
        await self.db.put(
            f.guild.id,
            "voice_panel_messages",
            f.voice_lobby.id,
            {"channel": f.destination.id, "message": 17},
        )
        async with Cosmic(self.path) as bot:
            await bot.load_project()
            self.assertTrue(bot.intents.guild_scheduled_events)
            panel = next(
                view
                for view in bot.persistent_views
                if any(child.custom_id == "voice:midnight:lock" for child in view.children)
            )
            self.assertTrue(panel.is_persistent())
            self.assertEqual(
                {child.label for child in panel.children}, {label for row in ROWS for label in row}
            )
            self.interaction.message = NS(id=17)
            self.interaction.response = NS(
                defer=AsyncMock(), is_done=lambda: False, send_message=AsyncMock()
            )
            button = next(child for child in panel.children if child.label == "Lock")
            await button.callback(self.interaction)
            self.interaction.followup.send.assert_awaited_once_with(
                "Lock completed.", ephemeral=True
            )
            self.assertFalse(f.voice.overwrites[f.guild.default_role].connect)
        view = Panel(self.cog, user=f.target.id)
        button = next(child for child in view.children if child.label == "Hide")
        await button.callback(self.interaction)
        self.assertIn("Open your own", self.interaction.response.send_message.await_args.args[0])

    async def test_setup_saves_defaults_and_disables_only_the_selected_lobby(self):
        f = self.f
        ctx = NS(guild=f.guild, author=f.author, interaction=None, send=AsyncMock())
        await self.cog.setup.callback(
            self.cog,
            ctx,
            f.voice_lobby,
            f.category,
            name="{user} • Studio",
            limit=12,
            panel_channel=f.destination,
            auto_delete=False,
            privacy="hidden",
            staff_role=f.selected_role,
            allow_claim=False,
        )
        cfg = await self.db.get(f.guild.id, "voice_lobbies", f.voice_lobby.id)
        self.assertEqual(
            (cfg["limit"], cfg["panel"], cfg["staff"]), (12, f.destination.id, [f.selected_role.id])
        )
        self.assertEqual(
            (cfg["auto_delete"], cfg["privacy"], cfg["claim"]), (False, "hidden", False)
        )
        await self.db.put(f.guild.id, "voice_lobbies", 90, {"category": f.category.id})
        await self.cog.setup.callback(self.cog, ctx, f.voice_lobby, f.category, enabled=False)
        self.assertIsNone(await self.db.get(f.guild.id, "voice_lobbies", f.voice_lobby.id))
        self.assertIsNotNone(await self.db.get(f.guild.id, "voice_lobbies", 90))
