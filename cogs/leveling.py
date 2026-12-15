"""Opt-in chat and voice participation with local calendar leaderboards."""

import asyncio
import logging
import sqlite3
from time import monotonic
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord.ext import commands, tasks

from core.access import gated, require, role_ok
from core.progression import Progression, buckets, reward_allowed
from core.ui import Pages, card, confirmed, listing, reply

log = logging.getLogger("cosmic")
Track = Literal["chat", "voice", "combined"]
Period = Literal["weekly", "monthly", "all-time"]


def settings_lines(cfg):
    yield f"Chat · {'on' if cfg['chat_enabled'] else 'off'} · {cfg['minimum']}–{cfg['maximum']} XP × {cfg['chat_multiplier']}% · cooldown {cfg['cooldown']}s"
    yield f"Minimum {cfg['length']} characters · repeated message delay {cfg['repeat']}s"
    yield f"Voice · {'on' if cfg['voice_enabled'] else 'off'} · {cfg['voice_xp']} XP × {cfg['voice_multiplier']}% per {cfg['interval']}s · minimum {cfg['minimum_people']} eligible people"
    yield f"Level cost · {cfg['curve']} · base {cfg['step']} XP · combined {'on' if cfg['combined'] else 'off'}"
    yield f"Boards · {cfg['timezone']} · default {cfg['board']} · {cfg['page_size']} per page"
    channel = cfg["announce"]
    yield f"Notifications · {f'<#{channel}>' if channel else 'off'} · {cfg['message']}"
    yield "Excluded channels · " + (", ".join(f"<#{cid}>" for cid in cfg["channels"]) or "none")
    yield "Excluded roles · " + (", ".join(f"<@&{rid}>" for rid in cfg["roles"]) or "none")
    yield "Rewards · " + (
        ", ".join(f"{key} <@&{rid}>" for key, rid in cfg["rewards"].items()) or "none"
    )
    yield "Configure with /level chat, voice, setup, announce, exclude or reward."


def board_pages(guild, rows, track, period, cfg, now):
    title = f"{track.title()} · {period} XP"
    start = buckets(now, cfg).get(period)
    heading = f"Since {start} · {cfg['timezone']}" if start else "Lifetime progression"
    lines = []
    for rank, row in enumerate(rows, 1):
        member = guild.get_member(row["member"])
        label = (
            discord.utils.escape_markdown(member.display_name)
            if member
            else f"Member {row['member']}"
        )
        lines.append(f"**{rank}.** {label[:80]} · **{row['xp']:,} XP** · Level {row['level']}")
    size = cfg["page_size"]
    pages = []
    for offset in range(0, len(lines), size):
        pages.append(card(title, heading + "\n\n" + "\n".join(lines[offset : offset + size])))
    return pages or [card(title, heading + "\nNo XP earned in this period.")]


class Leveling(commands.Cog, name="Community Progression"):
    def __init__(self, bot):
        self.bot = bot
        self.progress = Progression(bot)
        self.connected = False

    async def cog_load(self):
        self.tick.start()

    async def cog_unload(self):
        self.tick.cancel()
        if task := self.tick.get_task():
            await asyncio.gather(task, return_exceptions=True)

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.guild and isinstance(message.author, discord.Member) and not message.author.bot:
            await self.progress.chat(message)

    @commands.Cog.listener()
    async def on_disconnect(self):
        self.connected = False
        self.progress.sessions.clear()

    @commands.Cog.listener()
    async def on_ready(self):
        self.connected = True

    @commands.Cog.listener()
    async def on_resumed(self):
        self.connected = True

    @commands.Cog.listener()
    async def on_guild_remove(self, guild):
        self.progress.sessions.pop(guild.id, None)

    @commands.Cog.listener()
    async def on_guild_unavailable(self, guild):
        self.progress.sessions.pop(guild.id, None)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if not member.bot and any(
            getattr(before, k) != getattr(after, k) for k in ("channel", "self_deaf", "deaf", "afk")
        ):
            await self.observe(member.guild)

    async def observe(self, guild):
        if self.connected:
            try:
                await self.progress.sample(guild, monotonic(), discord.utils.utcnow())
            except (sqlite3.Error, OSError, ValueError, discord.DiscordException) as exc:
                log.warning(
                    "event=voice_xp_sample_failed guild=%s error=%s", guild.id, type(exc).__name__
                )

    @tasks.loop(seconds=15)
    async def tick(self):
        for guild in self.bot.guilds:
            await self.observe(guild)

    @tick.before_loop
    async def wait(self):
        await self.bot.wait_until_ready()
        self.connected = True

    @commands.hybrid_group(invoke_without_command=True, fallback="profile", aliases=["rank"])
    async def level(self, ctx, member: discord.Member = None):
        """Show a member's chat, voice and community XP and levels."""
        member = member or ctx.author
        cfg = await self.progress.config(ctx.guild.id)
        row = await self.bot.db.one(
            "SELECT * FROM member_progress WHERE guild=? AND member=?", ctx.guild.id, member.id
        )
        chat, voice = (row["chat"], row["voice"]) if row else (0, 0)
        lines = [
            f"Chat · Level {row['chat_level'] if row else 0} · {chat:,} XP",
            f"Voice · Level {row['voice_level'] if row else 0} · {voice:,} XP · {row['voice_seconds'] if row else 0:,} credited seconds",
        ]
        if cfg["combined"]:
            lines.append(
                f"Combined · Level {row['combined_level'] if row else 0} · {chat + voice:,} XP"
            )
        if not cfg["chat_enabled"] and not cfg["voice_enabled"]:
            lines.append(
                "XP is paused. An administrator can enable it with /level chat or /level voice."
            )
        await reply(ctx, embed=card(f"{member.display_name} · Progression", "\n".join(lines)))

    @commands.hybrid_command()
    async def leaderboard(self, ctx, track: Track = "chat", period: Period = None):
        """Rank chat, voice or combined XP for this week, this month or all time."""
        cfg = await self.progress.config(ctx.guild.id)
        period = period or cfg["board"]
        now = discord.utils.utcnow()
        rows = await self.progress.rankings(ctx.guild.id, track, period, now, cfg)
        pages = board_pages(ctx.guild, rows, track, period, cfg, now)
        await reply(
            ctx, embed=pages[0], view=Pages(ctx.author.id, pages) if len(pages) > 1 else None
        )

    async def save(self, ctx, **options):
        cfg = await self.progress.configure(ctx.guild.id, ctx.author.id, **options)
        await listing(ctx, "Progression settings saved", settings_lines(cfg))

    @gated("manage_guild")
    @level.command(name="settings")
    async def settings(self, ctx):
        """Inspect leveling, anti-spam, exclusions, announcements and role rewards."""
        await listing(
            ctx, "Progression settings", settings_lines(await self.progress.config(ctx.guild.id))
        )

    @gated("manage_guild")
    @level.command(name="chat")
    async def chat(
        self,
        ctx,
        enabled: bool,
        minimum: commands.Range[int, 1, 1000] = None,
        maximum: commands.Range[int, 1, 1000] = None,
        cooldown: commands.Range[int, 5, 3600] = None,
        min_length: commands.Range[int, 1, 200] = None,
        repeat_delay: commands.Range[int, 0, 86400] = None,
        multiplier_percent: commands.Range[int, 1, 1000] = None,
    ):
        """Enable chat XP and configure its range, cooldown seconds, spam limits and multiplier."""
        await self.save(
            ctx,
            chat_enabled=enabled,
            minimum=minimum,
            maximum=maximum,
            cooldown=cooldown,
            length=min_length,
            repeat=repeat_delay,
            chat_multiplier=multiplier_percent,
        )

    @gated("manage_guild")
    @level.command(name="voice")
    async def voice(
        self,
        ctx,
        enabled: bool,
        interval: commands.Range[int, 30, 3600] = None,
        xp: commands.Range[int, 1, 1000] = None,
        minimum_people: commands.Range[int, 2, 25] = None,
        multiplier_percent: commands.Range[int, 1, 1000] = None,
    ):
        """Enable voice XP and configure interval seconds, points, group size and multiplier."""
        await self.save(
            ctx,
            voice_enabled=enabled,
            interval=interval,
            voice_xp=xp,
            minimum_people=minimum_people,
            voice_multiplier=multiplier_percent,
        )

    @gated("manage_guild")
    @level.command(name="setup")
    async def setup_levels(
        self,
        ctx,
        timezone: str = None,
        base_xp: commands.Range[int, 1, 100000] = None,
        curve: Literal["linear", "quadratic"] = None,
        combined: bool = None,
        default_period: Period = None,
        page_size: commands.Range[int, 3, 20] = None,
    ):
        """Set the IANA timezone, level formula, community level and leaderboard defaults."""
        if timezone is not None:
            try:
                ZoneInfo(timezone)
            except (ZoneInfoNotFoundError, ValueError):
                raise commands.BadArgument(
                    "Choose an IANA timezone such as Asia/Kolkata."
                ) from None
        await self.save(
            ctx,
            timezone=timezone,
            step=base_xp,
            curve=curve,
            combined=combined,
            board=default_period,
            page_size=page_size,
        )

    @gated("manage_guild")
    @level.command(name="announce")
    async def announce(
        self,
        ctx,
        channel: discord.TextChannel = None,
        *,
        message: commands.Range[str, 1, 500] = None,
    ):
        """Set level-up destination and text. Omit the channel to stop announcements."""
        require(channel or not message, "Choose a channel for the message.")
        if channel:
            bot = channel.permissions_for(ctx.guild.me)
            require(
                channel.permissions_for(ctx.author).view_channel
                and bot.view_channel
                and bot.send_messages,
                "Choose a visible channel where I can post.",
            )
        if message:
            require(message.strip(), "Enter a non-empty announcement.")
        await self.save(ctx, announce=channel.id if channel else 0, message=message)

    @gated("manage_guild")
    @level.command(name="exclude")
    async def exclude(
        self,
        ctx,
        action: Literal["exclude", "include", "clear"],
        channel: discord.TextChannel | discord.VoiceChannel | discord.CategoryChannel = None,
        role: discord.Role = None,
    ):
        """Exclude or include a channel, category or role. Clear removes all exclusions."""
        if action == "clear":
            await confirmed(ctx, "Clear all XP exclusions?")
            return await self.save(ctx, channels=[], roles=[])
        if not channel and not role:
            return await listing(
                ctx,
                "Select a channel or role to update",
                settings_lines(await self.progress.config(ctx.guild.id)),
            )
        require(not role or not role.is_default(), "Disable leveling to pause XP for everyone.")

        def update(cfg):
            result = {}
            for key, item in (("channels", channel), ("roles", role)):
                if item:
                    ids = set(cfg[key])
                    (ids.add if action == "exclude" else ids.discard)(item.id)
                    result[key] = sorted(ids)
            return result

        await self.save(ctx, mutate=update)

    @gated("administrator")
    @level.command(name="reward")
    async def reward(
        self,
        ctx,
        track: Track,
        threshold: commands.Range[int, 1, 100000],
        role: discord.Role = None,
    ):
        """Assign a safe reward role to a level. Omit the role to clear that threshold."""
        key = f"{track}/{threshold}"
        if role:
            role_ok(ctx.author, role)
            await reward_allowed(self.bot.db, role)
        else:
            await confirmed(ctx, f"Remove the reward for {key}?")

        def update(cfg):
            rewards = dict(cfg["rewards"])
            if role:
                rewards[key] = role.id
            else:
                rewards.pop(key, None)
            return {"rewards": rewards}

        await self.save(ctx, mutate=update)

    @gated("administrator")
    @level.command(name="reset")
    async def reset(self, ctx, period: Literal["weekly", "monthly"]):
        """Reset the current weekly or monthly board while keeping lifetime XP and levels."""
        await confirmed(ctx, f"Reset this server's {period} leaderboard for all tracks?")
        gid = ctx.guild.id
        async with self.progress.lock(gid):
            cfg = await self.progress.config(gid)
            start = buckets(discord.utils.utcnow(), cfg)[period]
            await self.bot.db.execute(
                "DELETE FROM xp_periods WHERE guild=? AND period=? AND starts=?", gid, period, start
            )
        await reply(ctx, f"Reset the {period} leaderboard. Lifetime XP is unchanged.")


async def setup(bot):
    await bot.add_cog(Leveling(bot))
