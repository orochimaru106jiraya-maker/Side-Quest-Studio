import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from core.backup import snapshot
from core.health import database_health
from core.storage import MIGRATIONS, Store


class BackupTests(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_export_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(path)
            conn.executescript(MIGRATIONS[0] + "PRAGMA user_version=1;")
            conn.execute("INSERT INTO settings VALUES(1,'welcome','message',?)", ('"Hi {user}"',))
            conn.commit()
            conn.close()
            db = await Store(path).open()
            try:
                self.assertEqual(await db.get(1, "welcome", "message"), "Hi {user}")
                out = snapshot(path, Path(tmp) / "copy.db")
                with self.assertRaises(FileExistsError):
                    snapshot(path, out)
            finally:
                await db.close()
            restored = await Store(snapshot(out, Path(tmp) / "new.db")).open()
            try:
                self.assertEqual(await restored.get(1, "welcome", "message"), "Hi {user}")
            finally:
                await restored.close()

    async def test_every_schema_preserves_settings_and_restores_progression(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        health = {"status": "ok", "version": len(MIGRATIONS)}
        for version in range(1, len(MIGRATIONS) + 1):
            with self.subTest(version=version):
                path = tmp / f"v{version}.db"
                with closing(sqlite3.connect(path)) as conn:
                    conn.executescript("\n".join(MIGRATIONS[:version]))
                    conn.execute(f"PRAGMA user_version={version}")
                    conn.execute("INSERT INTO settings VALUES(11,'marker','x','42')")
                    conn.commit()
                db = await Store(path).open()
                try:
                    self.assertEqual(await db.get(11, "marker", "x"), 42)
                    self.assertEqual((await db.one("PRAGMA integrity_check"))[0], "ok")
                    self.assertFalse(await db.rows("PRAGMA foreign_key_check"))
                    await db.execute(
                        "INSERT INTO member_progress(guild,member,chat) VALUES(11,12,13)"
                    )
                    await db.execute(
                        "INSERT INTO xp_periods VALUES(11,12,'monthly','2026-12-01',13,0)"
                    )
                    exported = snapshot(path, tmp / f"v{version}.copy.db")
                finally:
                    await db.close()
                self.assertEqual(database_health(path, allow_new=False), health)
                backups = list((tmp / "backups").glob(f"{path.name}.v{version}.*.db"))
                self.assertEqual(len(backups), int(version < len(MIGRATIONS)))
                restored = snapshot(exported, tmp / f"v{version}.restored.db")
                self.assertEqual(database_health(restored, allow_new=False), health)
                with closing(sqlite3.connect(restored)) as conn:
                    row = conn.execute(
                        "SELECT p.chat,b.chat FROM member_progress p JOIN xp_periods b USING(guild,member)"
                    ).fetchone()
                    self.assertEqual(row, (13, 13))
