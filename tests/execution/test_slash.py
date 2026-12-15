import discord
from discord.ext import commands

from tests.execution.harness import ExecutionCase


class SlashExecution(ExecutionCase):
    async def test_every_slash_command(self):
        for name in self.inventory():
            with self.subTest(command=name):
                fixture = await self.fixture(name)
                interaction = await self.slash_command(fixture, name)
                self.assert_completed(name)
                if name == "voice transfer":
                    self.confirm.assert_awaited_once()
                interaction.response.defer.assert_awaited_once_with(ephemeral=True)
                interaction.response.send_message.assert_not_awaited()
                interaction.followup.send.assert_awaited()
                self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])

    async def test_stale_route_private_error(self):
        fixture = await self.fixture("help")
        with self.assertLogs("cosmic", level="WARNING"):
            interaction = await self.slash_command(fixture, "help", stale=True)
        interaction.response.defer.assert_awaited_once_with(ephemeral=True)
        interaction.followup.send.assert_awaited_once()
        self.assertIn("out of date", interaction.followup.send.await_args.args[0])
        self.assertTrue(interaction.followup.send.await_args.kwargs["ephemeral"])
        self.send.assert_not_awaited()

    async def test_checks_follow_early_acknowledgement(self):
        fixture = await self.fixture("ban")
        fixture.author.id += 20
        fixture.author.guild_permissions = discord.Permissions.none()
        interaction = await self.slash_command(fixture, "ban")
        ctx, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.MissingPermissions)
        interaction.response.defer.assert_awaited_once()
        await self.bot.on_command_error(ctx, error)
        self.assertIn("Ban Members", interaction.followup.send.await_args.kwargs["content"])
        fixture.target.ban.assert_not_awaited()

    async def test_missing_argument_and_configuration(self):
        fixture = await self.fixture("utility calc")
        with self.assertLogs("cosmic", level="WARNING"):
            interaction = await self.slash_command(fixture, "utility calc", {})
        self.assertIn("out of date", interaction.followup.send.await_args.args[0])

        fixture = await self.fixture("utility report")
        await self.bot.db.drop(fixture.guild.id, "logs", "reports")
        interaction = await self.slash_command(fixture, "utility report")
        ctx, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.CheckFailure)
        await self.bot.on_command_error(ctx, error)
        self.assertIn(
            "configure a reports logging channel",
            interaction.followup.send.await_args.kwargs["content"],
        )

    async def test_unresolved_member_produces_private_validation_error(self):
        fixture = await self.fixture("ban")
        interaction = await self.slash_command(
            fixture, "ban", {"member": str(fixture.target.id), "reason": "Test"}
        )
        ctx, error = self.command_event("command_error")
        await self.bot.on_command_error(ctx, error)
        self.assertIn("Member", interaction.followup.send.await_args.kwargs["content"])
        fixture.target.ban.assert_not_awaited()

    async def test_acknowledgement_precedes_permission_database_reads(self):
        from unittest.mock import patch

        fixture = await self.fixture("info ping")
        load = self.bot.db.get

        async def get(*args):
            (ctx,) = self.command_event("command")
            self.assertTrue(ctx.interaction.response.is_done())
            return await load(*args)

        with patch.object(self.bot.db, "get", side_effect=get):
            interaction = await self.slash_command(fixture, "info ping")
        interaction.followup.send.assert_awaited_once()
