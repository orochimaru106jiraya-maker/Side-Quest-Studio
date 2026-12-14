from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from core.ui import reply
from tests.execution.harness import ExecutionCase


class SharedExecution(ExecutionCase):
    async def test_expired_private_response_never_uses_public_channel(self):
        ctx = SimpleNamespace(
            command=self.bot.get_command("help"),
            interaction=SimpleNamespace(is_expired=lambda: True),
            send=AsyncMock(),
        )
        with self.assertLogs("cosmic", level="WARNING"):
            await reply(ctx, "private message")
        ctx.send.assert_not_awaited()

    async def test_no_defer_for_autocomplete_or_already_acknowledged_interaction(self):
        i = MagicMock()
        i.response.defer = AsyncMock()
        i.type = discord.InteractionType.autocomplete
        i.response.is_done.return_value = False
        self.assertTrue(await self.bot.tree.interaction_check(i))
        i.type = discord.InteractionType.application_command
        i.response.is_done.return_value = True
        self.assertTrue(await self.bot.tree.interaction_check(i))
        i.response.defer.assert_not_awaited()

    async def test_unknown_interaction_aborts_before_command_dispatch(self):
        i = MagicMock(id=123, type=discord.InteractionType.application_command)
        i.response.is_done.return_value = False
        resp = SimpleNamespace(status=404, reason="Not Found")
        i.response.defer = AsyncMock(
            side_effect=discord.NotFound(resp, {"code": 10062, "message": "Unknown interaction"})
        )
        i.command_failed = False
        with self.assertLogs("cosmic", level="WARNING"):
            await self.bot.tree._call(i)
        self.assertTrue(i.command_failed)
        self.events.assert_not_called()
