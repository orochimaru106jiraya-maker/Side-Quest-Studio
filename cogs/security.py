import asyncio
from datetime import timedelta
from typing import Literal

import discord
from discord.ext import commands

from core.access import DANGEROUS, gated, require
from core.overwrites import restore, restrict
from core.permissions import delegated
from core.ui import confirmed, listing, reply

WATCH = {
    "channel_create",
    "channel_delete",
    "role_delete",
    "role_create",
    "webhook_create",
    "bot_add",
    "ban",
    "kick",
    "guild_update",
    "role_update",
    "overwrite_update",
    "overwrite_create",
    "channel_update",
}


class Evidence:
    def __init__(self):
        self.events = {}

    def add(self, key, event_id, timestamp, now, window, threshold):
        self.events = {
            k: entries for k, entries in self.events.items() if max(entries.values()) >= now - 600
        }
        entries = {i: t for i, t in self.events.get(key, {}).items() if t >= now - window}
        if event_id in entries or not now - window <= timestamp <= now + 5:
            return False
        entries[event_id] = timestamp
        self.events[key] = entries
        return len(entries) == threshold


class Security(commands.Cog, name="Anti-Nuke"):
    def __init__(self, bot):
        self.bot = bot
        self.evidence = Evidence()
        self.transition_lock = asyncio.Lock()

    async def owner(self, ctx):
        require(
            ctx.author.id == ctx.guild.owner_id,
            "Only the server owner can change protection authority.",
        )

    async def trusted(self, ctx):
        extra = await ctx.bot.db.get(ctx.guild.id, "extraowners", ctx.author.id)
        require(
            ctx.author.id == ctx.guild.owner_id or extra,
            "Server owner or configured extra owner required.",
        )

    async def report(self, guild, text):
        await self.bot.db.audit(guild.id, None, "security alert", None, text)
        self.bot.dispatch("cosmic_log", guild, "security", text)

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry):
        g = entry.guild
        action = entry.action.name
        uid = entry.user_id
        if not uid or action not in WATCH or uid in {g.me.id, g.owner_id}:
            return
        db = self.bot.db
        if not await db.get(g.id, "security", "enabled", False):
            return
        if await db.get(g.id, "whitelist", uid) or await db.get(g.id, "extraowners", uid):
            return
        if action == "guild_update" and not any(
            hasattr(entry.after, field)
            for field in (
                "owner",
                "verification_level",
                "explicit_content_filter",
                "mfa_level",
                "vanity_url_code",
            )
        ):
            return
        if action == "role_update":
            before = getattr(entry.before, "permissions", None)
            after = getattr(entry.after, "permissions", None)
            if (
                before is None
                or after is None
                or not any(
                    getattr(after, p, False) and not getattr(before, p, False) for p in DANGEROUS
                )
            ):
                return
        if action == "channel_update" and not hasattr(entry.after, "overwrites"):
            return
        if (
            action == "bot_add"
            and entry.target
            and await db.get(g.id, "trusted_bots", entry.target.id)
        ):
            return
        rule = await db.get(g.id, "security", "rule_" + action)
        threshold = rule["threshold"] if rule else await db.get(g.id, "security", "threshold", 4)
        if await db.get(g.id, "security", "night", False):
            threshold = max(2, threshold - 1)
        window = rule["window"] if rule else await db.get(g.id, "security", "window", 30)
        now = discord.utils.utcnow().timestamp()
        if not self.evidence.add(
            (g.id, uid, action), entry.id, entry.created_at.timestamp(), now, window, threshold
        ):
            return
        mode = await db.get(g.id, "security", "punishment", "alert")
        await self.report(
            g,
            f"{threshold} attributed {action} entries within {window}s by <@{uid}>. Response: {mode}.",
        )
        member = g.get_member(uid)
        if not member or member.top_role >= g.me.top_role:
            return
        reason = f"Anti-nuke: {threshold} audit entries for {action}"
        try:
            if mode == "timeout":
                await member.timeout(timedelta(minutes=10), reason=reason)
            elif mode == "ban":
                await member.ban(reason=reason, delete_message_seconds=0)
            elif mode == "strip":
                roles = [
                    r
                    for r in member.roles
                    if r.is_assignable()
                    and any(getattr(r.permissions, p, False) for p in DANGEROUS)
                ]
                if roles:
                    await member.remove_roles(*roles, reason=reason)
        except discord.HTTPException as exc:
            await self.report(g, f"Discord rejected {mode} for {uid} (code {exc.code}).")

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def antinuke(self, ctx):
        """Inspect audit-based protection settings."""
        await listing(
            ctx,
            "Anti-nuke",
            (f"{k}: {v}" for k, v in (await ctx.bot.db.entries(ctx.guild.id, "security")).items()),
        )

    @antinuke.command(name="rule")
    async def action_rule(
        self,
        ctx,
        action: str,
        threshold: commands.Range[int, 2, 50],
        seconds: commands.Range[int, 5, 600],
    ):
        """Set a dedicated detection threshold and time window for one audit action."""
        await self.trusted(ctx)
        require(action in WATCH, "Choose an audit action: " + ", ".join(sorted(WATCH)))
        await ctx.bot.db.put(
            ctx.guild.id, "security", "rule_" + action, {"threshold": threshold, "window": seconds}
        )
        await reply(ctx, "Action threshold saved.")

    @antinuke.command(name="config")
    async def configure(
        self,
        ctx,
        threshold: commands.Range[int, 2, 50],
        seconds: commands.Range[int, 5, 600],
        punishment: Literal["alert", "timeout", "strip", "ban"],
        channel: discord.TextChannel,
    ):
        """Set evidence requirements, response and security alert destination."""
        await self.trusted(ctx)
        if punishment != "alert":
            await confirmed(ctx, f"Enable automatic {punishment} for attributed audit bursts?")
        for key, val in {
            "threshold": threshold,
            "window": seconds,
            "punishment": punishment,
        }.items():
            await ctx.bot.db.put(ctx.guild.id, "security", key, val)
        await ctx.bot.db.put(ctx.guild.id, "logs", "security", channel.id)
        await reply(ctx, "Protection settings saved.")

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def nightmode(self, ctx):
        """Inspect stricter audit thresholds (one fewer event, minimum two)."""
        await reply(
            ctx, f"Night mode: {await ctx.bot.db.get(ctx.guild.id, 'security', 'night', False)}"
        )

    @antinuke.command(name="enable")
    async def antinuke_enable(self, ctx):
        """enable antinuke for this server."""
        await self.trusted(ctx)
        await ctx.bot.db.put(ctx.guild.id, "security", "enabled", True)
        await reply(ctx, "Setting saved.")

    @antinuke.command(name="disable")
    async def antinuke_disable(self, ctx):
        """disable antinuke for this server."""
        await self.trusted(ctx)
        await ctx.bot.db.put(ctx.guild.id, "security", "enabled", False)
        await reply(ctx, "Setting saved.")

    @nightmode.command(name="enable")
    async def nightmode_enable(self, ctx):
        """enable nightmode for this server."""
        await self.trusted(ctx)
        await ctx.bot.db.put(ctx.guild.id, "security", "night", True)
        await reply(ctx, "Setting saved.")

    @nightmode.command(name="disable")
    async def nightmode_disable(self, ctx):
        """disable nightmode for this server."""
        await self.trusted(ctx)
        await ctx.bot.db.put(ctx.guild.id, "security", "night", False)
        await reply(ctx, "Setting saved.")

    @gated("administrator")
    @commands.hybrid_command()
    async def whitelist(self, ctx, member: discord.Member):
        """Owner only. Exempt one account from anti-nuke enforcement."""
        await self.owner(ctx)
        await ctx.bot.db.put(ctx.guild.id, "whitelist", member.id, True)
        await reply(ctx, "Exemption saved.")

    @gated("administrator")
    @commands.hybrid_command()
    async def unwhitelist(self, ctx, member: discord.Member):
        """Remove an anti-nuke exemption."""
        await self.owner(ctx)
        await ctx.bot.db.drop(ctx.guild.id, "whitelist", member.id)
        await reply(ctx, "Exemption removed.")

    @gated("administrator")
    @commands.hybrid_command()
    async def whitelisted(self, ctx):
        """List explicit anti-nuke exemptions."""
        await listing(
            ctx,
            "Whitelisted accounts",
            (await ctx.bot.db.entries(ctx.guild.id, "whitelist")).keys(),
        )

    @gated("administrator")
    @commands.hybrid_command()
    async def whitelistreset(self, ctx):
        """Clear all explicit anti-nuke exemptions."""
        await self.owner(ctx)
        await confirmed(ctx, "Clear anti-nuke exemptions?")
        await ctx.bot.db.clear(ctx.guild.id, "whitelist")
        await reply(ctx, "Exemptions cleared.")

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="list")
    async def extraowner(self, ctx):
        """List explicitly delegated senior administrators."""
        await listing(
            ctx, "Extra owners", (await ctx.bot.db.entries(ctx.guild.id, "extraowners")).keys()
        )

    @extraowner.command(name="view")
    async def extra_view(self, ctx):
        """View configured extra owners."""
        await delegated(ctx, self.extraowner)

    @extraowner.command(name="set")
    async def extra_set(self, ctx, member: discord.Member):
        """Owner only. Delegate protection controls to an administrator."""
        await self.owner(ctx)
        require(
            member.guild_permissions.administrator and not member.bot,
            "Choose a human administrator.",
        )
        await confirmed(ctx, f"Delegate protection controls and exempt {member} from anti-nuke?")
        await ctx.bot.db.put(ctx.guild.id, "extraowners", member.id, True)
        await reply(ctx, "Extra owner saved.")

    @extraowner.command(name="reset")
    async def extra_reset(self, ctx):
        """Owner only. Remove all delegated extra owners."""
        await self.owner(ctx)
        await confirmed(ctx, "Remove all extra owners?")
        await ctx.bot.db.clear(ctx.guild.id, "extraowners")
        await reply(ctx, "Delegations removed.")

    @gated("administrator")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="status", extras={"category": "Security"}
    )
    async def emergency(self, ctx):
        """Inspect emergency mode and its activation reason."""
        await reply(
            ctx,
            f"Active: {await ctx.bot.db.get(ctx.guild.id, 'security', 'emergency', False)} · {await ctx.bot.db.get(ctx.guild.id, 'security', 'reason', 'No activation recorded.')}",
        )

    async def emergency_access(self, ctx):
        if ctx.author.id == ctx.guild.owner_id or await ctx.bot.db.get(
            ctx.guild.id, "extraowners", ctx.author.id
        ):
            return
        role = await ctx.bot.db.get(ctx.guild.id, "security", "emergency_role")
        require(
            role in [r.id for r in ctx.author.roles]
            or await ctx.bot.db.get(ctx.guild.id, "emergency_staff", ctx.author.id),
            "Explicit emergency authority required.",
        )

    @emergency.command(name="role")
    async def emergency_role(self, ctx, role: discord.Role):
        """Owner only. Allow administrators with this role to operate emergency mode."""
        await self.owner(ctx)
        await ctx.bot.db.put(ctx.guild.id, "security", "emergency_role", role.id)
        await reply(ctx, "Emergency role saved.")

    @emergency.command(name="authorise")
    async def authorise(self, ctx, member: discord.Member, allow: bool):
        """Owner only. Grant or revoke emergency authority for an administrator."""
        await self.owner(ctx)
        await ctx.bot.db.put(ctx.guild.id, "emergency_staff", member.id, allow)
        await reply(ctx, "Emergency authority saved.")

    @emergency.command(name="policy")
    async def emergency_policy(self, ctx, permissions: str, channel: discord.TextChannel = None):
        """Configure restrictive bits, optionally for a single text channel."""
        await self.owner(ctx)
        bits = list(dict.fromkeys(k.strip() for k in permissions.split(",")))
        require(
            set(bits)
            <= {
                "send_messages",
                "send_messages_in_threads",
                "add_reactions",
                "create_public_threads",
                "create_private_threads",
            },
            "Choose sending, thread creation or reaction permission names.",
        )
        await ctx.bot.db.put(
            ctx.guild.id, "security", "policy", {"bits": bits, "channel": channel and channel.id}
        )
        await reply(ctx, "Emergency policy saved.")

    @emergency.command(name="enable")
    async def em_enable(self, ctx, *, reason: str):
        """Pause sensitive bot commands and restrict @everyone in text channels."""
        await self.emergency_access(ctx)
        await confirmed(
            ctx, "Apply the configured emergency restrictions and pause sensitive commands?"
        )
        async with self.transition_lock:
            await self.emergency_access(ctx)
            db = ctx.bot.db
            await db.put(ctx.guild.id, "security", "emergency", True)
            await db.put(ctx.guild.id, "security", "reason", reason[:1000])
            await self.report(ctx.guild, f"Emergency activated by {ctx.author.id}: {reason[:1000]}")
            policy = await db.get(
                ctx.guild.id,
                "security",
                "policy",
                {"bits": ["send_messages", "send_messages_in_threads"], "channel": None},
            )
            updated, failed = 0, []
            for channel in ctx.guild.text_channels:
                if policy["channel"] and channel.id != policy["channel"]:
                    continue
                try:
                    await restrict(
                        db,
                        channel,
                        ctx.guild.default_role,
                        policy["bits"],
                        reason[:512],
                        section="emergency_snapshots",
                    )
                except discord.HTTPException:
                    failed.append(channel.id)
                else:
                    updated += 1
            msg = f"Emergency mode active. Restrictions applied to {updated} channel(s)."
            if failed:
                msg += f" Discord refused changes in {len(failed)} channel(s): {failed}."
                await self.report(ctx.guild, msg[:1900])
            elif not updated:
                msg += " No configured text channel was available."
            await reply(ctx, msg[:1900])

    @emergency.command(name="disable")
    async def em_disable(self, ctx):
        """Restore saved emergency overwrites and resume sensitive commands."""
        await self.recover(ctx)

    async def recover(self, ctx):
        await self.emergency_access(ctx)
        await confirmed(ctx, "Restore saved permission bits and end the emergency?")
        async with self.transition_lock:
            await self.emergency_access(ctx)
            db = ctx.bot.db
            snapshots = {}
            for key in await db.entries(ctx.guild.id, "emergency_snapshots"):
                cid, _, bit = key.split("/")
                snapshots.setdefault(int(cid), []).append((key, bit))
            missing, failed = [], []
            for cid, entries in snapshots.items():
                channel = ctx.guild.get_channel(cid)
                if channel is None:
                    try:
                        channel = await ctx.guild.fetch_channel(cid)
                    except discord.NotFound:
                        missing.append(cid)
                        for key, _ in entries:
                            await db.drop(ctx.guild.id, "emergency_snapshots", key)
                        continue
                    except discord.HTTPException:
                        failed.append(cid)
                        continue
                try:
                    await restore(
                        db,
                        channel,
                        ctx.guild.default_role,
                        [bit for _, bit in entries],
                        "Emergency recovery",
                        section="emergency_snapshots",
                    )
                except (discord.HTTPException, commands.CheckFailure):
                    failed.append(cid)
            await db.put(ctx.guild.id, "security", "emergency", bool(failed))
            if failed:
                msg = f"Emergency mode remains active. Could not restore {len(failed)} channel(s): {failed}. Retry recovery after resolving permissions or overwrite conflicts."
            else:
                msg = "Emergency ended. Saved channel permissions restored."
            if missing:
                msg += f" Removed snapshots of {len(missing)} deleted channel(s)."
            await self.report(ctx.guild, msg[:1900])
            await reply(ctx, msg[:1900])

    @gated("administrator")
    @commands.hybrid_command(aliases=["emgrestore"], extras={"category": "Security"})
    async def emergencyrestore(self, ctx):
        """Recover saved emergency permission snapshots."""
        await self.recover(ctx)

    @gated("administrator")
    @commands.hybrid_command(extras={"category": "Security"})
    async def emergencysituation(self, ctx):
        """Read the emergency status and reason."""
        await delegated(ctx, self.emergency)


async def setup(bot):
    await bot.add_cog(Security(bot))
