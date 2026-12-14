import logging
import re
from typing import Literal
from urllib.parse import urlsplit

import discord
from discord.ext import commands

from core.access import gated, require
from core.ui import card, reply

log = logging.getLogger("cosmic")

DEFAULT = {"welcome": "Welcome {user} to {server}!", "goodbye": "{username} left {server}."}
FIELDS = {
    "user",
    "username",
    "user_id",
    "server",
    "membercount",
    "server_id",
    "created_at",
    "joined_at",
}
TOKEN = re.compile(r"\{([^{}]+)\}")


def render(template, member):
    guild = member.guild
    values = dict(
        user=member.mention,
        username=member.display_name,
        user_id=str(member.id),
        server=guild.name,
        membercount=str(guild.member_count),
        server_id=str(guild.id),
        created_at=discord.utils.format_dt(member.created_at),
        joined_at=discord.utils.format_dt(member.joined_at) if member.joined_at else "Unknown",
    )

    def replace(match):
        if match[1] not in FIELDS:
            raise ValueError("Unknown template field: " + match[1])
        return values[match[1]]

    return TOKEN.sub(replace, template)


def output(kind, cfg, member, template=None):
    text = render(template or cfg.get("message") or DEFAULT[kind], member)
    if not cfg.get("embed", True):
        return {"content": text[:2000]}
    embed = card(kind.title(), text)
    embed.color = discord.Color(cfg.get("color", 0x8257DB))
    embed.set_footer(text=cfg.get("footer", "Cosmic ki baddie"))
    if cfg.get("image"):
        embed.set_image(url=cfg["image"])
    if cfg.get("thumbnail"):
        embed.set_thumbnail(url=cfg["thumbnail"])
    return {"embed": embed}


def image_url(value):
    if not value:
        return ""
    try:
        url = urlsplit(value)
        require(
            url.scheme in {"http", "https"}
            and url.hostname
            and not url.username
            and len(value) <= 2048
            and not any(c.isspace() for c in value),
            "Enter a public HTTP or HTTPS image URL, or leave the option blank.",
        )
    except ValueError as exc:
        raise commands.BadArgument("Enter a valid HTTP or HTTPS image URL.") from exc
    return value


class Greetings(commands.Cog, name="Welcome & Goodbye"):
    def __init__(self, bot):
        self.bot = bot

    async def send_greeting(self, member, kind):
        cfg = await self.bot.db.entries(member.guild.id, kind)
        guild = member.guild
        if not cfg.get("enabled"):
            return
        if kind == "welcome" and await self.bot.db.get(guild.id, "welcome_bypass", member.id):
            return
        destinations = {}
        if cfg.get("channel"):
            destinations[cfg["channel"]] = cfg
        if kind == "welcome":
            additional = await self.bot.db.entries(guild.id, "welcome_destinations")
            for key, settings in additional.items():
                destinations[int(key)] = cfg | settings
        for channel_id, settings in destinations.items():
            channel = guild.get_channel(channel_id)
            if channel is None:
                continue
            try:
                await channel.send(**output(kind, settings, member))
            except discord.HTTPException as exc:
                log.warning(
                    "%s delivery failed in guild %s, channel %s (Discord %s)",
                    kind,
                    guild.id,
                    channel_id,
                    exc.code,
                )

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self.send_greeting(member, "welcome")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self.send_greeting(member, "goodbye")

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def welcome(self, ctx):
        """View the current welcome template."""
        await reply(
            ctx, **output("welcome", await ctx.bot.db.entries(ctx.guild.id, "welcome"), ctx.author)
        )

    @welcome.command(name="setup")
    async def setup_welcome(
        self, ctx, channel: discord.TextChannel, *, message: commands.Range[str, 1, 1800]
    ):
        """Set the welcome channel and message and enable delivery."""
        render(message, ctx.author)
        await ctx.bot.db.put_many(
            ctx.guild.id, "welcome", {"channel": channel.id, "message": message, "enabled": True}
        )
        await reply(ctx, "Greeting saved and enabled.")

    @welcome.command(name="destination")
    async def destination(
        self,
        ctx,
        channel: discord.TextChannel,
        operation: Literal["save", "preview", "remove"] = "save",
        *,
        message: commands.Range[str, 1, 1800] = None,
    ):
        """Save, preview or remove an additional welcome destination."""
        db, guild = ctx.bot.db, ctx.guild.id
        cfg = await db.entries(guild, "welcome")
        if operation == "preview":
            saved = await db.get(guild, "welcome_destinations", channel.id, {})
            return await reply(ctx, **output("welcome", cfg | saved, ctx.author, message))
        if operation == "remove":
            removed = await db.drop(guild, "welcome_destinations", channel.id)
            return await reply(
                ctx,
                "Destination removed." if removed else "No additional destination was saved there.",
            )
        if message:
            render(message, ctx.author)
        async with db.lock:
            existing = await db.entries(guild, "welcome_destinations")
            require(
                str(channel.id) in existing or len(existing) < 5,
                "Use up to five additional welcome destinations.",
            )
            await db.put(
                guild, "welcome_destinations", channel.id, {"message": message} if message else {}
            )
        status = "Welcome destination saved."
        if not cfg.get("enabled"):
            status += " Use /welcome enable to start delivery."
        await reply(ctx, status)

    @welcome.command(name="message")
    async def message_welcome(self, ctx, *, message: commands.Range[str, 1, 1800]):
        """Save the welcome message template."""
        render(message, ctx.author)
        await ctx.bot.db.put(ctx.guild.id, "welcome", "message", message)
        await reply(ctx, "Message saved.")

    @welcome.command(name="channel")
    async def channel_welcome(self, ctx, channel: discord.TextChannel):
        """Set the welcome destination."""
        await ctx.bot.db.put(ctx.guild.id, "welcome", "channel", channel.id)
        await reply(ctx, "Channel saved.")

    @welcome.command(name="embed")
    async def embed_welcome(
        self,
        ctx,
        enabled: bool,
        color: discord.Color = discord.Color.purple(),
        image: str = "",
        thumbnail: str = "",
        footer: str = "Cosmic ki baddie",
    ):
        """Configure embed styling or switch to plain text."""
        await ctx.bot.db.put_many(
            ctx.guild.id,
            "welcome",
            {
                "embed": enabled,
                "color": color.value,
                "image": image_url(image),
                "thumbnail": image_url(thumbnail),
                "footer": footer[:2048],
            },
        )
        await reply(ctx, "Embed style saved.")

    @welcome.command(name="preview")
    async def preview_welcome(self, ctx, *, draft: str = ""):
        """Preview the saved greeting or an unsaved draft."""
        await reply(
            ctx,
            **output(
                "welcome", await ctx.bot.db.entries(ctx.guild.id, "welcome"), ctx.author, draft
            ),
        )

    @welcome.command(name="enable")
    async def enable_welcome(self, ctx):
        """enable welcome delivery."""
        await ctx.bot.db.put(ctx.guild.id, "welcome", "enabled", True)
        await reply(ctx, "Delivery setting saved.")

    @welcome.command(name="disable")
    async def disable_welcome(self, ctx):
        """disable welcome delivery."""
        await ctx.bot.db.put(ctx.guild.id, "welcome", "enabled", False)
        await reply(ctx, "Delivery setting saved.")

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def goodbye(self, ctx):
        """View the current goodbye template."""
        await reply(
            ctx, **output("goodbye", await ctx.bot.db.entries(ctx.guild.id, "goodbye"), ctx.author)
        )

    @goodbye.command(name="setup")
    async def setup_goodbye(
        self, ctx, channel: discord.TextChannel, *, message: commands.Range[str, 1, 1800]
    ):
        """Set the goodbye channel and message and enable delivery."""
        render(message, ctx.author)
        await ctx.bot.db.put_many(
            ctx.guild.id, "goodbye", {"channel": channel.id, "message": message, "enabled": True}
        )
        await reply(ctx, "Greeting saved and enabled.")

    @goodbye.command(name="message")
    async def message_goodbye(self, ctx, *, message: commands.Range[str, 1, 1800]):
        """Save the goodbye message template."""
        render(message, ctx.author)
        await ctx.bot.db.put(ctx.guild.id, "goodbye", "message", message)
        await reply(ctx, "Message saved.")

    @goodbye.command(name="channel")
    async def channel_goodbye(self, ctx, channel: discord.TextChannel):
        """Set the goodbye destination."""
        await ctx.bot.db.put(ctx.guild.id, "goodbye", "channel", channel.id)
        await reply(ctx, "Channel saved.")

    @goodbye.command(name="embed")
    async def embed_goodbye(
        self,
        ctx,
        enabled: bool,
        color: discord.Color = discord.Color.purple(),
        image: str = "",
        thumbnail: str = "",
        footer: str = "Cosmic ki baddie",
    ):
        """Configure embed styling or switch to plain text."""
        await ctx.bot.db.put_many(
            ctx.guild.id,
            "goodbye",
            {
                "embed": enabled,
                "color": color.value,
                "image": image_url(image),
                "thumbnail": image_url(thumbnail),
                "footer": footer[:2048],
            },
        )
        await reply(ctx, "Embed style saved.")

    @goodbye.command(name="preview")
    async def preview_goodbye(self, ctx, *, draft: str = ""):
        """Preview the saved greeting or an unsaved draft."""
        await reply(
            ctx,
            **output(
                "goodbye", await ctx.bot.db.entries(ctx.guild.id, "goodbye"), ctx.author, draft
            ),
        )

    @goodbye.command(name="enable")
    async def enable_goodbye(self, ctx):
        """enable goodbye delivery."""
        await ctx.bot.db.put(ctx.guild.id, "goodbye", "enabled", True)
        await reply(ctx, "Delivery setting saved.")

    @goodbye.command(name="disable")
    async def disable_goodbye(self, ctx):
        """disable goodbye delivery."""
        await ctx.bot.db.put(ctx.guild.id, "goodbye", "enabled", False)
        await reply(ctx, "Delivery setting saved.")


async def setup(bot):
    await bot.add_cog(Greetings(bot))
