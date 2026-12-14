from typing import Literal

import discord
from discord.ext import commands

from core.access import gated, require
from core.ui import confirmed, listing, reply


class AntiBot(commands.Cog, name="Security"):
    def __init__(self, bot):
        self.bot = bot

    @gated("administrator")
    @commands.hybrid_group(invoke_without_command=True, fallback="config")
    async def antibot(self, ctx, action: Literal["log", "kick", "off"] = None):
        """Select how to handle newly joined, untrusted bots."""
        if action is None:
            current = await ctx.bot.db.get(ctx.guild.id, "antibot", "action", "off")
            return await reply(ctx, f"Anti-bot mode: {current}.")
        if action == "kick":
            await confirmed(ctx, "Remove newly joined bots outside the trusted list?")
        await ctx.bot.db.put(ctx.guild.id, "antibot", "action", action)
        await reply(ctx, f"Anti-bot mode: {action}.")

    @antibot.command(name="remove")
    async def remove(self, ctx):
        """Turn off the bot join restriction."""
        await ctx.bot.db.drop(ctx.guild.id, "antibot", "action")
        await reply(ctx, "Bot join restriction disabled.")

    @antibot.command(name="whitelist")
    async def whitelist(self, ctx, bot_id: str):
        """Add a bot ID in trusted bot settings."""
        require(bot_id.isdecimal(), "Enter a numeric Discord bot ID.")
        await ctx.bot.db.put(ctx.guild.id, "trusted_bots", bot_id, True)
        await reply(ctx, "Bot settings updated.")

    @antibot.command(name="unwhitelist")
    async def unwhitelist(self, ctx, bot_id: str):
        """Remove a bot ID in trusted bot settings."""
        require(bot_id.isdecimal(), "Enter a numeric Discord bot ID.")
        await ctx.bot.db.drop(ctx.guild.id, "trusted_bots", bot_id)
        await reply(ctx, "Bot settings updated.")

    @antibot.command(name="welcomebypass")
    async def welcomebypass(self, ctx, bot_id: str):
        """Add a bot ID from welcome bypass settings."""
        require(bot_id.isdecimal(), "Enter a numeric Discord bot ID.")
        await ctx.bot.db.put(ctx.guild.id, "welcome_bypass", bot_id, True)
        await reply(ctx, "Bot settings updated.")

    @antibot.command(name="unwelcomebypass")
    async def unwelcomebypass(self, ctx, bot_id: str):
        """Remove a bot ID from welcome bypass settings."""
        require(bot_id.isdecimal(), "Enter a numeric Discord bot ID.")
        await ctx.bot.db.drop(ctx.guild.id, "welcome_bypass", bot_id)
        await reply(ctx, "Bot settings updated.")

    @antibot.command(name="list")
    async def list_bots(self, ctx):
        """List trusted bot and welcome bypass IDs."""
        db = ctx.bot.db
        await listing(
            ctx,
            "Bot exceptions",
            [
                f"{s}: {k}"
                for s in ("trusted_bots", "welcome_bypass")
                for k in await db.entries(ctx.guild.id, s)
            ],
        )

    @antibot.command(name="reset")
    async def reset(self, ctx):
        """Clear bot join settings and exemptions."""
        await confirmed(ctx, "Clear anti-bot settings and bot exemptions?")
        for section in ("antibot", "trusted_bots", "welcome_bypass"):
            await ctx.bot.db.clear(ctx.guild.id, section)
        await reply(ctx, "Anti-bot settings reset.")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if not member.bot or member.id == member.guild.me.id:
            return
        db = self.bot.db
        gid = member.guild.id
        action = await db.get(gid, "antibot", "action", "off")
        await db.audit(gid, None, "bot join", member.id, action)
        self.bot.dispatch(
            "cosmic_log", member.guild, "security", f"Bot joined: {member} ({member.id})"
        )
        if (
            action == "kick"
            and not await db.get(gid, "trusted_bots", member.id)
            and member.top_role < member.guild.me.top_role
        ):
            try:
                await member.kick(reason="Server anti-bot join restriction")
            except discord.HTTPException as exc:
                detail = f"Could not remove untrusted bot {member.id} (Discord {exc.code})."
                await db.audit(gid, None, "bot kick failed", member.id, detail)
                self.bot.dispatch("cosmic_log", member.guild, "security", detail)


async def setup(bot):
    await bot.add_cog(AntiBot(bot))
