from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Literal

import discord
from discord.ext import commands

from core.access import gated, require, target_ok
from core.ui import card, confirmed, listing, reply


async def record(ctx, action, target, reason):
    await ctx.bot.db.audit(ctx.guild.id, ctx.author.id, action, target, reason[:1000])
    ctx.bot.dispatch(
        "cosmic_log",
        ctx.guild,
        "moderation",
        f"{action} · actor {ctx.author.id} · target {target}\n{reason[:1000]}",
    )


def audit_reason(ctx, reason):
    return f"{ctx.author} ({ctx.author.id}): {reason}"[:512]


async def recent(channel, amount, predicate):
    cutoff = discord.utils.utcnow() - timedelta(days=14) + timedelta(minutes=1)
    return [m async for m in channel.history(limit=amount, after=cutoff) if predicate(m)]


async def purge(ctx, amount, predicate, reactions=False):
    messages = await recent(ctx.channel, amount, predicate)
    if ctx.message in messages:
        messages.remove(ctx.message)
    if not messages:
        return await reply(ctx, "No eligible messages in the selected recent history.")
    await confirmed(
        ctx,
        f"{'Clear reactions from' if reactions else 'Delete'} up to {len(messages)} matched messages?",
    )
    count = 0
    try:
        if reactions:
            for message in messages:
                await message.clear_reactions()
                count += 1
        else:
            for start in range(0, len(messages), 100):
                batch = messages[start : start + 100]
                if len(batch) == 1:
                    await batch[0].delete()
                else:
                    await ctx.channel.delete_messages(
                        batch, reason=audit_reason(ctx, "Message purge")
                    )
                count += len(batch)
    finally:
        await record(
            ctx,
            "clear reactions" if reactions else "purge",
            ctx.channel.id,
            f"{count} confirmed by Discord",
        )
    await reply(ctx, f"Processed {count} messages.")


class Moderation(commands.Cog):
    def __init__(self):
        self.last = OrderedDict()

    @gated("ban_members")
    @commands.hybrid_command()
    async def ban(self, ctx, member: discord.Member, *, reason: str):
        """Ban a lower-ranked member after confirmation."""
        target_ok(ctx.author, member)
        await confirmed(ctx, f"Ban {member} for {reason[:200]}?")
        target_ok(ctx.author, member)
        await member.ban(reason=audit_reason(ctx, reason), delete_message_seconds=0)
        await record(ctx, "ban", member.id, reason)
        await reply(ctx, f"Banned {member}.")

    @gated("kick_members")
    @commands.hybrid_command()
    async def kick(self, ctx, member: discord.Member, *, reason: str):
        """Remove a lower-ranked member from the server."""
        target_ok(ctx.author, member)
        await confirmed(ctx, f"Kick {member}?")
        target_ok(ctx.author, member)
        await member.kick(reason=audit_reason(ctx, reason))
        await record(ctx, "kick", member.id, reason)
        await reply(ctx, f"Kicked {member}.")

    @gated("moderate_members")
    @commands.hybrid_command(aliases=["timeout"])
    async def mute(
        self, ctx, member: discord.Member, minutes: commands.Range[int, 1, 40320], *, reason: str
    ):
        """Time out a member for up to 28 days."""
        target_ok(ctx.author, member)
        require(
            not member.guild_permissions.administrator, "Discord cannot time out an Administrator."
        )
        await member.timeout(timedelta(minutes=minutes), reason=audit_reason(ctx, reason))
        await record(ctx, "mute", member.id, reason)
        await reply(ctx, f"Timed out {member} for {minutes} minutes.")

    @gated("moderate_members")
    @commands.hybrid_command()
    async def unmute(self, ctx, member: discord.Member, *, reason: str):
        """End a member's timeout."""
        target_ok(ctx.author, member)
        await member.timeout(None, reason=audit_reason(ctx, reason))
        await record(ctx, "unmute", member.id, reason)
        await reply(ctx, f"Ended timeout for {member}.")

    @gated("ban_members")
    @commands.hybrid_command()
    async def unban(self, ctx, user_id: str, *, reason: str):
        """Lift a ban by numeric Discord user ID."""
        require(
            user_id.isascii() and user_id.isdecimal() and len(user_id) <= 20,
            "Enter a numeric Discord user ID.",
        )
        snowflake = int(user_id)
        require(0 < snowflake < 2**64, "Enter a valid Discord user ID.")
        user = discord.Object(id=snowflake)
        await ctx.guild.unban(user, reason=audit_reason(ctx, reason))
        await record(ctx, "unban", user.id, reason)
        await reply(ctx, "Ban lifted.")

    @gated("administrator")
    @commands.hybrid_command()
    async def unbanall(self, ctx, *, reason: str):
        """Server owner only. Lift all current bans after confirmation."""
        require(ctx.author.id == ctx.guild.owner_id, "Only the server owner can lift all bans.")
        entries = [e async for e in ctx.guild.bans(limit=None)]
        await confirmed(ctx, f"Lift all {len(entries)} current bans?")
        for entry in entries:
            await ctx.guild.unban(entry.user, reason=audit_reason(ctx, reason))
            await record(ctx, "unbanall", entry.user.id, reason)
        await reply(ctx, f"Lifted {len(entries)} bans.")

    @gated("moderate_members")
    @commands.hybrid_command()
    async def warn(self, ctx, member: discord.Member, *, reason: commands.Range[str, 1, 1000]):
        """Save a warning to a member's server history."""
        target_ok(ctx.author, member)
        await ctx.bot.db.execute(
            "INSERT INTO warnings(guild,member,actor,reason) VALUES(?,?,?,?)",
            ctx.guild.id,
            member.id,
            ctx.author.id,
            reason,
        )
        await record(ctx, "warn", member.id, reason)
        await reply(ctx, embed=card("Warning recorded", f"{member.mention}\n{reason}"))

    @gated("moderate_members")
    @commands.hybrid_command()
    async def clearwarns(self, ctx, member: discord.Member, *, reason: str):
        """Clear active warnings while retaining the audit trail."""
        target_ok(ctx.author, member)
        await confirmed(ctx, f"Clear active warnings for {member}?")
        count = await ctx.bot.db.execute(
            "DELETE FROM warnings WHERE guild=? AND member=?", ctx.guild.id, member.id
        )
        await record(ctx, "clearwarns", member.id, reason)
        await reply(ctx, f"Cleared {count} warnings.")

    @gated("view_audit_log")
    @commands.hybrid_command()
    async def audit(
        self,
        ctx,
        member: discord.Member = None,
        category: Literal["all", "moderation", "warnings", "commands"] = "all",
        limit: commands.Range[int, 1, 300] = 300,
    ):
        """Browse server history or active warnings. Filter by member and category."""
        guild_id = ctx.guild.id
        target = member and member.id
        if category == "warnings":
            rows = await ctx.bot.db.rows(
                "SELECT id,at,actor,member AS target,reason,'warning' AS action FROM warnings "
                "WHERE guild=? AND (? IS NULL OR member=?) ORDER BY id DESC LIMIT ?",
                guild_id,
                target,
                target,
                limit,
            )
        else:
            condition = {
                "all": "",
                "commands": " AND (action LIKE 'command %' OR action LIKE 'failed %')",
                "moderation": (
                    " AND action IN ('ban','kick','mute','unmute','unban','unbanall','warn',"
                    "'clearwarns','nick','purge','clear reactions','automod')"
                ),
            }[category]
            rows = await ctx.bot.db.rows(
                "SELECT id,at,action,actor,target,reason FROM history "
                "WHERE guild=? AND (? IS NULL OR target=?)"
                + condition
                + " ORDER BY id DESC LIMIT ?",
                guild_id,
                target,
                target,
                limit,
            )

        def local(utc):
            return (
                datetime.fromisoformat(utc)
                .replace(tzinfo=timezone.utc)
                .astimezone(ctx.bot.zone)
                .strftime("%Y-%m-%d %H:%M %Z")
            )

        await listing(
            ctx,
            "Active warnings" if category == "warnings" else "Server audit",
            [
                f"#{r['id']} · {local(r['at'])} · {r['action']} · actor {r['actor'] or 'bot'}"
                f" · target {r['target'] or '—'}\n{r['reason'] or 'No reason recorded.'}"
                for r in rows
            ],
        )

    @gated("manage_nicknames")
    @commands.hybrid_command()
    async def nick(
        self, ctx, member: discord.Member, nickname: commands.Range[str, 1, 32], *, reason: str
    ):
        """Set a member's server nickname."""
        target_ok(ctx.author, member)
        await member.edit(nick=nickname, reason=audit_reason(ctx, reason))
        await record(ctx, "nick", member.id, reason)
        await reply(ctx, "Nickname updated.")

    @gated("manage_messages")
    @commands.hybrid_group(invoke_without_command=True, fallback="recent")
    async def clear(self, ctx, amount: commands.Range[int, 1, 500]):
        """Delete eligible messages from recent history with confirmation."""
        await purge(ctx, amount, lambda m: True)

    @clear.command()
    async def embeds(self, ctx, amount: commands.Range[int, 1, 500]):
        """Clear embeds from recent matching messages."""
        await purge(ctx, amount, lambda m: m.embeds, reactions=False)

    @clear.command()
    async def files(self, ctx, amount: commands.Range[int, 1, 500]):
        """Clear files from recent matching messages."""
        await purge(ctx, amount, lambda m: m.attachments, reactions=False)

    @clear.command()
    async def images(self, ctx, amount: commands.Range[int, 1, 500]):
        """Clear images from recent matching messages."""
        await purge(
            ctx,
            amount,
            lambda m: any((a.content_type or "").startswith("image/") for a in m.attachments),
            reactions=False,
        )

    @clear.command()
    async def reactions(self, ctx, amount: commands.Range[int, 1, 500]):
        """Clear reactions from recent matching messages."""
        await purge(ctx, amount, lambda m: m.reactions, reactions=True)

    @clear.command()
    async def contains(self, ctx, amount: commands.Range[int, 1, 500], *, text: str):
        """Delete recent messages containing the supplied text."""
        await purge(ctx, amount, lambda m: text.casefold() in m.content.casefold())

    @gated("manage_messages")
    @commands.hybrid_command()
    async def purgeuser(self, ctx, member: discord.Member, amount: commands.Range[int, 1, 500]):
        """Delete recent messages by one lower-ranked member."""
        target_ok(ctx.author, member)
        await purge(ctx, amount, lambda m: m.author.id == member.id)

    @gated("manage_messages")
    @commands.hybrid_command()
    async def purgebots(self, ctx, amount: commands.Range[int, 1, 500]):
        """Delete recent bot messages."""
        await purge(ctx, amount, lambda m: m.author.bot)

    def cache(self, event, msg):
        if msg.guild and not msg.author.bot:
            key = (event, msg.channel.id)
            self.last[key] = (discord.utils.utcnow(), f"{msg.author}: {msg.content[:1200]}")
            self.last.move_to_end(key)
            if len(self.last) > 500:
                self.last.popitem(last=False)

    @commands.Cog.listener()
    async def on_message_delete(self, msg):
        self.cache("snipe", msg)

    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.content != after.content:
            self.cache("editsnipe", before)


def snipe(name):
    async def show(ctx):
        item = ctx.bot.get_cog("Moderation").last.get((name, ctx.channel.id))
        fresh = item and discord.utils.utcnow() - item[0] < timedelta(minutes=1)
        await reply(
            ctx,
            embed=card(
                "Recently changed message", item[1] if fresh else "No recent cached message."
            ),
        )

    return gated("manage_messages")(
        commands.hybrid_command(
            name=name, description="Inspect the last cached change here within one minute."
        )(show)
    )


async def setup(bot):
    await bot.add_cog(Moderation())
    for name in ("snipe", "editsnipe"):
        cmd = snipe(name)
        cmd.extras["category"] = "Moderation"
        bot.add_command(cmd)
