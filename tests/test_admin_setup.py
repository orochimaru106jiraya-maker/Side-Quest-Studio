from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands

from cogs.command_permissions import (
    RolePickerView,
    RoleSetName,
    SettingsView,
    effective_access,
    staff_capability,
)
from core.permissions import Rule, native_permissions
from tests.execution.harness import ExecutionCase


class StaffPermissions(ExecutionCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.f = f = await self.fixture("admin setup")
        self.cog = self.bot.get_cog("Command Permissions")
        self.entry = self.bot.get_command("admin setup")
        self.module = self.bot.extensions["cogs.command_permissions"]
        self.editor = self.module.CommandEditor(
            self.cog, f.author.id, source="slash", entry=self.entry, staff=True
        )
        self.event = NS(
            guild=f.guild,
            guild_id=f.guild.id,
            user=f.author,
            channel=f.channel,
            response=NS(send_message=AsyncMock(), defer=AsyncMock(), is_done=lambda: True),
            followup=NS(send=AsyncMock()),
            edit_original_response=AsyncMock(),
        )
        self.approval = self.enterContext(
            patch.object(self.module, "confirmation", return_value=self.event)
        )

    async def test_both_entry_points_and_alias_search(self):
        f = self.f
        await self.bot.db.put(f.guild.id, "general", "prefix", "?")
        await self.bot.on_message(f.message(self.bot, ".admin setup"))
        self.assert_completed("admin setup")
        self.assertTrue(self.send.await_args.kwargs["view"].editor.staff)
        self.events.reset_mock()
        interaction = await self.slash_command(f, "admin setup")
        self.assert_completed("admin setup")
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])
        editor = interaction.followup.send.await_args.kwargs["view"]
        self.assertTrue(editor.staff)
        editor.query = "timeout"
        editor.update_options()
        self.assertIn("mute", [item.value for item in editor.picker.options])
        for cmd in self.bot.walk_commands():
            if native_permissions(cmd):
                self.assertTrue(staff_capability(cmd), cmd.qualified_name)
        category = next(i for i in editor.children if isinstance(i, self.module.CategoryPicker))
        self.assertLessEqual(len(category.options), 25)
        for label in [
            "Moderation",
            "Tickets",
            "Security",
            "Voice Management",
            "Configuration",
            "AutoMod",
        ]:
            self.assertIn(label, [i.label for i in category.options])

    async def test_confirmed_edits_share_commandrole_and_preserve_location(self):
        f = self.f
        cmd = self.bot.get_command("ban")
        await self.bot.permissions.save(
            f.guild.id, "ban", Rule(denied_channels=(f.channel.id,)), f.author.id
        )
        picker = RolePickerView(self.cog, f.author.id, cmd, "set", self.editor).children[0]
        picker._values = [f.selected_role, f.second_role]
        await picker.callback(self.event)
        self.approval.assert_awaited_once()

        async def rule():
            return (await self.bot.permissions.rules(f.guild.id)).get("ban")

        self.assertEqual((await rule()).roles, (f.selected_role.id, f.second_role.id))
        await self.editor.apply_change(self.event, cmd, "remove", [f.selected_role])
        self.assertEqual((await rule()).roles, (f.second_role.id,))
        await self.editor.apply_change(self.event, cmd, "add", [f.selected_role])
        self.assertEqual((await rule()).denied_channels, (f.channel.id,))
        f.target.roles = [f.selected_role]
        with self.assertRaisesRegex(commands.CheckFailure, "channel"):
            await self.bot.permissions.check(f.guild, f.target, f.channel, cmd)
        await self.editor.apply_change(self.event, cmd, "reset")
        self.assertIsNone(await rule())

    async def test_permission_preview_enforces_native_policy_interfaces_and_ticket_staff(self):
        f = self.f
        cmd = self.bot.get_command("ban")
        f.target.roles = [f.selected_role]
        f.target.guild_permissions = discord.Permissions(view_channel=True)
        await self.bot.permissions.save(
            f.guild.id,
            "ban",
            Rule("roles", (f.selected_role.id,), slash_enabled=False),
            f.author.id,
        )

        async def check():
            return await effective_access(self.bot, f.guild, f.target, f.channel, cmd)

        self.assertIn("Ban Members", await check())
        f.target.guild_permissions.ban_members = True
        self.assertIn("Prefix · Command policy passed", await check())
        self.assertIn("Slash · Blocked", await check())
        f.target.ban.assert_not_awaited()
        await self.bot.db.execute(
            "INSERT INTO tickets(guild,channel,creator,staff,category,status) VALUES(?,?,?,?,'support','open')",
            f.guild.id,
            f.channel.id,
            f.author.id,
            f.selected_role.id,
        )
        cmd = self.bot.get_command("ticket claim")
        f.target.roles = []
        self.assertIn("Blocked in this channel", await check())
        f.target.roles = [f.selected_role]
        self.assertIn("check · Passed", await check())

    async def test_reusable_set_and_real_everyone(self):
        f = self.f
        f.selected_role.name = "Everyone"
        cmd = self.bot.get_command("warn")
        await self.bot.db.put(f.guild.id, "access_role_sets", "staff", [f.selected_role.id])
        modal = RoleSetName(SettingsView(self.editor, cmd), "apply_set")
        modal.name._value = "staff"
        await modal.on_submit(self.event)
        self.assertEqual(
            (await self.bot.permissions.rules(f.guild.id))["warn"].roles, (f.selected_role.id,)
        )
        with self.assertRaisesRegex(commands.CheckFailure, "everyone"):
            await self.editor.apply_change(self.event, cmd, "add", [f.guild.default_role])

    async def test_stale_authority_and_denied_entry_do_not_grant(self):
        f = self.f
        f.guild.owner_id = 7

        async def revoke(*args):
            f.author.guild_permissions = discord.Permissions.none()
            return self.event

        self.approval.side_effect = revoke
        with self.assertRaises(commands.CheckFailure):
            await self.editor.apply_change(
                self.event, self.bot.get_command("kick"), "set", [f.selected_role]
            )
        self.assertEqual(await self.bot.permissions.rules(f.guild.id), {})
        f.author.guild_permissions = discord.Permissions.all()
        await self.bot.permissions.save(f.guild.id, "role setup", Rule(enabled=False), 7)
        with self.assertRaisesRegex(commands.CheckFailure, "disabled"):
            await self.editor.guard(self.event)
        f.guild.owner_id = f.author.id
        await self.bot.permissions.save(f.guild.id, "admin", Rule(enabled=False), 7)
        await self.editor.guard(self.event)

    async def test_no_delegation_of_security_authority_or_higher_role(self):
        f = self.f
        f.guild.owner_id = f.target.id
        with self.assertRaisesRegex(commands.CheckFailure, "server owner"):
            await self.editor.apply_change(
                self.event, self.bot.get_command("antinuke enable"), "set", [f.selected_role]
            )
        f.selected_role.position = 20
        with self.assertRaisesRegex(commands.CheckFailure, "below"):
            await self.editor.apply_change(
                self.event, self.bot.get_command("ban"), "set", [f.selected_role]
            )
