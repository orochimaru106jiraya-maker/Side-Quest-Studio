import asyncio
import json
import logging

import discord
from discord.ext import commands, tasks

from core.access import gated, require
from core.ui import reply

log = logging.getLogger("cosmic")


class Voice(commands.Cog, name="Voice Management"):
    def __init__(self, bot):
        self.bot = bot
        self.locks = [asyncio.Lock() for _ in range(16)]

    async def cog_load(self):
        self.sweep.start()

    async def cog_unload(self):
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
        cfg = await self.bot.db.get(ctx.guild.id, "voice", "lobby")
        if not cfg:
            return await reply(
                ctx, "Join-to-create is off. Staff can configure it with /voice setup."
            )
        room = ctx.author.voice and ctx.author.voice.channel
        row = room and await self.room(ctx.guild, room)
        details = f"Join <#{cfg['channel']}> to create a temporary room."
        if row:
            state = "private" if row["private_base"] is not None else "server permissions"
            details += (
                f" Your current room is managed by <@{row['owner']}> and uses {state} access."
            )
        await reply(ctx, details)

    @gated("manage_guild")
    @voice.command(name="setup")
    async def setup(
        self,
        ctx,
        lobby: discord.VoiceChannel,
        category: discord.CategoryChannel,
        enabled: bool = True,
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
                await self.bot.db.put(
                    ctx.guild.id, "voice", "lobby", {"channel": lobby.id, "category": category.id}
                )
            else:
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
                await self.privacy(ctx.guild, channel, row, ctx.author, private, fields)
            elif fields:
                await channel.edit(
                    **fields, reason=f"Temporary voice room updated by {ctx.author.id}"
                )
            else:
                raise commands.BadArgument("Choose a name, limit or privacy change.")
        await reply(ctx, "Temporary room updated.")

    async def privacy(self, guild, channel, row, owner, private, fields):
        channel = await guild.fetch_channel(channel.id)
        require(
            channel.permissions_for(guild.me).manage_roles,
            "I need Manage Permissions in this room to change its privacy.",
        )
        overwrites = dict(channel.overwrites)
        base = json.loads(row["private_base"]) if row["private_base"] is not None else None
        if private:
            for subject in (guild.default_role, owner, guild.me):
                overwrites.setdefault(subject, discord.PermissionOverwrite())
            saved = base or {}
            for subject, overwrite in overwrites.items():
                saved.setdefault(str(subject.id), [overwrite.view_channel, overwrite.connect])
                allowed = subject.id in {owner.id, guild.me.id}
                overwrite.view_channel = overwrite.connect = allowed
            await self.bot.db.execute(
                "UPDATE voice_rooms SET private_base=? WHERE channel=?",
                json.dumps(saved),
                channel.id,
            )
        elif base is not None:
            for subject, overwrite in overwrites.items():
                if (old := base.get(str(subject.id))) is None:
                    continue
                expected = subject.id in {row["owner"], guild.me.id}
                if overwrite.view_channel is expected:
                    overwrite.view_channel = old[0]
                if overwrite.connect is expected:
                    overwrite.connect = old[1]
            overwrites = {subject: ow for subject, ow in overwrites.items() if not ow.is_empty()}
        if private or base is not None:
            fields["overwrites"] = overwrites
        if fields:
            await channel.edit(**fields, reason=f"Temporary voice room updated by {owner.id}")
        if not private and base is not None:
            await self.bot.db.execute(
                "UPDATE voice_rooms SET private_base=NULL WHERE channel=?", channel.id
            )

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
            if row["private_base"] is not None:
                await self.privacy(ctx.guild, channel, row, member, True, {})
            await self.bot.db.execute(
                "UPDATE voice_rooms SET owner=? WHERE channel=?", member.id, channel.id
            )
        await reply(ctx, f"{member.mention} now controls this temporary room.")

    async def retire(self, guild, channel_id):
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.NotFound:
                pass
        if channel is not None:
            if not isinstance(channel, discord.VoiceChannel) or channel.members:
                return
            try:
                await channel.delete(reason="Empty temporary voice room")
            except discord.NotFound:
                pass
        await self.bot.db.execute(
            "DELETE FROM voice_rooms WHERE guild=? AND channel=?", guild.id, channel_id
        )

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
            try:
                channel = await guild.create_voice_channel(
                    f"{member.display_name[:85] or 'Member'}'s room",
                    category=category,
                    reason="Join-to-create voice lobby",
                )
                await self.bot.db.execute(
                    "INSERT INTO voice_rooms(channel,guild,owner) VALUES(?,?,?)",
                    channel.id,
                    guild.id,
                    member.id,
                )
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
