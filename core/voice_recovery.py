"""Durable voice intents. All mutations run under the voice cog's guild lock."""

import json
import logging
import time
import uuid

import discord
from discord.ext import commands

from core.access import require

log = logging.getLogger("cosmic")
MAX_ATTEMPTS = 3
BITS = ("connect", "view_channel", "send_messages")


def snapshot(overwrites):
    return {
        str(subject.id): [getattr(ow, bit) for bit in BITS]
        for subject, ow in overwrites.items()
        if any(getattr(ow, bit) is not None for bit in BITS)
    }


def drift(channel, state):
    actual = snapshot(channel.overwrites)
    return any(
        actual.get(uid, [None] * 3)[BITS.index(bit)] != imposed
        for uid, bits in state.get("overwrites", {}).items()
        for bit, (_, imposed) in bits.items()
    )


class Recovery:
    async def operation(self, guild, slot):
        return await self.bot.db.one(
            "SELECT * FROM voice_operations WHERE guild=? AND slot=?", guild.id, slot
        )

    async def begin(self, guild, slot, kind, data, channel=None):
        saved = await self.bot.db.execute(
            "INSERT INTO voice_operations(guild,slot,token,kind,channel,data) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(guild,slot) DO NOTHING",
            guild.id,
            slot,
            uuid.uuid4().hex,
            kind,
            channel,
            json.dumps(data),
        )
        require(
            saved,
            "A voice operation is pending recovery. Ask staff to inspect voice setup.",
        )
        return await self.operation(guild, slot)

    async def finish(self, op, outcome="complete", *writes):
        await self.bot.db.transaction(
            *writes,
            (
                "INSERT INTO history(guild,action,target,reason) SELECT guild, 'voice ' || kind,channel,? "
                "FROM voice_operations WHERE token=?",
                outcome,
                op["token"],
            ),
            ("DELETE FROM voice_operations WHERE token=?", op["token"]),
        )

    async def failed(self, guild, op, error, *, manual=False):
        attempts = MAX_ATTEMPTS if manual else op["attempts"] + 1
        message = (
            error
            if isinstance(error, str)
            else type(error).__name__ + " " + str(getattr(error, "code", ""))
        )
        delay = max(120 * 2 ** min(attempts - 1, 3), getattr(error, "retry_after", 0))
        changed = await self.bot.db.execute(
            "UPDATE voice_operations SET attempts=?,retry_at=?,error=? WHERE token=? AND attempts<?",
            attempts,
            int(time.time() + delay),
            message,
            op["token"],
            MAX_ATTEMPTS,
        )
        if not changed:
            return
        log.warning(
            "event=voice_recovery guild=%s operation=%s attempt=%s error=%s",
            guild.id,
            op["kind"],
            attempts,
            message,
        )
        if attempts >= MAX_ATTEMPTS:
            await self.notify_staff(guild)

    async def notify_staff(self, guild):
        # Only the guild owner receives this hint. Never send diagnostics to a public panel.
        owner = guild.get_member(guild.owner_id)
        if owner and time.time() - await self.bot.db.get(guild.id, "voice", "alert", 0) >= 3600:
            await self.bot.db.put(guild.id, "voice", "alert", int(time.time()))
            try:
                await owner.send(
                    f"Voice recovery needs staff attention in server {guild.id}. "
                    "Open /voice setup without arguments."
                )
            except (discord.DiscordException, OSError):
                log.warning("event=voice_alert_unavailable guild=%s", guild.id)

    async def commit_change(self, guild, channel, op, *, recovering=False):
        """One guarded SQLite write, verified before the durable intent can be retired."""
        data = json.loads(op["data"])
        row = await self.room(guild, channel)
        require(row is not None, "The room registration is missing.")
        old = (data["owner"], data["revision"])
        new = (data["target"], data["revision"] + 1)
        current = (row["owner"], row["revision"])
        observed = snapshot(channel.overwrites)
        if (
            current == old
            and observed == data["before"]
            and (recovering or observed != data["after"])
        ):
            # With identical permissions only the SQLite revision proves a completed transfer.
            await self.finish(op, "unchanged")
            return False
        if observed != data["after"]:
            raise commands.CheckFailure("Discord permissions changed. Staff review is required.")
        if current == old:
            # A departed target with verified new overwrites is handled like any departed owner.
            # Finalizing the original intent here allows a fresh, authorized Claim.
            updated = await self.bot.db.execute(
                "UPDATE voice_rooms SET owner=?, controls=?, private_base=NULL, revision=revision+1 "
                "WHERE guild=? AND channel=? AND owner=? AND revision=?",
                new[0],
                json.dumps(data["state"]),
                guild.id,
                channel.id,
                *old,
            )
            require(updated, "Room ownership changed during recovery.")
            row = await self.room(guild, channel)
        require(
            row
            and (row["owner"], row["revision"]) == new
            and json.loads(row["controls"]) == data["state"],
            "Room verification failed.",
        )
        await self.finish(op, f"verified {old[0]} to {new[0]}")
        return True

    async def apply_change(self, guild, channel, row, owner, state, fields, *, change_owner):
        fresh = await guild.fetch_channel(channel.id)
        require(
            isinstance(fresh, discord.VoiceChannel) and fresh.guild.id == guild.id,
            "The voice room is no longer available.",
        )
        perms = fresh.permissions_for(guild.me)
        editing = not change_owner or any(
            state.get(key)
            for key in (
                "locked",
                "hidden",
                "waiting",
                "chat_closed",
                "overwrites",
                "invited",
                "banned",
            )
        )
        require(
            perms.manage_channels and (not editing or perms.manage_roles),
            "I need Manage Channels and Manage Permissions here.",
        )
        current = await self.room(guild, fresh)
        require(
            current and current["owner"] == row["owner"] and current["revision"] == row["revision"],
            "Room ownership changed. Open the control again.",
        )
        if (
            change_owner
            and guild.get_member(row["owner"]) is None
            and str(row["owner"]) not in snapshot(fresh.overwrites)
        ):
            # Discord may already have removed a departed owner's member overwrite.
            state.get("overwrites", {}).pop(str(row["owner"]), None)
        require(
            not drift(fresh, state),
            "Room permissions changed. Ask staff to inspect voice setup.",
        )
        if change_owner:
            require(
                owner.voice and owner.voice.channel == channel and guild.get_member(owner.id),
                "The new owner must still be in this room.",
            )
        before = snapshot(fresh.overwrites)
        if editing:
            fields["overwrites"] = await self.render_overwrites(
                guild, fresh, owner, json.loads(row["configuration"]), state
            )
        data = dict(
            owner=row["owner"],
            revision=row["revision"],
            target=owner.id,
            state=state,
            before=before,
            after=snapshot(fields.get("overwrites", fresh.overwrites)),
        )
        op = await self.begin(
            guild,
            f"room:{channel.id}",
            "owner" if change_owner else "controls",
            data,
            channel.id,
        )
        try:
            if editing:
                await fresh.edit(**fields, reason="Midnight voice controls")
                fresh = await guild.fetch_channel(channel.id)
            require(
                await self.commit_change(guild, fresh, op),
                "Discord did not apply the room permissions.",
            )
        except Exception as exc:
            await self.failed(guild, op, exc)
            raise

    async def available(self, guild, cid):
        require(
            not await self.bot.db.one(
                "SELECT 1 FROM voice_operations WHERE guild=? AND channel=? AND kind!='publish'",
                guild.id,
                cid,
            ),
            "This room has an unfinished operation. Ask staff to inspect voice recovery.",
        )

    async def record_panel(self, op, message_id):
        data = json.loads(op["data"])
        await self.finish(
            op,
            "published",
            (
                "INSERT INTO settings VALUES(?,'voice_panel_messages',?,?) "
                "ON CONFLICT(guild,section,key) DO UPDATE SET value=excluded.value",
                op["guild"],
                str(data["lobby"]),
                json.dumps(dict(channel=data["destination"], message=message_id)),
            ),
        )

    async def profiles(self, guild):
        profiles = await self.bot.db.entries(guild.id, "voice_lobbies")
        legacy = await self.bot.db.get(guild.id, "voice", "lobby")
        if legacy:
            profiles.setdefault(str(legacy["channel"]), legacy)
        return profiles

    async def findings(self, guild, *, check_messages=True):
        """Read-only inspection. Never infer room provenance from a name or a category."""
        db = self.bot.db
        results = []
        profiles = await self.profiles(guild)
        panels = await db.entries(guild.id, "voice_panel_messages")
        for key, cfg in profiles.items():
            for field, kind in (
                ("channel", discord.VoiceChannel),
                ("category", discord.CategoryChannel),
                ("waiting", discord.VoiceChannel),
            ):
                if field == "waiting" and not cfg.get(field):
                    continue
                if not isinstance(guild.get_channel(cfg.get(field)), kind):
                    results.append(f"Staff · lobby {key} missing {field}")
            if cfg.get("panel") and panels.get(key, {}).get("channel") != cfg["panel"]:
                results.append(f"Staff · lobby {key} needs /voice publish")
        for key, panel in panels.items():
            dest = guild.get_channel(panel.get("channel"))
            if not isinstance(dest, discord.TextChannel) or not panel.get("message"):
                results.append(f"Staff · lobby {key} missing panel destination or message")
            elif check_messages:
                try:
                    message = await dest.fetch_message(panel["message"])
                    if not self.valid_panel(guild, message):
                        results.append(f"Staff · lobby {key} invalid panel")
                except discord.NotFound:
                    results.append(f"Staff · lobby {key} deleted panel, use /voice publish")
                except (discord.DiscordException, OSError):
                    results.append(f"Staff · lobby {key} panel cannot be verified")
        receipts = await db.entries(guild.id, "voice_receipts")
        operations = await db.rows("SELECT * FROM voice_operations WHERE guild=?", guild.id)
        unfinished = {op["channel"] for op in operations}
        for row in await db.rows("SELECT * FROM voice_rooms WHERE guild=?", guild.id):
            cid, uid = row["channel"], row["owner"]
            label = f"room {cid} · owner {uid}"
            room = guild.get_channel(cid)
            issues = []
            receipt = receipts.pop(str(cid), None)
            if not receipt or receipt.get("lobby") != row["lobby"]:
                issues.append("missing or inconsistent creation receipt")
            if not isinstance(room, discord.VoiceChannel):
                results.append(f"Recoverable · {label} · check missing channel")
                continue
            try:
                cfg = json.loads(row["configuration"])
                state = self.room_state(guild, row)
                owner = guild.get_member(uid)
                if owner is None or owner.bot:
                    issues.append("missing or invalid owner")
                elif not owner.voice or owner.voice.channel != room:
                    label += " · owner away"
                if drift(room, state):
                    issues.append("permission mismatch")
                    actual = snapshot(room.overwrites)
                    for subject, changes in state["overwrites"].items():
                        for bit, (_, expected) in changes.items():
                            if actual.get(subject, [None] * 3)[BITS.index(bit)] != expected:
                                results.append(
                                    f"Staff · room {cid} · subject {subject} · expected {bit}={expected}"
                                )
                if cfg.get("category") and room.category_id != cfg["category"]:
                    issues.append("destination changed")
                if not issues and cid in unfinished:
                    results.append("Recoverable · " + label + " · operation pending")
                    continue
                if (cfg.get("waiting") or state.get("waiting")) and not isinstance(
                    guild.get_channel(cfg.get("waiting")), discord.VoiceChannel
                ):
                    issues.append("missing waiting room")
                if cfg.get("panel") and str(row["lobby"]) not in panels:
                    issues.append("missing panel reference")
            except (ValueError, AttributeError, KeyError, TypeError):
                issues.append("invalid room settings")
            results.append(
                ("Staff · " + label + " · " + ", ".join(issues)) if issues else "Healthy · " + label
            )
        for cid in receipts:
            results.append(f"Staff · receipt {cid} without room record")
        for op in operations:
            severity = "Staff" if op["attempts"] >= MAX_ATTEMPTS else "Recoverable"
            data = json.loads(op["data"])
            detail = f" → {data['target']}" if op["kind"] == "owner" else ""
            results.append(
                f"{severity} · {op['kind']} {op['slot']}{detail} · channel {op['channel'] or 'unknown'}"
                f" · attempts {op['attempts']} · {op['error'] or 'incomplete'}"
            )
            if op["kind"] in {"controls", "owner"} and op["attempts"] >= MAX_ATTEMPTS:
                for uid in data["before"].keys() | data["after"].keys():
                    old = data["before"].get(uid, [None] * 3)
                    new = data["after"].get(uid, [None] * 3)
                    for bit, previous, intended in zip(BITS, old, new, strict=True):
                        if previous != intended:
                            results.append(
                                f"Staff · {op['slot']} · subject {uid} · {bit} {previous} → {intended}"
                            )
        return results

    @staticmethod
    def valid_panel(guild, message):
        from core.voice_panel import ROWS

        expected = {f"voice:midnight:{label.lower()}" for row in ROWS for label in row}
        return message.author.id == guild.me.id and expected <= {
            getattr(component, "custom_id", None)
            for row in message.components
            for component in row.children
        }

    async def recover(self, guild, op):
        """Never replay an uncertain permission write or create request."""
        try:
            if op["kind"] == "create":
                await self.recover_creation(guild, op)
            elif op["kind"] == "cooldown":
                require(op["retry_at"] <= time.time(), "Wait for the Discord cooldown.")
                await self.finish(op, "cooldown elapsed")
            elif op["kind"] == "publish":
                destination = json.loads(op["data"])["destination"]
                dest = guild.get_channel(destination)
                if not dest:
                    try:
                        dest = await guild.fetch_channel(destination)
                    except discord.NotFound:
                        await self.finish(op, "destination absent")
                        return
                require(
                    dest and op["channel"],
                    "Check for an unregistered panel before publishing.",
                )
                try:
                    message = await dest.fetch_message(op["channel"])
                except discord.NotFound:
                    await self.finish(op, "panel absent")
                    return
                require(self.valid_panel(guild, message), "Invalid Midnight panel.")
                await self.record_panel(op, message.id)
            elif op["kind"] == "delete":
                if json.loads(op["data"]).get("manual"):
                    await self.failed(guild, op, "Renew deletion confirmation", manual=True)
                else:
                    await self.retire(guild, op["channel"], retry=op)
            elif op["kind"] in {"owner", "controls"}:
                try:
                    channel = await guild.fetch_channel(op["channel"])
                except discord.NotFound:
                    await self.forget(guild, op["channel"])
                    return
                require(isinstance(channel, discord.VoiceChannel), "Invalid voice channel.")
                await self.commit_change(guild, channel, op, recovering=True)
        except commands.CheckFailure as exc:
            await self.failed(guild, op, str(exc), manual=True)
        except Exception as exc:
            await self.failed(guild, op, exc)

    async def forget(self, guild, cid):
        """Only called for a confirmed deletion or Discord Unknown Channel."""
        await self.bot.db.transaction(
            ("DELETE FROM voice_rooms WHERE guild=? AND channel=?", guild.id, cid),
            (
                "DELETE FROM settings WHERE guild=? AND section='voice_receipts' AND key=?",
                guild.id,
                str(cid),
            ),
            (
                "DELETE FROM voice_operations WHERE guild=? AND channel=? AND kind!='publish'",
                guild.id,
                cid,
            ),
        )

    async def reconcile(self, guild):
        db = self.bot.db
        # Don't test a just-recovered move for emptiness before its gateway event arrives.
        for row in await db.rows("SELECT channel FROM voice_rooms WHERE guild=?", guild.id):
            try:
                await self.retire(guild, row["channel"])
            except Exception as exc:
                self.warn(guild.id, exc)
        for op in await db.rows(
            "SELECT * FROM voice_operations WHERE guild=? AND attempts<? AND retry_at<=? "
            "ORDER BY created_at LIMIT 20",
            guild.id,
            MAX_ATTEMPTS,
            int(time.time()),
        ):
            await self.recover(guild, op)

    async def remove_trigger(self, guild, cid):
        await self.bot.db.execute(
            "DELETE FROM settings WHERE guild=? AND "
            "((section IN ('voice_lobbies','voice_panel_messages') AND key=?) "
            "OR (section='voice' AND key='lobby' AND json_extract(value,'$.channel')=?))",
            guild.id,
            str(cid),
            cid,
        )

    async def inspect_periodically(self, guild):
        if self.next_inspection.get(guild.id, 0) <= time.monotonic():
            self.next_inspection[guild.id] = time.monotonic() + 1800
            for key in await self.profiles(guild):
                if guild.get_channel(int(key)) is None:
                    try:
                        await guild.fetch_channel(int(key))
                    except discord.NotFound:
                        async with self.lock(guild):
                            await self.remove_trigger(guild, int(key))
                    except (discord.DiscordException, OSError) as exc:
                        self.warn(guild.id, exc)
            if any(item.startswith("Staff") for item in await self.findings(guild)):
                await self.notify_staff(guild)

    def warn(self, gid, exc):
        if time.monotonic() >= self.next_warning.get(gid, 0):
            self.next_warning[gid] = time.monotonic() + 600
            log.warning(
                "event=voice_maintenance_failed guild=%s error=%s",
                gid,
                type(exc).__name__,
            )
