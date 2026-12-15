import asyncio
import json
import logging
from typing import Literal

import discord
from discord.ext import commands, tasks

from core.access import gated, require, role_ok
from core.ui import reply
from core.voice_controls import Controls
from core.voice_panel import Panel, panel_embed

log = logging.getLogger("cosmic")


class Voice(Controls, commands.Cog, name="Voice Management"):
    def __init__(self, bot):
        self.bot = bot
        self.locks = [asyncio.Lock() for _ in range(16)]

    async def cog_load(self):
        self.persistent_panel = Panel(self)
        self.bot.add_view(self.persistent_panel)
        self.sweep.start()

    async def cog_unload(self):
        self.persistent_panel.stop()
        self.sweep.cancel()
        if task := self.sweep.get_task():
            await asyncio.gather(task, return_exceptions=True)

    def lock(self, guild):
        return self.locks[guild.id % len(self.locks)]

    async def room(self, guild, channel):
        return await self.bot.db.one(
            "SELECT * FROM voice_rooms WHERE guild=? AND channel=?", guild.id, channel.id
        )

    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def voice(self, ctx):
        """Find the join-to-create lobby and your temporary room."""
        profiles = await self.bot.db.entries(ctx.guild.id, "voice_lobbies")
        legacy = await self.bot.db.get(ctx.guild.id, "voice", "lobby")
        if legacy:
            profiles.setdefault(str(legacy["channel"]), legacy)
        details = ", ".join(f"<#{cid}>" for cid in profiles)
        text = (
            f"Join a lobby to create a room: {details}."
            if details
            else "Join-to-create is off. Use /voice setup."
        )
        room = ctx.author.voice and ctx.author.voice.channel
        if room and (row := await self.room(ctx.guild, room)):
            text += f" Current room owner: <@{row['owner']}>."
        await reply(ctx, text + " Open your controls with /voice panel.")

    @voice.command(name="panel")
    async def panel(self, ctx):
        """Open the Midnight Interface for your temporary room."""
        await reply(ctx, embed=panel_embed(), view=Panel(self, user=ctx.author.id))

    @gated("manage_guild")
    @voice.command(name="publish")
    async def publish(self, ctx, lobby: discord.VoiceChannel):
        """Post a persistent Midnight Interface in the lobby's configured text channel."""
        async with self.lock(ctx.guild):
            cfg = await self.bot.db.get(ctx.guild.id, "voice_lobbies", lobby.id)
            destination = cfg and ctx.guild.get_channel(cfg.get("panel"))
            require(destination is not None, "Choose a panel channel in /voice setup first.")
            require(
                destination.permissions_for(ctx.author).view_channel,
                "You cannot view the panel channel.",
            )
            if existing := await self.bot.db.get(ctx.guild.id, "voice_panel_messages", lobby.id):
                if existing["channel"] == destination.id:
                    try:
                        message = await destination.fetch_message(existing["message"])
                    except discord.NotFound:
                        pass
                    else:
                        return await reply(
                            ctx, f"The lobby already has a panel: {message.jump_url}"
                        )
            message = await destination.send(embed=panel_embed(), view=self.persistent_panel)
            await self.bot.db.put(
                ctx.guild.id,
                "voice_panel_messages",
                lobby.id,
                {"channel": destination.id, "message": message.id},
            )
        await reply(ctx, f"Published {message.jump_url}")

    @gated("manage_guild")
    @voice.command(name="setup")
    async def setup(
        self,
        ctx,
        lobby: discord.VoiceChannel,
        category: discord.CategoryChannel,
        enabled: bool = True,
        name: commands.Range[str, 1, 100] = "{user}'s room",
        limit: commands.Range[int, 0, 99] = 0,
        panel_channel: discord.TextChannel = None,
        auto_delete: bool = True,
        privacy: Literal["normal", "locked", "hidden"] = "normal",
        staff_role: discord.Role = None,
        second_staff_role: discord.Role = None,
        waiting_channel: discord.VoiceChannel = None,
        allow_claim: bool = True,
        allow_transfer: bool = True,
    ):
        """Set the Discord voice lobby and destination category, or turn creation off."""
        async with self.lock(ctx.guild):
            if enabled:
                require(not await self.room(ctx.guild, lobby), "Choose a permanent voice lobby.")
                perms = category.permissions_for(ctx.guild.me)
                require(
                    perms.manage_channels and perms.connect and perms.move_members,
                    "I need Manage Channels, Connect and Move Members in that category.",
                )
                require(
                    lobby.permissions_for(ctx.guild.me).move_members,
                    "I need Move Members in the lobby.",
                )
                profiles = await self.bot.db.entries(ctx.guild.id, "voice_lobbies")
                legacy = await self.bot.db.get(ctx.guild.id, "voice", "lobby")
                require(
                    str(lobby.id) in profiles or len(profiles) < 25, "Use up to 25 voice lobbies."
                )
                require(
                    lobby.id not in {cfg.get("waiting") for cfg in profiles.values()},
                    "A lobby cannot also be a waiting room.",
                )
                if waiting_channel:
                    require(
                        waiting_channel.id != lobby.id
                        and str(waiting_channel.id) not in profiles
                        and (not legacy or legacy["channel"] != waiting_channel.id)
                        and not await self.room(ctx.guild, waiting_channel),
                        "Choose a permanent waiting channel separate from the creation lobbies.",
                    )
                if privacy != "normal" or staff_role or second_staff_role:
                    require(perms.manage_roles, "I need Manage Permissions in that category.")
                roles = [r for r in (staff_role, second_staff_role) if r]
                for role in roles:
                    role_ok(ctx.author, role)
                require(bool(name.strip()), "Enter a channel name.")
                cfg = dict(
                    channel=lobby.id,
                    category=category.id,
                    name=name.strip(),
                    limit=limit,
                    panel=panel_channel and panel_channel.id,
                    auto_delete=auto_delete,
                    privacy=privacy,
                    staff=[r.id for r in roles],
                    waiting=waiting_channel and waiting_channel.id,
                    claim=allow_claim,
                    transfer=allow_transfer,
                )
                await self.bot.db.put(ctx.guild.id, "voice_lobbies", lobby.id, cfg)
            else:
                await self.bot.db.drop(ctx.guild.id, "voice_lobbies", lobby.id)
            legacy = await self.bot.db.get(ctx.guild.id, "voice", "lobby")
            if legacy and legacy["channel"] == lobby.id:
                await self.bot.db.drop(ctx.guild.id, "voice", "lobby")
        await reply(
            ctx,
            "Temporary room creation enabled." if enabled else "Temporary room creation disabled.",
        )

    async def owned_room(self, ctx):
        channel = ctx.author.voice and ctx.author.voice.channel
        require(isinstance(channel, discord.VoiceChannel), "Join your temporary voice room first.")
        row = await self.room(ctx.guild, channel)
        require(row and row["owner"] == ctx.author.id, "Only the temporary room owner can do that.")
        require(
            not await self.bot.db.get(ctx.guild.id, "security", "emergency", False),
            "Temporary room changes are paused during emergency mode.",
        )
        return channel, row

    @voice.command(name="edit")
    async def edit(
        self,
        ctx,
        name: commands.Range[str, 1, 100] = None,
        limit: commands.Range[int, 0, 99] = None,
        private: bool = None,
    ):
        """Rename your room, set a user limit (0 for unlimited), or change its privacy."""
        async with self.lock(ctx.guild):
            channel, row = await self.owned_room(ctx)
            fields = {}
            if name is not None:
                require(bool(name.strip()), "Enter a channel name.")
                fields["name"] = name.strip()
            if limit is not None:
                fields["user_limit"] = limit
            if private is not None:
                state = self.room_state(ctx.guild, row)
                state.update(locked=private, hidden=private)
                await self.write_controls(ctx.guild, channel, row, ctx.author, state, fields)
            elif fields:
                await channel.edit(
                    **fields, reason=f"Temporary voice room updated by {ctx.author.id}"
                )
            else:
                raise commands.BadArgument("Choose a name, limit or privacy change.")
        await reply(ctx, "Temporary room updated.")

    @voice.command(name="transfer")
    async def transfer(self, ctx, member: discord.Member):
        """Give control of your temporary room to another member already in it."""
        async with self.lock(ctx.guild):
            channel, row = await self.owned_room(ctx)
            require(
                not member.bot
                and member.id != ctx.author.id
                and member.voice
                and member.voice.channel == channel,
                "Choose another human member currently in the room.",
            )
            require(
                json.loads(row["configuration"]).get("transfer", True),
                "Transfer is disabled for this lobby.",
            )
            await self.change_owner(ctx.guild, channel, row, member)
        await reply(ctx, f"{member.mention} now controls this temporary room.")

    async def retire(self, guild, channel_id):
        row = await self.bot.db.one(
            "SELECT * FROM voice_rooms WHERE guild=? AND channel=?", guild.id, channel_id
        )
        if row is None:
            return
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.NotFound:
                pass
        if channel is not None:
            if isinstance(channel, discord.VoiceChannel):
                if channel.members or not json.loads(row["configuration"]).get("auto_delete", True):
                    return
                try:
                    await channel.delete(reason="Empty temporary voice room")
                except discord.NotFound:
                    pass
        await self.bot.db.execute(
            "DELETE FROM voice_rooms WHERE guild=? AND channel=?", guild.id, channel_id
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        if isinstance(channel, discord.VoiceChannel):
            async with self.lock(channel.guild):
                await self.bot.db.execute(
                    "DELETE FROM voice_rooms WHERE guild=? AND channel=?",
                    channel.guild.id,
                    channel.id,
                )
                await self.bot.db.drop(channel.guild.id, "voice_lobbies", channel.id)
                await self.bot.db.drop(channel.guild.id, "voice_panel_messages", channel.id)
                legacy = await self.bot.db.get(channel.guild.id, "voice", "lobby")
                if legacy and legacy["channel"] == channel.id:
                    await self.bot.db.drop(channel.guild.id, "voice", "lobby")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if before.channel == after.channel:
            return
        guild = member.guild
        async with self.lock(guild):
            if before.channel and await self.room(guild, before.channel):
                try:
                    await self.retire(guild, before.channel.id)
                except discord.HTTPException as exc:
                    log.warning(
                        "Temporary voice cleanup failed in %s (Discord %s)", guild.id, exc.code
                    )
            if member.bot or not after.channel:
                return
            if (
                not isinstance(after.channel, discord.VoiceChannel)
                or guild.get_channel(after.channel.id) is None
            ):
                return
            cfg = await self.bot.db.get(guild.id, "voice_lobbies", after.channel.id)
            if not cfg:
                cfg = await self.bot.db.get(guild.id, "voice", "lobby")
            if not cfg or after.channel.id != cfg["channel"] or not member.voice:
                return
            if member.voice.channel != after.channel:
                return
            if await self.bot.db.get(guild.id, "security", "emergency", False):
                return
            category = guild.get_channel(cfg["category"])
            if not isinstance(category, discord.CategoryChannel):
                return
            access = category.permissions_for(member)
            if not access.view_channel or not access.connect:
                return
            if await self.bot.db.get(guild.id, "vcban", member.id):
                return
            try:
                await self.bot.permissions.check(guild, member, after.channel, self.voice)
            except commands.CheckFailure:
                return
            existing = await self.bot.db.one(
                "SELECT channel FROM voice_rooms WHERE guild=? AND lobby=? AND owner=?",
                guild.id,
                after.channel.id,
                member.id,
            )
            try:
                if existing:
                    channel = guild.get_channel(existing["channel"])
                    if channel is None:
                        try:
                            channel = await guild.fetch_channel(existing["channel"])
                        except discord.NotFound:
                            await self.retire(guild, existing["channel"])
                    if isinstance(channel, discord.VoiceChannel):
                        access = channel.permissions_for(member)
                        if not access.view_channel or not access.connect:
                            return
                        if member.voice and member.voice.channel == after.channel:
                            await member.move_to(
                                channel, reason="Return to existing temporary voice room"
                            )
                        return
                state = {
                    "locked": cfg.get("privacy") in {"locked", "hidden"},
                    "hidden": cfg.get("privacy") == "hidden",
                }
                fields = {"user_limit": cfg.get("limit", 0)}
                if state["locked"] or cfg.get("staff"):
                    fields["overwrites"] = await self.render_overwrites(
                        guild, category, member, cfg, state
                    )
                name = cfg.get("name", "{user}'s room").replace("{user}", member.display_name)
                channel = await guild.create_voice_channel(
                    name[:100].strip() or "Temporary room",
                    category=category,
                    reason="Join-to-create voice lobby",
                    **fields,
                )
                try:
                    await self.bot.db.execute(
                        "INSERT INTO voice_rooms(channel,guild,owner,lobby,configuration,controls) VALUES(?,?,?,?,?,?)",
                        channel.id,
                        guild.id,
                        member.id,
                        after.channel.id,
                        json.dumps(cfg),
                        json.dumps(state),
                    )
                except Exception:
                    await channel.delete(reason="Temporary room registration failed")
                    raise
                if member.voice and member.voice.channel == after.channel:
                    await member.move_to(channel, reason="Move into temporary voice room")
            except discord.HTTPException as exc:
                log.warning(
                    "Temporary voice creation or move failed in %s (Discord %s)", guild.id, exc.code
                )

    @tasks.loop(minutes=2)
    async def sweep(self):
        rows = await self.bot.db.rows("SELECT guild,channel FROM voice_rooms")
        for row in rows:
            guild = self.bot.get_guild(row["guild"])
            if guild is None or guild.unavailable:
                continue
            async with self.lock(guild):
                try:
                    await self.retire(guild, row["channel"])
                except discord.HTTPException as exc:
                    log.warning(
                        "Temporary voice cleanup failed in %s (Discord %s)", guild.id, exc.code
                    )

    @sweep.before_loop
    async def before_sweep(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Voice(bot))
