import asyncio
import fcntl
import io
import json
import os
import signal
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from core.deployment import Deployment, DeploymentError
from core.health import database_health
from core.health import main as health_main
from core.storage import MIGRATIONS, Store
from main import Cosmic, run_worker

APP_ID = 123456789012345678
TEST_GUILD = 234567890123456789


def worker_config(path, **settings):
    with patch.dict(os.environ, settings, clear=True):
        return Deployment.from_env(path)


class ConfigTests(unittest.TestCase):
    def test_sync_modes_require_explicit_identity_and_guild(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            self.assertEqual(worker_config(path).sync_mode, "verify")
            cases = (
                ({"COMMAND_SYNC_MODE": "global"}, "EXPECTED_APPLICATION_ID"),
                (
                    {"COMMAND_SYNC_MODE": "guild", "EXPECTED_APPLICATION_ID": str(APP_ID)},
                    "TEST_GUILD_ID",
                ),
                (
                    {
                        "COMMAND_SYNC_MODE": "global",
                        "EXPECTED_APPLICATION_ID": str(APP_ID),
                        "TEST_GUILD_ID": str(TEST_GUILD),
                    },
                    "cannot perform global",
                ),
                (
                    {"COMMAND_SYNC_MODE": "verify", "EXPECTED_APPLICATION_ID": "not-an-id"},
                    "numeric Discord ID",
                ),
                ({"ENABLE_PRESENCES": "yes"}, "true or false"),
                ({"DEFAULT_TIMEZONE": "invalid"}, "IANA timezone"),
                ({"COMMAND_PREFIX": " "}, "visible non-space"),
            )
            for env, reason in cases:
                with self.subTest(settings=env), self.assertRaisesRegex(DeploymentError, reason):
                    worker_config(path, **env)

    def test_railway_volume_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            volume = base / "mounted"
            path = volume / "test.db"
            with patch.dict(
                os.environ,
                {"RAILWAY_VOLUME_MOUNT_PATH": str(volume), "DATABASE_PATH": str(path)},
                clear=True,
            ):
                self.assertEqual(Deployment.from_env().database, path)
                os.environ["DATABASE_PATH"] = str(base / "elsewhere" / "test.db")
                with self.assertRaisesRegex(DeploymentError, "inside the Railway volume"):
                    Deployment.from_env()


class DeploymentTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "test.db"

    async def bot(self, **settings):
        config = worker_config(self.path, **settings)
        bot = await self.enterAsyncContext(Cosmic(deployment=config))
        bot._connection.application_id = APP_ID
        self.sync = self.enterContext(patch.object(bot.tree, "sync", AsyncMock(return_value=[])))
        self.fetch = self.enterContext(
            patch.object(bot.tree, "fetch_commands", AsyncMock(return_value=[]))
        )
        return bot

    async def test_default_startup_only_reads_registrations(self):
        bot = await self.bot()
        with self.assertLogs("cosmic", level="INFO") as logs:
            await bot.setup_hook()
        self.fetch.assert_awaited_once_with(guild=None)
        self.sync.assert_not_awaited()
        self.assertIn(
            "scope=global mode=verify local_roots=75 remote_roots=0 missing=75",
            "\n".join(logs.output),
        )

    async def test_refuses_sync_for_wrong_application_before_work(self):
        bot = await self.bot(COMMAND_SYNC_MODE="global", EXPECTED_APPLICATION_ID=str(APP_ID + 1))
        with self.assertRaisesRegex(DeploymentError, "does not match EXPECTED_APPLICATION_ID"):
            await bot.setup_hook()
        self.assertFalse(self.path.exists())
        self.fetch.assert_not_awaited()
        self.sync.assert_not_awaited()

    async def test_read_only_mode_warns_about_endpoint_and_verify_failure(self):
        bot = await self.bot()
        bot._application = SimpleNamespace(interactions_endpoint_url="https://example.test/private")
        self.fetch.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"),
            {"code": 50001, "message": "Missing Access"},
        )
        with self.assertLogs("cosmic", level="WARNING") as logs:
            await bot.setup_hook()
        output = "\n".join(logs.output)
        self.assertIn("event=interactions_endpoint_configured", output)
        self.assertIn("event=command_read_failed", output)
        self.assertNotIn("https://example.test/private", output)
        self.sync.assert_not_awaited()

    async def test_guild_sync_is_scoped_to_the_dedicated_guild(self):
        bot = await self.bot(
            COMMAND_SYNC_MODE="guild",
            EXPECTED_APPLICATION_ID=str(APP_ID),
            TEST_GUILD_ID=str(TEST_GUILD),
        )

        async def guilds(**kwargs):
            self.assertEqual(kwargs, {"limit": 2, "with_counts": False})
            yield SimpleNamespace(id=TEST_GUILD)

        with patch.object(bot, "fetch_guilds", guilds):
            await bot.setup_hook()
        guild = discord.Object(id=TEST_GUILD)
        self.fetch.assert_awaited_once_with(guild=guild)
        self.sync.assert_awaited_once_with(guild=guild)
        self.assertEqual(len(bot.tree.get_commands(guild=guild)), 75)

    async def test_guild_sync_refuses_application_in_another_guild(self):
        bot = await self.bot(
            COMMAND_SYNC_MODE="guild",
            EXPECTED_APPLICATION_ID=str(APP_ID),
            TEST_GUILD_ID=str(TEST_GUILD),
        )

        async def guilds(**kwargs):
            yield SimpleNamespace(id=TEST_GUILD)
            yield SimpleNamespace(id=TEST_GUILD + 1)

        with patch.object(bot, "fetch_guilds", guilds):
            with self.assertRaisesRegex(DeploymentError, "exactly TEST_GUILD_ID"):
                await bot.setup_hook()
        self.fetch.assert_not_awaited()
        self.sync.assert_not_awaited()

    async def test_never_bulk_deletes_unknown_roots(self):
        bot = await self.bot(COMMAND_SYNC_MODE="global", EXPECTED_APPLICATION_ID=str(APP_ID))
        self.fetch.return_value = [
            discord.app_commands.AppCommand(
                data={
                    "id": "1",
                    "application_id": str(APP_ID),
                    "type": 2,
                    "name": "External menu",
                    "description": "",
                },
                state=bot._connection,
            )
        ]
        with self.assertRaisesRegex(DeploymentError, "unrecognized command roots"):
            await bot.setup_hook()
        self.sync.assert_not_awaited()

    async def test_matching_inventory_does_not_write(self):
        bot = await self.bot(COMMAND_SYNC_MODE="global", EXPECTED_APPLICATION_ID=str(APP_ID))

        async def fetch(**kwargs):
            return [
                discord.app_commands.AppCommand(
                    data=dict(cmd.to_dict(bot.tree), id=str(i), application_id=str(APP_ID)),
                    state=bot._connection,
                )
                for i, cmd in enumerate(bot.tree.get_commands(), 1)
            ]

        self.fetch.side_effect = fetch
        with self.assertLogs("cosmic", level="INFO") as logs:
            await bot.setup_hook()
        self.assertIn("event=command_sync_skipped", "\n".join(logs.output))
        self.sync.assert_not_awaited()

    async def test_failed_inventory_read_never_syncs(self):
        bot = await self.bot(COMMAND_SYNC_MODE="global", EXPECTED_APPLICATION_ID=str(APP_ID))
        self.fetch.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="Forbidden"),
            {"code": 50001, "message": "Missing Access"},
        )
        with (
            self.assertLogs("cosmic", level="WARNING"),
            self.assertRaisesRegex(DeploymentError, "could not be read"),
        ):
            await bot.setup_hook()
        self.sync.assert_not_awaited()

    async def test_test_application_endpoint_blocks_explicit_sync(self):
        bot = await self.bot(COMMAND_SYNC_MODE="global", EXPECTED_APPLICATION_ID=str(APP_ID))
        bot._application = SimpleNamespace(interactions_endpoint_url="https://example.test/private")
        with self.assertRaisesRegex(DeploymentError, "Interactions Endpoint URL"):
            await bot.setup_hook()
        self.sync.assert_not_awaited()

    async def test_preflight_checks_db_without_initializing_it(self):
        self.assertEqual(
            database_health(self.path, allow_new=True)["status"], "new_database_allowed"
        )
        self.assertFalse(self.path.exists())
        db = await Store(self.path).open()
        self.addAsyncCleanup(db.close)
        self.assertEqual(
            database_health(self.path, allow_new=False),
            {"status": "ok", "version": len(MIGRATIONS)},
        )
        with closing(sqlite3.connect(self.path)) as check:
            check.execute("INSERT INTO ticket_transcripts(ticket,filename) VALUES(1,'test')")
            check.commit()
        self.assertEqual(
            database_health(self.path, allow_new=False)["status"], "foreign_key_check_failed"
        )

    async def test_preflight_reports_credential_presence_without_logging_value(self):
        db = await Store(self.path).open()
        await db.close()
        output = io.StringIO()
        with (
            patch.dict(
                os.environ,
                {"DISCORD_TOKEN": "fixture-secret", "DATABASE_PATH": str(self.path)},
                clear=True,
            ),
            patch("sys.argv", ["health"]),
            redirect_stdout(output),
        ):
            self.assertEqual(health_main(), 0)
        self.assertNotIn("fixture-secret", output.getvalue())
        report = json.loads(output.getvalue())
        self.assertTrue(report["token_configured"])
        self.assertEqual(report["live_discord"], "unchecked")

    async def test_sigterm_closes_client_and_database_before_unlock(self):
        path = self.path
        lock_path = path.with_suffix(".db.lock")
        entered = asyncio.Event()
        cancelled = asyncio.Event()
        test = self

        class Worker:
            async def __aenter__(self):
                self.db = await Store(path).open()

            async def __aexit__(self, *args):
                test.assertTrue(cancelled.is_set())
                with lock_path.open("r") as lock:
                    with test.assertRaises(BlockingIOError):
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                await self.db.close()

            async def start(self, token):
                entered.set()
                try:
                    await asyncio.Future()
                finally:
                    cancelled.set()

        worker = Worker()
        worker.db = SimpleNamespace(path=path)
        with self.assertLogs("cosmic", level="INFO") as logs:
            task = asyncio.create_task(run_worker(worker, "fixture"))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                os.kill(os.getpid(), signal.SIGTERM)
                await asyncio.wait_for(task, 2)
            finally:
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        self.assertIn("event=shutdown_complete", "\n".join(logs.output))
        with lock_path.open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
