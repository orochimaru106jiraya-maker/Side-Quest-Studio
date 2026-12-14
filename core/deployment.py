"""Validated worker configuration and explicit Discord registration policy."""

import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("cosmic")


class DeploymentError(ValueError):
    """An actionable startup configuration or deployment failure."""


def optional_id(key):
    raw = os.getenv(key, "")
    if not raw:
        return None
    if raw.isascii() and raw.isdecimal() and len(raw) <= 20 and 0 < int(raw) < 2**64:
        return int(raw)
    raise DeploymentError(f"{key} must be a numeric Discord ID.")


def configured_token():
    return os.getenv("DISCORD_TOKEN", "").strip()


@dataclass(frozen=True)
class Deployment:
    database: Path
    platform: str
    prefix: str
    timezone: ZoneInfo
    presences: bool
    log_level: str
    sync_mode: str
    application_id: int | None
    test_guild_id: int | None
    revision: str

    @classmethod
    def from_env(cls, path=None):
        database = Path(path or os.getenv("DATABASE_PATH") or ROOT / "data/cosmic.db").resolve()
        volume = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
        if path is None and volume and not database.is_relative_to(Path(volume).resolve()):
            raise DeploymentError("DATABASE_PATH must point inside the Railway volume.")

        prefix = os.getenv("COMMAND_PREFIX", "!")
        if (
            not 1 <= len(prefix) <= 10
            or not prefix.isprintable()
            or any(c.isspace() for c in prefix)
        ):
            raise DeploymentError(
                "COMMAND_PREFIX must contain 1 to 10 visible non-space characters."
            )
        try:
            timezone = ZoneInfo(os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata"))
        except (ZoneInfoNotFoundError, ValueError):
            raise DeploymentError("DEFAULT_TIMEZONE must be a valid IANA timezone.") from None

        presences = os.getenv("ENABLE_PRESENCES", "false").lower()
        if presences not in {"true", "false"}:
            raise DeploymentError("ENABLE_PRESENCES must be true or false.")
        log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise DeploymentError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL.")

        platform = os.getenv("HOSTING_PLATFORM", "auto").lower()
        if platform not in {"auto", "railway", "bot-hosting"}:
            raise DeploymentError("HOSTING_PLATFORM must be auto, railway, or bot-hosting.")

        mode = os.getenv("COMMAND_SYNC_MODE", "verify").lower()
        if mode not in {"verify", "global", "guild"}:
            raise DeploymentError("COMMAND_SYNC_MODE must be verify, global, or guild.")
        application_id = optional_id("EXPECTED_APPLICATION_ID")
        test_guild_id = optional_id("TEST_GUILD_ID")
        if mode != "verify" and application_id is None:
            raise DeploymentError(
                "EXPECTED_APPLICATION_ID is required to write Discord command registrations."
            )
        if mode == "guild" and test_guild_id is None:
            raise DeploymentError("TEST_GUILD_ID is required for guild sync.")
        if mode == "global" and test_guild_id is not None:
            raise DeploymentError("A worker with TEST_GUILD_ID cannot perform global command sync.")

        revision = os.getenv("DEPLOY_REVISION") or os.getenv("RAILWAY_GIT_COMMIT_SHA", "")
        revision = revision if re.fullmatch(r"[0-9a-fA-F]{7,64}", revision) else "unknown"
        return cls(
            database,
            platform,
            prefix,
            timezone,
            presences == "true",
            log_level,
            mode,
            application_id,
            test_guild_id,
            revision,
        )


def command_shapes(commands):
    """Names and invocation shape, ignoring server-generated IDs and default fields."""

    def shape(node):
        return (
            node["name"],
            node["type"],
            node.get("description", ""),
            bool(node.get("required")),
            bool(node.get("autocomplete")),
            tuple((c["name"], c["value"]) for c in node.get("choices", [])),
            tuple(sorted(node.get("channel_types", []))),
            tuple(node.get(key) for key in ("min_value", "max_value", "min_length", "max_length")),
            tuple(sorted(shape(child) for child in node.get("options", []))),
        )

    return {
        (cmd["name"], cmd["type"]): (
            shape(cmd),
            int(cmd["default_member_permissions"])
            if cmd.get("default_member_permissions") is not None
            else None,
            bool(cmd.get("nsfw")),
        )
        for cmd in commands
    }


async def check_application(bot, config):
    if config.application_id is not None and bot.application_id != config.application_id:
        raise DeploymentError("Authenticated application does not match EXPECTED_APPLICATION_ID.")
    if config.test_guild_id is not None:
        guilds = [guild.id async for guild in bot.fetch_guilds(limit=2, with_counts=False)]
        if guilds != [config.test_guild_id]:
            raise DeploymentError(
                "The test application must be installed in exactly TEST_GUILD_ID."
            )
    app = bot.application
    endpoint = bool(app and app.interactions_endpoint_url)
    log.info(
        "event=discord_application application_id=%s interactions_endpoint=%s",
        bot.application_id,
        endpoint,
    )
    if endpoint:
        message = "The application has an Interactions Endpoint URL. Slash commands need Discord Gateway delivery."
        if config.sync_mode != "verify":
            raise DeploymentError(message)
        log.warning("event=interactions_endpoint_configured %s", message)


async def configure_commands(bot, config):
    tree = bot.tree
    guild = discord.Object(id=config.test_guild_id) if config.test_guild_id else None
    scope = "guild" if guild else "global"
    expected = command_shapes(cmd.to_dict(tree) for cmd in tree.get_commands())
    try:
        remote = await tree.fetch_commands(guild=guild)
    except discord.HTTPException as exc:
        log.warning(
            "event=command_read_failed scope=%s status=%d discord_code=%d",
            scope,
            exc.status,
            exc.code,
        )
        if config.sync_mode == "verify":
            return
        raise DeploymentError(
            "Discord command inventory could not be read. Check application installation and scope before syncing."
        ) from None
    actual = command_shapes(
        dict(
            cmd.to_dict(),
            default_member_permissions=(
                cmd.default_member_permissions.value
                if cmd.default_member_permissions is not None
                else None
            ),
            nsfw=cmd.nsfw,
        )
        for cmd in remote
    )
    missing = expected.keys() - actual.keys()
    extra = actual.keys() - expected.keys()
    changed = {key for key in expected.keys() & actual.keys() if expected[key] != actual[key]}
    log.info(
        "event=command_inventory scope=%s mode=%s local_roots=%d remote_roots=%d missing=%d extra=%d stale=%d",
        scope,
        config.sync_mode,
        len(expected),
        len(actual),
        len(missing),
        len(extra),
        len(changed),
    )
    if config.sync_mode == "verify":
        return
    if extra:
        names = ", ".join(name for name, _ in sorted(extra))
        raise DeploymentError(
            f"Sync would remove unrecognized command roots ({names}). Review the remote inventory first."
        )
    if guild:
        tree.copy_global_to(guild=guild)
    if not missing and not changed:
        log.info("event=command_sync_skipped scope=%s reason=inventory_matches", scope)
        return
    try:
        synced = await tree.sync(guild=guild)
    except discord.HTTPException as exc:
        raise DeploymentError(
            f"Discord command sync failed (HTTP {exc.status}, Discord {exc.code}). Confirm scope and registration payload."
        ) from None
    log.info("event=command_sync_complete scope=%s roots=%d", scope, len(synced))
