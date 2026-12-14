import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.ext import commands

from core.permissions import Rule
from main import Cosmic


class TicketPanelTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.bot = await self.enterAsyncContext(Cosmic(Path(tmp) / "test.db"))
        await self.bot.load_project()
        self.app = self.bot.tree.get_command("ticket").get_command("panel")
        self.cog = self.app.binding
        self.guild = MagicMock(id=5, owner_id=1)
        self.author = MagicMock(id=2, roles=[], guild_permissions=discord.Permissions.all())
        self.ctx = NS(
            bot=self.bot, guild=self.guild, author=self.author, send=AsyncMock(), interaction=None
        )
        self.dest = MagicMock(spec=discord.TextChannel, id=16)
        self.dest.send = AsyncMock(return_value=NS(id=15, jump_url="panel-link"))
        self.parent = MagicMock(spec=discord.CategoryChannel, id=6)
        self.role = MagicMock(id=7)
        self.role.is_default.return_value = False

    async def save_category(self, name):
        await self.cog.setup_category.callback(self.cog, self.ctx, name, self.role, self.parent)

    def interaction(self):
        i = MagicMock(spec=discord.Interaction)
        i.client = self.bot
        i.guild = self.guild
        i.guild_id = self.guild.id
        i.user = self.author
        i.command = self.app
        i.message = MagicMock(guild=self.guild, author=self.author)
        i.data = {"type": 1}
        i.command_failed = False
        i.is_expired.return_value = False
        i.response.is_done.return_value = False
        i.response.defer = AsyncMock()
        i.response.autocomplete = AsyncMock()
        return i

    async def suggestions(self, current):
        i = self.interaction()
        ns = discord.app_commands.Namespace.__new__(discord.app_commands.Namespace)
        ns.categories = current
        await self.app._invoke_autocomplete(i, "categories", ns)
        return i.response.autocomplete.await_args.args[0]

    async def test_slash_selection_publishes_and_opens_ticket(self):
        await self.save_category("General Help")
        await self.save_category("Files | Support")
        option = next(
            o for o in self.app.to_dict(self.bot.tree)["options"] if o["name"] == "categories"
        )
        self.assertTrue(option["autocomplete"])
        choices = await self.suggestions("general help~Ask staff~💬~success|fil")
        self.assertEqual([c.name for c in choices], ["Files | Support"])
        ns = discord.app_commands.Namespace.__new__(discord.app_commands.Namespace)
        ns.channel = NS(resolve=lambda: self.dest)
        ns.title, ns.description = "Help desk", "Choose a category."
        ns.layout, ns.categories = "select", choices[0].value
        i = self.interaction()
        i.namespace = ns
        with patch.object(commands.Context, "send", new_callable=AsyncMock) as response:
            await self.app._invoke_with_namespace(i, ns)
            self.assertFalse(i.command_failed)
            self.assertIn("panel-link", response.await_args.args[0])
        self.dest.send.assert_awaited_once()
        menu = self.dest.send.await_args.kwargs["view"].children[0]
        self.assertEqual(
            [(o.label, o.value) for o in menu.options],
            [("Ask staff", "General Help"), ("Files | Support", "Files | Support")],
        )
        row = await self.bot.db.one(
            "SELECT categories FROM ticket_panels WHERE guild=5 AND message=15"
        )
        self.assertEqual(json.loads(row["categories"])[1]["name"], "Files | Support")
        self.guild.get_channel.return_value = self.parent
        self.guild.get_role.return_value = self.role
        self.guild.create_text_channel = AsyncMock(return_value=AsyncMock(id=37))
        click = NS(
            guild=self.guild,
            guild_id=5,
            user=self.author,
            message=NS(id=15),
            response=AsyncMock(),
            followup=AsyncMock(),
        )
        menu._values = [menu.options[1].value]
        await menu.callback(click)
        opened = await self.cog.find(5, 37)
        self.assertEqual(opened["category"], "Files | Support")

    async def test_single_category_default_and_setup_guidance(self):
        args = (self.cog, self.ctx, self.dest, "Tickets", "Choose")
        with self.assertRaisesRegex(commands.BadArgument, "/ticket setup"):
            await self.cog.panel.callback(*args)
        self.dest.send.assert_not_awaited()
        await self.save_category("General Help")
        await self.cog.panel.callback(*args)
        button = self.dest.send.await_args.kwargs["view"].children[0]
        self.assertEqual(button.label, "General Help")
        await self.save_category("GENERAL HELP")
        with self.assertRaisesRegex(commands.BadArgument, "exact name"):
            await self.cog.panel.callback(*args, categories="general help")
        with self.assertRaisesRegex(commands.BadArgument, "Choose a saved category"):
            await self.cog.panel.callback(*args)
        self.dest.send.assert_awaited_once()

    async def test_suggestions_respect_server_access_and_discord_limits(self):
        for n in range(30):
            await self.save_category(f"Help {n:02}")
        await self.bot.db.execute(
            "INSERT INTO ticket_categories VALUES(99,'Private',1,1,'Hello',1)"
        )
        self.assertEqual(len(await self.suggestions("")), 25)
        self.assertFalse(await self.suggestions("Priv"))
        self.assertFalse(await self.suggestions("Help 00|Help 00"))
        self.assertFalse(await self.suggestions("Help 00~" + "A" * 90 + "|Help"))
        await self.bot.permissions.save(5, "ticket panel", Rule("roles", (123,)), 1)
        self.assertFalse(await self.suggestions(""))

    async def test_parent_channel_id_and_ambiguous_category(self):
        await self.save_category("General Help")
        self.assertEqual([choice.name for choice in await self.suggestions("6")], ["General Help"])
        args = (self.cog, self.ctx, self.dest, "Tickets", "Choose")
        await self.cog.panel.callback(*args, categories="<#6>")
        self.assertEqual(self.dest.send.await_args.kwargs["view"].children[0].label, "General Help")
        await self.save_category("Staff Help")
        with self.assertRaisesRegex(commands.BadArgument, "Several saved categories"):
            await self.cog.panel.callback(*args, categories="6")

    async def test_delete_button_checks_staff_and_confirmation(self):
        from cogs.tickets import Controls

        await self.bot.db.execute(
            "INSERT INTO tickets(guild,channel,creator,staff,category,status) VALUES(5,37,8,7,'Help','closed')"
        )
        channel = MagicMock(id=37, delete=AsyncMock())
        i = NS(
            guild=self.guild,
            channel=channel,
            user=self.author,
            response=AsyncMock(),
            followup=AsyncMock(),
        )
        button = next(
            c for c in Controls(self.cog).children if c.custom_id == "ticket:control:delete"
        )
        self.author.guild_permissions = discord.Permissions.none()
        with (
            patch("cogs.tickets.confirmation", new_callable=AsyncMock) as confirm,
            patch.object(self.cog, "transcript", new_callable=AsyncMock) as transcript,
        ):
            await button.callback(i)
            confirm.assert_not_awaited()
            channel.delete.assert_not_awaited()
            self.author.guild_permissions = discord.Permissions.all()
            confirm.side_effect = commands.UserInputError("Operation cancelled or expired.")
            await button.callback(i)
            channel.delete.assert_not_awaited()
            confirm.side_effect = None
            confirm.return_value = i
            await button.callback(i)
            transcript.assert_awaited_once()
            channel.delete.assert_awaited_once()
            self.assertEqual((await self.cog.find(5, 37))["status"], "deleted")
