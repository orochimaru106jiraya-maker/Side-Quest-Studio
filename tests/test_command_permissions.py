import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

from cogs.command_permissions import CommandEditor, RolePickerView
from core.storage import MIGRATIONS, Store
from tests.execution.harness import ExecutionCase, next_id


class CommandPolicies(ExecutionCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.fixture_guild = await self.fixture("info ping")
        self.guild = self.fixture_guild.guild
        self.owner = self.fixture_guild.author
        self.user = self.fixture_guild.target
        self.role = self.fixture_guild.selected_role
        self.second = self.fixture_guild.second_role
        self.channel = self.fixture_guild.channel
        self.manager = self.bot.permissions

    async def change(self, name, action, *roles, actor=None, **flags):
        return await self.manager.change(
            self.guild,
            actor or self.owner,
            self.channel,
            self.manager.resolve(name) if name else None,
            action,
            roles,
            **flags,
        )

    async def check(self, name, user=None):
        return await self.manager.check(
            self.guild, user or self.user, self.channel, self.manager.resolve(name)
        )

    async def test_either_role_satisfies_rule_and_deleting_last_fails_closed(self):
        await self.change("/info ping", "set", self.role, self.second)
        self.user.guild_permissions = discord.Permissions.none()
        for role in (self.role, self.second):
            self.user.roles = [role]
            self.assertTrue(await self.check("ping"))
        self.user.roles = []
        with self.assertRaisesRegex(commands.CheckFailure, "configured staff role"):
            await self.check("info ping")
        await self.change("info ping", "remove", self.role, self.second)
        saved = (await self.manager.rules(self.guild.id))["info ping"]
        self.assertEqual((saved.policy, saved.roles), ("roles", ()))
        self.assertIsNotNone(saved.updated_at)
        with self.assertRaisesRegex(commands.CheckFailure, "configured staff role"):
            await self.check("info ping")
        await self.change("info ping", "reset")
        self.assertTrue(await self.check("info ping"))

    async def test_native_permissions_and_owner_authority_cannot_be_granted_by_roles(self):
        await self.change("ban", "set", self.role, bypass=True)
        self.user.guild_permissions = discord.Permissions.none()
        self.user.roles = [self.role]
        with self.assertRaises(commands.MissingPermissions):
            await self.check("ban")
        self.user.guild_permissions = discord.Permissions(ban_members=True)
        self.assertTrue(await self.check("ban"))
        await self.change("antinuke enable", "set", self.role, bypass=True)
        self.user.guild_permissions = discord.Permissions.all()
        with self.assertRaisesRegex(commands.CheckFailure, "Required authority"):
            await self.check("antinuke enable")
        await self.bot.db.put(self.guild.id, "extraowners", self.user.id, True)
        self.assertTrue(await self.check("antinuke enable"))

    async def test_admin_bypass_is_configurable_and_does_not_override_disable(self):
        await self.change("info ping", "set", self.role)
        with self.assertRaises(commands.CheckFailure):
            await self.check("info ping")  # Fixture member has Administrator.
        await self.change(None, "set", bypass=True)
        self.assertTrue(await self.check("info ping"))
        await self.change("info ping", "set", self.role, bypass=False)
        with self.assertRaisesRegex(commands.CheckFailure, "configured staff role"):
            await self.check("info ping")
        await self.change("info ping", "disable")
        self.assertEqual(
            (await self.manager.rules(self.guild.id))["info ping"].roles, (self.role.id,)
        )
        with self.assertRaisesRegex(commands.CheckFailure, "disabled"):
            await self.check("info ping", self.owner)
        await self.change("info ping", "enable")
        self.assertTrue(await self.check("info ping", self.owner))

    async def test_defaults_and_nested_rules_are_independent(self):
        self.user.guild_permissions = discord.Permissions(manage_guild=True)
        await self.change(None, "set", policy="administrator")
        with self.assertRaisesRegex(commands.CheckFailure, "Administrator"):
            await self.check("info ping")
        await self.change("automod ignore", "set", self.role)
        await self.change("automod ignore user", "set", self.second)
        self.user.roles = [self.role]
        with self.assertRaisesRegex(commands.CheckFailure, "automod ignore user"):
            await self.check("automod ignore user")
        self.assertTrue(await self.check("automod ignore channel"))
        self.user.roles.append(self.second)
        self.assertTrue(await self.check("automod ignore user"))
        await self.change("automod ignore", "disable")
        with self.assertRaisesRegex(commands.CheckFailure, "automod ignore.*disabled"):
            await self.check("automod ignore user")
        await self.change("automod ignore", "enable")
        await self.change("automod ignore user", "reset")
        self.user.roles = [self.role]
        self.assertTrue(await self.check("automod ignore user"))

    async def test_delegation_checks_roles_guild_and_recovery_authority(self):
        self.assertTrue(self.user.guild_permissions.administrator)
        await self.change("info ping", "add", self.role, actor=self.user)
        with self.assertRaisesRegex(commands.CheckFailure, "configured staff role"):
            await self.change("info ping", "reset", actor=self.user)
        self.user.roles = [self.role]
        with self.assertRaisesRegex(commands.CheckFailure, "highest role"):
            await self.change("info ping", "add", self.second, actor=self.user)
        with self.assertRaisesRegex(commands.CheckFailure, "protected command"):
            await self.change("antinuke", "disable", actor=self.user)
        with self.assertRaisesRegex(commands.CheckFailure, "server owner"):
            await self.change(None, "set", policy="administrator", actor=self.user)
        another = await self.fixture("info ping")
        with self.assertRaisesRegex(commands.CheckFailure, "from this server"):
            await self.change("info ping", "set", another.selected_role)
        missing = SimpleNamespace(id=next_id(99), guild=self.guild)
        with self.assertRaisesRegex(commands.CheckFailure, "existing role"):
            await self.change("info ping", "set", missing)
        await self.change("commandrole", "disable")
        await self.change("emergency", "disable")
        await self.bot.db.put(self.guild.id, "security", "emergency", True)
        self.assertTrue(await self.check("commandrole reset", self.owner))
        self.assertTrue(await self.check("emergency disable", self.owner))
        with self.assertRaises(commands.CheckFailure):
            await self.check("emergency enable", self.owner)

    async def test_rule_edits_are_serialized_and_survive_reopen(self):
        await asyncio.gather(
            self.change("ticket claim", "add", self.role),
            self.change("ticket claim", "add", self.second),
        )
        reopened = await Store(self.path).open()
        self.addAsyncCleanup(reopened.close)
        row = await reopened.one(
            "SELECT roles,updated_by FROM command_permission_rules WHERE guild=? AND command=?",
            self.guild.id,
            "ticket claim",
        )
        self.assertIn(str(self.role.id), row["roles"])
        self.assertIn(str(self.second.id), row["roles"])
        self.assertEqual(row["updated_by"], self.owner.id)
        self.assertTrue(await self.check("ticket transcript"))

    async def test_delegated_callback_cannot_skip_a_disabled_command(self):
        await self.change("info serverinfo", "disable")
        await self.prefix_command(self.fixture_guild, "info")
        _, error = self.command_event("command_error")
        self.assertIn("info serverinfo", str(error))
        self.assertIn("disabled", str(error))

    async def test_slash_mutation_and_editor_component_recheck(self):
        await self.slash_command(
            self.fixture_guild,
            "commandrole set",
            {"command": "info ping", "role": self.role, "second": self.second},
        )
        self.assert_completed("commandrole set")
        manager_cog = self.bot.get_cog("Command Permissions")
        editor = CommandEditor(manager_cog, self.owner.id)
        self.assertLessEqual(len(editor.picker.options), 25)
        action = SimpleNamespace(
            guild=self.guild,
            user=self.user,
            channel=self.channel,
            response=AsyncMock(),
        )
        self.assertFalse(await editor.interaction_check(action))
        with self.assertRaisesRegex(commands.CheckFailure, "configured staff role"):
            await manager_cog.apply(
                (self.guild, self.user, self.channel),
                self.manager.resolve("info ping"),
                "reset",
            )

    async def test_matching_roles_pass_real_prefix_and_slash_dispatch(self):
        await self.change("info ping", "set", self.role, self.second)
        f = self.fixture_guild
        f.author = self.user
        self.user.guild_permissions = discord.Permissions.none()
        self.user.roles = [self.role]
        await self.prefix_command(f, "info ping")
        self.assert_completed("info ping")
        self.events.reset_mock()
        self.user.roles = [self.second]
        await self.slash_command(f, "info ping")
        self.assert_completed("info ping")

    async def test_role_selector_persists_multiple_roles_after_component_recheck(self):
        cog = self.bot.get_cog("Command Permissions")
        view = RolePickerView(cog, self.owner.id, self.manager.resolve("info ping"), "set")
        picker = view.children[0]
        picker._values = [self.role, self.second]
        followup = SimpleNamespace(send=AsyncMock())
        interaction = SimpleNamespace(
            guild=self.guild,
            user=self.owner,
            channel=self.channel,
            response=AsyncMock(),
            followup=followup,
        )
        await picker.callback(interaction)
        self.assertEqual(
            (await self.manager.rules(self.guild.id))["info ping"].roles,
            (self.role.id, self.second.id),
        )
        self.assertIn("Updated role settings", followup.send.await_args.args[0])

    async def test_enabling_group_does_not_enable_a_disabled_subcommand(self):
        await self.change("info ping", "disable")
        await self.change("info", "disable", actor=self.user)
        await self.change("info", "enable", actor=self.user)
        self.assertTrue(await self.check("info membercount"))
        with self.assertRaisesRegex(commands.CheckFailure, "info ping.*disabled"):
            await self.check("info ping")


class Migration(unittest.IsolatedAsyncioTestCase):
    async def test_v4_roles_migrate_with_backup_and_empty_entries_remain_unrestricted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.db"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("\n".join(MIGRATIONS[:4]) + "\nPRAGMA user_version=4;")
                db.executemany(
                    "INSERT INTO permission_settings VALUES(?,'command_roles',?,?)",
                    (
                        (6, "ticket claim", "[12,13]"),
                        (6, "info ping", "[]"),
                        (7, "ticket claim", "[14]"),
                    ),
                )
                db.commit()
            migrated = await Store(path).open()
            try:
                self.assertEqual((await migrated.one("PRAGMA user_version"))[0], len(MIGRATIONS))
                self.assertEqual(await migrated.rows("PRAGMA foreign_key_check"), [])
                rows = await migrated.rows(
                    "SELECT guild,command,policy,roles FROM command_permission_rules ORDER BY guild"
                )
                self.assertEqual(
                    [tuple(row) for row in rows],
                    [
                        (6, "ticket claim", "roles", "[12,13]"),
                        (7, "ticket claim", "roles", "[14]"),
                    ],
                )
                self.assertEqual(
                    (await migrated.one("SELECT count(*) FROM permission_settings"))[0], 3
                )
            finally:
                await migrated.close()
            (backup,) = (path.parent / "backups").glob("legacy.db.v4.*.db")
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 4)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
