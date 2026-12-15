import asyncio
import json
from typing import Literal

import discord
from discord.ext import commands, tasks

from core.access import gated, require, role_ok
from core.ui import confirmed, reply
from core.voice_controls import Controls
from core.voice_panel import Panel, panel_embed
from core.voice_staff import StaffLauncher


class Voice(Controls, commands.Cog, name="Voice Management"):
    def __init__(self, bot):
        self.bot = bot
        self.disconnected = False
        self.handled = {}
        self.next_inspection = {}
        self.next_warning = {}
        self.locks = [asyncio.Lock() for _ in range(16)]

    async def cog_load(self):
        if self.sweep.is_running():
            return
        if not hasattr(self, "persistent_panel") or self.persistent_panel.is_finished():
            self.persistent_panel = Panel(self)
            self.bot.add_view(self.persistent_panel)
        self.sweep.start()

    async def cog_unload(self):
        self.persistent_panel.stop()
        self.sweep.cancel()
        if task := self.sweep.get_task():
            await asyncio.gather(task, return_exceptions=True)

    @commands.Cog.listener()
    async def on_disconnect(self):
        self.disconnected = True

    @commands.Cog.listener()
    async def on_ready(self):
        self.disconnected = False

    @commands.Cog.listener()
    async def on_resumed(self):
        self.disconnected = False

    def lock(self, guild):
        return self.locks[guild.id % len(self.locks)]

    async def room(self, guild, channel):
        return await self.bot.db.one(
            "SELECT * FROM voice_rooms WHERE guild=? AND channel=?",
            guild.id,
            channel.id,
        )

    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def voice(self, ctx):
        """Find the join-to-create lobby and your temporary room."""
        profiles = await self.profiles(ctx.guild)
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
            require(
                isinstance(destination, discord.TextChannel),
                "Choose a panel channel in /voice setup first.",
            )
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
                        require(
                            self.valid_panel(ctx.guild, message),
                            "Inspect the invalid panel and remove it before publishing again.",
                        )
                        return await reply(
                            ctx, f"The lobby already has a panel: {message.jump_url}"
                        )
            op = await self.begin(
                ctx.guild,
                f"panel:{lobby.id}",
                "publish",
                {"destination": destination.id, "lobby": lobby.id},
            )
            try:
                message = await destination.send(embed=panel_embed(), view=self.persistent_panel)
                await self.bot.db.execute(
                    "UPDATE voice_operations SET channel=? WHERE token=?",
                    message.id,
                    op["token"],
                )
                await self.record_panel(op, message.id)
            except Exception as exc:
                if isinstance(exc, discord.HTTPException) and exc.status in (
                    400,
                    401,
                    403,
                    404,
                    429,
                ):
                    await self.finish(op, f"Discord rejected publication {exc.code}")
                else:
                    await self.failed(ctx.guild, op, exc)
                raise
        await reply(ctx, f"Published {message.jump_url}")

    @gated("manage_guild")
    @voice.command(name="setup")
    async def setup(
        self,
        ctx,
        lobby: discord.VoiceChannel = None,
        category: discord.CategoryChannel = None,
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
        """Configure a lobby and category, or omit both to open private voice recovery."""
        if lobby is None and category is None:
            return await reply(
                ctx,
                "Open the private staff report to inspect voice rooms and operations.",
                view=StaffLauncher(self, ctx.author.id, "slash" if ctx.interaction else "prefix"),
            )
        require(lobby and (category or not enabled), "Choose a lobby and category.")
        async with self.lock(ctx.guild):
            if enabled:
                require(
                    not await self.room(ctx.guild, lobby),
                    "Choose a permanent voice lobby.",
                )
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
                    str(lobby.id) in profiles or len(profiles) < 25,
                    "Use up to 25 voice lobbies.",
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
                    require(
                        perms.manage_roles,
                        "I need Manage Permissions in that category.",
                    )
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
                change = (
                    "INSERT INTO settings VALUES(?,'voice_lobbies',?,?) "
                    "ON CONFLICT(guild,section,key) DO UPDATE SET value=excluded.value",
                    ctx.guild.id,
                    str(lobby.id),
                    json.dumps(cfg),
                )
            else:
                change = (
                    "DELETE FROM settings WHERE guild=? AND section='voice_lobbies' AND key=?",
                    ctx.guild.id,
                    str(lobby.id),
                )
            await self.bot.db.transaction(
                change,
                (
                    "DELETE FROM settings WHERE guild=? AND section='voice' AND key='lobby' "
                    "AND json_extract(value,'$.channel')=?",
                    ctx.guild.id,
                    lobby.id,
                ),
            )
        await reply(
            ctx,
            "Temporary room creation enabled." if enabled else "Temporary room creation disabled.",
        )

    async def owned_room(self, ctx):
        channel = ctx.author.voice and ctx.author.voice.channel
        require(
            isinstance(channel, discord.VoiceChannel),
            "Join your temporary voice room first.",
        )
        row = await self.room(ctx.guild, channel)
        require(
            row and row["owner"] == ctx.author.id,
            "Only the temporary room owner can do that.",
        )
        require(
            not await self.bot.db.get(ctx.guild.id, "security", "emergency", False),
            "Temporary room changes are paused during emergency mode.",
        )
        await self.available(ctx.guild, channel.id)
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
            expected = (channel.id, row["revision"])
            require(
                getattr(ctx, "voice_confirmation", expected) == expected,
                "Room changed. Confirm again.",
            )
            await self.change_owner(ctx.guild, channel, row, member)
        await reply(ctx, f"{member.mention} now controls this temporary room.")

    @transfer.before_invoke
    async def confirm_transfer(self, ctx):
        channel, row = await self.owned_room(ctx)
        ctx.voice_confirmation = (channel.id, row["revision"])
        target = ctx.kwargs.get("member") or ctx.args[-1]
        await confirmed(ctx, f"Transfer <#{channel.id}> to <@{target.id}>?")

    @staticmethod
    def in_use(channel):
        return bool(channel.members or len(channel.voice_states) or len(channel.scheduled_events))

    async def protected(self, guild, channel, row):
        cid = channel.id
        cfg = json.loads(row["configuration"])
        if (
            guild.unavailable
            or self.disconnected
            or not getattr(self.bot, "is_ready", lambda: True)()
            or cid == getattr(guild.afk_channel, "id", None)
        ):
            return True
        if await self.bot.db.get(guild.id, "security", "emergency", False):
            return True
        if cfg.get("category") and channel.category_id != cfg["category"]:
            return True
        profiles = await self.profiles(guild)
        return (
            cid in {cfg.get("waiting"), row["lobby"]}
            or str(cid) in profiles
            or any(c.get("waiting") == cid for c in profiles.values())
        )

    async def retire(self, guild, channel_id, *, retry=None, manual=False):
        db = self.bot.db
        row = await db.one(
            "SELECT * FROM voice_rooms WHERE guild=? AND channel=?",
            guild.id,
            channel_id,
        )
        if row is None:
            return False
        op = await db.one(
            "SELECT * FROM voice_operations WHERE guild=? AND channel=?",
            guild.id,
            channel_id,
        )
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.NotFound:
                await self.forget(guild, channel_id)
                return True
        if not isinstance(channel, discord.VoiceChannel) or channel.guild.id != guild.id:
            return False
        if op and (not retry or op["token"] != retry["token"] or op["kind"] != "delete"):
            return False
        if self.in_use(channel):
            if op:
                await self.finish(op, "occupied again")
            return False
        if not manual and not json.loads(row["configuration"]).get("auto_delete", True):
            return False
        receipt = await db.get(guild.id, "voice_receipts", channel_id)
        if (
            not receipt
            or receipt.get("lobby") != row["lobby"]
            or await self.protected(guild, channel, row)
        ):
            if op:
                await self.finish(op, "protected")
            return False
        if op and manual:
            await db.execute(
                "UPDATE voice_operations SET data=? WHERE token=?",
                json.dumps({"manual": True}),
                op["token"],
            )
        if not op:
            op = await self.begin(
                guild, f"room:{channel_id}", "delete", {"manual": manual}, channel_id
            )
        try:
            fresh = await guild.fetch_channel(channel_id)
            if (
                not isinstance(fresh, discord.VoiceChannel)
                or fresh.guild.id != guild.id
                or fresh.id != channel_id
                or await self.protected(guild, fresh, row)
                or self.in_use(channel)
                or self.in_use(fresh)
                or self.disconnected
                or guild.unavailable
            ):
                await self.finish(op, "protected or occupied")
                return False
            require(
                fresh.permissions_for(guild.me).manage_channels,
                "Missing Manage Channels",
            )
            await fresh.delete(reason="Empty temporary voice room")
        except discord.NotFound:
            pass
        except Exception as exc:
            await self.failed(guild, op, exc, manual=manual)
            return False
        await self.forget(guild, channel_id)
        return True

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        if isinstance(channel, discord.VoiceChannel):
            async with self.lock(channel.guild):
                await self.forget(channel.guild, channel.id)
                await self.remove_trigger(channel.guild, channel.id)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if before.channel == after.channel:
            return
        guild = member.guild
        async with self.lock(guild):
            if before.channel and await self.room(guild, before.channel):
                try:
                    await self.retire(guild, before.channel.id)
                except Exception as exc:
                    self.warn(guild.id, exc)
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
            try:
                await self.enter(guild, member, after.channel, cfg)
            except Exception as exc:
                self.warn(guild.id, exc)

    async def eligible(self, member, lobby, category):
        guild = member.guild
        if (
            self.disconnected
            or not member.voice
            or member.voice.channel != lobby
            or guild.unavailable
        ):
            return False
        if not isinstance(category, discord.CategoryChannel) or not isinstance(
            lobby, discord.VoiceChannel
        ):
            return False
        access = category.permissions_for(member)
        if not access.view_channel or not access.connect:
            return False
        if await self.bot.db.get(guild.id, "security", "emergency", False):
            return False
        if await self.bot.db.get(guild.id, "vcban", member.id):
            return False
        try:
            await self.bot.permissions.check(guild, member, lobby, self.voice)
        except commands.CheckFailure:
            return False
        return True

    async def enter(self, guild, member, lobby, cfg):
        db = self.bot.db
        category = guild.get_channel(cfg["category"])
        if not await self.eligible(member, lobby, category):
            return
        slot = f"create:{lobby.id}:{member.id}"
        if await self.operation(guild, slot):
            return
        existing = await db.one(
            "SELECT channel FROM voice_rooms WHERE guild=? AND lobby=? AND owner=?",
            guild.id,
            lobby.id,
            member.id,
        )
        if existing:
            try:
                channel = guild.get_channel(existing["channel"]) or await guild.fetch_channel(
                    existing["channel"]
                )
            except discord.NotFound:
                await self.forget(guild, existing["channel"])
            else:
                if isinstance(channel, discord.VoiceChannel) and not await self.operation(
                    guild, f"room:{channel.id}"
                ):
                    await self.move_from_lobby(member, lobby, channel)
                return
        # A lost registration with a surviving receipt needs inspection before creating another room.
        if await db.one(
            "SELECT 1 FROM settings s LEFT JOIN voice_rooms r ON r.guild=s.guild AND r.channel=CAST(s.key AS INTEGER) "
            "WHERE s.guild=? AND s.section='voice_receipts' AND r.channel IS NULL "
            "AND json_extract(s.value,'$.lobby')=? AND json_extract(s.value,'$.owner')=?",
            guild.id,
            lobby.id,
            member.id,
        ):
            return
        state = {
            "locked": cfg.get("privacy") in {"locked", "hidden"},
            "hidden": cfg.get("privacy") == "hidden",
        }
        fields = {"user_limit": cfg.get("limit", 0)}
        if state["locked"] or cfg.get("staff"):
            fields["overwrites"] = await self.render_overwrites(guild, category, member, cfg, state)
        name = cfg.get("name", "{user}'s room").replace("{user}", member.display_name)
        op = await self.begin(guild, slot, "create", dict(cfg=cfg, owner=member.id, state=state))
        if not member.voice or member.voice.channel != lobby:
            await self.finish(op, "left lobby")
            return
        try:
            channel = await guild.create_voice_channel(
                name[:100].strip() or "Temporary room",
                category=category,
                reason=f"Join-to-create {op['token']}",
                **fields,
            )
        except discord.RateLimited as exc:
            await self.creation_cooldown(guild, op, exc)
            return
        except discord.HTTPException as exc:
            if exc.status == 429:
                await self.creation_cooldown(guild, op, exc)
            elif exc.status in (400, 401, 403, 404):
                await self.finish(op, f"Discord rejected creation {exc.code}")
            else:
                await self.failed(guild, op, exc)
            return
        except Exception as exc:
            await self.failed(guild, op, exc)
            return
        try:
            await self.register_created(guild, op, channel)
        except Exception as exc:
            await self.failed(guild, op, exc)

    async def creation_cooldown(self, guild, op, exc):
        # A known rate-limit rejection has no channel to rediscover.
        await self.bot.db.execute(
            "UPDATE voice_operations SET kind='cooldown' WHERE token=?", op["token"]
        )
        await self.failed(guild, op, exc)

    async def move_from_lobby(self, member, lobby, channel):
        access = channel.permissions_for(member)
        require(
            access.view_channel
            and access.connect
            and lobby.permissions_for(member.guild.me).move_members
            and channel.permissions_for(member.guild.me).move_members,
            "Check voice access and Move Members permissions.",
        )
        if member.voice and member.voice.channel == lobby:
            await member.move_to(channel, reason="Join-to-create voice room")

    async def register_created(self, guild, op, channel):
        db = self.bot.db
        data = json.loads(op["data"])
        cfg, uid = data["cfg"], data["owner"]
        require(
            isinstance(channel, discord.VoiceChannel)
            and channel.guild.id == guild.id
            and channel.id not in (cfg["channel"], cfg.get("waiting")),
            "Invalid creation result.",
        )
        if not op["channel"]:
            require(
                await db.execute(
                    "UPDATE voice_operations SET channel=? WHERE token=? AND channel IS NULL",
                    channel.id,
                    op["token"],
                ),
                "Creation intent changed.",
            )
        if not await self.room(guild, channel):
            await db.transaction(
                (
                    "INSERT INTO voice_rooms(channel,guild,owner,lobby,configuration,controls) VALUES(?,?,?,?,?,?)",
                    channel.id,
                    guild.id,
                    uid,
                    cfg["channel"],
                    json.dumps(cfg),
                    json.dumps(data["state"]),
                ),
                (
                    "INSERT INTO settings VALUES(?,'voice_receipts',?,?)",
                    guild.id,
                    str(channel.id),
                    json.dumps(dict(lobby=cfg["channel"], owner=uid)),
                ),
            )
        row = await self.room(guild, channel)
        require(
            row and row["owner"] == uid and row["lobby"] == cfg["channel"],
            "Registration changed.",
        )
        member = guild.get_member(uid)
        lobby = guild.get_channel(cfg["channel"])
        category = guild.get_channel(cfg["category"])
        if (
            member
            and await self.eligible(member, lobby, category)
            and (await self.profiles(guild)).get(str(cfg["channel"])) == cfg
        ):
            await self.move_from_lobby(member, lobby, channel)
        await self.finish(op, "registered")

    async def recover_creation(self, guild, op):
        cid = op["channel"]
        if not cid:
            require(
                guild.me.guild_permissions.view_audit_log,
                "Unknown creation result. Inspect Discord's audit log.",
            )
            matches = {
                entry.target.id
                async for entry in guild.audit_logs(
                    limit=50,
                    user=guild.me,
                    action=discord.AuditLogAction.channel_create,
                )
                if entry.user_id == guild.me.id
                and entry.reason == f"Join-to-create {op['token']}"
                and entry.target
            }
            if len(matches) != 1:
                await self.failed(guild, op, "No unique creation in audit log")
                return
            cid = matches.pop()
        try:
            channel = await guild.fetch_channel(cid)
        except discord.NotFound:
            await self.forget(guild, cid)
            await self.finish(op, "channel gone")
            return
        await self.register_created(guild, op, channel)

    @tasks.loop(minutes=2)
    async def sweep(self):
        if self.disconnected:
            return
        try:
            guilds = await self.bot.db.rows(
                "SELECT guild FROM voice_rooms UNION SELECT guild FROM voice_operations "
                "UNION SELECT guild FROM settings WHERE section IN "
                "('voice_lobbies','voice_panel_messages','voice_receipts') OR (section='voice' AND key='lobby')"
            )
        except Exception as exc:
            self.warn(None, exc)
            return
        for row in guilds:
            guild = self.bot.get_guild(row["guild"])
            if guild is None or guild.unavailable:
                continue
            try:
                async with self.lock(guild):
                    await self.reconcile(guild)
                await self.inspect_periodically(guild)
            except Exception as exc:
                self.warn(guild.id, exc)

    @sweep.before_loop
    async def before_sweep(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Voice(bot))
