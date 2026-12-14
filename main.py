import asyncio
import fcntl
import logging
import os
import signal
import sqlite3
import sys
from time import monotonic

import aiohttp
import discord
from discord.ext import commands
from dotenv import load_dotenv

from core.deployment import (
    ROOT,
    Deployment,
    DeploymentError,
    check_application,
    configure_commands,
    configured_token,
)
from core.interactions import CommandTree
from core.storage import Store
from core.ui import reply

logger = logging.getLogger("cosmic")


async def prefix(bot, message):
    if message.content.split(maxsplit=1)[:1] == [".config"]:
        return "."
    if message.guild:
        return await bot.db.get(message.guild.id, "general", "prefix", bot.default_prefix)
    return bot.default_prefix


class Cosmic(commands.Bot):
    def __init__(self, path=None, *, deployment=None):
        self.deployment = deployment or Deployment.from_env(path)
        intents = discord.Intents.none()
        intents.guilds = intents.members = intents.messages = intents.message_content = True
        intents.moderation = intents.voice_states = intents.reactions = (
            intents.emojis_and_stickers
        ) = True
        intents.presences = self.deployment.presences
        super().__init__(
            command_prefix=prefix,
            intents=intents,
            help_command=None,
            tree_cls=CommandTree,
            proxy=os.getenv("https_proxy") or os.getenv("HTTPS_PROXY"),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.db = Store(self.deployment.database)
        self.default_prefix = self.deployment.prefix
        self.zone = self.deployment.timezone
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
        await check_application(self, self.deployment)
        await self.load_project()
        logger.info(
            "event=extensions_loaded count=%d command_paths=%d database_schema=%d",
            len(self.extensions),
            len(list(self.walk_commands())),
            (await self.db.one("PRAGMA user_version"))[0],
        )
        await configure_commands(self, self.deployment)

    async def on_ready(self):
        logger.info(
            "event=gateway_ready application_id=%s guild_count=%d",
            self.application_id,
            len(self.guilds),
        )
        if not self.guilds:
            logger.warning(
                "event=no_guilds Check the application ID and Guild Install with bot and applications.commands scopes."
            )

    async def on_disconnect(self):
        logger.info("event=gateway_disconnected application_id=%s", self.application_id)

    async def on_resumed(self):
        logger.info("event=gateway_resumed application_id=%s", self.application_id)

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


async def run_worker(bot, token):
    # Keep the lock until the client and SQLite connection have both closed.
    bot.db.path.parent.mkdir(parents=True, exist_ok=True)
    with bot.db.path.with_suffix(bot.db.path.suffix + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DeploymentError("Another worker holds the database lock.") from None

        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        loop.add_signal_handler(signal.SIGTERM, stop.set)
        try:
            async with bot:
                worker = asyncio.create_task(bot.start(token))
                stopping = asyncio.create_task(stop.wait())
                try:
                    done, _ = await asyncio.wait(
                        {worker, stopping}, return_when=asyncio.FIRST_COMPLETED
                    )
                    if worker in done:
                        await worker
                    else:
                        logger.info("event=shutdown_requested signal=SIGTERM")
                finally:
                    for task in (worker, stopping):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(worker, stopping, return_exceptions=True)
            if stop.is_set():
                logger.info("event=shutdown_complete")
        finally:
            loop.remove_signal_handler(signal.SIGTERM)


async def main():
    load_dotenv(ROOT / ".env")
    try:
        config = Deployment.from_env()
        logging.basicConfig(
            level=config.log_level,
            format="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
        )
        token = configured_token()
        if not token:
            raise DeploymentError(
                "Set DISCORD_TOKEN in the host environment to connect to Discord."
            )
        bot = Cosmic(deployment=config)
        logger.info(
            "event=worker_start platform=%s revision=%s python=%s discord_py=%s sync_mode=%s members=%s message_content=%s presences=%s",
            config.platform,
            config.revision,
            sys.version.split()[0],
            discord.__version__,
            config.sync_mode,
            bot.intents.members,
            bot.intents.message_content,
            bot.intents.presences,
        )
        if config.platform == "railway" and not os.getenv("RAILWAY_VOLUME_MOUNT_PATH"):
            logger.warning(
                "event=database_persistence_unverified Railway did not report a mounted volume."
            )
        await run_worker(bot, token)
    except DeploymentError as exc:
        raise SystemExit(f"Startup blocked. {exc}") from None
    except discord.LoginFailure:
        raise SystemExit(
            "Discord rejected DISCORD_TOKEN. Check the bot token on the host."
        ) from None
    except discord.PrivilegedIntentsRequired:
        raise SystemExit(
            "Discord refused a privileged intent. Enable Server Members and Message Content in "
            "the Developer Portal, and enable Presence if ENABLE_PRESENCES is true."
        ) from None
    except discord.HTTPException as exc:
        raise SystemExit(
            f"Discord startup request failed (HTTP {exc.status}, Discord {exc.code})."
        ) from None
    except (aiohttp.ClientError, OSError, sqlite3.Error) as exc:
        raise SystemExit(
            f"Worker startup or shutdown failed ({type(exc).__name__}). Check host connectivity and database storage."
        ) from None


if __name__ == "__main__":
    asyncio.run(main())
