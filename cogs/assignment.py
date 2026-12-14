import asyncio
from typing import Literal

import discord
from discord.ext import commands

from core.access import gated, require, role_ok, self_role_ok
from core.permissions import delegated
from core.ui import card, confirmed, listing, reply

ActivityKind = Literal["playing", "streaming", "listening", "watching", "competing", "custom"]


def matches_activity(activities, rule):
    kind = discord.ActivityType[rule["kind"]]
    query = rule["text"].casefold()
    return any(
        activity.type == kind
        and (
            not query
            or query in (getattr(activity, "name", None) or "").casefold()
            or query in str(activity).casefold()
        )
        for activity in activities
    )


class RolePanel(discord.ui.View):
    def __init__(self, cog, cfg):
        super().__init__(timeout=None)

        async def apply(i, ids):
            await i.response.defer(ephemeral=True, thinking=True)
            try:
                await cog.apply(i.user, i.message.id, ids)
                await i.followup.send("Role selection applied.", ephemeral=True)
            except (commands.CheckFailure, discord.HTTPException) as exc:
                await i.followup.send(str(exc)[:1200], ephemeral=True)

        if cfg["layout"] == "buttons":
            for item in cfg["items"]:
                b = discord.ui.Button(label=item["name"][:80], custom_id=f"rr:button:{item['id']}")

                async def click(i, rid=item["id"]):
                    await apply(i, [rid])

                b.callback = click
                self.add_item(b)
        elif cfg["layout"] == "select":
            menu = discord.ui.Select(
                custom_id="rr:select",
                placeholder="Choose a role",
                options=[
                    discord.SelectOption(label=r["name"][:100], value=str(r["id"]))
                    for r in cfg["items"]
                ],
            )

            async def select(i):
                await apply(i, [int(v) for v in menu.values])

            menu.callback = select
            self.add_item(menu)


class Assignment(commands.Cog, name="Auto Roles"):
    def __init__(self, bot):
        self.bot = bot
        self.panel_lock = asyncio.Lock()

    async def cog_load(self):
        for row in await self.bot.db.rows(
            "SELECT guild,key FROM reaction_roles WHERE section='role_panels'"
        ):
            cfg = await self.bot.db.get(row["guild"], "role_panels", row["key"])
            if cfg["layout"] != "reactions" and cfg["items"]:
                self.bot.add_view(RolePanel(self, cfg), message_id=int(row["key"]))

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def autorole(self, ctx):
        """Inspect roles assigned automatically on join or Spotify presence."""
        await self.summary(ctx)

    async def summary(self, ctx):
        await listing(
            ctx,
            "Auto roles",
            [f"{k}: {v}" for k, v in (await ctx.bot.db.entries(ctx.guild.id, "autoroles")).items()],
        )

    @autorole.command(name="config")
    async def config(self, ctx):
        """Show the current auto role settings."""
        await self.summary(ctx)

    @autorole.group(name="bots", invoke_without_command=True, fallback="status")
    async def ar_bots(self, ctx):
        """Inspect bots auto role settings."""
        await self.summary(ctx)

    @ar_bots.command(name="add")
    async def ar_bots_add(self, ctx, role: discord.Role):
        """add bots auto role settings."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        await ctx.bot.db.put(ctx.guild.id, "autoroles", f"bots/{role.id}", role.id)
        await reply(ctx, "Auto roles updated.")

    @ar_bots.command(name="remove")
    async def ar_bots_remove(self, ctx, role: discord.Role):
        """remove bots auto role settings."""
        await ctx.bot.db.drop(ctx.guild.id, "autoroles", f"bots/{role.id}")
        await reply(ctx, "Auto roles updated.")

    @autorole.group(name="humans", invoke_without_command=True, fallback="status")
    async def ar_humans(self, ctx):
        """Inspect humans auto role settings."""
        await self.summary(ctx)

    @ar_humans.command(name="add")
    async def ar_humans_add(self, ctx, role: discord.Role):
        """add humans auto role settings."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        await ctx.bot.db.put(ctx.guild.id, "autoroles", f"humans/{role.id}", role.id)
        await reply(ctx, "Auto roles updated.")

    @ar_humans.command(name="remove")
    async def ar_humans_remove(self, ctx, role: discord.Role):
        """remove humans auto role settings."""
        await ctx.bot.db.drop(ctx.guild.id, "autoroles", f"humans/{role.id}")
        await reply(ctx, "Auto roles updated.")

    @autorole.group(name="spotify", invoke_without_command=True, fallback="status")
    async def ar_spotify(self, ctx):
        """Inspect spotify auto role settings."""
        await self.summary(ctx)

    @ar_spotify.command(name="set")
    async def ar_spotify_set(self, ctx, role: discord.Role):
        """set spotify auto role settings."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        require(
            ctx.bot.intents.presences, "Enable presence intent on the host and in Discord first."
        )
        async with ctx.bot.db.lock:
            await self.check_activity_role(ctx, role, "spotify")
            await ctx.bot.db.put(ctx.guild.id, "autoroles", "spotify", role.id)
        await reply(ctx, "Auto roles updated.")

    @ar_spotify.command(name="remove")
    async def ar_spotify_remove(self, ctx):
        """remove spotify auto role settings."""
        await ctx.bot.db.drop(ctx.guild.id, "autoroles", "spotify")
        await reply(ctx, "Auto roles updated.")

    @autorole.group(name="reset", invoke_without_command=True, fallback="status")
    async def ar_reset(self, ctx):
        """Inspect reset auto role settings."""
        await self.summary(ctx)

    @ar_reset.command(name="all")
    async def ar_reset_all(self, ctx):
        """Reset reset auto role settings."""
        await confirmed(ctx, "Clear all automatic role settings?")
        await ctx.bot.db.clear(ctx.guild.id, "autoroles", "%")
        await reply(ctx, "Auto roles updated.")

    @ar_reset.command(name="bots")
    async def ar_reset_bots(self, ctx):
        """Reset reset auto role settings."""
        await confirmed(ctx, "Clear bots automatic role settings?")
        await ctx.bot.db.clear(ctx.guild.id, "autoroles", "bots/%")
        await reply(ctx, "Auto roles updated.")

    @ar_reset.command(name="humans")
    async def ar_reset_humans(self, ctx):
        """Reset reset auto role settings."""
        await confirmed(ctx, "Clear humans automatic role settings?")
        await ctx.bot.db.clear(ctx.guild.id, "autoroles", "humans/%")
        await reply(ctx, "Auto roles updated.")

    @commands.Cog.listener()
    async def on_member_join(self, m):
        items = await self.bot.db.entries(m.guild.id, "autoroles")
        for key, rid in items.items():
            if key.startswith("bots/" if m.bot else "humans/"):
                await self.assign(m, rid, True, "Join auto role")

    async def assign(self, m, rid, enable, reason):
        role = m.guild.get_role(rid)
        try:
            self_role_ok(role)
            if enable and role not in m.roles:
                await m.add_roles(role, reason=reason)
            elif not enable and role in m.roles:
                await m.remove_roles(role, reason=reason)
        except (commands.CheckFailure, discord.HTTPException) as exc:
            await self.bot.db.audit(
                m.guild.id, None, "role assignment failed", m.id, str(exc)[:500]
            )

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="list")
    async def activityrole(self, ctx):
        """View automatic roles for visible Discord activities."""
        entries = await ctx.bot.db.entries(ctx.guild.id, "activity_roles")
        lines = [
            f"<@&{rid}> · {rule['kind']} · {rule['text'] or 'any activity name'}"
            for rid, rule in entries.items()
        ]
        if not ctx.bot.intents.presences:
            lines.insert(
                0, "Enable Presence Intent in Discord and set ENABLE_PRESENCES=true on the host."
            )
        await listing(ctx, "Activity roles", lines)

    @activityrole.command(name="set")
    async def activity_set(self, ctx, role: discord.Role, kind: ActivityKind, *, text: str = ""):
        """Assign a dedicated role for an activity type and optional matching text."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        db = ctx.bot.db
        async with db.lock:
            await self.check_activity_role(ctx, role, "activity")
            await db.put(
                ctx.guild.id, "activity_roles", role.id, {"kind": kind, "text": text.strip()}
            )
        status = "Activity role saved."
        if not ctx.bot.intents.presences:
            status += " Enable Presence Intent in Discord and set ENABLE_PRESENCES=true on the host to activate it."
        await reply(ctx, status)

    @activityrole.command(name="remove")
    async def activity_remove(self, ctx, role: discord.Role):
        """Remove an activity rule. Roles assigned by it clear on the next presence update."""
        async with ctx.bot.db.lock:
            await ctx.bot.db.drop(ctx.guild.id, "activity_roles", role.id)
        await reply(ctx, f"Removed the activity rule for {role.mention}.")

    async def check_activity_role(self, ctx, role, source):
        db = ctx.bot.db
        modes = {
            "spotify": await db.get(ctx.guild.id, "autoroles", "spotify") == role.id,
            "vanity": await db.get(ctx.guild.id, "vanity", "role") == role.id,
            "activity": await db.get(ctx.guild.id, "activity_roles", role.id) is not None,
        }
        require(
            not any(used for name, used in modes.items() if name != source),
            "Choose a dedicated role. This role is used by another activity rule.",
        )

    async def sync_activity_roles(self, member):
        db = self.bot.db
        gid = member.guild.id
        async with db.lock:
            tracked = set(await db.get(gid, "activity_role_members", member.id, []))
            rules = await db.entries(gid, "activity_roles")
            spotify = await db.get(gid, "autoroles", "spotify")
            vanity = await db.entries(gid, "vanity")
            activities = () if member.status == discord.Status.offline else member.activities
            matching = {
                int(rid) for rid, rule in rules.items() if matches_activity(activities, rule)
            }
            if spotify and any(isinstance(a, discord.Spotify) for a in activities):
                matching.add(spotify)
            if (
                vanity.get("enabled")
                and vanity.get("role")
                and activities
                and self.matches(member, vanity)
            ):
                matching.add(vanity["role"])
            current = {r.id for r in member.roles}
            for rid in (matching - current) | (tracked - matching):
                role = member.guild.get_role(rid)
                if rid not in matching and (role is None or rid not in current):
                    tracked.discard(rid)
                    continue
                try:
                    self_role_ok(role)
                    if rid in matching:
                        await member.add_roles(role, reason="Matched an activity role")
                        tracked.add(rid)
                    else:
                        await member.remove_roles(role, reason="Activity role no longer matches")
                        tracked.discard(rid)
                except (commands.CheckFailure, discord.HTTPException) as exc:
                    await db.audit(gid, None, "activity role failed", member.id, str(exc)[:500])
            if tracked:
                await db.put(gid, "activity_role_members", member.id, sorted(tracked))
            else:
                await db.drop(gid, "activity_role_members", member.id)

    @commands.Cog.listener()
    async def on_presence_update(self, before, after):
        if after.bot:
            return
        await self.sync_activity_roles(after)

    def matches(self, m, cfg):
        return any(
            isinstance(a, discord.CustomActivity)
            and cfg.get("phrase", "").casefold() in str(a).casefold()
            for a in m.activities
        )

    @gated("administrator")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="config", extras={"category": "Role Management"}
    )
    async def vanityroles(self, ctx):
        """Inspect opt-in custom status phrase roles (requires presence intent)."""
        await listing(
            ctx,
            "Vanity roles",
            [f"{k}: {v}" for k, v in (await ctx.bot.db.entries(ctx.guild.id, "vanity")).items()],
        )

    @vanityroles.command(name="setup")
    async def vanity_setup(self, ctx, role: discord.Role, *, phrase: commands.Range[str, 1, 100]):
        """Associate a visible custom status phrase with an ordinary role."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        require(ctx.bot.intents.presences, "Enable presence intent first.")
        async with ctx.bot.db.lock:
            await self.check_activity_role(ctx, role, "vanity")
            await ctx.bot.db.put_many(
                ctx.guild.id, "vanity", {"role": role.id, "phrase": phrase, "enabled": True}
            )
        await reply(ctx, "Status role enabled.")

    @vanityroles.command(name="toggle")
    async def vanity_toggle(self, ctx, enabled: bool):
        """Enable or pause status role changes."""
        await ctx.bot.db.put(ctx.guild.id, "vanity", "enabled", enabled)
        await reply(ctx, "Status role setting saved.")

    @vanityroles.command(name="reset")
    async def vanity_reset(self, ctx):
        """Clear status role settings. Tracked grants reconcile on presence updates."""
        await confirmed(ctx, "Clear vanity role settings?")
        await ctx.bot.db.clear(ctx.guild.id, "vanity")
        await reply(ctx, "Settings cleared.")

    @vanityroles.command(name="show")
    async def vanity_show(self, ctx):
        """Show the configured vanity role and phrase."""
        await delegated(ctx, self.vanityroles)

    @vanityroles.command(name="test")
    async def vanity_test(self, ctx, member: discord.Member):
        """Check a member's currently visible status against the phrase."""
        cfg = await ctx.bot.db.entries(ctx.guild.id, "vanity")
        require(
            ctx.bot.intents.presences and cfg.get("phrase"),
            "Configure a status phrase and presence intent first.",
        )
        await reply(ctx, f"Visible match: {self.matches(member, cfg)}")

    @vanityroles.command(name="stats")
    async def vanity_stats(self, ctx):
        """Count current holders of the configured status role."""
        rid = await ctx.bot.db.get(ctx.guild.id, "vanity", "role")
        role = ctx.guild.get_role(rid) if rid else None
        await reply(ctx, f"Current role holders: {len(role.members) if role else 0}")

    @gated("administrator")
    @commands.hybrid_group(
        name="rr",
        aliases=["reactionrole"],
        invoke_without_command=True,
        fallback="config",
        extras={"category": "Reaction Roles"},
    )
    async def rr(self, ctx):
        """Show this server's self-service role panels."""
        await self.panels(ctx)

    async def panels(self, ctx):
        entries = await ctx.bot.db.entries(ctx.guild.id, "role_panels")
        await listing(
            ctx,
            "Role panels",
            [
                f"{key} · {v['layout']} · {v['mode']} · {len(v['items'])} roles"
                for key, v in entries.items()
            ],
        )

    @rr.command(name="list")
    async def rr_list(self, ctx):
        """List published role panel message IDs."""
        await self.panels(ctx)

    @rr.command(name="add")
    async def rr_add(
        self,
        ctx,
        channel: discord.TextChannel,
        role: discord.Role,
        emoji: str,
        layout: Literal["buttons", "select", "reactions"] = "buttons",
        message_id: str = "",
    ):
        """Create a panel or append a role to an existing bot panel."""
        role_ok(ctx.author, role)
        self_role_ok(role)
        async with self.panel_lock:
            cfg = await ctx.bot.db.get(ctx.guild.id, "role_panels", message_id)
            require(
                not message_id or cfg and cfg["channel"] == channel.id,
                "Unknown panel in this channel.",
            )
            cfg = cfg or dict(channel=channel.id, layout=layout, items=[], mode="toggle")
            require(
                len(cfg["items"]) < 25
                and all(r["id"] != role.id and r["emoji"] != emoji for r in cfg["items"]),
                "Each panel allows 25 distinct roles and emoji.",
            )
            cfg["items"].append(dict(id=role.id, name=role.name, emoji=emoji))
            if message_id:
                msg = await channel.fetch_message(int(message_id))
            else:
                msg = await channel.send(embed=card("Choose your roles"))
            await self.edit_panel(msg, cfg)
            await ctx.bot.db.put(ctx.guild.id, "role_panels", msg.id, cfg)
            if cfg["layout"] == "reactions":
                await msg.add_reaction(emoji)
        await reply(ctx, f"Panel updated: {msg.jump_url}")

    async def edit_panel(self, msg, cfg):
        embed = card(
            "Choose your roles", "\n".join(f"{r['emoji']} · {r['name']}" for r in cfg["items"])
        )
        await msg.edit(
            embed=embed,
            view=RolePanel(self, cfg) if cfg["items"] and cfg["layout"] != "reactions" else None,
        )

    @rr.command(name="mode")
    async def rr_mode(
        self, ctx, message_id: str, mode: Literal["toggle", "persistent", "exclusive"]
    ):
        """Set toggle, keep-on-removal, or mutually exclusive selection."""
        async with self.panel_lock:
            cfg = await ctx.bot.db.get(ctx.guild.id, "role_panels", message_id)
            require(cfg, "Unknown panel.")
            cfg["mode"] = mode
            await ctx.bot.db.put(ctx.guild.id, "role_panels", message_id, cfg)
        await reply(ctx, "Panel mode saved.")

    @rr.command(name="remove")
    async def rr_remove(self, ctx, message_id: str, role: discord.Role):
        """Remove one role from a published panel."""
        async with self.panel_lock:
            cfg = await ctx.bot.db.get(ctx.guild.id, "role_panels", message_id)
            require(cfg, "Unknown panel.")
            cfg["items"] = [r for r in cfg["items"] if r["id"] != role.id]
            msg = await ctx.guild.get_channel(cfg["channel"]).fetch_message(int(message_id))
            await self.edit_panel(msg, cfg)
            await ctx.bot.db.put(ctx.guild.id, "role_panels", message_id, cfg)
        await reply(ctx, "Panel updated.")

    @rr.command(name="clear")
    async def rr_clear(self, ctx, message_id: str):
        """Deactivate a single role panel."""
        await confirmed(ctx, "Deactivate this panel?")
        await ctx.bot.db.drop(ctx.guild.id, "role_panels", message_id)
        await reply(ctx, "Panel deactivated.")

    @rr.command(name="reset")
    async def rr_reset(self, ctx):
        """Deactivate all role panels on this server."""
        await confirmed(ctx, "Deactivate every role panel in this server?")
        await ctx.bot.db.clear(ctx.guild.id, "role_panels")
        await reply(ctx, "All panels deactivated.")

    async def apply(self, m, mid, ids, reaction=None):
        async with self.panel_lock:
            db = self.bot.db
            require(
                not await db.get(m.guild.id, "security", "emergency", False),
                "Role changes paused during emergency.",
            )
            cfg = await db.get(m.guild.id, "role_panels", mid)
            require(cfg, "Panel is inactive.")
            valid = {r["id"] for r in cfg["items"]}
            for rid in ids:
                require(rid in valid, "Role is no longer on this panel.")
                role = m.guild.get_role(rid)
                self_role_ok(role)
                if reaction == "remove" and cfg["mode"] != "toggle":
                    continue
                if (
                    reaction == "remove"
                    or reaction is None
                    and role in m.roles
                    and cfg["mode"] == "toggle"
                ):
                    await m.remove_roles(role, reason="Self-service panel")
                else:
                    if cfg["mode"] == "exclusive":
                        for other in m.roles:
                            if other.id in valid and other != role:
                                self_role_ok(other)
                                await m.remove_roles(other, reason="Exclusive role selection")
                    await m.add_roles(role, reason="Self-service panel")

    async def reaction(self, p, action):
        g = self.bot.get_guild(p.guild_id)
        if not g:
            return
        db = self.bot.db
        cfg = await db.get(g.id, "role_panels", p.message_id)
        if not cfg or cfg["layout"] != "reactions":
            return
        ids = [r["id"] for r in cfg["items"] if r["emoji"] == str(p.emoji)]
        if not ids:
            return
        try:
            member = getattr(p, "member", None) or g.get_member(p.user_id)
            if member is None:
                member = await g.fetch_member(p.user_id)
            if not member.bot:
                await self.apply(member, p.message_id, ids, action)
        except discord.NotFound:
            return
        except (commands.CheckFailure, discord.HTTPException) as exc:
            await db.audit(g.id, None, "reaction role failed", p.user_id, str(exc)[:500])

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, p):
        await self.reaction(p, "add")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, p):
        await self.reaction(p, "remove")


async def setup(bot):
    await bot.add_cog(Assignment(bot))
