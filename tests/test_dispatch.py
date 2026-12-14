import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.ext import commands

from main import Cosmic


class Dispatch(unittest.IsolatedAsyncioTestCase):
    async def test_prefix_and_slash(self):
        with tempfile.TemporaryDirectory() as folder:
            async with Cosmic(Path(folder) / "test.db") as bot:
                await bot.load_project()
                bot._connection.user = NS(id=99)
                msg = MagicMock()
                msg.guild = NS(id=7, owner_id=100)
                msg.author = NS(
                    id=8, bot=False, guild_permissions=discord.Permissions.none(), roles=[]
                )
                msg.content = "!calc 3*(4+1)"
                with patch.object(commands.Context, "send", new_callable=AsyncMock) as send:
                    ctx = await bot.get_context(msg)
                    self.assertEqual(ctx.command.qualified_name, "utility calc")
                    await bot.invoke(ctx)
                    send.assert_awaited_once_with("15", ephemeral=False)
                    app = bot.tree.get_command("utility").get_command("calc")
                    i = MagicMock(spec=discord.Interaction)
                    i.client = bot
                    i.command = app
                    i.message = msg
                    i.data = {"type": 1}
                    i.command_failed = False
                    i.is_expired.return_value = False
                    namespace = discord.app_commands.Namespace.__new__(
                        discord.app_commands.Namespace
                    )
                    namespace.__dict__["expression"] = "8/2"
                    i.namespace = namespace
                    await app._invoke_with_namespace(i, namespace)
                    self.assertFalse(i.command_failed)
                    self.assertEqual(send.await_args.args, ("4.0",))

    async def test_purge_failure_is_reported(self):
        from cogs.moderation import purge

        ctx = NS(channel=AsyncMock(id=7), message=None, author=NS(id=9))
        ctx.channel.delete_messages.side_effect = discord.Forbidden(
            NS(status=403, reason="Forbidden"), "denied"
        )
        with (
            patch("cogs.moderation.recent", AsyncMock(return_value=[MagicMock(), MagicMock()])),
            patch("cogs.moderation.confirmed", AsyncMock()),
            patch("cogs.moderation.record", new_callable=AsyncMock) as record,
            patch("cogs.moderation.reply", new_callable=AsyncMock) as reply,
        ):
            with self.assertRaises(discord.Forbidden):
                await purge(ctx, 10, lambda _: True)
            self.assertIn("0 confirmed", record.await_args.args[-1])
            reply.assert_not_awaited()
