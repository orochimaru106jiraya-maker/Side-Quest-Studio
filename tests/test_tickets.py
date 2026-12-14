import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import discord
from discord.ext import commands

from cogs.tickets import Controls, Tickets
from core.storage import Store


class TicketsTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_close_and_permission(self):
        with tempfile.TemporaryDirectory() as folder:
            db = await Store(Path(folder) / "x.db").open()
            self.addAsyncCleanup(db.close)
            cog = Tickets(NS(db=db, dispatch=MagicMock()))
            guild = MagicMock(id=5)
            role = MagicMock(id=12)
            role.is_default.return_value = False
            guild.get_role.return_value = role
            guild.get_channel.return_value = MagicMock(spec=discord.CategoryChannel)
            author = MagicMock(id=3, roles=[])
            author.guild_permissions.administrator = False
            author.send = AsyncMock()
            channel = AsyncMock(id=25)
            channel.overwrites = {}
            channel.guild = guild
            guild.fetch_channel = AsyncMock(return_value=channel)
            channel.overwrites_for = MagicMock(return_value=discord.PermissionOverwrite())
            guild.create_text_channel = AsyncMock(return_value=channel)
            guild.get_member.return_value = author
            i = NS(
                user=author,
                guild=guild,
                guild_id=5,
                message=NS(id=7),
                response=AsyncMock(),
                followup=AsyncMock(),
            )
            await db.execute("INSERT INTO ticket_categories VALUES(5,'Help',12,4,'Welcome',1)")
            await db.execute(
                """INSERT INTO ticket_panels VALUES(7,5,'[{"name":"Help","label":"Help"}]','buttons')"""
            )
            await cog.open(i, "Help")
            perms = guild.create_text_channel.await_args.kwargs["overwrites"]
            self.assertFalse(perms[guild.default_role].view_channel)
            self.assertTrue(perms[author].view_channel)
            with self.assertRaises(commands.CheckFailure):
                await cog.open(i, "Help")
            with self.assertRaises(commands.CheckFailure):
                await cog.act(guild, channel, author, "claim")
            await cog.act(guild, channel, author, "close", "Resolved")
            row = await cog.find(5, 25)
            self.assertEqual((row["status"], row["reason"]), ("closed", "Resolved"))
            self.assertTrue(Controls(cog).is_persistent())

    async def test_close_and_reopen_preserve_participant_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            db = await Store(Path(folder) / "x.db").open()
            self.addAsyncCleanup(db.close)
            cog = Tickets(NS(db=db, dispatch=MagicMock()))
            moderator = MagicMock(spec=discord.Member, id=100, roles=[])
            moderator.guild_permissions = discord.Permissions(administrator=True)
            opener = MagicMock(spec=discord.Member, id=3, roles=[])
            opener.guild_permissions = discord.Permissions.none()
            participant = MagicMock(spec=discord.Member, id=4, roles=[])
            participant.guild_permissions = discord.Permissions.none()
            moderator_overwrite = discord.PermissionOverwrite(send_messages=True)
            overwrites = {
                opener: discord.PermissionOverwrite(send_messages=True),
                participant: discord.PermissionOverwrite(
                    view_channel=True, send_messages_in_threads=True
                ),
                moderator: moderator_overwrite,
            }
            guild = NS(id=5, name="Guild", me=moderator, get_member=lambda _: opener)
            channel = NS(id=25, guild=guild, overwrites=overwrites)
            channel.overwrites_for = overwrites.get

            async def edit(*, overwrites, reason):
                channel.overwrites = overwrites

            channel.edit = AsyncMock(side_effect=edit)
            guild.fetch_channel = AsyncMock(return_value=channel)
            await db.execute(
                "INSERT INTO tickets(guild,channel,creator,staff,category,status) "
                "VALUES(5,25,3,12,'Help','open')"
            )
            await cog.act(guild, channel, moderator, "lock")
            self.assertFalse(channel.overwrites[participant].send_messages_in_threads)
            self.assertFalse(channel.overwrites[opener].create_public_threads)
            self.assertTrue(channel.overwrites[moderator].send_messages)
            with self.assertRaisesRegex(commands.CheckFailure, "Open the ticket"):
                await cog.act(guild, channel, moderator, "add", "4")
            await cog.act(guild, channel, moderator, "close")
            await Tickets(cog.bot).act(guild, channel, moderator, "reopen")
            self.assertTrue(channel.overwrites[participant].send_messages_in_threads)
            self.assertIsNone(channel.overwrites[participant].send_messages)
            self.assertTrue(channel.overwrites[participant].view_channel)
            self.assertTrue(channel.overwrites[opener].send_messages)
