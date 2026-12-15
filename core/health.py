"""Read-only local deployment preflight for the Discord worker."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing

import discord
from dotenv import load_dotenv

from core.deployment import ROOT, Deployment, DeploymentError, configured_token
from core.storage import MIGRATIONS, SECTION_TABLE

TABLES = set(SECTION_TABLE.values()) | {
    "settings",
    "history",
    "warnings",
    "ticket_categories",
    "ticket_panels",
    "tickets",
    "ticket_transcripts",
    "command_permission_rules",
    "voice_rooms",
    "voice_operations",
    "member_progress",
    "xp_periods",
    "giveaways",
    "giveaway_entries",
}


def database_health(path, *, allow_new):
    if not path.exists():
        parent = next(ancestor for ancestor in path.parents if ancestor.exists())
        if allow_new and parent.is_dir() and os.access(parent, os.W_OK | os.X_OK):
            return {"status": "new_database_allowed"}
        return {"status": "missing"}
    if not path.is_file():
        return {"status": "invalid_path"}
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != len(MIGRATIONS):
                return {
                    "status": "schema_mismatch",
                    "version": version,
                    "expected": len(MIGRATIONS),
                }
            tables = {
                row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            missing = TABLES - tables
            if missing:
                return {"status": "missing_tables", "tables": sorted(missing)}
            if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                return {"status": "integrity_failed"}
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                return {"status": "foreign_key_check_failed"}
    except (OSError, sqlite3.Error) as exc:
        return {"status": "unreadable", "error": type(exc).__name__}
    return {"status": "ok", "version": version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--allow-new-database",
        action="store_true",
        help="Accept a missing database during fresh staging setup. The check does not create it.",
    )
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    try:
        config = Deployment.from_env()
    except DeploymentError as exc:
        print(json.dumps({"status": "blocked", "configuration": str(exc)}))
        return 1

    token_present = bool(configured_token())
    database = database_health(config.database, allow_new=args.allow_new_database)
    passed = token_present and database["status"] in {"ok", "new_database_allowed"}
    print(
        json.dumps(
            {
                "status": "ok" if passed else "blocked",
                "token_configured": token_present,
                "database": database,
                "python": sys.version.split()[0],
                "discord_py": discord.__version__,
                "platform": config.platform,
                "revision": config.revision,
                "command_sync_mode": config.sync_mode,
                "live_discord": "unchecked",
            },
            sort_keys=True,
        )
    )
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
