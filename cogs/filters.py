import re
from collections import OrderedDict, deque
from datetime import timedelta
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

import discord
from discord.ext import commands

from core.access import gated, require
from core.ui import confirmed, listing, reply

RULES = (
    "flood",
    "duplicate",
    "mentions",
    "massmention",
    "link",
    "invite",
    "emoji",
    "attachment",
    "word",
)
URL = re.compile(r"https?://[^\s<>]+", re.I)
INVITE = re.compile(
    r"(?<![\w./-])(?:https?://)?(?:www\.)?(?:discord\.gg/|discord(?:app)?\.com/invite/)([A-Za-z0-9-]+)",
    re.I,
)
EMOJI = re.compile(r"<a?:\w+:\d+>|[\U0001F300-\U0001FAFF]")
Rule = Literal[
    "flood", "duplicate", "mentions", "massmention", "link", "invite", "emoji", "attachment", "word"
]


def prohibited(text, words):
    return any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.I) for word in words)


class Filters(commands.Cog, name="AutoMod"):
    def __init__(self, bot):
        self.bot = bot
        self.windows = OrderedDict()

    async def config(self, ctx, section="automod"):
        values = await ctx.bot.db.entries(ctx.guild.id, section)
        await listing(ctx, section, (f"{k}: {v}" for k, v in values.items()))

    async def save(self, ctx, section, key, val):
        await ctx.bot.db.put(ctx.guild.id, section, key, val)
        await reply(ctx, "Setting saved.")

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def automod(self, ctx):
        """View configured message filters, thresholds, and actions."""
        await self.config(ctx)

    @automod.command(name="enable")
    async def am_enable(self, ctx):
        """Configure AutoMod enforcement."""
        await self.save(ctx, "automod", "enabled", True)

    @automod.command(name="disable")
    async def am_disable(self, ctx):
        """Configure AutoMod enforcement."""
        await self.save(ctx, "automod", "enabled", False)

    @automod.command(name="config")
    async def am_config(self, ctx):
        """Inspect AutoMod enforcement."""
        await self.config(ctx)

    @automod.command(name="toggle")
    async def toggle(self, ctx, rule: Rule, enabled: bool):
        """Enable or disable one filter."""
        await self.save(ctx, "automod", "rule_" + rule, enabled)

    @automod.command(name="threshold")
    async def threshold(self, ctx, rule: Rule, hits: commands.Range[int, 2, 50]):
        """Set the number of matching signals required in 20 seconds."""
        await self.save(ctx, "automod", "threshold_" + rule, hits)

    @automod.command(name="punishment")
    async def punishment(self, ctx, action: Literal["log", "delete", "timeout"]):
        """Choose how confirmed filter matches are handled."""
        await self.save(ctx, "automod", "action", action)

    @automod.command(name="duration")
    async def duration(self, ctx, minutes: commands.Range[int, 1, 40320]):
        """Set AutoMod timeout duration in minutes."""
        await self.save(ctx, "automod", "minutes", minutes)

    @automod.command(name="logging")
    async def logging(self, ctx, channel: discord.TextChannel):
        """Set the filter log destination."""
        await self.save(ctx, "logs", "automod", channel.id)

    @automod.group(name="ignore", invoke_without_command=True, fallback="entries")
    async def am_ignore(self, ctx):
        """Inspect ignore entries."""
        await self.config(ctx, "ignore")

    @am_ignore.command(name="channel")
    async def ignore_channel(self, ctx, target: discord.TextChannel):
        """Exempt this channel."""
        await ctx.bot.db.put(ctx.guild.id, "ignore", "channel/" + str(target.id), True)
        await reply(ctx, "Exemptions updated.")

    @am_ignore.command(name="role")
    async def ignore_role(self, ctx, target: discord.Role):
        """Exempt this role."""
        await ctx.bot.db.put(ctx.guild.id, "ignore", "role/" + str(target.id), True)
        await reply(ctx, "Exemptions updated.")

    @am_ignore.command(name="user")
    async def ignore_user(self, ctx, target: discord.Member):
        """Exempt this user."""
        await ctx.bot.db.put(ctx.guild.id, "ignore", "user/" + str(target.id), True)
        await reply(ctx, "Exemptions updated.")

    @automod.group(name="unignore", invoke_without_command=True, fallback="entries")
    async def am_unignore(self, ctx):
        """Inspect ignore entries."""
        await self.config(ctx, "ignore")

    @am_unignore.command(name="channel")
    async def unignore_channel(self, ctx, target: discord.TextChannel):
        """Remove exemption for this channel."""
        await ctx.bot.db.drop(ctx.guild.id, "ignore", "channel/" + str(target.id))
        await reply(ctx, "Exemptions updated.")

    @am_unignore.command(name="role")
    async def unignore_role(self, ctx, target: discord.Role):
        """Remove exemption for this role."""
        await ctx.bot.db.drop(ctx.guild.id, "ignore", "role/" + str(target.id))
        await reply(ctx, "Exemptions updated.")

    @am_unignore.command(name="user")
    async def unignore_user(self, ctx, target: discord.Member):
        """Remove exemption for this user."""
        await ctx.bot.db.drop(ctx.guild.id, "ignore", "user/" + str(target.id))
        await reply(ctx, "Exemptions updated.")

    @automod.group(name="badwords", invoke_without_command=True, fallback="entries")
    async def am_badwords(self, ctx):
        """Inspect badwords entries."""
        await self.config(ctx, "badwords")

    @automod.group(name="allow", invoke_without_command=True, fallback="entries")
    async def am_allow(self, ctx):
        """Inspect allow entries."""
        await self.config(ctx, "allow")

    @am_ignore.command(name="show")
    async def ignored(self, ctx):
        """List all configured exemptions."""
        await self.config(ctx, "ignore")

    @am_ignore.command(name="reset")
    async def reset_ignore(self, ctx):
        """Clear all filter exemptions."""
        await self.reset(ctx, "ignore")

    async def reset(self, ctx, section):
        await confirmed(ctx, f"Clear all {section} entries?")
        await ctx.bot.db.clear(ctx.guild.id, section)
        await reply(ctx, "Entries cleared.")

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="list")
    async def blacklistword(self, ctx):
        """List whole words and phrases blocked by the word filter."""
        await self.config(ctx, "badwords")

    @blacklistword.command(name="add")
    async def blacklistword_add(self, ctx, *, word: commands.Range[str, 1, 80]):
        """add entries in the whole-word filter."""
        require(bool(word.strip()), "Enter a word or phrase.")
        await ctx.bot.db.put(ctx.guild.id, "badwords", word.strip().casefold(), True)
        await reply(ctx, "Word filter updated.")

    @blacklistword.command(name="remove")
    async def blacklistword_remove(self, ctx, *, word: commands.Range[str, 1, 80]):
        """remove entries in the whole-word filter."""
        require(bool(word.strip()), "Enter a word or phrase.")
        await ctx.bot.db.drop(ctx.guild.id, "badwords", word.strip().casefold())
        await reply(ctx, "Word filter updated.")

    @blacklistword.command(name="reset")
    async def blacklistword_reset(self, ctx):
        """reset entries in the whole-word filter."""
        await self.reset(ctx, "badwords")

    @blacklistword.command(name="config")
    async def blacklistword_config(self, ctx):
        """config entries in the whole-word filter."""
        await self.config(ctx, "badwords")

    @am_badwords.command(name="add")
    async def am_badwords_add(self, ctx, *, word: commands.Range[str, 1, 80]):
        """add entries in the whole-word filter."""
        require(bool(word.strip()), "Enter a word or phrase.")
        await ctx.bot.db.put(ctx.guild.id, "badwords", word.strip().casefold(), True)
        await reply(ctx, "Word filter updated.")

    @am_badwords.command(name="remove")
    async def am_badwords_remove(self, ctx, *, word: commands.Range[str, 1, 80]):
        """remove entries in the whole-word filter."""
        require(bool(word.strip()), "Enter a word or phrase.")
        await ctx.bot.db.drop(ctx.guild.id, "badwords", word.strip().casefold())
        await reply(ctx, "Word filter updated.")

    @am_badwords.command(name="reset")
    async def am_badwords_reset(self, ctx):
        """reset entries in the whole-word filter."""
        await self.reset(ctx, "badwords")

    @am_badwords.command(name="list")
    async def am_badwords_list(self, ctx):
        """list entries in the whole-word filter."""
        await self.config(ctx, "badwords")

    @blacklistword.group(name="bypass", invoke_without_command=True, fallback="list")
    async def bypass(self, ctx):
        """Inspect word filter exemptions."""
        await self.config(ctx, "word_bypass")

    @bypass.command(name="add")
    async def bypass_add(self, ctx, target: discord.Member | discord.Role):
        """add a user or role exemption for word matching."""
        await ctx.bot.db.put(ctx.guild.id, "word_bypass", target.id, True)
        await reply(ctx, "Word bypass updated.")

    @bypass.command(name="remove")
    async def bypass_remove(self, ctx, target: discord.Member | discord.Role):
        """remove a user or role exemption for word matching."""
        await ctx.bot.db.drop(ctx.guild.id, "word_bypass", target.id)
        await reply(ctx, "Word bypass updated.")

    @bypass.command(name="show")
    async def bypass_show(self, ctx):
        """Show word bypass IDs."""
        await self.config(ctx, "word_bypass")

    @am_allow.command(name="link")
    async def allow_link(self, ctx, value: str, allowed: bool = True):
        """Allow or remove an exact link hostname."""
        key = "link/" + value.casefold()
        await ctx.bot.db.put(ctx.guild.id, "allow", key, allowed)
        await reply(ctx, "Allow list updated.")

    @am_allow.command(name="invite")
    async def allow_invite(self, ctx, value: str, allowed: bool = True):
        """Allow or remove an exact invite code."""
        value = value.strip()
        match = INVITE.fullmatch(value)
        code = match[1] if match else value
        require(re.fullmatch(r"[A-Za-z0-9-]{1,100}", code), "Enter a Discord invite code or URL.")
        await ctx.bot.db.put(ctx.guild.id, "allow", "invite/" + code, allowed)
        await reply(ctx, "Allow list updated.")

    @commands.Cog.listener()
    async def on_message(self, m):
        if not m.guild or m.author.bot or m.webhook_id or not isinstance(m.author, discord.Member):
            return
        gid = m.guild.id
        db = self.bot.db
        cfg = await db.entries(gid, "automod")
        if not cfg.get("enabled"):
            return
        ignored = await db.entries(gid, "ignore")
        ids = [str(m.author.id), *(str(r.id) for r in m.author.roles)]
        if any(
            k in ignored
            for k in [f"user/{ids[0]}", f"channel/{m.channel.id}", *(f"role/{r}" for r in ids[1:])]
        ):
            return
        enabled = {rule for rule in RULES if cfg.get("rule_" + rule, True)}
        if not enabled:
            return
        allow = await db.entries(gid, "allow") if enabled & {"link", "invite"} else {}
        words = await db.entries(gid, "badwords") if "word" in enabled else {}
        bypass = await db.entries(gid, "word_bypass") if words else {}
        text = m.content.casefold()
        now = monotonic()
        key = (gid, m.author.id)
        history = self.windows.setdefault(key, deque(maxlen=80))
        self.windows.move_to_end(key)
        if len(self.windows) > 5000:
            self.windows.popitem(last=False)
        while history and now - history[0][0] > 20:
            history.popleft()
        hosts = []
        if "link" in enabled:
            for url in URL.findall(m.content):
                try:
                    hosts.append(urlsplit(url).hostname or "")
                except ValueError:
                    hosts.append("")
        signals = {
            "flood": 1,
            "duplicate": text,
            "mentions": len(m.mentions) + len(m.role_mentions),
            "massmention": int(m.mention_everyone),
            "link": int(any(not allow.get("link/" + h) for h in hosts)),
            "invite": int(
                "invite" in enabled
                and any(not allow.get("invite/" + code) for code in INVITE.findall(m.content))
            ),
            "emoji": len(EMOJI.findall(text)) if "emoji" in enabled else 0,
            "attachment": tuple(a.filename.casefold() for a in m.attachments)
            if "attachment" in enabled
            else (),
            "word": int(not any(i in bypass for i in ids) and prohibited(text, words)),
        }
        history.append((now, signals))
        hits = []
        for rule in RULES:
            if rule not in enabled or not signals[rule]:
                continue
            score = (
                sum(s[rule] == signals[rule] for _, s in history)
                if rule in ("duplicate", "attachment")
                else sum(s[rule] for _, s in history)
            )
            if sum(bool(s[rule]) for _, s in history) >= 2 and score >= cfg.get(
                "threshold_" + rule, {"flood": 8, "mentions": 8, "emoji": 20}.get(rule, 3)
            ):
                hits.append(rule)
        if not hits:
            return
        history.clear()
        action = cfg.get("action", "log")
        report = f"{m.author.id} matched {', '.join(hits)} in {m.channel.mention}"
        try:
            if (
                action != "log"
                and m.author.id != m.guild.owner_id
                and m.author.top_role < m.guild.me.top_role
            ):
                if action == "delete":
                    await m.delete()
                elif m.author.guild_permissions.administrator:
                    report += " · timeout skipped for administrator"
                    action = "log"
                else:
                    await m.author.timeout(timedelta(minutes=cfg.get("minutes", 5)), reason=report)
                if action != "log":
                    report += " · " + action
        except discord.HTTPException as exc:
            report += f" · rejected ({exc.code})"
        await db.audit(gid, None, "automod", m.author.id, report)
        self.bot.dispatch("cosmic_log", m.guild, "automod", report)


async def setup(bot):
    await bot.add_cog(Filters(bot))
