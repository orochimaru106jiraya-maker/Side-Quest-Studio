"""Guild authorization for canonical hybrid command paths."""

import json
from dataclasses import dataclass, replace
from typing import Literal

import discord
from discord.ext import commands

from core.access import require

Policy = Literal["native", "roles", "administrator", "owner"]
CHANNEL_PERMISSIONS = {"manage_channels", "manage_messages", "manage_webhooks", "send_tts_messages"}
EMERGENCY_ROOTS = {"emergency", "emergencyrestore", "help", "audit", "emergencysituation"}
OWNER_RECOVERY = {
    "emergency",
    "emergency disable",
    "emergencyrestore",
    "emergencysituation",
    "role setup",
    "admin",
    "admin setup",
}
DEFAULT_KEY = ""
CATEGORY_PREFIX = "category:"


@dataclass(frozen=True)
class Rule:
    policy: Policy | None = None
    roles: tuple[int, ...] = ()
    enabled: bool | None = None
    admin_bypass: bool | None = None
    updated_at: str | None = None
    allowed_channels: tuple[int, ...] = ()
    denied_channels: tuple[int, ...] = ()
    prefix_enabled: bool | None = None
    slash_enabled: bool | None = None


@dataclass(frozen=True)
class CategoryScope:
    name: str

    @property
    def qualified_name(self):
        return CATEGORY_PREFIX + self.name


def command_category(command):
    explicit = command.extras.get("category") or (command.root_parent or command).extras.get(
        "category"
    )
    if explicit:
        return explicit
    name = command.cog.qualified_name
    return "Moderation" if name == "Staff Operations" else name


def category_key(command):
    return CATEGORY_PREFIX + command_category(command)


def invocation_source(ctx):
    if getattr(ctx, "dashboard_interaction", None):
        return "prefix"  # The dashboard modal parses the same arguments as a prefix command.
    return "slash" if getattr(ctx, "interaction", None) else "prefix"


def ancestry(command):
    return [command, *command.parents]


def native_permissions(command):
    return tuple(
        dict.fromkeys(
            item.extras["permission"] for item in ancestry(command) if item.extras.get("permission")
        )
    )


def check_native(member, channel, permissions):
    for flag in permissions:
        if not getattr(member.guild_permissions, flag):
            raise commands.MissingPermissions([flag])
        if flag in CHANNEL_PERMISSIONS and not getattr(channel.permissions_for(member), flag):
            raise commands.MissingPermissions([flag])


def owner_recovery(command):
    return (
        command.qualified_name in OWNER_RECOVERY
        or (command.root_parent or command).name == "commandrole"
    )


class PermissionManager:
    def __init__(self, bot):
        self.bot = bot
        self.db = bot.db

    def resolve(self, name):
        name = " ".join(name.lstrip("/.").casefold().split())
        for candidate in (name, f"utility {name}", f"info {name}"):
            if command := self.bot.get_command(candidate):
                return command
        if " " in name:
            parent, fallback = name.rsplit(" ", 1)
            group = self.bot.get_command(parent)
            if getattr(group, "fallback", None) == fallback:
                return group
        raise commands.BadArgument("Unknown command. Choose its full name from the suggestions.")

    def categories(self):
        return sorted({command_category(c) for c in self.bot.walk_commands() if not c.hidden})

    async def rules(self, guild_id, paths=None):
        sql = "SELECT * FROM command_permission_rules WHERE guild=?"
        if paths is not None:
            sql += " AND command IN (" + ",".join("?" for _ in paths) + ")"
        rows = await self.db.rows(sql, guild_id, *(paths or ()))
        return {
            row["command"]: Rule(
                row["policy"],
                tuple(json.loads(row["roles"])),
                row["enabled"],
                row["admin_bypass"],
                row["updated_at"],
                tuple(json.loads(row["allowed_channels"])),
                tuple(json.loads(row["denied_channels"])),
                row["prefix_enabled"],
                row["slash_enabled"],
            )
            for row in rows
        }

    async def check(self, guild, member, channel, command, *, preview=None, source=None):
        if guild is None:
            raise commands.NoPrivateMessage()
        owner = member.id == guild.owner_id
        permissions = native_permissions(command)
        check_native(member, channel, permissions)

        root = (command.root_parent or command).name
        recovery = owner and owner_recovery(command)
        if permissions and root not in EMERGENCY_ROOTS and not recovery:
            emergency = (
                preview[0]
                if preview
                else await self.db.get(guild.id, "security", "emergency", False)
            )
            if emergency:
                raise commands.CheckFailure("Emergency mode has paused sensitive commands.")
        if not recovery:
            paths = [item.qualified_name for item in ancestry(command)]
            category = category_key(command)
            saved = (
                preview[1]
                if preview
                else await self.rules(guild.id, [DEFAULT_KEY, category, *paths])
            )
            self.check_rules(member, owner, paths, saved, category=category)
            self.check_location(channel, source, [*paths, category], saved)
        await self.check_authority(guild, member, command, owner)
        return True

    async def check_authority(self, guild, member, command, owner):
        authority = command.extras.get("authority")
        if not authority or owner:
            return
        if authority != "server owner" and await self.db.get(guild.id, "extraowners", member.id):
            return
        if authority == "emergency authority":
            role = await self.db.get(guild.id, "security", "emergency_role")
            if any(r.id == role for r in member.roles) or await self.db.get(
                guild.id, "emergency_staff", member.id
            ):
                return
        raise commands.CheckFailure(f"Required authority: {authority}.")

    @staticmethod
    def check_location(channel, source, keys, saved):
        rules = [saved[key] for key in keys if key in saved]
        if any(rule.allowed_channels or rule.denied_channels for rule in rules):
            channel_ids = {getattr(channel, "id", None)}
            if isinstance(channel, discord.Thread):
                require(
                    channel.parent is not None,
                    "I couldn't verify this thread's channel permissions.",
                )
                channel_ids.add(channel.parent_id)
                category_id = channel.parent.category_id
            else:
                category_id = getattr(channel, "category_id", None)
            if category_id is not None:
                channel_ids.add(category_id)
            require(
                all(
                    not channel_ids.intersection(rule.denied_channels)
                    and (
                        not rule.allowed_channels or channel_ids.intersection(rule.allowed_channels)
                    )
                    for rule in rules
                ),
                "This command is unavailable in this channel.",
            )
        if source in {"prefix", "slash"}:
            require(
                all(getattr(rule, f"{source}_enabled") != 0 for rule in rules),
                f"This command is unavailable through {source} commands.",
            )

    @staticmethod
    def check_rules(member, owner, paths, saved, *, category=None, delegating=False):
        defaults = saved.get(DEFAULT_KEY, Rule())
        explicit = []
        for path in paths:
            rule = saved.get(path, Rule())
            if rule.enabled == 0:
                raise commands.CheckFailure(f"`{path}` is disabled in this server.")
            if rule.policy:
                explicit.append((path, rule, rule.admin_bypass))
        if category is not None:
            category_rule = saved.get(category, Rule())
            if category_rule.enabled == 0:
                raise commands.CheckFailure("This command category is disabled in this server.")
            if not explicit and category_rule.policy:
                explicit.append((paths[0], category_rule, category_rule.admin_bypass))
        if not explicit:
            override = next(
                (
                    saved[path].admin_bypass
                    for path in paths
                    if path in saved and saved[path].admin_bypass is not None
                ),
                None,
            )
            explicit.append((paths[0], defaults, override))

        admin = member.guild_permissions.administrator
        for path, rule, bypass in explicit:
            if owner or not rule.policy or rule.policy == "native":
                continue
            if rule.policy == "administrator" and admin:
                continue
            if rule.policy == "roles":
                if (
                    admin
                    and not delegating
                    and (defaults.admin_bypass if bypass is None else bypass)
                ):
                    continue
                if any(role.id in rule.roles and not role.is_default() for role in member.roles):
                    continue
                raise commands.CheckFailure(f"`{path}` requires a configured staff role.")
            raise commands.CheckFailure(
                f"`{path}` requires {'the server owner' if rule.policy == 'owner' else 'Administrator'}."
            )

    @staticmethod
    def require_admin(guild, actor):
        if guild is None:
            raise commands.NoPrivateMessage()
        require(actor.guild_permissions.administrator, "Administrator permission required.")

    async def change(
        self,
        guild,
        actor,
        channel,
        command,
        action,
        roles=(),
        *,
        policy=None,
        bypass=None,
        channels=(),
    ):
        self.require_admin(guild, actor)
        owner = actor.id == guild.owner_id
        key = command.qualified_name if command else DEFAULT_KEY
        is_category = isinstance(command, CategoryScope)
        if is_category:
            require(command.name in self.categories(), "Choose an existing command category.")
        if not owner:
            require(
                command is not None and bypass is None and policy != "owner",
                "Only the server owner can change defaults, owner policy, or administrator bypass.",
            )
        if is_category:
            affected = [c for c in self.bot.walk_commands() if command_category(c) == command.name]
        elif command:
            affected = [
                command,
                *(command.walk_commands() if isinstance(command, commands.Group) else ()),
            ]
        else:
            affected = []
        if not owner:
            require(
                not any(
                    owner_recovery(item) or any(c.extras.get("authority") for c in ancestry(item))
                    for item in affected
                ),
                "Only the server owner can configure this protected command or group.",
            )

        async with self.db.lock:
            saved = await self.rules(guild.id)
            current = saved.get(key, Rule())
            if not owner:
                if action == "reset":
                    require(
                        current.admin_bypass is None,
                        "Only the server owner can reset an explicit administrator bypass.",
                    )
                # Disabled descendants retain their individual states when a group is changed.
                # Check their policies, while allowing the selected command itself to be recovered.
                inspect_only = {item.qualified_name for item in affected if item is not command}
                if action in {"enable", "reset"}:
                    inspect_only.add(key)
                view = {
                    path: replace(rule, enabled=None) if path in inspect_only else rule
                    for path, rule in saved.items()
                }
                for item in affected:
                    paths = [ancestor.qualified_name for ancestor in ancestry(item)]
                    category = category_key(item)
                    self.check_rules(actor, False, paths, view, category=category, delegating=True)
                    check_native(actor, channel, native_permissions(item))

            if action == "reset":
                await self.db.execute(
                    "DELETE FROM command_permission_rules WHERE guild=? AND command=?",
                    guild.id,
                    key,
                )
                await self.db.audit(
                    guild.id, actor.id, "command policy reset", reason=key or "default"
                )
                return
            if action in {
                "add_allow",
                "remove_allow",
                "add_deny",
                "remove_deny",
                "reset_channels",
            }:
                require(command is not None, "Choose a command or category.")
                updated = self.change_channels(guild, current, action, channels)
            elif action in {"prefix_only", "slash_only", "both_interfaces"}:
                require(command is not None, "Choose a command or category.")
                # Both restores inheritance. It cannot override an ancestor's disabled interface.
                updated = replace(
                    current,
                    prefix_enabled=False if action == "slash_only" else None,
                    slash_enabled=False if action == "prefix_only" else None,
                )
            elif action in {"enable", "disable"}:
                if action == "enable" and current.enabled != 0:
                    return
                updated = replace(current, enabled=0 if action == "disable" else None)
            else:
                require(action in {"set", "add", "remove"}, "Choose a valid permission change.")
                ids = self.validate_roles(guild, actor, roles)
                previous = set(current.roles)
                if action == "add":
                    ids |= previous
                elif action == "remove":
                    ids = previous - ids
                if key == DEFAULT_KEY and policy is None:
                    selected_policy = current.policy or "native"
                    if not roles:
                        ids = previous
                else:
                    selected_policy = policy or (current.policy if action == "remove" else "roles")
                require(
                    selected_policy != "roles"
                    or ids
                    or action == "remove"
                    or (key == DEFAULT_KEY and policy is None),
                    "Select at least one role for the roles policy.",
                )
                updated = replace(
                    current,
                    policy=selected_policy,
                    roles=tuple(sorted(ids)),
                    admin_bypass=bypass if bypass is not None else current.admin_bypass,
                )
            await self.save(guild.id, key, updated, actor.id)
            await self.db.audit(
                guild.id,
                actor.id,
                "command policy updated",
                reason=f"{key or 'default'} · {action}",
            )

    @staticmethod
    def validate_roles(guild, actor, roles):
        ids = set()
        for supplied in roles:
            role = guild.get_role(supplied.id)
            require(
                role is not None and supplied.guild.id == guild.id and not role.is_default(),
                "Choose an existing role from this server other than @everyone.",
            )
            if actor.id != guild.owner_id:
                require(
                    actor.top_role > role and not role.managed,
                    "Choose an unmanaged role below your highest role.",
                )
            ids.add(role.id)
        return ids

    @staticmethod
    def change_channels(guild, current, action, channels):
        if action == "reset_channels":
            return replace(current, allowed_channels=(), denied_channels=())
        operation, mode = action.split("_")
        field = "allowed_channels" if mode == "allow" else "denied_channels"
        ids = set(channels)
        if operation != "remove":
            get_channel = getattr(guild, "get_channel_or_thread", guild.get_channel)
            require(
                all(get_channel(cid) is not None for cid in ids),
                "Choose channels from this server.",
            )
        previous = set(getattr(current, field))
        if operation == "add":
            ids |= previous
        elif operation == "remove":
            ids = previous - ids
        require(len(ids) <= 25, "Use up to 25 channels in each list.")
        return replace(current, **{field: tuple(sorted(ids))})

    async def save(self, guild_id, path, rule, actor_id):
        await self.db.execute(
            """
            INSERT INTO command_permission_rules(
                guild,command,policy,roles,enabled,admin_bypass,updated_by,
                allowed_channels,denied_channels,prefix_enabled,slash_enabled
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(guild,command) DO UPDATE SET policy=excluded.policy,roles=excluded.roles,
                enabled=excluded.enabled,admin_bypass=excluded.admin_bypass,updated_by=excluded.updated_by,
                allowed_channels=excluded.allowed_channels,denied_channels=excluded.denied_channels,
                prefix_enabled=excluded.prefix_enabled,slash_enabled=excluded.slash_enabled,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            """,
            guild_id,
            path,
            rule.policy,
            json.dumps(rule.roles),
            rule.enabled,
            rule.admin_bypass,
            actor_id,
            json.dumps(rule.allowed_channels),
            json.dumps(rule.denied_channels),
            rule.prefix_enabled,
            rule.slash_enabled,
        )


async def delegated(ctx, command, *arguments):
    """Enforce access when an existing command calls another command's callback."""
    await ctx.bot.permissions.check(
        ctx.guild, ctx.author, ctx.channel, command, source=invocation_source(ctx)
    )
    return await command.callback(command.cog, ctx, *arguments)
