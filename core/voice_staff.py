"""Private, owner-bound recovery actions launched by voice setup."""

import discord

from core.access import require
from core.ui import Owned, Pages, confirmation, pages
from core.voice_panel import ERRORS, respond


async def authorize(cog, event, actor, source):
    member = event.guild and event.guild.get_member(event.user.id)
    require(
        member and member.id == actor and member.guild_permissions.manage_guild,
        "Voice recovery requires Manage Server.",
    )
    await cog.bot.permissions.check(event.guild, member, event.channel, cog.setup, source=source)
    return member


class RecoveryInput(discord.ui.Modal):
    def __init__(self, launcher, action):
        super().__init__(title=action, timeout=120)
        self.launcher, self.action = launcher, action
        self.key = discord.ui.TextInput(
            label="Room ID" if action == "Delete empty room" else "Operation key",
            max_length=80,
        )
        self.add_item(self.key)

    async def on_submit(self, event):
        launcher = self.launcher
        cog, guild = launcher.cog, event.guild
        try:
            actor = await authorize(cog, event, launcher.user, launcher.source)
            key = self.key.value.strip()
            if self.action == "Delete empty room":
                require(
                    key.isascii() and key.isdecimal() and 0 < int(key) < 2**63,
                    "Enter a room ID.",
                )
                room = guild.get_channel(int(key))
                row = room and await cog.room(guild, room)
                require(
                    row
                    and isinstance(room, discord.VoiceChannel)
                    and room.permissions_for(actor).manage_channels,
                    "Select a tracked room where you have Manage Channels.",
                )
                prompt = f"Delete empty tracked room <#{room.id}> belonging to <@{row['owner']}>?"
            else:
                op = await cog.operation(guild, key)
                require(op, "Unknown operation. Refresh the report.")
                prompt = f"{self.action} for {op['slot']}?"
                if self.action == "Dismiss uncertainty":
                    require(
                        op["kind"] in {"publish", "create"} and op["channel"] is None,
                        "Only unknown creation or publication results can be dismissed.",
                    )
                    prompt += " Confirm you checked Discord for a lost message or channel and resolved it manually."
                else:
                    require(
                        op["kind"] not in {"delete", "cooldown"},
                        "Use Delete empty room for cleanup and wait for cooldowns.",
                    )
            accepted = await confirmation(
                actor.id,
                lambda text, **kw: event.response.send_message(text, ephemeral=True, **kw),
                prompt,
            )
            async with cog.lock(guild):
                actor = await authorize(cog, accepted, launcher.user, launcher.source)
                if self.action == "Delete empty room":
                    current = await cog.room(guild, room)
                    require(
                        current
                        and current["revision"] == row["revision"]
                        and current["owner"] == row["owner"]
                        and room.permissions_for(actor).manage_channels,
                        "The room changed. Review it again.",
                    )
                    pending = await cog.operation(guild, f"room:{room.id}")
                    require(
                        await cog.retire(guild, room.id, retry=pending, manual=True),
                        "Deletion could not be confirmed. Check occupancy, protections and the report.",
                    )
                    result = "Room deletion confirmed."
                else:
                    current = await cog.operation(guild, key)
                    require(
                        current
                        and current["token"] == op["token"]
                        and current["channel"] == op["channel"],
                        "The operation changed. Refresh the report.",
                    )
                    if self.action == "Dismiss uncertainty":
                        await cog.finish(current, f"reviewed by {actor.id}")
                    else:
                        await cog.recover(guild, current)
                    result = (
                        "Still unresolved. Review the report."
                        if await cog.operation(guild, key)
                        else "Operation closed. Refresh the report to check the room."
                    )
                await cog.bot.db.audit(guild.id, actor.id, "voice recovery", reason=self.action)
            await accepted.followup.send(result, ephemeral=True)
        except ERRORS as exc:
            await respond(event, exc)


class StaffLauncher(Owned):
    def __init__(self, cog, user, source):
        super().__init__(user, timeout=180)
        self.cog, self.source = cog, source

    @discord.ui.button(label="Inspect voice recovery")
    async def inspect_rooms(self, event, button):
        try:
            await event.response.defer(ephemeral=True, thinking=True)
            await authorize(self.cog, event, self.user, self.source)
            report = pages("Voice recovery", await self.cog.findings(event.guild))
            view = Pages(self.user, report)
            for action in (
                "Retry operation",
                "Dismiss uncertainty",
                "Delete empty room",
            ):
                item = discord.ui.Button(label=action, row=1)

                async def launch(interaction, selected=action):
                    await interaction.response.send_modal(RecoveryInput(self, selected))

                item.callback = launch
                view.add_item(item)
            await event.followup.send(embed=report[0], view=view, ephemeral=True)
        except ERRORS as exc:
            await respond(event, exc)
