from discord.ext import commands

from tests.execution.harness import ExecutionCase


class PrefixExecution(ExecutionCase):
    async def test_every_prefix_command(self):
        for name in self.inventory():
            with self.subTest(command=name):
                fixture = await self.fixture(name)
                await self.prefix_command(fixture, name)
                self.assert_completed(name)
                if name == "voice transfer":
                    self.confirm.assert_awaited_once()
                if name in {"nuke", "ticket delete"}:
                    fixture.channel.delete.assert_awaited_once()
                    self.confirm.assert_awaited_once()
                else:
                    self.send.assert_awaited()

    async def test_every_registered_prefix_alias_invokes_the_canonical_command(self):
        for name in self.inventory():
            command = self.bot.get_command(name)
            for alias in command.aliases:
                trigger = f"{command.parent.qualified_name} {alias}" if command.parent else alias
                with self.subTest(command=name, alias=trigger):
                    fixture = await self.fixture(name)
                    await self.prefix_command(fixture, name, trigger=trigger)
                    self.assert_completed(name)

    async def test_missing_reason_and_unknown_member(self):
        fixture = await self.fixture("ban")
        await self.prefix_command(fixture, "ban", str(fixture.target.id))
        ctx, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.MissingRequiredArgument)
        await self.bot.on_command_error(ctx, error)
        self.assertIn("reason", self.send.await_args.kwargs["content"])
        fixture.target.ban.assert_not_awaited()

        fixture = await self.fixture("role add")
        fixture.guild.query_members.return_value = []
        await self.prefix_command(fixture, "role add", f"unknown {fixture.selected_role.id}")
        ctx, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.MemberNotFound)
        await self.bot.on_command_error(ctx, error)
        self.assertIn("unknown", self.send.await_args.kwargs["content"])
        fixture.target.add_roles.assert_not_awaited()

    async def test_custom_prefix_dispatches_through_message_handler(self):
        fixture = await self.fixture("utility calc")
        await self.bot.db.put(fixture.guild.id, "general", "prefix", "?")
        msg = fixture.message(self.bot, "?calc 7*6")
        await self.bot.on_message(msg)
        self.assert_completed("utility calc")
        self.assertEqual(self.send.await_args.kwargs["content"], "42")
        self.events.reset_mock()
        fixture.author.bot = True
        await self.bot.on_message(msg)
        self.events.assert_not_called()

    async def test_channel_commands_reject_threads_with_explanation(self):
        from unittest.mock import MagicMock

        import discord

        for name in ("clone", "lock", "unlock", "hide", "unhide"):
            with self.subTest(command=name):
                fixture = await self.fixture(name)
                fixture.channel = MagicMock(spec=discord.Thread, id=25)
                fixture.channel.permissions_for.return_value = discord.Permissions.all()
                await self.prefix_command(fixture, name)
                ctx, error = self.command_event("command_error")
                self.assertIsInstance(error, commands.CheckFailure)
                await self.bot.on_command_error(ctx, error)
                self.assertIn("channel", self.send.await_args.kwargs["content"])

    async def test_invalid_unban_id_and_blank_poll_question(self):
        for name, arguments, message in (
            ("unban", "-123 test", "numeric Discord user ID"),
            ("utility poll", '"" "One|Two"', "short question"),
        ):
            with self.subTest(command=name):
                fixture = await self.fixture(name)
                await self.prefix_command(fixture, name, arguments)
                ctx, error = self.command_event("command_error")
                await self.bot.on_command_error(ctx, error)
                self.assertIn(message, self.send.await_args.kwargs["content"])
                fixture.guild.unban.assert_not_awaited()
                fixture.channel.send.assert_not_awaited()
