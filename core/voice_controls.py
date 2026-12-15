"""Shared permissions and mutations for temporary voice rooms."""

import json
from copy import deepcopy

import discord
from discord.ext import commands
from discord.http import Route

from core.access import require, target_ok
from core.voice_recovery import Recovery


class Controls(Recovery):
    async def render_overwrites(self, guild, channel, owner, cfg, state):
        overwrites = {subject: deepcopy(ow) for subject, ow in channel.overwrites.items()}
        applied = {}
        previous = state.pop("overwrites", {})
        staff = {rid for rid in cfg.get("staff", []) if guild.get_role(rid)}
        permitted = set(state.get("invited", []))
        banned = set(state.get("banned", []))
        restricted = {int(uid) for uid in await self.bot.db.entries(guild.id, "vcban")}
        for subject in (guild.default_role, guild.me, owner):
            overwrites.setdefault(subject, discord.PermissionOverwrite())
        for rid in staff:
            overwrites.setdefault(guild.get_role(rid), discord.PermissionOverwrite())
        for uid in permitted | banned:
            target = guild.get_member(uid)
            if target is not None:
                overwrites.setdefault(target, discord.PermissionOverwrite())
        for subject, overwrite in overwrites.items():
            uid = subject.id
            saved = previous.get(str(uid), {})
            force = {}
            for bit, (old, imposed) in saved.items():
                if getattr(overwrite, bit) is imposed and not (
                    uid in restricted and bit == "connect"
                ):
                    setattr(overwrite, bit, old)
            privileged = uid in staff or uid in permitted or uid in {owner.id, guild.me.id}
            for bit, active in (
                ("connect", state.get("locked") or state.get("waiting")),
                ("view_channel", state.get("hidden")),
                ("send_messages", state.get("chat_closed")),
            ):
                if active:
                    force[bit] = privileged
            if uid in permitted:
                force.update(connect=True, view_channel=True)
            if uid in banned or uid in restricted:
                force["connect"] = False
            if uid in staff and cfg.get("staff"):
                force.update(connect=True, view_channel=True)
            for bit, value in force.items():
                old = getattr(overwrite, bit)
                # A pre-existing explicit denial still belongs to Discord or another moderation tool.
                if value and old is False:
                    continue
                if old is not value:
                    applied.setdefault(str(uid), {})[bit] = [old, value]
                    setattr(overwrite, bit, value)
        state["overwrites"] = applied
        return {subject: ow for subject, ow in overwrites.items() if not ow.is_empty()}

    @staticmethod
    def room_state(guild, row):
        state = json.loads(row["controls"])
        if row["private_base"] is not None:
            baseline = json.loads(row["private_base"])
            state.update(
                locked=True,
                hidden=True,
                overwrites={
                    uid: {
                        bit: [old, int(uid) in {row["owner"], guild.me.id}]
                        for bit, old in zip(("view_channel", "connect"), saved, strict=True)
                    }
                    for uid, saved in baseline.items()
                },
            )
        return state

    async def write_controls(
        self, guild, channel, row, owner, state, fields, *, change_owner=False
    ):
        await self.apply_change(
            guild, channel, row, owner, state, fields, change_owner=change_owner
        )

    async def change_owner(self, guild, channel, row, member):
        state = self.room_state(guild, row)
        require(
            isinstance(member, discord.Member)
            and member.guild.id == guild.id
            and not member.bot
            and member.id != row["owner"]
            and member.voice
            and member.voice.channel == channel
            and guild.get_member(member.id),
            "Choose another human occupant.",
        )
        require(
            member.id not in state.get("banned", [])
            and not await self.bot.db.get(guild.id, "vcban", member.id),
            "This member is restricted from voice.",
        )
        await self.write_controls(guild, channel, row, member, state, {}, change_owner=True)

    async def panel_room(self, interaction, action, lobby):
        guild, actor = interaction.guild, interaction.user
        require(guild is not None, "Use these controls in a server.")
        actor = guild.get_member(actor.id)
        require(actor and not actor.bot, "You must be a current server member.")
        await self.bot.permissions.check(
            guild, actor, interaction.channel, self.panel, source="slash"
        )
        if lobby is not None:
            record = await self.bot.db.get(guild.id, "voice_panel_messages", lobby)
            require(
                record and interaction.channel_id == record["channel"],
                "This panel is no longer active.",
            )
        command = self.transfer if action == "Transfer" else self.edit
        await self.bot.permissions.check(guild, actor, interaction.channel, command, source="slash")
        require(
            not await self.bot.db.get(guild.id, "security", "emergency", False),
            "Voice changes are paused during emergency mode.",
        )
        channel = actor.voice and actor.voice.channel
        require(
            isinstance(channel, discord.VoiceChannel),
            "Join a tracked temporary voice room first.",
        )
        row = await self.room(guild, channel)
        require(
            row is not None and (lobby is None or row["lobby"] == lobby),
            "This panel does not manage your current channel.",
        )
        require(
            guild.get_channel(channel.id) is not None,
            "The room is no longer available.",
        )
        await self.available(guild, channel.id)
        cfg = json.loads(row["configuration"])
        perms = channel.permissions_for(actor)
        staff = perms.manage_channels and (
            actor.guild_permissions.administrator
            or any(role.id in cfg.get("staff", []) for role in actor.roles)
        )
        if action != "Claim":
            require(
                row["owner"] == actor.id or staff,
                "Only the room owner or authorized staff can do that.",
            )
        require(
            perms.view_channel and perms.connect,
            "You need native access to this voice room.",
        )
        return guild, actor, channel, row, cfg, staff

    async def execute_control(
        self, interaction, action, value=None, lobby=None, expected_room=None
    ):
        guild = interaction.guild
        require(guild is not None, "Use these controls in a server.")
        async with self.lock(guild):
            guild, actor, channel, row, cfg, staff = await self.panel_room(
                interaction, action, lobby
            )
            event_id = getattr(interaction, "id", None)
            if event_id is not None:
                require(
                    event_id not in self.handled,
                    "This action has already been processed.",
                )
                self.handled[event_id] = None
                if len(self.handled) > 2048:
                    self.handled.pop(next(iter(self.handled)))
            if isinstance(expected_room, tuple):
                expected_room, revision, message_id = expected_room
                require(
                    revision == row["revision"],
                    "Room settings changed. Open the control again.",
                )
                if lobby is not None:
                    record = await self.bot.db.get(guild.id, "voice_panel_messages", lobby)
                    require(
                        record and record["message"] == message_id,
                        "This panel is no longer active.",
                    )
            if action in {"Admit", "Ban", "Permit", "Invite", "Transfer"}:
                require(
                    isinstance(value, discord.Member) and value.guild.id == guild.id,
                    "Choose a member of this server.",
                )
                value = guild.get_member(value.id)
                require(value is not None, "This member is no longer available.")
            require(
                expected_room is None or channel.id == expected_room,
                "Your voice room changed. Open the control again.",
            )
            state = self.room_state(guild, row)
            owner = guild.get_member(row["owner"])
            if action == "Claim":
                require(actor.id != row["owner"], "You already own this room.")
                require(
                    staff or cfg.get("claim", True),
                    "Claiming is disabled for this lobby.",
                )
                require(
                    row["owner"] not in channel.voice_states
                    and (owner is None or not owner.voice or owner.voice.channel != channel),
                    "The current owner is still in the room.",
                )
                await self.change_owner(guild, channel, row, actor)
            elif action == "Transfer":
                require(
                    cfg.get("transfer", True) or staff,
                    "Transfer is disabled for this lobby.",
                )
                require(
                    isinstance(value, discord.Member)
                    and value.guild.id == guild.id
                    and not value.bot
                    and value.id != row["owner"]
                    and value.voice
                    and value.voice.channel == channel,
                    "Choose another human occupant.",
                )
                require(
                    value.id not in state.get("banned", []),
                    "Permit this member before transferring ownership.",
                )
                await self.change_owner(guild, channel, row, value)
            elif action in {"Limit", "Rename", "Bitrate", "Region"}:
                fields = await self.channel_fields(guild, action, value)
                require(
                    channel.permissions_for(guild.me).manage_channels,
                    "I need Manage Channels here.",
                )
                await channel.edit(**fields, reason="Midnight voice controls")
            elif action == "Save template":
                await self.bot.db.put(
                    guild.id,
                    "voice_templates",
                    actor.id,
                    {
                        "name": channel.name,
                        "limit": channel.user_limit,
                        "locked": bool(state.get("locked")),
                        "hidden": bool(state.get("hidden")),
                    },
                )
            else:
                require(owner is not None, "Claim the room before changing its permissions.")
                fields = {}
                bits = {
                    "Lock": ("locked", True),
                    "Unlock": ("locked", False),
                    "Hide": ("hidden", True),
                    "Unhide": ("hidden", False),
                    "Close chat": ("chat_closed", True),
                    "Open chat": ("chat_closed", False),
                    "Waiting on": ("waiting", True),
                    "Waiting off": ("waiting", False),
                }
                if action in bits:
                    key, enabled = bits[action]
                    if action == "Waiting on":
                        require(
                            isinstance(
                                guild.get_channel(cfg.get("waiting")),
                                discord.VoiceChannel,
                            ),
                            "Staff must configure a separate waiting channel in /voice setup.",
                        )
                    state[key] = enabled
                elif action in {"Ban", "Permit", "Invite", "Admit"}:
                    await self.member_access(
                        guild, channel, actor, owner, cfg, state, action, value
                    )
                elif action == "Apply template":
                    template = await self.bot.db.get(guild.id, "voice_templates", actor.id)
                    require(template is not None, "Save a template first.")
                    fields = {"name": template["name"], "user_limit": template["limit"]}
                    state.update(locked=template["locked"], hidden=template["hidden"])
                else:
                    raise commands.BadArgument("Choose a supported voice control.")
                await self.write_controls(guild, channel, row, owner, state, fields)
                if action == "Admit":
                    require(
                        value.voice
                        and value.voice.channel
                        and value.voice.channel.id == cfg["waiting"],
                        "The member left the waiting channel.",
                    )
                    fresh = await guild.fetch_channel(channel.id)
                    access = fresh.permissions_for(value)
                    require(
                        access.connect and access.view_channel,
                        "This member still lacks native room access.",
                    )
                    try:
                        await value.move_to(
                            fresh, reason="Admitted from the configured waiting room"
                        )
                    except (discord.DiscordException, OSError) as exc:
                        raise commands.CheckFailure(
                            "Room access granted, but movement could not be verified."
                        ) from exc
            await self.bot.db.audit(guild.id, actor.id, "voice control", channel.id, action)
        return f"{action} completed."

    async def member_access(self, guild, room, actor, owner, cfg, state, action, member):
        require(
            isinstance(member, discord.Member)
            and member.guild.id == guild.id
            and not member.bot
            and member.id != owner.id,
            "Choose another human member.",
        )
        invited, banned = set(state.get("invited", [])), set(state.get("banned", []))
        if action == "Ban":
            target_ok(actor, member)
            require(
                not member.guild_permissions.administrator
                and not any(role.id in cfg.get("staff", []) for role in member.roles),
                "Choose a member without staff or administrator access.",
            )
            banned.add(member.id)
            invited.discard(member.id)
        elif action == "Permit":
            banned.discard(member.id)
        else:
            require(member.id not in banned, "Use Permit to lift the room ban first.")
            require(
                not await self.bot.db.get(guild.id, "vcban", member.id),
                "This member is restricted from voice.",
            )
            category = room.category
            require(
                category is not None
                and category.permissions_for(member).connect
                and category.permissions_for(member).view_channel,
                "This member lacks access to the parent category.",
            )
            if action == "Admit":
                require(
                    state.get("waiting")
                    and member.voice
                    and member.voice.channel
                    and member.voice.channel.id == cfg.get("waiting"),
                    "Choose a member currently in the configured waiting channel.",
                )
                waiting = member.voice.channel
                require(
                    waiting.permissions_for(guild.me).move_members
                    and room.permissions_for(guild.me).move_members,
                    "I need Move Members in both voice channels.",
                )
            invited.add(member.id)
        state.update(invited=sorted(invited), banned=sorted(banned))

    async def channel_fields(self, guild, action, value):
        value = value.strip()
        if action == "Rename":
            require(1 <= len(value) <= 100, "Enter a name of 1–100 characters.")
            return {"name": value}
        if action == "Region":
            if value.casefold() == "auto":
                return {"rtc_region": None}
            regions = await self.bot.http.request(Route("GET", "/voice/regions"))
            ids = sorted(
                r["id"] for r in regions if not r.get("deprecated") and not r.get("custom")
            )
            require(value in ids, "Choose auto or a supported region: " + ", ".join(ids))
            return {"rtc_region": value}
        require(
            value.isascii() and value.isdecimal() and len(value) <= 6,
            "Enter a whole number.",
        )
        number = int(value)
        if action == "Limit":
            require(0 <= number <= 99, "Use 0–99 members. Zero means unlimited.")
            return {"user_limit": number}
        limit = int(guild.bitrate_limit) // 1000
        require(8 <= number <= limit, f"Use 8–{limit} kbps in this server.")
        return {"bitrate": number * 1000}
