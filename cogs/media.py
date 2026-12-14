import logging

import discord
from discord.ext import commands

from core.access import gated, require
from core.permissions import delegated
from core.ui import confirmed, listing, reply

log = logging.getLogger("cosmic")


class Media(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="status")
    async def media(self, ctx):
        """View attachment-only channel rules."""
        await delegated(ctx, self.media_config)

    @media.command(name="setup")
    async def media_setup(
        self,
        ctx,
        channel: discord.TextChannel,
        types: str = "image,video",
        *,
        message: str = "Please include an allowed attachment.",
    ):
        """Require attachments of selected MIME types in a channel."""
        allowed = {s.strip().lower() for s in types.split(",")}
        require(
            allowed and allowed <= {"image", "video", "audio", "text", "application"},
            "Choose comma-separated image, video, audio, text, or application.",
        )
        await ctx.bot.db.put(
            ctx.guild.id, "media", channel.id, dict(types=sorted(allowed), message=message[:1000])
        )
        await reply(ctx, "Media rule saved.")

    @media.command(name="remove")
    async def media_remove(self, ctx, channel: discord.TextChannel):
        """Remove attachment restrictions from a channel."""
        await ctx.bot.db.drop(ctx.guild.id, "media", channel.id)
        await reply(ctx, "Media rule removed.")

    @media.command(name="config")
    async def media_config(self, ctx):
        """List media channels and accepted attachment types."""
        await listing(
            ctx,
            "Media rules",
            [
                f"<#{k}> · {', '.join(v['types'])}"
                for k, v in (await ctx.bot.db.entries(ctx.guild.id, "media")).items()
            ],
        )

    @media.group(name="bypass", invoke_without_command=True, fallback="list")
    async def bypass(self, ctx):
        """Show exempt users and roles."""
        await delegated(ctx, self.show)

    @bypass.command(name="show")
    async def show(self, ctx):
        """Show all media exemption IDs."""
        await listing(
            ctx, "Media exemptions", (await ctx.bot.db.entries(ctx.guild.id, "media_bypass")).keys()
        )

    @bypass.command(name="add")
    async def bypass_add(self, ctx, target: discord.Member | discord.Role):
        """add a media exemption for a role or user."""
        await ctx.bot.db.put(ctx.guild.id, "media_bypass", target.id, True)
        await reply(ctx, "Exemptions updated.")

    @bypass.command(name="remove")
    async def bypass_remove(self, ctx, target: discord.Member | discord.Role):
        """remove a media exemption for a role or user."""
        await ctx.bot.db.drop(ctx.guild.id, "media_bypass", target.id)
        await reply(ctx, "Exemptions updated.")

    @gated("manage_guild")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="status", extras={"category": "Automation"}
    )
    async def react(self, ctx):
        """Inspect keyword-triggered automatic reactions."""
        await delegated(ctx, self.react_list)

    @react.command(name="add")
    async def react_add(
        self,
        ctx,
        channel: discord.TextChannel,
        keyword: commands.Range[str, 1, 100],
        emoji: str,
        enabled: bool = True,
    ):
        """React to matching text in a channel using space-separated emoji."""
        emojis = emoji.split()
        require(0 < len(emojis) <= 5, "Choose one to five emoji.")
        await ctx.bot.db.put(
            ctx.guild.id,
            "react",
            f"{channel.id}/{keyword.casefold()}",
            dict(emojis=emojis, enabled=enabled),
        )
        await reply(ctx, "Reaction rule saved.")

    @react.command(name="remove")
    async def react_remove(self, ctx, channel: discord.TextChannel, *, keyword: str):
        """Remove a keyword reaction rule."""
        await ctx.bot.db.drop(ctx.guild.id, "react", f"{channel.id}/{keyword.casefold()}")
        await reply(ctx, "Rule removed.")

    @react.command(name="list")
    async def react_list(self, ctx):
        """List keyword reaction rules."""
        await listing(
            ctx,
            "Automatic reactions",
            [f"{k}: {v}" for k, v in (await ctx.bot.db.entries(ctx.guild.id, "react")).items()],
        )

    @react.command(name="reset")
    async def react_reset(self, ctx):
        """Clear automatic reactions for the guild."""
        await confirmed(ctx, "Clear all automatic reactions?")
        await ctx.bot.db.clear(ctx.guild.id, "react")
        await reply(ctx, "Reactions cleared.")

    @commands.Cog.listener()
    async def on_message(self, m):
        if not m.guild or m.author.bot or not isinstance(m.author, discord.Member):
            return
        db = self.bot.db
        gid = m.guild.id
        cfg = await db.get(gid, "media", m.channel.id)
        if cfg:
            bypass = await db.entries(gid, "media_bypass")
            exempt = any(
                str(id_) in bypass for id_ in [m.author.id, *[r.id for r in m.author.roles]]
            )
            matches = m.attachments and all(
                (a.content_type or "").partition("/")[0] in cfg["types"] for a in m.attachments
            )
            if not matches and not exempt:
                try:
                    await m.delete()
                except discord.NotFound:
                    return
                except discord.HTTPException as exc:
                    log.warning(
                        "Media removal failed in guild %s, channel %s (Discord %s)",
                        gid,
                        m.channel.id,
                        exc.code,
                    )
                    return
                self.bot.dispatch(
                    "cosmic_log",
                    m.guild,
                    "media",
                    f"Removed message in {m.channel.mention} from {m.author.id}",
                )
                try:
                    await m.channel.send(cfg["message"], delete_after=10)
                except discord.HTTPException as exc:
                    log.warning(
                        "Media notice failed in guild %s, channel %s (Discord %s)",
                        gid,
                        m.channel.id,
                        exc.code,
                    )
                return
        content = m.content.casefold()
        if not content:
            return
        rules = await db.entries(gid, "react")
        reactions = {}
        for key, value in rules.items():
            cid, keyword = key.split("/", 1)
            if cid == str(m.channel.id) and value["enabled"] and keyword in content:
                reactions.update(dict.fromkeys(value["emojis"]))
        # Discord allows up to twenty unique reactions on one message.
        for emoji in list(reactions)[:20]:
            try:
                await m.add_reaction(emoji)
            except discord.NotFound:
                return
            except discord.HTTPException as exc:
                log.warning(
                    "Automatic reaction failed in guild %s, channel %s (Discord %s)",
                    gid,
                    m.channel.id,
                    exc.code,
                )


async def setup(bot):
    await bot.add_cog(Media(bot))
