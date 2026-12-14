import asyncio
import json
import logging
from random import SystemRandom

import discord
from discord.ext import commands, tasks

from core.access import gated, require
from core.ui import card, confirmed, reply

log = logging.getLogger("cosmic")


def timestamp():
    return int(discord.utils.utcnow().timestamp())


def giveaway_id(value):
    require(
        value.isascii() and value.isdecimal() and 0 < len(value) <= 19 and int(value) <= 2**63 - 1,
        "Enter a Discord giveaway message ID.",
    )
    return int(value)


def giveaway_embed(row):
    body = f"{row['prize']}\nHosted by <@{row['host']}> · Ends <t:{row['ends']}:R>"
    if row["closed"]:
        draws = json.loads(row["draws"])
        winners = ", ".join(f"<@{user}>" for user in draws[-1])
        body += f"\n\nDraw {len(draws)} · {winners or 'No entries qualified for this draw.'}"
    else:
        body += f"\n{row['winner_count']} winner(s). Entry is free."
    return card("Giveaway ended" if row["closed"] else "Giveaway", body)


class GiveawayEntry(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Enter giveaway", style=discord.ButtonStyle.primary, custom_id="giveaway:enter"
    )
    async def enter(self, interaction, button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            joined = await self.cog.enter(interaction)
        except commands.CommandError as exc:
            return await interaction.followup.send(str(exc), ephemeral=True)
        message = "Entry saved." if joined else "You already entered this giveaway."
        await interaction.followup.send(message, ephemeral=True)

    async def on_error(self, interaction, error, item):
        await super().on_error(interaction, error, item)
        if interaction.response.is_done():
            await interaction.followup.send(
                "Giveaway entry failed. Try again shortly.", ephemeral=True
            )


class Giveaways(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.locks = [asyncio.Lock() for _ in range(16)]
        self.random = SystemRandom()

    def lock(self, guild_id):
        return self.locks[guild_id % len(self.locks)]

    async def cog_load(self):
        self.entry_view = GiveawayEntry(self)
        self.bot.add_view(self.entry_view)
        self.finish_due.start()

    async def cog_unload(self):
        self.entry_view.stop()
        self.finish_due.cancel()
        if task := self.finish_due.get_task():
            await asyncio.gather(task, return_exceptions=True)

    async def find(self, guild_id, message_id):
        row = await self.bot.db.one(
            "SELECT * FROM giveaways WHERE guild=? AND message=?", guild_id, message_id
        )
        require(row is not None, "Giveaway message not found in this server.")
        return row

    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def giveaway(self, ctx, message_id: str = None):
        """View a giveaway by its announcement ID, or show how to enter."""
        if message_id is None:
            return await reply(
                ctx, "Use Enter giveaway on an announcement. Staff can use /giveaway start."
            )
        row = await self.find(ctx.guild.id, giveaway_id(message_id))
        channel = ctx.guild.get_channel(row["channel"])
        require(
            channel is not None and channel.permissions_for(ctx.author).view_channel,
            "You need access to the giveaway's announcement channel.",
        )
        await reply(ctx, embed=giveaway_embed(row))

    @gated("manage_guild")
    @giveaway.command(name="start")
    async def start(
        self,
        ctx,
        channel: discord.TextChannel,
        minutes: commands.Range[int, 1, 10080],
        winners: commands.Range[int, 1, 10],
        *,
        prize: commands.Range[str, 1, 500],
    ):
        """Post a free-entry giveaway that closes at the selected time."""
        require(bool(prize.strip()), "Enter the giveaway prize.")
        require(
            channel.permissions_for(ctx.author).view_channel,
            "You need access to the giveaway's announcement channel.",
        )
        row = dict(
            prize=prize.strip(),
            host=ctx.author.id,
            ends=timestamp() + minutes * 60,
            winner_count=winners,
            closed=0,
        )
        message = await channel.send(embed=giveaway_embed(row), view=GiveawayEntry(self))
        try:
            await self.bot.db.execute(
                "INSERT INTO giveaways(message,guild,channel,host,prize,ends,winner_count) "
                "VALUES(?,?,?,?,?,?,?)",
                message.id,
                ctx.guild.id,
                channel.id,
                row["host"],
                row["prize"],
                row["ends"],
                row["winner_count"],
            )
        except Exception:
            # Entries fail closed even if Discord is unable to remove the button.
            try:
                await message.edit(view=None, content="This giveaway could not be saved.")
            except discord.HTTPException:
                log.warning("Could not remove unsaved giveaway controls for message %s", message.id)
            raise
        await reply(ctx, f"Giveaway posted. Announcement ID: `{message.id}` · {message.jump_url}")

    async def enter(self, interaction):
        guild = interaction.guild
        require(
            guild and not interaction.user.bot and interaction.message,
            "Use a server giveaway button.",
        )
        await self.bot.permissions.check(
            guild, interaction.user, interaction.channel, self.giveaway, source="slash"
        )
        async with self.lock(guild.id):
            row = await self.find(guild.id, interaction.message.id)
            require(
                row["channel"] == interaction.channel_id, "This is not the giveaway announcement."
            )
            require(not row["closed"] and row["ends"] > timestamp(), "This giveaway has ended.")
            return bool(
                await self.bot.db.execute(
                    "INSERT INTO giveaway_entries(message,member) VALUES(?,?) ON CONFLICT DO NOTHING",
                    row["message"],
                    interaction.user.id,
                )
            )

    async def draw(self, guild_id, message_id, *, reroll, scheduled=False):
        db = self.bot.db
        async with self.lock(guild_id):
            row = await self.find(guild_id, message_id)
            if scheduled and row["closed"]:
                return False
            require(
                bool(row["closed"]) == reroll,
                "End the giveaway before rerolling."
                if reroll
                else "This giveaway has already ended.",
            )
            draws = json.loads(row["draws"])
            prior = {winner for group in draws for winner in group}
            entries = await db.rows(
                "SELECT member FROM giveaway_entries WHERE message=? ORDER BY member", message_id
            )
            eligible = [entry["member"] for entry in entries if entry["member"] not in prior]
            require(eligible or not reroll, "No entrants remain who have not already won.")
            draws.append(self.random.sample(eligible, min(len(eligible), row["winner_count"])))
            await db.execute(
                "UPDATE giveaways SET closed=1,draws=?,publish_after=? WHERE message=? AND guild=?",
                json.dumps(draws),
                timestamp(),
                message_id,
                guild_id,
            )
            return await self.publish(guild_id, message_id)

    async def publish(self, guild_id, message_id):
        db = self.bot.db
        row = await self.find(guild_id, message_id)
        if row["publish_after"] is None:
            return True
        guild = self.bot.get_guild(guild_id)
        if not guild or guild.unavailable:
            await db.execute(
                "UPDATE giveaways SET publish_after=? WHERE message=?",
                timestamp() + 300,
                message_id,
            )
            return False
        try:
            channel = guild.get_channel(row["channel"]) or await guild.fetch_channel(row["channel"])
            message = channel.get_partial_message(message_id)
            await message.edit(embed=giveaway_embed(row), view=None)
        except discord.NotFound:
            log.warning("Giveaway %s result saved but announcement was deleted", message_id)
            # Keep the result retrievable with /giveaway status.
            await db.execute("UPDATE giveaways SET publish_after=NULL WHERE message=?", message_id)
            return False
        except discord.HTTPException as exc:
            log.warning("Giveaway %s result pending (Discord %s)", message_id, exc.code)
            await db.execute(
                "UPDATE giveaways SET publish_after=? WHERE message=?",
                timestamp() + 300,
                message_id,
            )
            return False
        await db.execute("UPDATE giveaways SET publish_after=NULL WHERE message=?", message_id)
        return True

    async def finish(self, ctx, message_id, reroll):
        mid = giveaway_id(message_id)
        row = await self.find(ctx.guild.id, mid)
        channel = ctx.guild.get_channel(row["channel"])
        require(
            channel is not None and channel.permissions_for(ctx.author).view_channel,
            "You need access to the giveaway's announcement channel.",
        )
        await confirmed(
            ctx,
            "Draw from entrants who have not yet won?"
            if reroll
            else "Close entries and draw winners now?",
        )
        published = await self.draw(ctx.guild.id, mid, reroll=reroll)
        await reply(
            ctx,
            "Draw saved and published."
            if published
            else f"Draw saved. Use /giveaway status with message ID {mid} to see the result.",
        )

    @gated("manage_guild")
    @giveaway.command(name="end")
    async def end(self, ctx, message_id: str):
        """Close a giveaway early and draw winners after confirmation."""
        await self.finish(ctx, message_id, False)

    @gated("manage_guild")
    @giveaway.command(name="reroll")
    async def reroll(self, ctx, message_id: str):
        """Draw again from entrants who have never won this giveaway."""
        await self.finish(ctx, message_id, True)

    @tasks.loop(seconds=30)
    async def finish_due(self):
        db = self.bot.db
        due = await db.rows(
            "SELECT guild,message FROM giveaways WHERE closed=0 AND ends<=? ORDER BY ends LIMIT 25",
            timestamp(),
        )
        for row in due:
            await self.draw(row["guild"], row["message"], reroll=False, scheduled=True)
        pending = await db.rows(
            "SELECT guild,message FROM giveaways WHERE publish_after<=? ORDER BY publish_after LIMIT 25",
            timestamp(),
        )
        for row in pending:
            async with self.lock(row["guild"]):
                await self.publish(row["guild"], row["message"])

    @finish_due.before_loop
    async def before_finish_due(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Giveaways(bot))
