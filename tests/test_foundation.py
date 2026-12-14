import tempfile
import unittest
from pathlib import Path

from core.storage import Store
from main import Cosmic


class Foundation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "cosmic.db"

    async def test_restart_isolation(self):
        db = await Store(self.path).open()
        try:
            await db.put(7, "general", "prefix", "?")
        finally:
            await db.close()
        db = await Store(self.path).open()
        try:
            self.assertEqual(await db.get(7, "general", "prefix"), "?")
            self.assertIsNone(await db.get(8, "general", "prefix"))
        finally:
            await db.close()

    async def test_registered(self):
        async with Cosmic(self.path) as bot:
            await bot.load_project()
            for name in ("help", "prefix"):
                self.assertIsNotNone(bot.get_command(name))
                self.assertIsNotNone(bot.tree.get_command(name))
            self.assertLessEqual(len(bot.tree.get_commands()), 100)
            for app in bot.tree.get_commands():
                app.to_dict(bot.tree)

    async def test_startup_sync_payload(self):
        from unittest.mock import AsyncMock, patch

        with patch.dict(
            "os.environ",
            {"COMMAND_SYNC_MODE": "global", "EXPECTED_APPLICATION_ID": "42", "TEST_GUILD_ID": ""},
        ):
            worker = Cosmic(self.path)
        async with worker as bot:
            bot._connection.application_id = 42

            async def sync(application_id, *, payload):
                self.assertEqual(application_id, 42)
                self.assertIn("dashboard", {c["name"] for c in payload})
                self.assertLessEqual(len(payload), 100)

                def check(node):
                    options = node.get("options", [])
                    self.assertLessEqual(len(options), 25)
                    self.assertEqual(len(options), len({o["name"] for o in options}))
                    for option in options:
                        check(option)

                for root in payload:
                    check(root)
                return [dict(c, id=str(i), application_id="42") for i, c in enumerate(payload, 1)]

            with (
                patch.object(bot.tree, "fetch_commands", AsyncMock(return_value=[])),
                patch.object(bot.http, "bulk_upsert_global_commands", side_effect=sync) as upload,
            ):
                await bot.setup_hook()
                upload.assert_called_once()
