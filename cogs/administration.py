import copy
import logging
import re
from typing import Literal

import discord
from discord.ext import commands
from discord.ext.commands.view import StringView

from cogs.help import details, visible
from core.access import gated, require
from core.permissions import invocation_source
from core.ui import Pages, card, listing, pages, reply

SECTIONS = {
    "General Settings": ("help", "info"),
    "Community Progression": ("level", "leaderboard"),
    "Moderation": ("warn", "clear", "ban", "audit", "mute", "kick"),
    "Anti-Nuke": ("antinuke", "emergency", "whitelist"),
    "Anti-Spam": ("automod threshold", "automod toggle", "automod duration"),
    "AutoMod": ("automod", "blacklistword"),
    "Auto Roles": ("autorole", "vanityroles", "activityrole"),
    "Welcome & Goodbye": ("welcome", "goodbye"),
    "Tickets": ("ticket",),
    "Role Management": ("role", "topcheck", "give"),
    "Reaction Roles": ("rr",),
    "Logging": ("logchannel", "automation"),
    "Server Management": ("channel", "lock", "hide", "slowmode"),
    "Media": ("media", "react"),
    "Notifications & Giveaways": ("setnotif", "giveaway"),
    "Voice Management": ("voice",),
    "Permissions": (
        "admin",
        "role setup",
        "commandrole",
        "role config",
        "role permission",
        "role preset",
        "channel permission",
        "info permissions",
    ),
    "Bot Configuration": ("prefix", "dashboard", "config"),
    "Other Commands": (),
}


def in_section(command, section):
    roots = SECTIONS[section]
    if section == "Other Commands":
        roots = tuple(root for group in SECTIONS.values() for root in group)
        return not any(command == root or command.startswith(root + " ") for root in roots)
    return any(command == root or command.startswith(root + " ") for root in roots)


Event = Literal[
    "members",
    "messages",
    "roles",
    "channels",
    "permissions",
    "voice",
    "moderation",
    "tickets",
    "security",
    "automod",
    "media",
    "reports",
]
EVENTS = {
    "join",
    "leave",
    "role_create",
    "role_delete",
    "role_update",
    "channel_create",
    "channel_delete",
    "channel_update",
    "nickname",
    "voice",
}


class Dashboard(Pages):
    def __init__(self, ctx, sections):
        self.ctx = ctx
        self.sections = sections
        self.section = next(iter(sections))
        super().__init__(ctx.author.id, sections[self.section])
        select = discord.ui.Select(
            placeholder="Administration section",
            options=[discord.SelectOption(label=s) for s in sections],
        )

        async def choose(i):
            self.section = select.values[0]
            self.pages = sections[self.section]
            self.index = 0
            await self.turn(i, 0)

        select.callback = choose
        self.add_item(select)

    async def interaction_check(self, i):
        if not await super().interaction_check(i):
            return False
        if not i.user.guild_permissions.administrator:
            await i.response.send_message("Administrator permission required.", ephemeral=True)
            return False
        if self.ctx.command:
            try:
                await self.ctx.bot.permissions.check(
                    i.guild, i.user, i.channel, self.ctx.command, source=invocation_source(self.ctx)
                )
            except commands.CheckFailure as exc:
                await i.response.send_message(str(exc), ephemeral=True)
                return False
        return True

    @discord.ui.button(label="Find setting", style=discord.ButtonStyle.primary)
    async def search(self, i, button):
        await i.response.send_modal(Search(self))

    @discord.ui.button(label="Run command")
    async def run_setting(self, i, button):
        await i.response.send_modal(RunSetting(self))


class DashboardContext(commands.Context):
    async def send(self, content=None, **kwargs):
        kwargs.pop("ephemeral", None)
        return await self.dashboard_interaction.followup.send(
            content, ephemeral=True, wait=True, **kwargs
        )


class RunSetting(discord.ui.Modal, title="Run an administration command"):
    command_name = discord.ui.TextInput(
        label="Full command name", placeholder="welcome message", max_length=100
    )
    arguments = discord.ui.TextInput(
        label="Arguments in prefix syntax", required=False, style=discord.TextStyle.paragraph
    )

    def __init__(self, menu):
        super().__init__()
        self.menu = menu

    async def on_submit(self, i):
        if not await self.menu.interaction_check(i):
            return
        original = self.menu.ctx
        cmd = original.bot.get_command(self.command_name.value.strip())
        if (
            not cmd
            or cmd.qualified_name in {"dashboard", "config"}
            or not in_section(cmd.qualified_name, self.menu.section)
        ):
            await i.response.send_message(
                "Choose a command from the selected section.", ephemeral=True
            )
            return
        await i.response.defer(ephemeral=True, thinking=True)
        # Prefix parsing accepts exactly the syntax shown in the menu. Discord's
        # current member and channel supply permissions at the time of submission.
        msg = copy.copy(original.message)
        msg.author = i.user
        msg.channel = i.channel
        msg.id = i.id
        msg.content = self.arguments.value
        ctx = DashboardContext(
            message=msg,
            bot=original.bot,
            view=StringView(self.arguments.value),
            command=cmd,
            invoked_with=cmd.name,
            prefix=original.prefix or "!",
        )
        ctx.dashboard_interaction = i
        await original.bot.invoke(ctx)


class Search(discord.ui.Modal, title="Find an administration setting"):
    term = discord.ui.TextInput(label="Command or keyword", max_length=80)

    def __init__(self, menu):
        super().__init__()
        self.menu = menu

    async def on_submit(self, i):
        if not await self.menu.interaction_check(i):
            return
        matches = [
            k
            for k, group in self.menu.sections.items()
            if any(self.term.value.casefold() in p.description.casefold() for p in group)
        ]
        await i.response.send_message(
            "Matching sections: " + (", ".join(matches) or "none"), ephemeral=True
        )


class Administration(commands.Cog, name="Automation"):
    def __init__(self, bot):
        self.bot = bot

    @gated("administrator")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="overview", extras={"category": "Configuration"}
    )
    async def admin(self, ctx):
        """Find staff permission, moderation, ticket and voice administration settings."""
        await reply(
            ctx,
            embed=card(
                "Administration",
                "**/admin setup** · Assign moderation and management roles or check a member.\n"
                "**/role setup** · All command, category and channel rules.\n"
                "**/ticket setup** · Ticket staff and destination.\n"
                "**/voice setup** · Lobby settings and private recovery.\n"
                "**/config** · Browse server configuration.",
            ),
        )

    @admin.command(name="setup")
    async def admin_setup(self, ctx):
        """Manage moderation and administration roles, reusable sets and effective command access."""
        await self.bot.get_cog("Command Permissions").open_editor(ctx, staff=True)

    @gated("administrator")
    @commands.hybrid_command(extras={"category": "Configuration"})
    async def dashboard(self, ctx):
        """Browse administration sections and find editable settings by command."""
        await self.configuration_menu(ctx)

    @gated("administrator")
    @commands.hybrid_command(extras={"category": "Configuration"})
    async def config(self, ctx):
        """Open the server configuration menu for roles, commands, logs, tickets and more."""
        await self.configuration_menu(ctx)

    async def configuration_menu(self, ctx):
        prefix = await ctx.bot.db.get(ctx.guild.id, "general", "prefix", ctx.bot.default_prefix)
        allowed = await visible(ctx)
        sections = {}
        for name in SECTIONS:
            entries = [details(c, prefix) for c in allowed if in_section(c.qualified_name, name)]
            if name == "General Settings":
                entries.insert(
                    0,
                    "Choose a section, then use **Run command** to change a setting. "
                    "Open **/admin setup** for staff access or **/level settings** for community XP. "
                    "Use **Logging** for channel destinations.",
                )
            sections[name] = pages(name, entries)
        menu = Dashboard(ctx, sections)
        await reply(ctx, embed=menu.pages[0], view=menu)

    @gated("manage_guild")
    @commands.hybrid_command()
    async def logchannel(
        self, ctx, event: Event = None, channel: discord.TextChannel = None, clear: bool = False
    ):
        """View log destinations, set a channel, or clear a destination."""
        db = ctx.bot.db
        if clear:
            require(
                event is not None and channel is None,
                "Choose an event and leave the channel blank to clear it.",
            )
            await db.drop(ctx.guild.id, "logs", event)
            return await reply(ctx, f"Cleared the {event} destination.")
        if channel:
            require(event is not None, "Choose the event category for this channel.")
            await db.put(ctx.guild.id, "logs", event, channel.id)
            return await reply(ctx, f"{event} logs will go to {channel.mention}.")
        entries = await db.entries(ctx.guild.id, "logs")
        events = [event] if event else Event.__args__
        await listing(
            ctx,
            "Log channels",
            [
                f"{name} · <#{entries[name]}>" if name in entries else f"{name} · unset"
                for name in events
            ],
        )

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="list")
    async def automation(self, ctx):
        """List custom event announcements."""
        await listing(
            ctx,
            "Automation",
            [
                f"{k} → <#{v['channel']}>"
                for k, v in (await ctx.bot.db.entries(ctx.guild.id, "automation")).items()
            ],
        )

    @automation.command(name="set")
    async def rule_set(
        self,
        ctx,
        event: str,
        channel: discord.TextChannel,
        *,
        message: commands.Range[str, 1, 1000],
    ):
        """Announce a server event. Use {server}, {event}, and {detail}."""
        require(event in EVENTS, "Choose an event: " + ", ".join(sorted(EVENTS)))
        await ctx.bot.db.put(
            ctx.guild.id, "automation", event, {"channel": channel.id, "message": message}
        )
        await reply(ctx, "Automation saved.")

    @automation.command(name="remove")
    async def rule_remove(self, ctx, event: str):
        """Remove a server event announcement."""
        await ctx.bot.db.drop(ctx.guild.id, "automation", event)
        await reply(ctx, "Automation removed.")

    @commands.Cog.listener()
    async def on_cosmic_log(self, guild, category, text):
        cid = await self.bot.db.get(guild.id, "logs", category)
        if cid and (channel := guild.get_channel(cid)):
            try:
                await channel.send(embed=card(category.title(), text))
            except discord.HTTPException as exc:
                logging.getLogger(__name__).warning(
                    "Guild %s log channel %s unavailable (%s)", guild.id, cid, exc.code
                )

    async def event(self, g, category, event, detail):
        await self.bot.db.audit(g.id, None, event, None, detail[:1000])
        self.bot.dispatch("cosmic_log", g, category, detail)
        cfg = await self.bot.db.get(g.id, "automation", event)
        ch = g.get_channel(cfg["channel"]) if cfg else None
        if ch:
            values = {"server": g.name, "event": event, "detail": detail}
            text = re.sub(r"\{(server|event|detail)\}", lambda m: values[m[1]], cfg["message"])
            try:
                await ch.send(text[:2000])
            except (discord.DiscordException, OSError) as exc:
                logging.getLogger(__name__).warning(
                    "event=automation_send_failed guild=%s error=%s", g.id, type(exc).__name__
                )

    @commands.Cog.listener()
    async def on_raw_message_delete(self, p):
        if g := self.bot.get_guild(p.guild_id):
            await self.event(
                g,
                "messages",
                "message_delete",
                f"Message {p.message_id} deleted in <#{p.channel_id}>",
            )

    @commands.Cog.listener()
    async def on_raw_message_edit(self, p):
        if (g := self.bot.get_guild(p.guild_id)) and "content" in p.data:
            await self.event(
                g, "messages", "message_edit", f"Message {p.message_id} edited in <#{p.channel_id}>"
            )

    @commands.Cog.listener()
    async def on_raw_bulk_message_delete(self, p):
        if g := self.bot.get_guild(p.guild_id):
            await self.event(
                g,
                "messages",
                "bulk_delete",
                f"{len(p.message_ids)} messages removed in <#{p.channel_id}>",
            )

    @commands.Cog.listener()
    async def on_voice_state_update(self, m, before, after):
        if (
            before.channel != after.channel
            or before.mute != after.mute
            or before.deaf != after.deaf
        ):
            await self.event(
                m.guild,
                "voice",
                "voice",
                f"{m} · {before.channel} → {after.channel} · muted {after.mute} · deafened {after.deaf}",
            )

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.nick != after.nick:
            await self.event(
                after.guild, "members", "nickname", f"{after.id}: {before.nick} → {after.nick}"
            )
        if before.roles != after.roles:
            await self.event(
                after.guild, "permissions", "member_roles", f"Roles changed for {after.id}."
            )

    @commands.Cog.listener()
    async def on_member_join(self, obj):
        await self.event(obj.guild, "members", "join", f"join: {obj} ({obj.id})")

    @commands.Cog.listener()
    async def on_member_remove(self, obj):
        await self.event(obj.guild, "members", "leave", f"leave: {obj} ({obj.id})")

    @commands.Cog.listener()
    async def on_guild_role_create(self, obj):
        await self.event(obj.guild, "roles", "role_create", f"role_create: {obj} ({obj.id})")

    @commands.Cog.listener()
    async def on_guild_role_delete(self, obj):
        await self.event(obj.guild, "roles", "role_delete", f"role_delete: {obj} ({obj.id})")

    @commands.Cog.listener()
    async def on_guild_channel_create(self, obj):
        await self.event(
            obj.guild, "channels", "channel_create", f"channel_create: {obj} ({obj.id})"
        )

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, obj):
        await self.event(
            obj.guild, "channels", "channel_delete", f"channel_delete: {obj} ({obj.id})"
        )

    @commands.Cog.listener()
    async def on_guild_role_update(self, before, after):
        await self.event(after.guild, "roles", "role_update", f"Updated {after} ({after.id})")
        if before.permissions != after.permissions:
            await self.event(
                after.guild,
                "permissions",
                "permission_update",
                f"Permissions changed for {after} ({after.id})",
            )

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before, after):
        await self.event(after.guild, "channels", "channel_update", f"Updated {after} ({after.id})")
        if before.overwrites != after.overwrites:
            await self.event(
                after.guild,
                "permissions",
                "permission_update",
                f"Permissions changed for {after} ({after.id})",
            )


async def setup(bot):
    await bot.add_cog(Administration(bot))
