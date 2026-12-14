import sqlite3
from unittest.mock import AsyncMock, patch

from discord.ext import commands

from core.storage import MIGRATIONS, Store
from tests.execution.harness import ExecutionCase


class DatabaseExecution(ExecutionCase):
    async def test_commands_persist_data_after_reopening(self):
        fixture = await self.fixture("warn")
        await self.prefix_command(fixture, "warn")
        self.assert_completed("warn")
        self.events.reset_mock()
        await self.slash_command(fixture, "prefix")
        self.assert_completed("prefix")
        (ctx,) = self.command_event("command_completion")
        await self.bot.on_command_completion(ctx)
        reopened = await Store(self.path).open()
        self.addAsyncCleanup(reopened.close)
        self.assertEqual((await reopened.one("PRAGMA integrity_check"))[0], "ok")
        self.assertEqual((await reopened.one("PRAGMA user_version"))[0], len(MIGRATIONS))
        self.assertEqual(await reopened.rows("PRAGMA foreign_key_check"), [])
        self.assertEqual(await reopened.get(fixture.guild.id, "general", "prefix"), "$")
        warning = await reopened.one(
            "SELECT actor,member,reason FROM warnings WHERE guild=?", fixture.guild.id
        )
        self.assertEqual(tuple(warning), (fixture.author.id, fixture.target.id, "Test reason"))
        audit = await reopened.one(
            "SELECT actor FROM history WHERE guild=? AND action=?",
            fixture.guild.id,
            "command prefix",
        )
        self.assertEqual(audit[0], fixture.author.id)

    async def test_database_error_cannot_hide_command_feedback(self):
        fixture = await self.fixture("utility calc")
        await self.prefix_command(fixture, "utility calc", "invalid()")
        ctx, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.CommandInvokeError)
        with (
            patch.object(
                self.bot.db, "audit", AsyncMock(side_effect=sqlite3.OperationalError("fixture"))
            ),
            self.assertLogs("cosmic", level="ERROR"),
        ):
            await self.bot.on_command_error(ctx, error)
        self.assertIn("arithmetic", self.send.await_args.kwargs["content"])
