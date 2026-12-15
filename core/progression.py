"""Guild XP ledgers. The single worker serializes config and award batches per guild."""

import asyncio
import hashlib
import json
import logging
import random
import re
from datetime import timedelta
from math import isqrt
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands

from core.access import require, self_role_ok

log = logging.getLogger("cosmic")
TRACKS = ("chat", "voice", "combined")
DEFAULTS = {
    "chat_enabled": False,
    "minimum": 10,
    "maximum": 20,
    "cooldown": 60,
    "length": 4,
    "repeat": 300,
    "chat_multiplier": 100,
    "voice_enabled": False,
    "interval": 300,
    "voice_xp": 20,
    "minimum_people": 2,
    "voice_multiplier": 100,
    "step": 100,
    "curve": "quadratic",
    "combined": True,
    "page_size": 10,
    "board": "weekly",
    "announce": None,
    "message": "{member} reached {track} level {level} with {xp} XP!",
    "channels": [],
    "roles": [],
    "rewards": {},
}


def level_for(xp, cfg):
    units = xp // cfg["step"]
    return isqrt(units) if cfg["curve"] == "quadratic" else units


def levels(chat, voice, cfg):
    return tuple(level_for(points, cfg) for points in (chat, voice, chat + voice))


def buckets(now, cfg):
    local = now.astimezone(ZoneInfo(cfg["timezone"])).date()
    return {
        "weekly": (local - timedelta(days=local.weekday())).isoformat(),
        "monthly": local.replace(day=1).isoformat(),
    }


def excluded(member, channel, cfg):
    ids = {channel.id, getattr(channel, "category_id", None)}
    if isinstance(channel, discord.Thread):
        ids.add(channel.parent_id)
        if channel.parent:
            ids.add(channel.parent.category_id)
    return bool(
        ids.intersection(cfg["channels"]) or any(r.id in cfg["roles"] for r in member.roles)
    )


def chat_digest(message, cfg, prefix):
    text = " ".join(message.content.casefold().split())
    if (
        not text
        or len(text) < cfg["length"]
        or message.content.startswith((prefix, "/"))
        or message.webhook_id
        or message.is_system()
        or message.author.bot
        or excluded(message.author, message.channel, cfg)
    ):
        return None
    return hashlib.sha256(text.encode()).hexdigest()


def participants(guild, cfg):
    """Only count other eligible, present listeners towards the minimum."""
    for room in guild.voice_channels:
        if room == guild.afk_channel:
            continue
        eligible = []
        for member in room.members:
            state = member.voice
            if (
                not member.bot
                and state
                and state.channel == room
                and not state.self_deaf
                and not state.deaf
                and not state.afk
                and not excluded(member, room, cfg)
            ):
                eligible.append(member)
        if len(eligible) >= cfg["minimum_people"]:
            for member in eligible:
                yield member, room.id


async def reward_allowed(db, role):
    self_role_ok(role)
    guild = role.guild
    rid = role.id
    require(
        not role.managed and not role.is_default() and guild.me.top_role > role,
        "Choose a regular reward role below my highest role.",
    )
    # Native permission bits alone cannot identify ticket, voice or command authority.
    privileged = await db.one(
        """
        SELECT 1 FROM command_permission_rules, json_each(roles) WHERE guild=? AND json_each.value=?
        UNION ALL SELECT 1 FROM ticket_categories WHERE guild=? AND staff=?
        UNION ALL SELECT 1 FROM tickets WHERE guild=? AND staff=? AND status!='deleted'
        UNION ALL SELECT 1 FROM voice_rooms, json_each(configuration, '$.staff')
            WHERE guild=? AND json_each.value=?
        UNION ALL SELECT 1 FROM settings AS s, json_each(s.value,'$.staff') AS j
            WHERE s.guild=? AND section='voice_lobbies' AND j.value=?
        LIMIT 1""",
        *([guild.id, rid] * 5),
    )
    require(
        not privileged and await db.get(guild.id, "security", "emergency_role") != rid,
        "Choose a dedicated reward role without staff or command access.",
    )
    for section, key in (("ignore", f"role/{rid}"), ("media_bypass", rid), ("word_bypass", rid)):
        require(not await db.get(guild.id, section, key), "Reward roles cannot bypass moderation.")


class Progression:
    def __init__(self, bot):
        self.bot, self.db = bot, bot.db
        self.locks = [asyncio.Lock() for _ in range(32)]
        self.sessions = {}

    def lock(self, gid):
        return self.locks[gid % len(self.locks)]

    async def config(self, gid):
        return (
            DEFAULTS
            | {"timezone": self.bot.zone.key}
            | await self.db.get(gid, "leveling", "config", {})
        )

    async def configure(self, gid, actor, *, mutate=None, **changes):
        async with self.lock(gid):
            old = await self.config(gid)
            if mutate:
                changes.update(mutate(old))
            cfg = old | {key: value for key, value in changes.items() if value is not None}
            require(cfg["minimum"] <= cfg["maximum"], "The minimum cannot exceed the maximum.")
            writes = []
            if (cfg["step"], cfg["curve"]) != (old["step"], old["curve"]):
                for row in await self.db.rows(
                    "SELECT member,chat,voice FROM member_progress WHERE guild=?", gid
                ):
                    writes.append(
                        (
                            "UPDATE member_progress SET chat_level=?,voice_level=?,combined_level=? WHERE guild=? AND member=?",
                            *levels(row["chat"], row["voice"], cfg),
                            gid,
                            row["member"],
                        )
                    )
            writes.append(
                (
                    "INSERT INTO settings VALUES(?,'leveling','config',?) "
                    "ON CONFLICT(guild,section,key) DO UPDATE SET value=excluded.value",
                    gid,
                    json.dumps(cfg),
                )
            )
            writes.append(
                (
                    "INSERT INTO history(guild,actor,action,reason) VALUES(?,?,'level settings',?)",
                    gid,
                    actor,
                    ", ".join(changes),
                )
            )
            await self.db.transaction(*writes)
            if any(
                old[k] != cfg[k]
                for k in ("channels", "roles", "interval", "voice_enabled", "minimum_people")
            ):
                self.sessions.pop(gid, None)
            return cfg

    async def award(self, gid, cfg, now, track, awards):
        """Called under the guild lock. Commit totals and both period buckets together."""
        writes, notices = [], []
        periods = buckets(now, cfg)
        for member, points, mid, digest in awards:
            row = await self.db.one(
                "SELECT * FROM member_progress WHERE guild=? AND member=?", gid, member.id
            )
            chat, voice = (row["chat"], row["voice"]) if row else (0, 0)
            previous = levels(chat, voice, cfg)
            stamp = int(now.timestamp())
            if track == "chat":
                if row and (
                    mid <= row["last_message"]
                    or stamp - row["last_chat"] < cfg["cooldown"]
                    or (digest == row["digest"] and stamp - row["last_chat"] < cfg["repeat"])
                ):
                    continue
                chat += points
            else:
                voice += points
            current = levels(chat, voice, cfg)
            writes.append(
                (
                    """
                INSERT INTO member_progress(guild,member,chat,voice,chat_level,voice_level,combined_level,
                    voice_seconds,last_message,last_chat,digest) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(guild,member) DO UPDATE SET chat=excluded.chat,voice=excluded.voice,
                    chat_level=excluded.chat_level,voice_level=excluded.voice_level,
                    combined_level=excluded.combined_level,voice_seconds=voice_seconds+excluded.voice_seconds,
                    last_message=excluded.last_message,last_chat=excluded.last_chat,digest=excluded.digest""",
                    gid,
                    member.id,
                    chat,
                    voice,
                    *current,
                    cfg["interval"] if track == "voice" else 0,
                    mid or (row["last_message"] if row else 0),
                    stamp if mid else (row["last_chat"] if row else 0),
                    digest or (row["digest"] if row else None),
                )
            )
            for period, start in periods.items():
                writes.append(
                    (
                        """
                    INSERT INTO xp_periods VALUES(?,?,?,?,?,?)
                    ON CONFLICT(guild,member,period,starts) DO UPDATE SET
                        chat=chat+excluded.chat, voice=voice+excluded.voice""",
                        gid,
                        member.id,
                        period,
                        start,
                        points if track == "chat" else 0,
                        points if track == "voice" else 0,
                    )
                )
            for name, old, new, total in zip(
                TRACKS, previous, current, (chat, voice, chat + voice), strict=True
            ):
                if new > old and (name != "combined" or cfg["combined"]):
                    notices.append((member, name, old, new, total))
        if writes:
            # Bound rolling storage without allowing a late event to replace a newer bucket.
            for period, start in periods.items():
                writes.append(
                    (
                        "DELETE FROM xp_periods WHERE guild=? AND period=? AND starts<date(?, '-65 days')",
                        gid,
                        period,
                        start,
                    )
                )
            await self.db.transaction(*writes)
        return notices

    async def chat(self, message):
        gid = message.guild.id
        async with self.lock(gid):
            cfg = await self.config(gid)
            if not cfg["chat_enabled"]:
                return
            digest = chat_digest(message, cfg, await self.bot.get_prefix(message))
            if not digest:
                return
            amount = max(
                1, random.randint(cfg["minimum"], cfg["maximum"]) * cfg["chat_multiplier"] // 100
            )
            notices = await self.award(
                gid, cfg, message.created_at, "chat", [(message.author, amount, message.id, digest)]
            )
        await self.deliver(cfg, notices)

    async def sample(self, guild, clock, now):
        gid = guild.id
        # A disconnect or configuration change detaches this session, including
        # samples queued for the lock and those already committing an award.
        previous = self.sessions.setdefault(gid, {})
        async with self.lock(gid):
            cfg = await self.config(gid)
            if self.sessions.get(gid) is not previous:
                return
            if guild.unavailable or not cfg["voice_enabled"]:
                self.sessions.pop(gid, None)
                return
            active, awards = {}, []
            for member, cid in participants(guild, cfg):
                channel, start = previous.get(member.id, (cid, clock))
                if channel != cid:
                    start = clock
                if clock - start >= cfg["interval"]:
                    points = max(1, cfg["voice_xp"] * cfg["voice_multiplier"] // 100)
                    awards.append((member, points, None, None))
                    start = max(clock - 15, start + cfg["interval"])
                active[member.id] = (cid, start)
            notices = await self.award(gid, cfg, now, "voice", awards) if awards else []
            previous.clear()
            previous.update(active)
        await self.deliver(cfg, notices)

    async def deliver(self, cfg, notices):
        for member, track, old, new, xp in notices:
            guild = member.guild
            for key, rid in cfg["rewards"].items():
                kind, threshold = key.split("/")
                if kind != track or not old < int(threshold) <= new:
                    continue
                try:
                    role = guild.get_role(rid)
                    if role in member.roles:
                        continue
                    require(
                        not await self.db.get(guild.id, "security", "emergency", False),
                        "Role grants paused.",
                    )
                    await reward_allowed(self.db, role)
                    require(
                        member.id != guild.owner_id and guild.me.top_role > member.top_role,
                        "Member exceeds my role hierarchy.",
                    )
                    await member.add_roles(role, reason=f"{track} level {threshold}")
                except (commands.CheckFailure, discord.DiscordException, OSError) as exc:
                    log.warning(
                        "event=level_reward_skipped guild=%s role=%s error=%s",
                        guild.id,
                        rid,
                        type(exc).__name__,
                    )
            if cfg["announce"] and (channel := guild.get_channel(cfg["announce"])):
                fields = dict(member=member.mention, track=track, level=str(new), xp=str(xp))
                text = re.sub(
                    r"\{(member|track|level|xp)\}", lambda match: fields[match[1]], cfg["message"]
                )
                try:
                    await channel.send(text[:2000], allowed_mentions=discord.AllowedMentions.none())
                except (discord.DiscordException, OSError) as exc:
                    log.warning(
                        "event=level_announcement_failed guild=%s error=%s",
                        guild.id,
                        type(exc).__name__,
                    )

    async def rankings(self, gid, track, period, now, cfg):
        require(
            track in TRACKS and (track != "combined" or cfg["combined"]),
            "Choose an enabled leaderboard.",
        )
        require(period in ("weekly", "monthly", "all-time"), "Choose a valid period.")
        source = "p" if period == "all-time" else "b"
        points = f"{source}.{track}" if track != "combined" else f"({source}.chat+{source}.voice)"
        join = (
            ""
            if period == "all-time"
            else "JOIN xp_periods b ON p.guild=b.guild AND p.member=b.member AND b.period=? AND b.starts=?"
        )
        args = () if period == "all-time" else (period, buckets(now, cfg)[period])
        return await self.db.rows(
            f"SELECT p.member,{points} AS xp,p.{track}_level AS level "
            f"FROM member_progress p {join} WHERE p.guild=? AND {points}>0 ORDER BY xp DESC,p.member",
            *args,
            gid,
        )
