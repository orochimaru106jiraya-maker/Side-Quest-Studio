import asyncio
import logging
from typing import Literal

import discord
from discord.ext import commands, tasks

from cogs.moderation import audit_reason, record
from core.access import dangerous, gated, require, role_ok, target_ok
from core.overwrites import restore, restrict
from core.ui import confirmed, listing, reply

PERMISSION_GROUPS = {
    "General": discord.Permissions.general(),
    "Membership": discord.Permissions.membership(),
    "Text": discord.Permissions.text(),
    "Voice": discord.Permissions.voice(),
    "Events": discord.Permissions.events(),
}


async def member_role(ctx, member, role, adding, reason, minutes=None):
    if ctx.author.id != ctx.guild.owner_id or member.id != ctx.author.id:
        target_ok(ctx.author, member)
    role_ok(ctx.author, role)
    require(
        not adding or not role.permissions.administrator,
        "Administrator roles must be assigned in Discord server settings.",
    )
    db = ctx.bot.db
    key = f"{member.id}/{role.id}"
    async with db.lock:
        if minutes is not None:
            require(role not in member.roles, "Member already has that role.")
            await db.put(
                ctx.guild.id, "temp_roles", key, discord.utils.utcnow().timestamp() + minutes * 60
            )
        try:
            await (member.add_roles if adding else member.remove_roles)(
                role, reason=audit_reason(ctx, reason)
            )
        except discord.HTTPException:
            if minutes is not None:
                await db.drop(ctx.guild.id, "temp_roles", key)
            raise
        if minutes is None:
            await db.drop(ctx.guild.id, "temp_roles", key)
    await record(ctx, "role add" if adding else "role remove", member.id, f"{role.id} · {reason}")


class Management(commands.Cog, name="Server Management"):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.expiry.start()

    async def cog_unload(self):
        self.expiry.cancel()
        if task := self.expiry.get_task():
            await asyncio.gather(task, return_exceptions=True)

    @tasks.loop(seconds=60)
    async def expiry(self):
        now = discord.utils.utcnow().timestamp()
        for guild in self.bot.guilds:
            if guild.unavailable:
                continue
            for key, due in (await self.bot.db.jobs(guild.id, "temp_roles")).items():
                try:
                    if due <= now:
                        await self.expire_role(guild, key, due)
                except (discord.DiscordException, OSError, TypeError, ValueError) as exc:
                    logging.getLogger(__name__).warning(
                        "event=role_expiry_deferred guild=%s error=%s", guild.id, type(exc).__name__
                    )

    async def expire_role(self, guild, key, due):
        uid, rid = map(int, key.split("/"))
        db = self.bot.db
        role, member = guild.get_role(rid), guild.get_member(uid)
        try:
            role = role or await guild.fetch_role(rid)
            member = member or await guild.fetch_member(uid)
        except discord.NotFound:
            role = None
        async with db.lock:
            if await db.get(guild.id, "temp_roles", key) != due:
                return
            if role is not None:
                if (
                    not member
                    or not guild.me.guild_permissions.manage_roles
                    or not role.is_assignable()
                ):
                    return
                await member.remove_roles(role, reason="Temporary role expired")
            await db.drop(guild.id, "temp_roles", key)

    @expiry.before_loop
    async def before_expiry(self):
        await self.bot.wait_until_ready()

    @gated("manage_roles")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="info", extras={"category": "Role Management"}
    )
    async def role(self, ctx, role: discord.Role):
        """Inspect a server role and its permissions."""
        await listing(
            ctx,
            role.name,
            [
                f"Position {role.position} · {len(role.members)} cached members",
                f"Your top role: {ctx.author.top_role.position} · Bot top role: {ctx.guild.me.top_role.position}",
                f"Assignable by the bot: {'Yes' if role.is_assignable() else 'No'}",
                *[p.replace("_", " ").title() for p, v in role.permissions if v],
            ],
        )

    @role.command(name="add")
    async def role_add(
        self, ctx, member: discord.Member, role: discord.Role, *, reason: str = "Role assignment"
    ):
        """Assign a server role."""
        await member_role(ctx, member, role, True, reason)
        await reply(ctx, f"Assigned {role.mention} to {member.mention}.")

    @role.command(name="remove")
    async def role_remove(self, ctx, member: discord.Member, role: discord.Role, *, reason: str):
        """Remove a server role."""
        await member_role(ctx, member, role, False, reason)
        await reply(ctx, "Role updated.")

    @role.command(name="temp")
    async def role_temp(
        self,
        ctx,
        member: discord.Member,
        role: discord.Role,
        minutes: commands.Range[int, 1, 525600],
        *,
        reason: str,
    ):
        """Assign a role until its expiration."""
        await member_role(ctx, member, role, True, reason, minutes)
        await reply(ctx, "Role updated.")

    @role.command(name="create")
    async def role_create(self, ctx, *, name: commands.Range[str, 1, 100]):
        """Create an ordinary role with no elevated permissions."""
        role = await ctx.guild.create_role(name=name, reason=audit_reason(ctx, "Role creation"))
        await reply(ctx, f"Created {role.mention}.")

    @role.command(name="delete")
    async def role_delete(self, ctx, role: discord.Role):
        """Delete a lower-ranked role after confirmation."""
        role_ok(ctx.author, role)
        await confirmed(ctx, f"Delete {role.name}?")
        role_ok(ctx.author, role)
        await role.delete(reason=audit_reason(ctx, "Role deletion"))
        await reply(ctx, "Role deleted.")

    @role.command(name="edit")
    async def role_edit(
        self,
        ctx,
        role: discord.Role,
        name: commands.Range[str, 1, 100],
        color: discord.Color,
        position: int,
    ):
        """Edit role name, color and rank below both actors."""
        role_ok(ctx.author, role)
        ceiling = ctx.guild.me.top_role.position
        if ctx.author.id != ctx.guild.owner_id:
            ceiling = min(ceiling, ctx.author.top_role.position)
        require(0 < position < ceiling, "Position exceeds the permitted range.")
        await role.edit(
            name=name, color=color, position=position, reason=audit_reason(ctx, "Role edit")
        )
        await reply(ctx, "Role updated.")

    @gated("administrator")
    @role.command(name="setup")
    async def role_setup(self, ctx):
        """Configure command and category access, channels, interfaces, and reusable roles."""
        await self.bot.get_cog("Command Permissions").open_editor(ctx)

    @role.command(name="config")
    async def role_config(self, ctx, role: discord.Role):
        """Review general, membership, text, voice and moderation permissions for a role."""
        perms = role.permissions
        lines = [
            "Use `/role permission` to toggle a permission or `/role preset` to apply a preset."
        ]
        groups = {"Moderation and management": []}
        for name, enabled in perms:
            group = (
                "Moderation and management"
                if dangerous(name) and name != "administrator"
                else next(
                    (label for label, mask in PERMISSION_GROUPS.items() if getattr(mask, name)),
                    "Other",
                )
            )
            groups.setdefault(group, []).append(
                f"{'✓' if enabled else '–'} {name.replace('_', ' ').title()}"
            )
        for group, entries in groups.items():
            if entries:
                lines.extend([f"**{group}**", *sorted(entries)])
        await listing(ctx, f"{role.name} permissions", lines)

    @role.command(name="permission")
    async def role_permission(self, ctx, role: discord.Role, permission: str, enabled: bool):
        """Edit a single role permission. Elevated grants require the server owner."""
        role_ok(ctx.author, role)
        permission = "_".join(permission.casefold().split())
        require(permission in discord.Permissions.VALID_FLAGS, "Unknown permission name.")
        require(
            not enabled or getattr(ctx.author.guild_permissions, permission),
            "You lack that permission.",
        )
        if enabled and dangerous(permission):
            require(
                permission != "administrator" and ctx.author.id == ctx.guild.owner_id,
                "This grant requires manual review by the server owner.",
            )
            await confirmed(ctx, f"Grant dangerous permission {permission} to {role}?")
        async with ctx.bot.db.lock:
            role = await ctx.guild.fetch_role(role.id)
            role_ok(ctx.author, role)
            perms = role.permissions
            setattr(perms, permission, enabled)
            await role.edit(permissions=perms, reason=audit_reason(ctx, "Permission edit"))
        await record(ctx, "role permission", role.id, f"{permission} = {enabled}")
        await reply(ctx, "Permission updated.")

    @role_permission.autocomplete("permission")
    async def permission_choices(self, interaction: discord.Interaction, current: str):
        query = current.casefold().replace("_", " ")
        return [
            discord.app_commands.Choice(name=p.replace("_", " ").title(), value=p)
            for p, _ in discord.Permissions.none()
            if query in p.replace("_", " ")
        ][:25]

    @role.command(name="preset")
    async def role_preset(
        self,
        ctx,
        role: discord.Role,
        preset: Literal["reader", "participant", "voice", "general", "moderator"],
    ):
        """Replace base permissions with a general, moderator, or other preset."""
        role_ok(ctx.author, role)
        values = {
            "reader": ["view_channel", "read_message_history"],
            "participant": [
                "view_channel",
                "read_message_history",
                "send_messages",
                "add_reactions",
            ],
            "voice": ["view_channel", "connect", "speak"],
        }
        values["general"] = values["participant"] + ["use_application_commands"]
        values["moderator"] = values["general"] + [
            "manage_messages",
            "moderate_members",
            "view_audit_log",
        ]
        if preset == "moderator":
            require(
                ctx.author.id == ctx.guild.owner_id,
                "Only the server owner can apply the Moderator preset.",
            )
        perms = discord.Permissions(**{k: True for k in values[preset]})
        require(perms <= ctx.author.guild_permissions, "Preset exceeds your permissions.")
        labels = ", ".join(name.replace("_", " ") for name in values[preset])
        await confirmed(
            ctx, f"Replace {role.name}'s base permissions with {preset}?\nPermissions: {labels}."
        )
        async with ctx.bot.db.lock:
            role = await ctx.guild.fetch_role(role.id)
            role_ok(ctx.author, role)
            require(perms <= ctx.author.guild_permissions, "Preset exceeds your permissions.")
            await role.edit(permissions=perms, reason=audit_reason(ctx, "Role preset"))
        await record(ctx, "role preset", role.id, preset)
        await reply(ctx, "Preset applied.")

    @role.command(name="compare")
    async def compare(self, ctx, first: discord.Role, second: discord.Role):
        """List differences between two roles' base permissions."""
        await listing(
            ctx,
            "Permission differences",
            [
                f"{p}: {v} / {getattr(second.permissions, p)}"
                for p, v in first.permissions
                if v != getattr(second.permissions, p)
            ],
        )

    @gated("administrator")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="info", extras={"category": "Role Management"}
    )
    async def removerole(self, ctx, member: discord.Member, role: discord.Role, *, reason: str):
        """Remove a role from an eligible member."""
        await member_role(ctx, member, role, False, reason)
        await reply(ctx, "Role removed.")

    async def bulk(self, ctx, role, audience, add):
        require(
            ctx.author.guild_permissions.administrator,
            "Bulk changes require administrator permission.",
        )
        role_ok(ctx.author, role)
        members = [
            m
            for m in ctx.guild.members
            if (
                audience == "all"
                or audience == "humans"
                and not m.bot
                or audience == "bots"
                and m.bot
                or audience == "unverified"
                and not m.bot
                and len(m.roles) == 1
            )
            and (role in m.roles) != add
        ]
        await confirmed(ctx, f"Apply {role} change to up to {len(members)} members?")
        count, blocked, failed = 0, 0, 0
        for m in members:
            try:
                await member_role(ctx, m, role, add, "Bulk role management")
            except commands.CheckFailure:
                blocked += 1
            except discord.HTTPException:
                failed += 1
            else:
                count += 1
        await reply(
            ctx,
            f"Changed {count} of {len(members)} matched members. "
            f"Skipped by permission or role order: {blocked}. Discord failures: {failed}.",
        )

    @gated("administrator")
    @role.command(name="all")
    async def role_all(self, ctx, role: discord.Role):
        """Assign a role for eligible all members with confirmation."""
        await self.bulk(ctx, role, "all", True)

    @gated("administrator")
    @role.command(name="humans")
    async def role_humans(self, ctx, role: discord.Role):
        """Assign a role for eligible humans members with confirmation."""
        await self.bulk(ctx, role, "humans", True)

    @gated("administrator")
    @role.command(name="bots")
    async def role_bots(self, ctx, role: discord.Role):
        """Assign a role for eligible bots members with confirmation."""
        await self.bulk(ctx, role, "bots", True)

    @gated("administrator")
    @role.command(name="unverified")
    async def role_unverified(self, ctx, role: discord.Role):
        """Assign a role for eligible unverified members with confirmation."""
        await self.bulk(ctx, role, "unverified", True)

    @gated("administrator")
    @removerole.command(name="all")
    async def removerole_all(self, ctx, role: discord.Role):
        """Remove a role for eligible all members with confirmation."""
        await self.bulk(ctx, role, "all", False)

    @gated("administrator")
    @removerole.command(name="humans")
    async def removerole_humans(self, ctx, role: discord.Role):
        """Remove a role for eligible humans members with confirmation."""
        await self.bulk(ctx, role, "humans", False)

    @gated("administrator")
    @removerole.command(name="bots")
    async def removerole_bots(self, ctx, role: discord.Role):
        """Remove a role for eligible bots members with confirmation."""
        await self.bulk(ctx, role, "bots", False)

    async def channels(self, ctx, permission, undo, mass, reason):
        destinations = ctx.guild.text_channels if mass else [ctx.channel]
        if not mass:
            require(
                isinstance(ctx.channel, discord.abc.GuildChannel),
                "Run this command in a channel with its own permission overrides.",
            )
            require(
                ctx.channel.permissions_for(ctx.author).manage_roles,
                "You need Manage Roles in this channel.",
            )
        if mass:
            await confirmed(ctx, f"Change {permission} in {len(destinations)} channels?")
        op = restore if undo else restrict
        count = 0
        for channel in destinations:
            if (
                await op(
                    ctx.bot.db,
                    channel,
                    ctx.guild.default_role,
                    permission,
                    audit_reason(ctx, reason),
                )
                is not False
            ):
                count += 1
        await record(ctx, ctx.command.qualified_name, ctx.channel.id, reason)
        await reply(ctx, f"Updated {count} channel overwrites.")

    @gated("manage_roles")
    @commands.hybrid_command()
    async def lock(self, ctx, *, reason: str):
        """Restrict @everyone sending in this channel."""
        await self.channels(ctx, "send_messages", False, False, reason)

    @gated("manage_roles")
    @commands.hybrid_command()
    async def unlock(self, ctx, *, reason: str):
        """Restore @everyone sending in this channel."""
        await self.channels(ctx, "send_messages", True, False, reason)

    @gated("manage_roles")
    @commands.hybrid_command()
    async def hide(self, ctx, *, reason: str):
        """Restrict @everyone visibility in this channel."""
        await self.channels(ctx, "view_channel", False, False, reason)

    @gated("manage_roles")
    @commands.hybrid_command()
    async def unhide(self, ctx, *, reason: str):
        """Restore @everyone visibility in this channel."""
        await self.channels(ctx, "view_channel", True, False, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def lockall(self, ctx, *, reason: str):
        """Restrict @everyone sending in all text channels."""
        await self.channels(ctx, "send_messages", False, True, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def unlockall(self, ctx, *, reason: str):
        """Restore @everyone sending in all text channels."""
        await self.channels(ctx, "send_messages", True, True, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def hideall(self, ctx, *, reason: str):
        """Restrict @everyone visibility in all text channels."""
        await self.channels(ctx, "view_channel", False, True, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def unhideall(self, ctx, *, reason: str):
        """Restore @everyone visibility in all text channels."""
        await self.channels(ctx, "view_channel", True, True, reason)

    @gated("manage_channels")
    @commands.hybrid_command()
    async def slowmode(self, ctx, seconds: commands.Range[int, 0, 21600]):
        """Set the current channel's slowmode delay."""
        await ctx.channel.edit(slowmode_delay=seconds, reason=audit_reason(ctx, "Slowmode"))
        await reply(ctx, f"Slowmode set to {seconds}s.")

    @gated("manage_channels")
    @commands.hybrid_command()
    async def unslowmode(self, ctx):
        """Remove this channel's slowmode delay."""
        await ctx.channel.edit(slowmode_delay=0, reason=audit_reason(ctx, "Slowmode disabled"))
        await reply(ctx, "Slowmode disabled.")

    @gated("manage_channels")
    @commands.hybrid_command()
    async def clone(self, ctx):
        """Clone the settings of this channel."""
        require(
            isinstance(ctx.channel, discord.abc.GuildChannel),
            "Run this command in a server channel outside a thread.",
        )
        channel = await ctx.channel.clone(reason=audit_reason(ctx, "Clone"))
        await reply(ctx, f"Created {channel.mention}.")

    @gated("manage_channels")
    @commands.hybrid_group(invoke_without_command=True, fallback="inspect")
    async def channel(self, ctx, channel: discord.TextChannel):
        """Inspect a text channel's settings."""
        await reply(
            ctx,
            f"{channel.mention} · ID {channel.id} · slowmode {channel.slowmode_delay}s · category {channel.category}",
        )

    @channel.command(name="create")
    async def channel_create(self, ctx, *, name: commands.Range[str, 1, 100]):
        """Create a text channel."""
        created = await ctx.guild.create_text_channel(
            name, reason=audit_reason(ctx, "Channel creation")
        )
        await reply(ctx, f"Created {created.mention}.")

    @gated("administrator")
    @channel.command(name="permission")
    async def channel_permission(
        self, ctx, channel: discord.TextChannel, role: discord.Role, permission: str, value: str
    ):
        """Set a role overwrite to allow, deny, or inherit in a text channel."""
        role_ok(ctx.author, role)
        require(
            permission in dict(discord.Permissions.all_channel())
            and getattr(discord.Permissions.all_channel(), permission, False),
            "Choose a channel permission.",
        )
        require(value in {"allow", "deny", "inherit"}, "Choose allow, deny, or inherit.")
        await confirmed(ctx, f"Set {permission} to {value} for {role} in {channel.mention}?")
        ow = channel.overwrites_for(role)
        setattr(ow, permission, {"allow": True, "deny": False, "inherit": None}[value])
        await channel.set_permissions(
            role,
            overwrite=None if ow.is_empty() else ow,
            reason=audit_reason(ctx, "Channel permission edit"),
        )
        await reply(ctx, "Channel permission saved.")

    @gated("administrator")
    @channel.command(name="delete")
    async def channel_delete(self, ctx, channel: discord.TextChannel, *, reason: str):
        """Delete one text channel after confirmation."""
        await confirmed(ctx, f"Delete #{channel.name} and its messages permanently?")
        await channel.delete(reason=audit_reason(ctx, reason))
        await record(ctx, "channel delete", channel.id, reason)
        if ctx.interaction or channel != ctx.channel:
            await reply(ctx, "Channel deleted.")


async def setup(bot):
    await bot.add_cog(Management(bot))
