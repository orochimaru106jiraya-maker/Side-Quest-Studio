"""Discord components for the Midnight voice interface."""

import sqlite3

import discord
from discord.ext import commands

from core.access import require
from core.ui import Owned, card, confirmation

ROWS = (
    ("Lock", "Unlock", "Hide", "Unhide"),
    ("Limit", "Invite", "Ban", "Permit"),
    ("Rename", "Bitrate", "Region", "Template"),
    ("Chat", "Waiting", "Claim", "Transfer"),
)
MEMBER = {"Invite", "Ban", "Permit", "Transfer", "Admit"}
INPUTS = {
    "Limit": "Maximum members (0–99)",
    "Rename": "Channel name",
    "Bitrate": "Bitrate in kbps",
    "Region": "Region ID or auto",
}
MENUS = {
    "Template": ("Save template", "Apply template"),
    "Chat": ("Close chat", "Open chat"),
    "Waiting": ("Waiting on", "Waiting off", "Admit"),
}


ERRORS = (
    commands.CommandError,
    discord.HTTPException,
    discord.RateLimited,
    OSError,
    sqlite3.Error,
)


def panel_embed():
    return card(
        "Midnight Interface — Voice Controls",
        "Join your temporary voice room to manage its access, settings and ownership.",
    )


async def respond(interaction, error):
    message = (
        str(error)
        if isinstance(error, commands.CommandError)
        else f"Discord rejected this voice operation (code {error.code})."
        if isinstance(error, discord.HTTPException)
        else "Unable to verify the operation. Check the room and ask staff to review voice recovery."
    )
    send = (
        interaction.followup.send
        if interaction.response.is_done()
        else interaction.response.send_message
    )
    await send(message, ephemeral=True)


class VoiceInput(discord.ui.Modal):
    def __init__(self, panel, actor, action, lobby, room):
        super().__init__(title=action, timeout=120)
        self.panel, self.actor, self.action, self.lobby = panel, actor, action, lobby
        self.room = room
        self.value_field = discord.ui.TextInput(label=INPUTS[action], max_length=100)
        self.add_item(self.value_field)

    async def on_submit(self, interaction):
        if interaction.user.id != self.actor:
            await interaction.response.send_message("Open your own controls.", ephemeral=True)
        else:
            await self.panel.run(
                interaction,
                self.action,
                self.lobby,
                self.value_field.value,
                room=self.room,
            )


class Panel(discord.ui.View):
    def __init__(self, cog, user=None):
        super().__init__(timeout=None if user is None else 180)
        self.cog, self.user = cog, user
        for row, actions in enumerate(ROWS):
            for action in actions:
                button = discord.ui.Button(
                    label=action,
                    custom_id=f"voice:midnight:{action.lower()}",
                    row=row,
                    style=discord.ButtonStyle.danger
                    if action == "Ban"
                    else discord.ButtonStyle.secondary,
                )

                async def click(interaction, selected=action):
                    await self.open(interaction, selected)

                button.callback = click
                self.add_item(button)

    async def open(self, interaction, action):
        try:
            lobby = None
            if self.user is None:
                require(
                    interaction.guild_id and interaction.message,
                    "Open a published server panel.",
                )
                records = await self.cog.bot.db.entries(
                    interaction.guild_id, "voice_panel_messages"
                )
                lobby = next(
                    (
                        int(key)
                        for key, value in records.items()
                        if value["message"] == interaction.message.id
                        and value["channel"] == interaction.channel_id
                    ),
                    None,
                )
                require(lobby is not None, "This panel is no longer active.")
            else:
                require(
                    self.user == interaction.user.id,
                    "Open your own voice controls with /voice panel.",
                )
            _, _, room, row, _, _ = await self.cog.panel_room(interaction, action, lobby)
            expected = (
                room.id,
                row["revision"],
                interaction.message.id if lobby is not None else None,
            )
            if action in INPUTS:
                await interaction.response.send_modal(
                    VoiceInput(self, interaction.user.id, action, lobby, expected)
                )
            elif action in MEMBER or action in MENUS:
                await self.picker(interaction, action, lobby, expected)
            else:
                await self.run(interaction, action, lobby, room=expected)
        except ERRORS as exc:
            await respond(interaction, exc)

    async def picker(self, interaction, action, lobby, room):
        view = Owned(interaction.user.id, timeout=120)
        if action in MEMBER:
            select = discord.ui.UserSelect(placeholder="Choose a server member")
        else:
            select = discord.ui.Select(
                options=[discord.SelectOption(label=x) for x in MENUS[action]]
            )

        async def choose(event):
            chosen = select.values[0]
            if chosen == "Admit":
                await self.picker(event, chosen, lobby, room)
            else:
                await self.run(
                    event,
                    action if action in MEMBER else chosen,
                    lobby,
                    chosen if action in MEMBER else None,
                    room=room,
                )
                view.stop()

        select.callback = choose
        view.add_item(select)
        await interaction.response.send_message(action, view=view, ephemeral=True)

    async def run(self, interaction, action, lobby, value=None, *, room=None):
        try:
            if action in {"Transfer", "Claim"}:
                target = value if action == "Transfer" else interaction.user
                interaction = await confirmation(
                    interaction.user.id,
                    lambda text, **kw: interaction.response.send_message(
                        text, ephemeral=True, **kw
                    ),
                    f"Confirm changing ownership of <#{room[0]}> to <@{target.id}>?",
                )
            else:
                await interaction.response.defer(ephemeral=True, thinking=True)
            message = await self.cog.execute_control(
                interaction, action, value, lobby, expected_room=room
            )
        except ERRORS as exc:
            return await respond(interaction, exc)
        await interaction.followup.send(message, ephemeral=True)
