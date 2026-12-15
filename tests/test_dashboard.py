import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import discord

from cogs.administration import SECTIONS, Dashboard
from cogs.help import visible
from core.permissions import Rule
from core.ui import card
from main import Cosmic


class Navigation(unittest.IsolatedAsyncioTestCase):
    async def test_visibility_and_dashboard(self):
        with tempfile.TemporaryDirectory() as folder:
            async with Cosmic(Path(folder) / "test.db") as bot:
                await bot.load_project()
                user = NS(id=8, guild_permissions=discord.Permissions.none(), roles=[])
                ctx = NS(
                    bot=bot,
                    guild=NS(id=5, owner_id=99),
                    author=user,
                    channel=NS(permissions_for=lambda _: discord.Permissions.none()),
                    command=bot.get_command("help"),
                    interaction=None,
                )
                await bot.permissions.save(5, "info ping", Rule("roles", (7,)), 1)
                allowed = {c.qualified_name for c in await visible(ctx)}
                self.assertIn("help", allowed)
                self.assertNotIn("dashboard", allowed)
                self.assertNotIn("info ping", allowed)
                self.assertNotIn("automod ignore reset", allowed)
                ctx.command = bot.get_command("dashboard")
                menu = Dashboard(ctx, {s: [card(s)] for s in SECTIONS})
                select = next(c for c in menu.children if isinstance(c, discord.ui.Select))
                select._values = ["Tickets"]
                i = NS(response=AsyncMock(), user=user, guild=ctx.guild, channel=ctx.channel)
                self.assertFalse(await menu.interaction_check(i))
                user.guild_permissions = discord.Permissions.all()
                self.assertTrue(await menu.interaction_check(i))
                await select.callback(i)
                self.assertEqual(menu.pages[0].title, "Tickets")

    async def test_search_matches_actual_slash_fallback_and_prefix_alias(self):
        from cogs.help import matches

        with tempfile.TemporaryDirectory() as folder:
            async with Cosmic(Path(folder) / "test.db") as bot:
                await bot.load_project()
                self.assertTrue(matches(bot.get_command("antinuke"), "/antinuke status", "!"))
                self.assertTrue(matches(bot.get_command("help"), "!commands", "!"))
                self.assertTrue(matches(bot.get_command("admin setup"), ".admin setup", "?"))
                self.assertTrue(matches(bot.get_command("level"), "/level profile", "!"))
                self.assertTrue(matches(bot.get_command("leaderboard"), "!leaderboard", "!"))
                self.assertFalse(matches(bot.get_command("ban"), "/antinuke status", "!"))

    async def test_pages_preserve_long_entries(self):
        from core.ui import pages

        long_row = "a" * 3500 + "b" * 1800
        result = pages("Test", [long_row, "Last"])
        self.assertEqual("".join(p.description for p in result), long_row + "\nLast\n")
        self.assertTrue(all(len(p.description) <= 3500 for p in result))
