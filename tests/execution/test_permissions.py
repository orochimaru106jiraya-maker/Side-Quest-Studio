import discord
from discord.ext import commands

from core.permissions import Rule
from tests.execution.harness import ExecutionCase


class PermissionExecution(ExecutionCase):
    async def test_every_slash_command_obeys_guild_role_restrictions(self):
        for name in self.inventory():
            with self.subTest(command=name):
                fixture = await self.fixture(name)
                fixture.author.id += 50
                await self.bot.permissions.save(fixture.guild.id, name, Rule("roles", (42,)), 1)
                interaction = await self.slash_command(fixture, name)
                ctx, error = self.command_event("command_error")
                self.assertIsInstance(error, commands.CheckFailure)
                self.assertIn("configured staff role", str(error))
                self.assertTrue(interaction.command_failed)
                interaction.followup.send.assert_not_awaited()

    async def test_owner_bypass_preserves_guild_permission_and_target_checks(self):
        fixture = await self.fixture("ban")
        await self.bot.permissions.save(fixture.guild.id, "ban", Rule("roles", (42,)), 1)
        await self.prefix_command(fixture, "ban")
        self.assert_completed("ban")
        fixture.target.ban.assert_awaited_once()

        fixture = await self.fixture("ban")
        fixture.guild.owner_id = fixture.target.id
        await self.prefix_command(fixture, "ban")
        _, error = self.command_event("command_error")
        self.assertIn("protected", str(error))
        fixture.target.ban.assert_not_awaited()

        fixture = await self.fixture("role add")
        fixture.guild.me.guild_permissions = discord.Permissions.none()
        await self.prefix_command(fixture, "role add")
        _, error = self.command_event("command_error")
        self.assertIn("Manage Roles", str(error))
        fixture.target.add_roles.assert_not_awaited()

    async def test_role_rule_is_guild_scoped(self):
        first = await self.fixture("info ping")
        await self.bot.permissions.save(first.guild.id, "info", Rule("roles", (42,)), 1)
        first.author.id += 50
        await self.prefix_command(first, "info ping")
        _, error = self.command_event("command_error")
        self.assertIn("configured staff role", str(error))

        second = await self.fixture("info ping")
        second.author.id += 50
        await self.prefix_command(second, "info ping")
        self.assert_completed("info ping")

    async def test_discord_administrator_target_cannot_be_timed_out(self):
        fixture = await self.fixture("mute")
        fixture.target.guild_permissions = discord.Permissions(administrator=True)
        await self.slash_command(fixture, "mute")
        _, error = self.command_event("command_error")
        self.assertIn("cannot time out an Administrator", str(error))
        fixture.target.timeout.assert_not_awaited()
