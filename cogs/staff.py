import discord
from discord.ext import commands

from cogs.management import member_role
from cogs.moderation import audit_reason, record
from core.access import gated, require, role_ok, target_ok
from core.overwrites import restore, restrict
from core.ui import confirmed, listing, reply


class Staff(commands.Cog, name="Staff Operations"):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_guild_channel_create(self, ch):
        if isinstance(ch, discord.TextChannel):
            section, bits = (
                "chatban",
                [
                    "send_messages",
                    "send_messages_in_threads",
                    "create_public_threads",
                    "create_private_threads",
                ],
            )
        elif isinstance(ch, (discord.VoiceChannel, discord.StageChannel)):
            section, bits = "vcban", ["connect"]
        else:
            return
        for uid in await self.bot.db.entries(ch.guild.id, section):
            member = ch.guild.get_member(int(uid))
            if (
                member
                and member.id != ch.guild.owner_id
                and not member.guild_permissions.administrator
                and member.top_role < ch.guild.me.top_role
            ):
                await restrict(self.bot.db, ch, member, bits, "Persistent member restriction")

    async def restriction(self, ctx, member, voice, undo, reason):
        target_ok(ctx.author, member)
        require(
            not member.guild_permissions.administrator, "Administrators bypass channel overwrites."
        )
        section = "vcban" if voice else "chatban"
        channels = (
            ctx.guild.voice_channels + ctx.guild.stage_channels
            if voice
            else ctx.guild.text_channels
        )
        bits = (
            ["connect"]
            if voice
            else [
                "send_messages",
                "send_messages_in_threads",
                "create_public_threads",
                "create_private_threads",
            ]
        )
        await confirmed(ctx, f"Change {section} for {member} across {len(channels)} channels?")
        target_ok(ctx.author, member)
        if not undo:
            await ctx.bot.db.put(ctx.guild.id, section, member.id, reason)
        for ch in channels:
            await (restore if undo else restrict)(
                ctx.bot.db, ch, member, bits, audit_reason(ctx, reason)
            )
        if voice and not undo and member.voice:
            await member.move_to(None, reason=audit_reason(ctx, reason))
        if undo:
            await ctx.bot.db.drop(ctx.guild.id, section, member.id)
        await record(ctx, ctx.command.name, member.id, reason)
        await reply(ctx, "Channel restrictions updated.")

    @gated("administrator")
    @commands.hybrid_command()
    async def vcban(self, ctx, member: discord.Member, *, reason: str):
        """Restrict voice permissions across existing channels."""
        await self.restriction(ctx, member, True, False, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def vcunban(self, ctx, member: discord.Member, *, reason: str):
        """Restore saved voice permissions across existing channels."""
        await self.restriction(ctx, member, True, True, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def chatban(self, ctx, member: discord.Member, *, reason: str):
        """Restrict text permissions across existing channels."""
        await self.restriction(ctx, member, False, False, reason)

    @gated("administrator")
    @commands.hybrid_command()
    async def unchatban(self, ctx, member: discord.Member, *, reason: str):
        """Restore saved text permissions across existing channels."""
        await self.restriction(ctx, member, False, True, reason)

    @gated("moderate_members")
    @commands.hybrid_command()
    async def vcbanlist(self, ctx):
        """List members with tracked vcban restrictions."""
        await listing(
            ctx,
            "vcban restrictions",
            [f"<@{k}> · {v}" for k, v in (await ctx.bot.db.entries(ctx.guild.id, "vcban")).items()],
        )

    @gated("moderate_members")
    @commands.hybrid_command()
    async def chatbanlist(self, ctx):
        """List members with tracked chatban restrictions."""
        await listing(
            ctx,
            "chatban restrictions",
            [
                f"<@{k}> · {v}"
                for k, v in (await ctx.bot.db.entries(ctx.guild.id, "chatban")).items()
            ],
        )

    @gated("administrator")
    @commands.hybrid_command()
    async def nuke(self, ctx, *, reason: str):
        """Owner only. Replace this text channel with an empty clone."""
        require(
            ctx.author.id == ctx.guild.owner_id and isinstance(ctx.channel, discord.TextChannel),
            "Server owner and text channel required.",
        )
        await confirmed(
            ctx,
            f"Permanently delete #{ctx.channel.name} and ALL its messages, then use a new channel ID? Integrations will need reconfiguration.",
        )
        new = await ctx.channel.clone(reason=audit_reason(ctx, reason))
        await new.send(f"Replacement for #{ctx.channel.name}. Requested by {ctx.author}.")
        await ctx.channel.delete(reason=audit_reason(ctx, reason))
        await record(ctx, "nuke", new.id, reason)
        if ctx.interaction:
            await reply(ctx, f"Channel replaced with {new.mention}.")

    @gated("manage_roles")
    @commands.hybrid_command(extras={"category": "Role Management"})
    async def give(
        self, ctx, member: discord.Member, role: discord.Role, *, reason: str = "Role assignment"
    ):
        """Give one eligible member a role."""
        await member_role(ctx, member, role, True, reason)
        await reply(ctx, "Role assigned.")

    @gated("manage_roles")
    @commands.hybrid_command(extras={"category": "Role Management"})
    async def roleicon(self, ctx, role: discord.Role, emoji: str):
        """Set a role's Unicode icon on servers supporting role icons."""
        role_ok(ctx.author, role)
        require("ROLE_ICONS" in ctx.guild.features, "This server lacks role icons.")
        await role.edit(display_icon=emoji, reason=audit_reason(ctx, "Role icon"))
        await reply(ctx, "Icon updated.")

    @gated("manage_expressions")
    @commands.hybrid_command()
    async def delemoji(self, ctx, emoji: discord.Emoji, *, reason: str):
        """Delete a custom emoji from this server."""
        require(emoji.guild_id == ctx.guild.id, "Choose an emoji from this server.")
        await confirmed(ctx, f"Delete {emoji.name}?")
        await emoji.delete(reason=audit_reason(ctx, reason))
        await record(ctx, "delemoji", emoji.id, reason)
        await reply(ctx, "Emoji deleted.")

    @gated("manage_expressions")
    @commands.hybrid_command()
    async def delsticker(self, ctx, sticker: discord.GuildSticker, *, reason: str):
        """Delete a sticker from this server."""
        require(sticker.guild_id == ctx.guild.id, "Choose a sticker from this server.")
        await confirmed(ctx, f"Delete {sticker.name}?")
        await sticker.delete(reason=audit_reason(ctx, reason))
        await record(ctx, "delsticker", sticker.id, reason)
        await reply(ctx, "Sticker deleted.")

    @gated("manage_roles")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="check", extras={"category": "Role Management"}
    )
    async def topcheck(self, ctx, member: discord.Member):
        """Check whether both actors outrank a member."""
        require(
            await ctx.bot.db.get(ctx.guild.id, "topcheck", "enabled", True),
            "The hierarchy inspection command is disabled.",
        )
        target_ok(ctx.author, member)
        await reply(ctx, "Both you and the bot outrank this member.")

    @topcheck.command(name="enable")
    async def top_enable(self, ctx):
        """Configure the optional hierarchy inspection command."""
        await ctx.bot.db.put(ctx.guild.id, "topcheck", "enabled", True)
        enabled = await ctx.bot.db.get(ctx.guild.id, "topcheck", "enabled", True)
        await reply(
            ctx, f"Hierarchy inspection enabled: {enabled}. Role enforcement is always active."
        )

    @topcheck.command(name="disable")
    async def top_disable(self, ctx):
        """Configure the optional hierarchy inspection command."""
        await ctx.bot.db.put(ctx.guild.id, "topcheck", "enabled", False)
        enabled = await ctx.bot.db.get(ctx.guild.id, "topcheck", "enabled", True)
        await reply(
            ctx, f"Hierarchy inspection enabled: {enabled}. Role enforcement is always active."
        )

    @topcheck.command(name="status")
    async def top_status(self, ctx):
        """Inspect the optional hierarchy inspection command."""
        enabled = await ctx.bot.db.get(ctx.guild.id, "topcheck", "enabled", True)
        await reply(
            ctx, f"Hierarchy inspection enabled: {enabled}. Role enforcement is always active."
        )

    @gated("administrator")
    @commands.hybrid_command(extras={"category": "Configuration"})
    async def commandrole(
        self, ctx, command: str, role: discord.Role = None, restricted: bool = True
    ):
        """Show, add, or remove a command’s required roles. Existing permissions still apply."""
        require(ctx.author.id == ctx.guild.owner_id, "Server owner required.")
        command = " ".join(command.removeprefix("/").casefold().split())
        cmd = next(
            (
                c
                for name in (command, f"utility {command}", f"info {command}")
                if (c := ctx.bot.get_command(name))
            ),
            None,
        )
        if cmd is None and " " in command:
            parent, fallback = command.rsplit(" ", 1)
            group = ctx.bot.get_command(parent)
            if getattr(group, "fallback", None) == fallback:
                cmd = group
        require(
            cmd is not None, "Unknown command. Choose its full command name from the suggestions."
        )
        db = ctx.bot.db
        if role is None:
            lines = []
            for item in [cmd, *cmd.parents]:
                roles = await db.get(ctx.guild.id, "command_roles", item.qualified_name, [])
                names = ", ".join(f"<@&{rid}>" for rid in roles)
                lines.append(f"`{item.qualified_name}` · {names or 'No extra role required'}")
            return await listing(ctx, "Command role restrictions", lines)
        require(
            role.guild.id == ctx.guild.id and not role.is_default(),
            "Choose a specific role from this server.",
        )
        async with db.lock:
            roles = set(await db.get(ctx.guild.id, "command_roles", cmd.qualified_name, []))
            (roles.add if restricted else roles.discard)(role.id)
            await db.put(ctx.guild.id, "command_roles", cmd.qualified_name, sorted(roles))
        await reply(ctx, "Command restriction saved.")

    @commandrole.autocomplete("command")
    async def command_choices(self, interaction: discord.Interaction, current: str):
        if not interaction.guild or interaction.user.id != interaction.guild.owner_id:
            return []
        query = current.lstrip("/").casefold()
        names = sorted(c.qualified_name for c in self.bot.walk_commands() if not c.hidden)
        return [
            discord.app_commands.Choice(name=name, value=name) for name in names if query in name
        ][:25]


async def setup(bot):
    await bot.add_cog(Staff(bot))
