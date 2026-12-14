import asyncio
import fcntl
import logging
import os
import sqlite3
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands
from dotenv import load_dotenv

from core.interactions import CommandTree
from core.storage import Store
from core.ui import reply

ROOT = Path(__file__).resolve().parent
logger = logging.getLogger("cosmic")


async def prefix(bot, message):
    if message.content.split(maxsplit=1)[:1] == [".config"]:
        return "."
    if message.guild:
        return await bot.db.get(message.guild.id, "general", "prefix", bot.default_prefix)
    return bot.default_prefix


class Cosmic(commands.Bot):
    def __init__(self, path=None):
        intents = discord.Intents.none()
        intents.guilds = intents.members = intents.messages = intents.message_content = True
        intents.moderation = intents.voice_states = intents.reactions = (
            intents.emojis_and_stickers
        ) = True
        intents.presences = os.getenv("ENABLE_PRESENCES", "false").lower() == "true"
        super().__init__(
            command_prefix=prefix,
            intents=intents,
            help_command=None,
            tree_cls=CommandTree,
            proxy=os.getenv("https_proxy") or os.getenv("HTTPS_PROXY"),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.db = Store(path or os.environ.get("DATABASE_PATH") or ROOT / "data/cosmic.db")
        self.default_prefix = os.getenv("COMMAND_PREFIX", "!")
        self.zone = ZoneInfo(os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata"))
        self.started = monotonic()
        self.check(self.access)
        self.limits = commands.CooldownMapping.from_cooldown(8, 10, commands.BucketType.member)
        self.before_invoke(self.rate_limit)

    async def get_context(self, origin, /, *, cls=commands.Context):
        ctx = await super().get_context(origin, cls=cls)
        if ctx.command is None and ctx.prefix and ctx.invoked_with:
            for group in ("utility", "info"):
                cmd = self.get_command(f"{group} {ctx.invoked_with}")
                if cmd:
                    ctx.command = cmd
                    break
        return ctx

    async def rate_limit(self, ctx):
        bucket = self.limits.get_bucket(ctx.message)
        retry = bucket.update_rate_limit()
        if retry:
            raise commands.CommandOnCooldown(bucket, retry, commands.BucketType.member)

    async def access(self, ctx):
        if not ctx.guild:
            raise commands.NoPrivateMessage()
        cmd = ctx.command
        for item in [cmd, *cmd.parents]:
            permission = item.extras.get("permission")
            if permission and not getattr(ctx.author.guild_permissions, permission):
                raise commands.MissingPermissions([permission])
            if permission in {
                "manage_channels",
                "manage_messages",
                "manage_webhooks",
                "send_tts_messages",
            } and not getattr(ctx.channel.permissions_for(ctx.author), permission):
                raise commands.MissingPermissions([permission])
            roles = await self.db.get(ctx.guild.id, "command_roles", item.qualified_name, [])
            if (
                roles
                and ctx.author.id != ctx.guild.owner_id
                and not any(r.id in roles for r in ctx.author.roles)
            ):
                raise commands.CheckFailure("This command requires a configured staff role.")
        authority = cmd.extras.get("authority")
        if authority and ctx.author.id != ctx.guild.owner_id:
            allowed = False
            if authority != "server owner":
                allowed = await self.db.get(ctx.guild.id, "extraowners", ctx.author.id, False)
            if authority == "emergency authority":
                role = await self.db.get(ctx.guild.id, "security", "emergency_role")
                allowed = (
                    allowed
                    or any(r.id == role for r in ctx.author.roles)
                    or await self.db.get(ctx.guild.id, "emergency_staff", ctx.author.id, False)
                )
            if not allowed:
                raise commands.CheckFailure(f"Required authority: {authority}.")
        if cmd.root_parent:
            root = cmd.root_parent.name
        else:
            root = cmd.name
        if root not in {
            "emergency",
            "emergencyrestore",
            "emgrestore",
            "help",
            "audit",
            "emergencysituation",
        } and any(x.extras.get("permission") for x in [cmd, *cmd.parents]):
            if await self.db.get(ctx.guild.id, "security", "emergency", False):
                raise commands.CheckFailure("Emergency mode has paused sensitive commands.")
        return True

    async def load_project(self):
        await self.db.open()
        for cog in sorted((ROOT / "cogs").glob("*.py")):
            if not cog.name.startswith("_"):
                await self.load_extension(f"cogs.{cog.stem}")

        scopes = {
            "server owner": (
                "nuke",
                "unbanall",
                "commandrole",
                "whitelist",
                "unwhitelist",
                "whitelistreset",
                "extraowner set",
                "extraowner reset",
                "emergency authorise",
                "emergency role",
                "emergency policy",
            ),
            "server owner or extra owner": (
                "antinuke enable",
                "antinuke disable",
                "antinuke config",
                "antinuke rule",
                "nightmode enable",
                "nightmode disable",
            ),
            "emergency authority": ("emergency enable", "emergency disable", "emergencyrestore"),
        }
        for scope, names in scopes.items():
            for name in names:
                self.get_command(name).extras["authority"] = scope
        for root in self.commands:
            app = root.app_command
            app.guild_only = True
            if permission := root.extras.get("permission"):
                app.default_permissions = discord.Permissions(**{permission: True})

    async def setup_hook(self):
        await self.load_project()
        logger.info(
            "Loaded %d extensions and %d command paths.",
            len(self.extensions),
            len(list(self.walk_commands())),
        )
        try:
            synced = await self.tree.sync()
        except discord.Forbidden:
            logger.error(
                "Discord refused command synchronization. Check the app’s installation and applications.commands scope."
            )
            raise
        logger.info("Discord synchronized %d global application command roots.", len(synced))

    async def on_ready(self):
        logger.info("Connected as %s to %d guilds.", self.user, len(self.guilds))
        if not self.guilds:
            logger.warning(
                "The bot is installed in zero guilds. Check the application ID and Guild Install with bot and applications.commands scopes."
            )

    async def close(self):
        try:
            await super().close()
        finally:
            if hasattr(self.db, "conn"):
                await self.db.close()

    async def on_command_completion(self, ctx):
        values = [*ctx.args, *ctx.kwargs.values()]
        target = next(
            (
                v.id
                for v in values
                if isinstance(v, (discord.Member, discord.Role, discord.abc.GuildChannel))
            ),
            None,
        )
        reason = ctx.kwargs.get("reason")
        await self.audit_command(
            ctx,
            "command " + ctx.command.qualified_name,
            target,
            str(reason)[:1000] if reason else None,
        )

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            return
        cause = error
        while hasattr(cause, "original"):
            cause = cause.original
        if isinstance(
            cause,
            (
                commands.UserInputError,
                commands.CheckFailure,
                commands.CommandOnCooldown,
                discord.app_commands.TransformerError,
                ValueError,
            ),
        ):
            msg = str(cause)
        elif isinstance(cause, discord.HTTPException):
            msg = f"Discord rejected the request (HTTP {cause.status}, code {cause.code}). Check permissions and role order."
        else:
            logger.error(
                "Command failed: %s",
                ctx.command,
                exc_info=(type(cause), cause, cause.__traceback__),
            )
            msg = "The operation failed. Check the bot log for details."
        try:
            await reply(ctx, msg[:1900])
        except discord.HTTPException as exc:
            logger.warning(
                "Could not deliver command error for %s (Discord %s)", ctx.command, exc.code
            )
        finally:
            if ctx.guild and ctx.command:
                await self.audit_command(
                    ctx, "failed " + ctx.command.qualified_name, None, type(cause).__name__
                )

    async def audit_command(self, ctx, action, target, reason):
        try:
            await self.db.audit(ctx.guild.id, ctx.author.id, action, target, reason)
        except (sqlite3.Error, OSError):
            logger.exception("Could not write command audit for %s", ctx.command)


async def main():
    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    logger.info("Starting %s worker.", os.getenv("HOSTING_PLATFORM", "auto"))
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Set DISCORD_TOKEN in the host environment to connect to Discord.")
    async with Cosmic() as bot:
        bot.db.path.parent.mkdir(parents=True, exist_ok=True)
        with bot.db.path.with_suffix(bot.db.path.suffix + ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("Another worker holds the database lock.") from None
            try:
                await bot.start(token)
            except discord.LoginFailure:
                raise SystemExit(
                    "Discord rejected DISCORD_TOKEN. Check the bot token on the host."
                ) from None
            except discord.PrivilegedIntentsRequired:
                raise SystemExit(
                    "Discord refused a privileged intent. Enable Server Members and Message Content in "
                    "the Developer Portal, and enable Presence if ENABLE_PRESENCES is true."
                ) from None


if __name__ == "__main__":
    asyncio.run(main())
