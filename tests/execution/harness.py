"""Synthetic guild and transport for the full command registry.

Command callbacks, Discord.py checks and conversion, and SQLite stay real.
Discord network operations and user confirmation are simulated in memory.
"""

import itertools
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.app_commands.namespace import ResolveKey

from main import Cosmic

BASE = 123456789012345000
MANIFEST = Path(__file__).with_name("inventory.txt")

STRING_ARGUMENTS = {
    "account": "test_channel",
    "action": "ban",
    "bot_id": str(BASE + 91),
    "color": "#8257DB",
    "command": "info ping",
    "description": "Test description",
    "emoji": "👋",
    "event": "join",
    "expression": "3+4",
    "keyword": "test",
    "message": "Test message",
    "message_id": str(BASE + 9),
    "name": "Test Name",
    "nickname": "Test",
    "options": "One|Two",
    "permission": "send_messages",
    "permissions": "send_messages",
    "phrase": "Test phrase",
    "prefix": "$",
    "prize": "A studio sticker",
    "question": "Test question?",
    "reason": "Test reason",
    "sticker": "teststicker",
    "text": "Test text",
    "title": "Test title",
    "user_id": str(BASE + 2),
    "value": "example.test",
    "word": "test",
}

OVERRIDES = {
    ("channel permission", "value"): "allow",
    ("automod allow invite", "value"): "TestInvite",
    ("setnotif youtube", "account"): "UC" + "A" * 22,
    ("ticket rename", "value"): "test-ticket",
}


def next_id(offset):
    return BASE + offset


class GuildFixture:
    def __init__(self, gid):
        self.guild = g = MagicMock(
            spec=discord.Guild, id=gid, name="Test guild", owner_id=next_id(1)
        )
        g.name = "Test guild"
        g.created_at = discord.utils.utcnow()
        g.member_count, g.premium_subscription_count, g.premium_tier = 2, 0, 0
        g.features = ["ROLE_ICONS"]
        g.icon = g.banner = None
        g.chunked = True
        self.author = self.member(1, 10)
        self.target = self.member(2, 3)
        g.me = self.member(3, 20, bot=True)
        g.default_role = self.role(4, 0)
        self.selected_role = self.role(5, 2)
        self.second_role = self.role(6, 4)
        g.members = [self.author, self.target, g.me]
        g.roles = [g.default_role, self.selected_role, self.second_role]
        g.get_member.side_effect = {m.id: m for m in g.members}.get
        g.get_role.side_effect = {r.id: r for r in g.roles}.get
        g.fetch_role.side_effect = g.get_role.side_effect
        g.create_role.return_value = self.selected_role

        g.unavailable = False
        self.channel = self.make_channel(discord.TextChannel, gid - BASE + 10000)
        self.destination = self.make_channel(discord.TextChannel, 8)
        self.category = self.make_channel(discord.CategoryChannel, 10)
        self.voice = self.make_channel(discord.VoiceChannel, gid - BASE + 20000)
        self.voice.bitrate, self.voice.user_limit, self.voice.members = 64000, 0, []
        g.text_channels = [self.channel, self.destination]
        self.voice_lobby = self.make_channel(discord.VoiceChannel, 15)
        g.voice_channels, g.stage_channels = [self.voice, self.voice_lobby], []
        g.channels = [*g.text_channels, self.category, *g.voice_channels]
        g.get_channel.side_effect = {ch.id: ch for ch in g.channels}.get
        g.get_channel_or_thread.side_effect = g.get_channel.side_effect
        g._resolve_channel.side_effect = g.get_channel.side_effect
        g.fetch_channel.side_effect = g.get_channel.side_effect
        g.create_text_channel.return_value = self.destination
        self.channel.clone.return_value = self.destination

        self.emoji = MagicMock(spec=discord.Emoji, id=next_id(12), guild_id=gid)
        self.sticker = MagicMock(spec=discord.GuildSticker, id=next_id(13), guild_id=gid)
        self.emoji.name, self.sticker.name = "testemoji", "teststicker"
        g.emojis, g.stickers = [self.emoji], [self.sticker]
        g.bans.return_value.__aiter__.return_value = []

    def member(self, offset, rank, bot=False):
        member = MagicMock(spec=discord.Member, id=next_id(offset), bot=bot, guild=self.guild)
        member.display_name, member.name, member.mention = "Tester", "Tester", f"<@{member.id}>"
        member.created_at = member.joined_at = discord.utils.utcnow()
        member.display_avatar = SimpleNamespace(url="https://example.test/avatar.png")
        member.public_flags = discord.PublicUserFlags()
        member.activities, member.voice, member.roles, member.premium_since = [], None, [], None
        member.is_timed_out.return_value = False
        member.guild_permissions = discord.Permissions.all()
        member.top_role = MagicMock(spec=discord.Role, position=rank, mention="@top")
        member.top_role.__gt__.side_effect = lambda role: rank > role.position
        return member

    def role(self, offset, rank):
        role = MagicMock(spec=discord.Role, id=next_id(offset), guild=self.guild, position=rank)
        role.name, role.mention, role.managed, role.members = (
            "Example role",
            f"<@&{role.id}>",
            False,
            [],
        )
        role.permissions, role.color = discord.Permissions.none(), discord.Color.purple()
        role.is_default.return_value = offset == 4
        role.is_assignable.return_value = offset != 4
        return role

    def make_channel(self, kind, offset):
        channel = MagicMock(spec=kind, id=next_id(offset), name=f"test-{offset}", guild=self.guild)
        channel.name = f"test-{offset}"
        channel.mention = f"<#{channel.id}>"
        channel.created_at = discord.utils.utcnow()
        channel.overwrites = {}
        channel.overwrites_for.side_effect = lambda _: discord.PermissionOverwrite()
        channel.permissions_for.side_effect = lambda member: member.guild_permissions
        if kind == discord.VoiceChannel:
            channel.category = self.category
            channel.category_id = self.category.id
            channel.voice_states, channel.scheduled_events = {}, []
        if kind == discord.TextChannel:
            channel.slowmode_delay, channel.category = 0, None
            channel.history.return_value.__aiter__.return_value = []
            msg = MagicMock(
                spec=discord.Message, id=next_id(9), jump_url="https://example.test/panel"
            )
            channel.send.return_value = channel.fetch_message.return_value = msg
            channel.get_partial_message.return_value = msg
        return channel

    async def seed(self, bot, name):
        # Use independent guild rows for each command so control commands cannot
        # invalidate the fixtures of later invocations.
        gid = self.guild.id
        db = bot.db
        await db.put(gid, "logs", "reports", self.destination.id)
        await db.put(gid, "vanity", "phrase", "Test phrase")
        await db.put(
            gid,
            "role_panels",
            next_id(9),
            dict(channel=self.destination.id, mode="toggle", layout="buttons", items=[]),
        )
        await db.execute(
            "INSERT INTO ticket_categories VALUES(?,?,?,?,?,?)",
            gid,
            "Support",
            self.selected_role.id,
            self.category.id,
            "Welcome",
            False,
        )
        if name.startswith("ticket"):
            status = {
                "ticket unlock": "locked",
                "ticket delete": "closed",
                "ticket reopen": "closed",
            }.get(name, "open")
            await db.execute(
                "INSERT INTO tickets(guild,channel,creator,staff,category,status) VALUES(?,?,?,?,?,?)",
                gid,
                self.channel.id,
                self.author.id,
                self.selected_role.id,
                "Support",
                status,
            )
        if name == "voice publish":
            await db.put(gid, "voice_lobbies", self.voice.id, {"panel": self.destination.id})
        if name in {"voice edit", "voice transfer"}:
            self.author.voice = self.target.voice = SimpleNamespace(channel=self.voice)
            await db.execute(
                "INSERT INTO voice_rooms(channel,guild,owner) VALUES(?,?,?)",
                self.voice.id,
                gid,
                self.author.id,
            )
        if name.startswith("giveaway"):
            self.giveaway_message = self.destination.send.return_value
            self.giveaway_message.id = gid + 30000
        if name in {"giveaway end", "giveaway reroll"}:
            closed = name == "giveaway reroll"
            await db.execute(
                "INSERT INTO giveaways(message,guild,channel,host,prize,ends,winner_count,closed,draws)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                self.giveaway_message.id,
                gid,
                self.destination.id,
                self.author.id,
                "Test prize",
                10,
                1,
                closed,
                "[[]]" if closed else "[]",
            )
            await db.execute(
                "INSERT INTO giveaway_entries(message,member) VALUES(?,?)",
                self.giveaway_message.id,
                self.target.id,
            )
        if name in {
            "chatban",
            "unchatban",
            "vcban",
            "vcunban",
            "ticket add",
            "ticket remove",
            "mute",
        }:
            self.target.guild_permissions = discord.Permissions.none()
        if name in {
            "role humans",
            "role all",
            "role unverified",
            "removerole humans",
            "removerole all",
        }:
            self.target.roles = [self.guild.default_role]
        if name.startswith("removerole "):
            self.target.roles = [self.guild.default_role, self.selected_role]

    def argument(self, name, param):
        kind = param.type
        if param.choices:
            return param.choices[0].value
        if kind is discord.AppCommandOptionType.string:
            if name.startswith("giveaway") and param.name == "message_id":
                return str(self.giveaway_message.id)
            if param.name == "emoji":
                if name in {"utility enlarge", "utility steal"}:
                    return f"<:testemoji:{self.emoji.id}>"
                if name == "delemoji":
                    return self.emoji.name
            return OVERRIDES.get((name, param.name), STRING_ARGUMENTS[param.name])
        if kind is discord.AppCommandOptionType.integer:
            return max(1, param.min_value or 0)
        if kind is discord.AppCommandOptionType.boolean:
            return True
        if kind is discord.AppCommandOptionType.role:
            return self.second_role if param.name == "second" else self.selected_role
        if kind in {discord.AppCommandOptionType.user, discord.AppCommandOptionType.mentionable}:
            return self.target
        if kind is discord.AppCommandOptionType.channel:
            if discord.ChannelType.category in param.channel_types:
                return self.category
            if discord.ChannelType.voice in param.channel_types:
                return self.voice
            return self.destination
        raise AssertionError(f"Add a fixture for {name} {param.name} {kind}")

    def message(self, bot, content=""):
        return MagicMock(
            spec=discord.Message,
            id=next_id(14),
            _state=bot._connection,
            channel=self.channel,
            guild=self.guild,
            author=self.author,
            content=content,
            attachments=[],
            mentions=[],
        )


class ExecutionCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / "command-tests.db"
        self.bot = await self.enterAsyncContext(Cosmic(self.path))
        await self.bot.load_project()
        self.bot._connection._intents.presences = True
        self.bot._connection.user = SimpleNamespace(id=next_id(3))
        self.events = self.enterContext(patch.object(self.bot, "dispatch"))
        self.send = self.enterContext(
            patch.object(discord.abc.Messageable, "send", new_callable=AsyncMock)
        )
        self.enterContext(
            patch.object(
                self.bot, "fetch_user", AsyncMock(return_value=SimpleNamespace(banner=None))
            )
        )
        self.enterContext(
            patch.object(discord.PartialEmoji, "read", AsyncMock(return_value=b"image"))
        )
        self.confirm = self.enterContext(patch("core.ui.confirmation", new_callable=AsyncMock))
        self.counter = itertools.count(BASE + 100)
        self.apps = {
            app.wrapped.qualified_name: app
            for app in self.bot.tree.walk_commands()
            if isinstance(app, discord.app_commands.Command)
        }

    def inventory(self):
        names = MANIFEST.read_text(encoding="utf-8").splitlines()
        self.assertEqual(set(names), {cmd.qualified_name for cmd in self.bot.walk_commands()})
        self.assertEqual(set(names), set(self.apps))
        return names

    async def fixture(self, name):
        self.events.reset_mock()
        self.send.reset_mock()
        self.confirm.reset_mock()
        fixture = GuildFixture(next(self.counter))
        await fixture.seed(self.bot, name)
        return fixture

    async def prefix_command(self, fixture, name, arguments=None, *, trigger=None):
        if arguments is None:
            cmd = self.bot.get_command(name)
            app = self.apps[name]
            parameters = list(cmd.clean_params.values())
            args = []
            for i, param in enumerate(app.parameters):
                if (
                    param.required
                    or name == "commandrole set"
                    and param.name == "role"
                    or name == "voice edit"
                    and param.name == "name"
                ):
                    value = fixture.argument(name, param)
                    if not isinstance(value, (str, int, bool)):
                        value = value.id
                    # Keyword-only prefix arguments consume the complete remaining text.
                    arg = str(value)
                    args.append(
                        arg
                        if parameters[i].kind is parameters[i].KEYWORD_ONLY
                        else double_quote(arg)
                    )
            arguments = " ".join(args)
        self.bot._connection._emojis[fixture.emoji.id] = fixture.emoji
        self.bot._connection._stickers[fixture.sticker.id] = fixture.sticker
        msg = fixture.message(self.bot, f"!{trigger or name} {arguments}".rstrip())
        ctx = await self.bot.get_context(msg)
        await self.bot.invoke(ctx)
        return ctx

    async def slash_command(self, fixture, name, values=None, *, stale=False):
        resolved = {}
        options = []
        app = self.apps[name]
        for param in app.parameters:
            if (
                values is not None
                and param.name not in values
                or values is None
                and not (
                    param.required
                    or name == "commandrole set"
                    and param.name == "role"
                    or name == "voice edit"
                    and param.name == "name"
                )
            ):
                continue
            value = fixture.argument(name, param) if values is None else values[param.name]
            if not isinstance(value, (str, int, bool)):
                entity = value
                value = str(entity.id)
                item_type = param.type.value
                if item_type == discord.AppCommandOptionType.mentionable.value:
                    item_type = discord.AppCommandOptionType.user.value
                if param.type is discord.AppCommandOptionType.channel:
                    entity = SimpleNamespace(resolve=lambda ch=entity: ch)
                resolved[ResolveKey(id=value, type=item_type)] = entity
            options.append({"name": param.name, "type": param.type.value, "value": value})

        root = app.root_parent or app
        path = app.qualified_name.split()
        for index in range(len(path) - 1, 0, -1):
            options = [
                {
                    "name": path[index],
                    "type": 1 if index == len(path) - 1 else 2,
                    "options": options,
                }
            ]
        state = self.bot._connection
        state._guilds[fixture.guild.id] = fixture.guild
        interaction = discord.Interaction(
            state=state,
            data={
                "id": str(discord.utils.time_snowflake(discord.utils.utcnow())),
                "type": discord.InteractionType.application_command.value,
                "data": {"name": "obsolete" if stale else root.name, "type": 1, "options": options},
                "guild_id": str(fixture.guild.id),
                "channel": {"id": str(fixture.channel.id)},
                "application_id": str(self.bot.user.id),
                "attachment_size_limit": 10_000_000,
                "version": 1,
                "token": "fixture",
            },
        )
        interaction.user = fixture.author
        deferred = AsyncMock()
        interaction._cs_response = SimpleNamespace(
            is_done=lambda: deferred.await_count > 0,
            defer=deferred,
            send_message=AsyncMock(),
        )
        interaction._cs_followup = SimpleNamespace(send=AsyncMock())
        state._emojis[fixture.emoji.id] = fixture.emoji
        state._stickers[fixture.sticker.id] = fixture.sticker
        with patch.object(
            discord.app_commands.Namespace, "_get_resolved_items", return_value=resolved
        ):
            try:
                await self.bot.tree._call(interaction)
            except discord.app_commands.AppCommandError as error:
                await self.bot.tree._dispatch_error(interaction, error)
        return interaction

    def command_event(self, event):
        matching = [call.args[1:] for call in self.events.call_args_list if call.args[0] == event]
        self.assertEqual(len(matching), 1, self.events.call_args_list)
        return matching[0]

    def assert_completed(self, name):
        if errors := [
            call.args[2] for call in self.events.call_args_list if call.args[0] == "command_error"
        ]:
            raise AssertionError(f"{name} failed: {errors[0]}") from errors[0]
        (ctx,) = self.command_event("command_completion")
        self.assertEqual(ctx.command.qualified_name, name)
        self.assertFalse(ctx.command_failed)


def double_quote(value):
    if value and not any(c.isspace() or c == chr(34) for c in value):
        return value
    return '"' + value.replace('"', '\\"') + '"'
