"""Guild-scoped storage. schema_version tracks additive migrations."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from core.backup import snapshot

MIGRATIONS = [
    """
    CREATE TABLE settings(guild INTEGER, section TEXT, key TEXT, value TEXT NOT NULL,
        PRIMARY KEY(guild, section, key));
    CREATE TABLE history(id INTEGER PRIMARY KEY, guild INTEGER NOT NULL, actor INTEGER,
        action TEXT NOT NULL, target INTEGER, reason TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX history_lookup ON history(guild,target,id);
    CREATE TABLE warnings(id INTEGER PRIMARY KEY, guild INTEGER, member INTEGER, actor INTEGER,
        reason TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP);
    """,
    """
    CREATE TABLE ticket_categories(guild INTEGER, name TEXT, staff INTEGER NOT NULL, parent INTEGER NOT NULL,
        welcome TEXT NOT NULL, one_open INTEGER NOT NULL, PRIMARY KEY(guild,name));
    CREATE TABLE ticket_panels(message INTEGER PRIMARY KEY, guild INTEGER NOT NULL, categories TEXT NOT NULL, style TEXT NOT NULL);
    CREATE TABLE tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, guild INTEGER NOT NULL, channel INTEGER UNIQUE,
        creator INTEGER NOT NULL, staff INTEGER NOT NULL, category TEXT NOT NULL, claimed INTEGER,
        created TEXT DEFAULT CURRENT_TIMESTAMP, closed TEXT, status TEXT NOT NULL, reason TEXT, transcript TEXT);
    CREATE INDEX tickets_creator ON tickets(guild,creator,status);
    """,
]


# Only these developer-defined identifiers can be interpolated into SQL.
SECTION_TABLE = {
    "general": "guild_configuration",
    "autoroles": "auto_roles",
    "role_panels": "reaction_roles",
    "welcome": "welcome_configuration",
    "goodbye": "goodbye_configuration",
    "security": "antinuke_configuration",
    "whitelist": "whitelists",
    "extraowners": "extra_owners",
    "automod": "automod_configuration",
    "badwords": "blacklisted_words",
    "command_roles": "permission_settings",
    "emergency_staff": "staff_configuration",
    "logs": "logging_channels",
    "media": "media_configuration",
    "notifications": "notification_subscriptions",
    "vanity": "vanity_roles",
    "react": "automatic_reactions",
    "afk": "afk_users",
    "temp_roles": "temporary_roles",
}
MIGRATIONS.append(
    "\n".join(
        f"CREATE TABLE {table}(guild INTEGER NOT NULL, section TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(guild,section,key));"
        f"INSERT INTO {table} SELECT * FROM settings WHERE section='{section}';"
        f"DELETE FROM settings WHERE section='{section}';"
        for section, table in SECTION_TABLE.items()
    )
)
MIGRATIONS.append("""
    CREATE TABLE ticket_transcripts(ticket INTEGER PRIMARY KEY REFERENCES tickets(id),
        filename TEXT NOT NULL, exported TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    INSERT INTO ticket_transcripts(ticket,filename) SELECT id,transcript FROM tickets WHERE transcript IS NOT NULL;
""")


MIGRATIONS.append("""
    CREATE TABLE command_permission_rules (
        guild INTEGER NOT NULL,
        command TEXT NOT NULL,
        policy TEXT CHECK(policy IN ('native', 'roles', 'administrator', 'owner')),
        roles TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(roles) AND json_type(roles)='array'),
        enabled INTEGER CHECK(enabled IN (0, 1)),
        admin_bypass INTEGER CHECK(admin_bypass IN (0, 1)),
        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        updated_by INTEGER,
        PRIMARY KEY(guild,command)
    );
    INSERT INTO command_permission_rules(guild,command,policy,roles)
    SELECT guild,key,'roles',value FROM permission_settings
    WHERE section='command_roles' AND json_array_length(value)>0;
""")


MIGRATIONS.append("""
    CREATE INDEX warnings_guild_member ON warnings(guild,member,id);
    CREATE TABLE voice_rooms (
        channel INTEGER PRIMARY KEY, guild INTEGER NOT NULL, owner INTEGER NOT NULL,
        private_base TEXT CHECK(private_base IS NULL OR json_valid(private_base))
    );
    CREATE INDEX voice_rooms_guild ON voice_rooms(guild);
    CREATE TABLE giveaways (
        message INTEGER PRIMARY KEY, guild INTEGER NOT NULL, channel INTEGER NOT NULL,
        host INTEGER NOT NULL, prize TEXT NOT NULL, ends INTEGER NOT NULL,
        winner_count INTEGER NOT NULL CHECK(winner_count BETWEEN 1 AND 10),
        closed INTEGER NOT NULL DEFAULT 0 CHECK(closed IN (0,1)),
        draws TEXT NOT NULL DEFAULT '[]' CHECK(json_valid(draws) AND json_type(draws)='array'),
        publish_after INTEGER
    );
    CREATE INDEX giveaways_due ON giveaways(closed,ends);
    CREATE INDEX giveaways_publish ON giveaways(publish_after) WHERE publish_after IS NOT NULL;
    CREATE TABLE giveaway_entries (
        message INTEGER NOT NULL REFERENCES giveaways(message) ON DELETE CASCADE,
        member INTEGER NOT NULL,
        PRIMARY KEY(message,member)
    );
""")


MIGRATIONS.append("""
    ALTER TABLE command_permission_rules ADD COLUMN allowed_channels TEXT NOT NULL DEFAULT '[]'
        CHECK(json_valid(allowed_channels) AND json_type(allowed_channels)='array');
    ALTER TABLE command_permission_rules ADD COLUMN denied_channels TEXT NOT NULL DEFAULT '[]'
        CHECK(json_valid(denied_channels) AND json_type(denied_channels)='array');
    ALTER TABLE command_permission_rules ADD COLUMN prefix_enabled INTEGER CHECK(prefix_enabled IN (0, 1));
    ALTER TABLE command_permission_rules ADD COLUMN slash_enabled INTEGER CHECK(slash_enabled IN (0, 1));
""")


MIGRATIONS.append("""
    ALTER TABLE voice_rooms ADD COLUMN lobby INTEGER;
    ALTER TABLE voice_rooms ADD COLUMN configuration TEXT NOT NULL DEFAULT '{}';
    ALTER TABLE voice_rooms ADD COLUMN controls TEXT NOT NULL DEFAULT '{}';
    CREATE INDEX voice_rooms_owner ON voice_rooms(guild,lobby,owner);
""")


MIGRATIONS.append("""
    ALTER TABLE voice_rooms ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE voice_operations (
        guild INTEGER NOT NULL, slot TEXT NOT NULL, token TEXT NOT NULL UNIQUE,
        kind TEXT NOT NULL, channel INTEGER, data TEXT NOT NULL CHECK(json_valid(data)),
        attempts INTEGER NOT NULL DEFAULT 0, retry_at INTEGER NOT NULL DEFAULT 0,
        error TEXT, created_at INTEGER NOT NULL DEFAULT (unixepoch()),
        PRIMARY KEY(guild,slot)
    );
    INSERT INTO settings(guild,section,key,value)
        SELECT guild,'voice_receipts',CAST(channel AS TEXT),json_object('lobby',lobby,'owner',owner)
        FROM voice_rooms;
""")


MIGRATIONS.append("""
    CREATE TABLE member_progress (
        guild INTEGER NOT NULL, member INTEGER NOT NULL,
        chat INTEGER NOT NULL DEFAULT 0, voice INTEGER NOT NULL DEFAULT 0,
        chat_level INTEGER NOT NULL DEFAULT 0, voice_level INTEGER NOT NULL DEFAULT 0,
        combined_level INTEGER NOT NULL DEFAULT 0, voice_seconds INTEGER NOT NULL DEFAULT 0,
        last_message INTEGER NOT NULL DEFAULT 0, last_chat INTEGER NOT NULL DEFAULT 0,
        digest TEXT, PRIMARY KEY(guild,member)
    );
    CREATE TABLE xp_periods (
        guild INTEGER NOT NULL, member INTEGER NOT NULL,
        period TEXT NOT NULL CHECK(period IN ('weekly','monthly')), starts TEXT NOT NULL,
        chat INTEGER NOT NULL, voice INTEGER NOT NULL,
        PRIMARY KEY(guild,member,period,starts),
        FOREIGN KEY(guild,member) REFERENCES member_progress(guild,member) ON DELETE CASCADE
    );
    CREATE INDEX xp_period_lookup ON xp_periods(guild,period,starts);
""")


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = asyncio.Lock()

    async def open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path, isolation_level=None)
        self.conn.row_factory = aiosqlite.Row
        try:
            await self.conn.execute("PRAGMA journal_mode=WAL")
            await self.conn.execute("PRAGMA foreign_keys=ON")
            version = (await self.one("PRAGMA user_version"))[0]
            if version > len(MIGRATIONS):
                raise RuntimeError("This database requires a newer bot version.")
            if 0 < version < len(MIGRATIONS):
                stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                dest = self.path.parent / "backups" / f"{self.path.name}.v{version}.{stamp}.db"
                await asyncio.to_thread(snapshot, self.path, dest)
            for index, sql in enumerate(MIGRATIONS[version:], version + 1):
                await self.conn.executescript(
                    f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={index};\nCOMMIT;"
                )
        except BaseException:
            await self.conn.close()
            raise
        return self

    async def close(self):
        await self.conn.close()

    async def execute(self, sql, *params):
        async with self.conn.execute(sql, params) as cur:
            return cur.rowcount

    async def transaction(self, *statements):
        """Run related writes on an isolated connection so other tasks cannot join the transaction."""
        async with aiosqlite.connect(self.path, isolation_level=None) as connection:
            await connection.execute("PRAGMA foreign_keys=ON")
            await connection.execute("BEGIN IMMEDIATE")
            for sql, *params in statements:
                await connection.execute(sql, params)
            await connection.commit()

    async def rows(self, sql, *params):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchall()

    async def one(self, sql, *params):
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def clear(self, guild, section, pattern="%"):
        table = SECTION_TABLE.get(section, "settings")
        return await self.execute(
            f"DELETE FROM {table} WHERE guild=? AND section=? AND key LIKE ?",
            guild,
            section,
            pattern,
        )

    async def get(self, guild, section, key, default=None):
        table = SECTION_TABLE.get(section, "settings")
        row = await self.one(
            f"SELECT value FROM {table} WHERE guild=? AND section=? AND key=?",
            guild,
            section,
            str(key),
        )
        return json.loads(row[0]) if row else default

    async def put(self, guild, section, key, value):
        await self.put_many(guild, section, {key: value})

    async def put_many(self, guild, section, values):
        if not values:
            return
        table = SECTION_TABLE.get(section, "settings")
        slots = ",".join("(?,?,?,?)" for _ in values)
        parameters = [
            field
            for key, value in values.items()
            for field in (guild, section, str(key), json.dumps(value))
        ]
        await self.execute(
            f"INSERT INTO {table} VALUES {slots} "
            "ON CONFLICT(guild,section,key) DO UPDATE SET value=excluded.value",
            *parameters,
        )

    async def drop(self, guild, section, key):
        table = SECTION_TABLE.get(section, "settings")
        return await self.execute(
            f"DELETE FROM {table} WHERE guild=? AND section=? AND key=?",
            guild,
            section,
            str(key),
        )

    async def entries(self, guild, section):
        table = SECTION_TABLE.get(section, "settings")
        return {
            r[0]: json.loads(r[1])
            for r in await self.rows(
                f"SELECT key,value FROM {table} WHERE guild=? AND section=? ORDER BY key",
                guild,
                section,
            )
        }

    async def jobs(self, guild, section):
        """Isolate broken scheduled records. Authorization settings still fail closed."""
        table = SECTION_TABLE.get(section, "settings")
        jobs = {}
        for row in await self.rows(
            f"SELECT key,value FROM {table} WHERE guild=? AND section=?", guild, section
        ):
            try:
                jobs[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                logging.getLogger(__name__).warning(
                    "event=invalid_job guild=%s section=%s", guild, section
                )
        return jobs

    async def audit(self, guild, actor, action, target=None, reason=None):
        await self.execute(
            "INSERT INTO history(guild,actor,action,target,reason) VALUES(?,?,?,?,?)",
            guild,
            actor,
            action,
            target,
            reason,
        )
