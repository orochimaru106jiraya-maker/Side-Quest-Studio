import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.ext import commands

from main import Cosmic


class ConfigurationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.bot = await self.enterAsyncContext(Cosmic(Path(folder) / "test.db"))
        await self.bot.load_project()
        self.bot._connection.user = NS(id=50)
        self.guild = MagicMock(id=5, owner_id=1)
        self.guild.me = NS(
            id=50, top_role=20, guild_permissions=discord.Permissions(manage_roles=True)
        )
        self.user = MagicMock(id=1, roles=[], guild_permissions=discord.Permissions.all())
        self.channel = MagicMock(id=75, mention="<#75>")
        self.channel.permissions_for.return_value = discord.Permissions.none()
        self.role = MagicMock(
            guild=self.guild,
            id=15,
            managed=False,
            mention="<@&15>",
            permissions=discord.Permissions.none(),
        )
        self.role.is_default.return_value = False
        self.role.__lt__.side_effect = lambda position: position > 3
        self.role.edit = AsyncMock()
        self.guild.fetch_role = AsyncMock(return_value=self.role)
        self.guild.get_role.side_effect = {self.role.id: self.role}.get

    async def invoke(self, text):
        message = MagicMock(content=text, guild=self.guild, author=self.user, channel=self.channel)
        ctx = await self.bot.get_context(message)
        await self.bot.invoke(ctx)
        self.assertFalse(ctx.command_failed)

    async def test_role_add_and_role_configuration(self):
        member = MagicMock(spec=discord.Member, id=2, guild=self.guild, top_role=1, mention="<@2>")
        member.add_roles = AsyncMock()
        with (
            patch.object(commands.MemberConverter, "convert", AsyncMock(return_value=member)),
            patch.object(commands.RoleConverter, "convert", AsyncMock(return_value=self.role)),
            patch.object(commands.Context, "send", new_callable=AsyncMock) as send,
        ):
            await self.invoke("!role add @member @role")
            member.add_roles.assert_awaited_once()
            self.assertIn("Assigned", send.await_args.args[0])
            await self.invoke("!role config @role")
            self.assertIn("Moderation and management", send.await_args.kwargs["embed"].description)
            await self.invoke('!role permission @role "Send Messages" true')
            self.assertTrue(self.role.edit.await_args.kwargs["permissions"].send_messages)
            with patch("cogs.management.confirmed", new_callable=AsyncMock) as confirm:
                await self.invoke("!role preset @role moderator")
            perms = self.role.edit.await_args.kwargs["permissions"]
            self.assertTrue(perms.moderate_members)
            self.assertFalse(perms.administrator)
            confirm.assert_awaited_once()

    async def test_config_menu_command_roles_and_logs(self):
        with (
            patch.object(commands.RoleConverter, "convert", AsyncMock(return_value=self.role)),
            patch.object(
                commands.TextChannelConverter, "convert", AsyncMock(return_value=self.channel)
            ),
            patch.object(commands.Context, "send", new_callable=AsyncMock) as send,
        ):
            await self.invoke(".config")
            view = send.await_args.kwargs["view"]
            self.assertIn(
                "activityrole set", "".join(p.description for p in view.sections["Auto Roles"])
            )
            await self.invoke('!commandrole "ticket delete" @role')
            await self.invoke("!logchannel tickets #log")
        self.assertEqual(await self.bot.db.get(5, "logs", "tickets"), 75)
        self.assertEqual((await self.bot.permissions.rules(5))["ticket delete"].roles, (15,))
        cmd = self.bot.get_command("ticket delete")
        self.user.id = 2
        self.user.top_role = 10
        ctx = NS(guild=self.guild, author=self.user, channel=self.channel, command=cmd)
        with self.assertRaises(commands.CheckFailure):
            await self.bot.access(ctx)
        self.user.roles = [self.role]
        self.assertTrue(await self.bot.access(ctx))

    async def test_activity_role_add_and_remove(self):
        self.user.id = 2
        self.user.top_role = 10
        self.user.bot = False
        self.user.guild = self.guild
        self.guild.get_role.return_value = self.role
        self.user.status = discord.Status.online
        self.user.activities = [discord.Game("Minecraft")]
        self.user.add_roles = AsyncMock()
        self.user.remove_roles = AsyncMock()
        with (
            patch.object(commands.RoleConverter, "convert", AsyncMock(return_value=self.role)),
            patch.object(commands.Context, "send", new_callable=AsyncMock),
        ):
            await self.invoke("!activityrole set @role playing minecraft")
        cog = self.bot.get_cog("Auto Roles")
        await cog.on_presence_update(None, self.user)
        self.user.add_roles.assert_awaited_once()
        self.assertEqual(await self.bot.db.get(5, "activity_role_members", 2), [15])
        self.user.roles = [self.role]
        self.user.activities = [discord.Game("Other")]
        await cog.on_presence_update(None, self.user)
        self.user.remove_roles.assert_awaited_once()
        await cog.on_presence_update(None, self.user)
        self.user.remove_roles.assert_awaited_once()
