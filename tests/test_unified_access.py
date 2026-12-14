import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from cogs.command_permissions import (
    CategoryPicker,
    CommandEditor,
    RoleSetName,
    SettingsView,
)
from core.permissions import CategoryScope, Rule, category_key
from core.storage import MIGRATIONS, Store
from tests.execution.harness import ExecutionCase


class UnifiedAccess(ExecutionCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.manager = self.bot.permissions

    async def set_rule(self, fixture, target, action, roles=(), **settings):
        if isinstance(target, str):
            target = self.manager.resolve(target)
        await self.manager.change(
            fixture.guild, fixture.author, fixture.channel, target, action, roles, **settings
        )

    async def dispatch(self, fixture, command, surface):
        self.events.reset_mock()
        if surface == "prefix":
            await self.prefix_command(fixture, command)
        else:
            return await self.slash_command(fixture, command)

    async def test_category_roles_are_shared_by_prefix_and_slash(self):
        f = await self.fixture("info ping")
        category = CategoryScope(category_key(self.manager.resolve("info ping")).split(":", 1)[1])
        await self.set_rule(f, category, "set", [f.selected_role, f.second_role])
        f.author = f.target
        f.author.guild_permissions = discord.Permissions.none()
        for source, role in (("prefix", f.selected_role), ("slash", f.second_role)):
            f.author.roles = [role]
            await self.dispatch(f, "info ping", source)
            self.assert_completed("info ping")
            f.author.roles = []
            await self.dispatch(f, "info ping", source)
            _, error = self.command_event("command_error")
            self.assertIn("configured staff role", str(error))

    async def test_category_roles_are_fallback_and_parent_rules_are_additive(self):
        f = await self.fixture("info ping")
        category = CategoryScope(category_key(self.manager.resolve("info ping")).split(":", 1)[1])
        await self.set_rule(f, category, "set", [f.selected_role])
        await self.set_rule(f, "info", "set", [f.second_role])
        await self.set_rule(f, "info ping", "set", [f.selected_role])
        member = f.target
        member.guild_permissions = discord.Permissions.none()
        member.roles = [f.second_role]
        await self.manager.check(
            f.guild, member, f.channel, self.manager.resolve("info membercount")
        )
        with self.assertRaisesRegex(commands.CheckFailure, "info ping"):
            await self.manager.check(f.guild, member, f.channel, self.manager.resolve("info ping"))
        member.roles.append(f.selected_role)
        self.assertTrue(
            await self.manager.check(f.guild, member, f.channel, self.manager.resolve("info ping"))
        )

    async def test_category_allow_and_command_deny_apply_on_both_interfaces(self):
        f = await self.fixture("info ping")
        category = CategoryScope(category_key(self.manager.resolve("info ping")).split(":", 1)[1])
        await self.set_rule(f, category, "add_allow", channels=[f.channel.id, f.destination.id])
        await self.set_rule(f, "info", "add_allow", channels=[f.channel.id])
        await self.set_rule(f, "info ping", "add_deny", channels=[f.channel.id])
        f.author = f.target
        for source in ("prefix", "slash"):
            await self.dispatch(f, "info ping", source)
            _, error = self.command_event("command_error")
            self.assertIn("unavailable in this channel", str(error))

        command = self.manager.resolve("info ping")
        await self.manager.change(
            f.guild,
            f.guild.get_member(f.guild.owner_id),
            f.channel,
            command,
            "remove_deny",
            channels=[f.channel.id],
        )
        self.assertTrue(await self.manager.check(f.guild, f.author, f.channel, command))
        with self.assertRaisesRegex(commands.CheckFailure, "unavailable in this channel"):
            await self.manager.check(f.guild, f.author, f.destination, command)

    async def test_thread_inherits_parent_channel_and_deleted_allow_fails_closed(self):
        f = await self.fixture("info ping")
        command = self.manager.resolve("info ping")
        await self.set_rule(f, command.qualified_name, "add_allow", channels=[f.channel.id])
        from unittest.mock import MagicMock

        thread = MagicMock(spec=discord.Thread, id=18, parent_id=f.channel.id)
        thread.parent = NS(category_id=f.category.id)
        self.assertTrue(await self.manager.check(f.guild, f.target, thread, command))
        thread.parent = None
        with self.assertRaisesRegex(commands.CheckFailure, "verify this thread"):
            await self.manager.check(f.guild, f.target, thread, command)
        thread.parent = NS(category_id=f.category.id)
        await self.set_rule(f, "info", "add_deny", channels=[f.category.id])
        with self.assertRaisesRegex(commands.CheckFailure, "unavailable in this channel"):
            await self.manager.check(f.guild, f.target, thread, command)
        await self.manager.save(f.guild.id, command.qualified_name, Rule(allowed_channels=(99,)), 1)
        with self.assertRaisesRegex(commands.CheckFailure, "unavailable in this channel"):
            await self.manager.check(f.guild, f.target, f.channel, command)
        with self.assertRaisesRegex(commands.CheckFailure, "Choose channels"):
            await self.set_rule(f, command.qualified_name, "add_allow", channels=[99])
        await self.set_rule(f, command.qualified_name, "remove_allow", channels=[99])
        self.assertTrue(await self.manager.check(f.guild, f.target, f.channel, command))

    async def test_interface_restrictions_inherit_and_do_not_override_parent(self):
        f = await self.fixture("info ping")
        await self.set_rule(f, "info", "slash_only")
        await self.set_rule(f, "info ping", "both_interfaces")
        await self.dispatch(f, "info ping", "prefix")
        _, error = self.command_event("command_error")
        self.assertIn("unavailable through prefix", str(error))
        await self.dispatch(f, "info ping", "slash")
        self.assert_completed("info ping")
        await self.set_rule(f, "info", "both_interfaces")
        await self.set_rule(f, "info ping", "prefix_only")
        await self.dispatch(f, "info ping", "slash")
        _, error = self.command_event("command_error")
        self.assertIn("unavailable through slash", str(error))
        await self.dispatch(f, "info ping", "prefix")
        self.assert_completed("info ping")

    async def test_role_setup_literal_dot_prefix_slash_and_owner_recovery(self):
        f = await self.fixture("role setup")
        await self.bot.db.put(f.guild.id, "general", "prefix", "?")
        await self.manager.save(
            f.guild.id, "role", Rule(denied_channels=(f.channel.id,), enabled=0), 1
        )
        await self.manager.save(f.guild.id, "commandrole", Rule(enabled=0), 1)
        message = f.message(self.bot, ".role setup")
        await self.bot.on_message(message)
        self.assert_completed("role setup")
        self.assertTrue(
            any(
                child.label == "Open permission editor"
                for child in self.send.await_args.kwargs["view"].children
                if isinstance(child, discord.ui.Button)
            )
        )
        interaction = await self.dispatch(f, "role setup", "slash")
        self.assert_completed("role setup")
        self.assertTrue(
            any(
                child.label == "More settings"
                for child in interaction.followup.send.await_args.kwargs["view"].children
                if isinstance(child, discord.ui.Button)
            )
        )

    async def test_role_rules_preserve_ticket_staff_and_native_permissions(self):
        f = await self.fixture("ticket claim")
        await self.set_rule(f, CategoryScope("Tickets"), "set", [f.second_role])
        f.author = f.target
        f.author.guild_permissions = discord.Permissions.none()
        f.author.roles = [f.second_role]
        for surface in ("prefix", "slash"):
            await self.dispatch(f, "ticket claim", surface)
            _, error = self.command_event("command_error")
            self.assertIn("Ticket staff access required", str(error))
        f = await self.fixture("role add")
        await self.set_rule(f, "role add", "set", [f.second_role])
        f.author = f.target
        f.author.guild_permissions = discord.Permissions.none()
        f.author.roles = [f.second_role]
        await self.dispatch(f, "role add", "slash")
        _, error = self.command_event("command_error")
        self.assertIsInstance(error, commands.MissingPermissions)

    async def test_timeout_alias_uses_same_canonical_policy_and_callback(self):
        f = await self.fixture("mute")
        self.assertIs(self.manager.resolve(".timeout"), self.manager.resolve("/mute"))
        arguments = f"{f.target.id} 5 Testing timeout"
        message = f.message(self.bot, "!timeout " + arguments)
        await self.bot.on_message(message)
        self.assert_completed("mute")
        f.target.timeout.assert_awaited_once()
        f.target.timeout.reset_mock()
        self.events.reset_mock()
        await self.set_rule(f, "mute", "disable")
        await self.bot.on_message(message)
        _, error = self.command_event("command_error")
        self.assertIn("disabled", str(error))
        f.target.timeout.assert_not_awaited()

    async def test_editor_category_channel_and_reusable_roles(self):
        f = await self.fixture("role setup")
        cog = self.bot.get_cog("Command Permissions")
        editor = CommandEditor(
            cog, f.author.id, source="slash", entry=self.manager.resolve("role setup")
        )

        def interaction():
            response = NS(
                defer=AsyncMock(),
                send_message=AsyncMock(),
                send_modal=AsyncMock(),
                is_done=lambda: False,
            )
            return NS(
                guild=f.guild,
                guild_id=f.guild.id,
                user=f.author,
                channel=f.channel,
                response=response,
                followup=NS(send=AsyncMock()),
                edit_original_response=AsyncMock(),
            )

        category = CategoryScope("Tickets")
        categories = next(child for child in editor.children if isinstance(child, CategoryPicker))
        categories._values = [category.name]
        await categories.callback(interaction())
        self.assertEqual(editor.command, category)
        options = SettingsView(editor, category)
        event = interaction()
        await options.channels(event, "add_allow")
        picker = event.response.send_message.await_args.kwargs["view"].children[0]
        picker._values = [f.channel]
        await picker.callback(interaction())
        stored = (await self.manager.rules(f.guild.id))[category.qualified_name]
        self.assertEqual(stored.allowed_channels, (f.channel.id,))

        event = interaction()
        modal = RoleSetName(options, "save_set")
        modal.name._value = "Support"
        await modal.on_submit(event)
        picker = event.response.send_message.await_args.kwargs["view"].children[0]
        picker._values = [f.selected_role, f.second_role]
        await picker.callback(interaction())
        modal = RoleSetName(options, "apply_set")
        modal.name._value = "Support"
        await modal.on_submit(interaction())
        async with self.bot.db.conn.execute(
            "SELECT roles FROM command_permission_rules WHERE guild=? AND command=?",
            (f.guild.id, category.qualified_name),
        ) as cursor:
            self.assertIn(str(f.second_role.id), (await cursor.fetchone())[0])
        reloaded = await Store(self.path).open()
        self.addAsyncCleanup(reloaded.close)
        self.assertEqual(
            await reloaded.get(f.guild.id, "access_role_sets", "support"),
            [f.selected_role.id, f.second_role.id],
        )


class UnifiedAccessMigration(IsolatedAsyncioTestCase):
    async def test_existing_v6_rule_is_retained(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "existing.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("\n".join(MIGRATIONS[:6]) + "\nPRAGMA user_version=6;")
                db.execute(
                    "INSERT INTO command_permission_rules(guild,command,policy,roles,enabled) "
                    "VALUES (7,'info ping','roles','[42]',0)"
                )
                db.commit()
            store = await Store(path).open()
            try:
                row = await store.one("SELECT * FROM command_permission_rules WHERE guild=7")
                self.assertEqual(
                    (row["roles"], row["enabled"], row["allowed_channels"]), ("[42]", 0, "[]")
                )
                self.assertIsNone(row["slash_enabled"])
                self.assertEqual((await store.one("PRAGMA user_version"))[0], len(MIGRATIONS))
                self.assertEqual(await store.rows("PRAGMA foreign_key_check"), [])
                (backup,) = (path.parent / "backups").glob("existing.db.v6.*.db")
                with closing(sqlite3.connect(backup)) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
            finally:
                await store.close()
