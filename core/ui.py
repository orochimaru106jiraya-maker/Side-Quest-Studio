import logging

import discord
from discord.ext import commands

log = logging.getLogger("cosmic")

BRAND = "Cosmic ki baddie"


def card(title, description=None):
    return discord.Embed(
        title=title[:256], description=(description or "")[:4096], color=0x8257DB
    ).set_footer(text=BRAND)


async def reply(ctx, message=None, **kwargs):
    if ctx.interaction and ctx.interaction.is_expired():
        log.warning("Interaction expired before %s could reply", ctx.command)
        return
    return await ctx.send(message, ephemeral=bool(ctx.interaction), **kwargs)


class Owned(discord.ui.View):
    def __init__(self, user, **kwargs):
        super().__init__(**kwargs)
        self.user = user

    async def interaction_check(self, interaction):
        if interaction.user.id == self.user:
            return True
        await interaction.response.send_message(
            "Open your own command to use these controls.", ephemeral=True
        )
        return False


class Pages(Owned):
    def __init__(self, user, pages):
        super().__init__(user, timeout=180)
        self.pages, self.index = pages, 0
        self.refresh()

    def refresh(self):
        self.previous.disabled = self.index == 0
        self.next_page.disabled = self.index + 1 >= len(self.pages)

    async def turn(self, interaction, offset):
        self.index = max(0, min(len(self.pages) - 1, self.index + offset))
        self.refresh()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="Previous")
    async def previous(self, interaction, button):
        await self.turn(interaction, -1)

    @discord.ui.button(label="Next")
    async def next_page(self, interaction, button):
        await self.turn(interaction, 1)


def pages(title, lines):
    limit = 3500
    chunks, current = [], ""
    for line in lines:
        row = str(line) + "\n"
        if current and len(current) + len(row) > limit:
            chunks.append(current)
            current = ""
        while len(row) > limit:
            chunks.append(row[:limit])
            row = row[limit:]
        current += row
    if current.strip():
        chunks.append(current)
    return [card(title, text) for text in chunks] or [card(title, "No entries.")]


async def listing(ctx, title, lines):
    items = pages(title, lines)
    await reply(ctx, embed=items[0], view=Pages(ctx.author.id, items) if len(items) > 1 else None)


class Confirm(Owned):
    def __init__(self, user):
        super().__init__(user, timeout=30)
        self.accepted_by = None

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.edit_message(content="Confirmed.", view=None)
        self.accepted_by = interaction
        self.stop()

    @discord.ui.button(label="Cancel")
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Cancelled.", view=None)
        self.stop()


async def confirmation(user_id, send, prompt):
    view = Confirm(user_id)
    await send(prompt, view=view)
    if await view.wait() or view.accepted_by is None:
        raise commands.UserInputError("Operation cancelled or expired.")
    return view.accepted_by


async def confirmed(ctx, prompt):
    await confirmation(ctx.author.id, lambda text, **kwargs: reply(ctx, text, **kwargs), prompt)
    if not await ctx.command.can_run(ctx):
        raise commands.CheckFailure("Your permissions changed.")
