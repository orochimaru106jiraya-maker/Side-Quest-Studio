"""Discord interface for server command permissions."""

import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from core.access import gated
from core.permissions import Policy, Rule, ancestry, native_permissions, owner_recovery
from core.ui import Owned, card, listing, reply


def rule_text(rule):
    roles = ", ".join(f"<@&{role_id}>" for role_id in rule.roles) or "none"
    bypass = {True: "on", False: "off", None: "inherit"}[rule.admin_bypass]
    enabled = "disabled" if rule.enabled == 0 else "enabled"
    return f"{rule.policy or 'inherit'} · {enabled} · admin bypass {bypass} · roles {roles}"


def describe(command, saved):
    lines = []
    if command:
        permissions = ", ".join(native_permissions(command)) or "guild member"
        lines.append(f"Discord gate · {permissions}")
        if authority := command.extras.get("authority"):
            lines.append(f"Required authority · {authority}")
        if owner_recovery(command):
            lines.append("The server owner retains recovery access.")
        paths = ancestry(command)
        for item in paths:
            if item is command or item.qualified_name in saved:
                rule = saved.get(item.qualified_name, Rule())
                stamp = f" · updated {rule.updated_at}" if rule.updated_at else ""
                lines.append(f"`{item.qualified_name}` · {rule_text(rule)}{stamp}")
    lines.append(
        "Server default · " + rule_text(saved.get("", Rule(policy="native", admin_bypass=False)))
    )
    return "\n".join(lines)


def context(interaction):
    # Component callbacks have no command Context but use the same actors and guild as slash commands.
    return interaction.guild, interaction.user, interaction.channel


async def suggest(interaction, current):
    if not interaction.guild or not interaction.user.guild_permissions.administrator:
        return []
    query = " ".join(current.lstrip("/").casefold().split())
    names = sorted(
        cmd.qualified_name for cmd in interaction.client.walk_commands() if not cmd.hidden
    )
    matches = [name for name in names if query in name]
    matches.sort(key=lambda name: not name.startswith(query))
    return [app_commands.Choice(name=name, value=name) for name in matches[:25]]


async def menu_error(interaction, error):
    if isinstance(error, (commands.CheckFailure, commands.UserInputError)):
        message = str(error)
    else:
        raise error
    send = (
        interaction.followup.send
        if interaction.response.is_done()
        else interaction.response.send_message
    )
    await send(message, ephemeral=True)


class RolePicker(discord.ui.RoleSelect):
    def __init__(self, action):
        super().__init__(placeholder=f"Choose roles to {action}", min_values=1, max_values=25)
        self.action = action

    async def callback(self, interaction):
        view = self.view
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await view.cog.apply(context(interaction), view.command, self.action, self.values)
        except (commands.CheckFailure, commands.UserInputError) as error:
            return await menu_error(interaction, error)
        await interaction.followup.send(
            f"Updated role settings for `{view.command.qualified_name}`. Use View to refresh the editor.",
            ephemeral=True,
        )
        view.stop()


class RolePickerView(Owned):
    def __init__(self, cog, actor_id, command, action):
        super().__init__(actor_id, timeout=180)
        self.cog, self.command = cog, command
        self.add_item(RolePicker(action))


class CommandPicker(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="Choose a command", row=0)

    async def callback(self, interaction):
        view = self.view
        async with view.lock:
            view.command = view.cog.manager.resolve(self.values[0])
            await interaction.response.defer()
            await view.refresh(interaction)


class Search(discord.ui.Modal, title="Find a command"):
    query = discord.ui.TextInput(
        label="Full or partial command name", required=False, max_length=100
    )

    def __init__(self, editor):
        super().__init__(timeout=180)
        self.editor = editor

    async def on_error(self, interaction, error):
        await menu_error(interaction, error)

    async def on_submit(self, interaction):
        if not await self.editor.interaction_check(interaction):
            return
        async with self.editor.lock:
            self.editor.query = self.query.value.lstrip("/").casefold().strip()
            self.editor.index = 0
            await interaction.response.defer()
            await self.editor.refresh(interaction)


class CommandEditor(Owned):
    def __init__(self, cog, actor_id):
        super().__init__(actor_id, timeout=180)
        self.cog = cog
        self.lock = asyncio.Lock()
        self.command = None
        self.query, self.index = "", 0
        self.picker = CommandPicker()
        self.add_item(self.picker)
        self.update_options()

    async def interaction_check(self, interaction):
        if not await super().interaction_check(interaction):
            return False
        try:
            await self.cog.manager.check(*context(interaction), self.cog.commandrole)
        except commands.CheckFailure as error:
            await menu_error(interaction, error)
            return False
        return True

    def update_options(self):
        names = sorted(c.qualified_name for c in self.cog.bot.walk_commands() if not c.hidden)
        matches = [name for name in names if self.query in name]
        start = self.index * 25
        self.picker.options = [
            discord.SelectOption(
                label=name,
                value=name,
                default=(self.command is not None and name == self.command.qualified_name),
            )
            for name in matches[start : start + 25]
        ] or [discord.SelectOption(label="No matching commands", value="-")]
        self.picker.disabled = not matches
        self.previous.disabled = self.index == 0
        self.next_page.disabled = start + 25 >= len(matches)
        for button in (
            self.set_roles,
            self.add_roles,
            self.remove_roles,
            self.reset,
            self.enable,
            self.disable,
        ):
            button.disabled = self.command is None

    async def refresh(self, interaction):
        await self.cog.manager.check(*context(interaction), self.cog.role_view)
        self.update_options()
        saved = await self.cog.manager.rules(interaction.guild_id)
        text = describe(self.command, saved)
        if self.command is None:
            text = "Select or search for a command.\n\n" + text
        await interaction.edit_original_response(embed=card("Command permissions", text), view=self)

    @discord.ui.button(label="Previous", row=1)
    async def previous(self, interaction, button):
        async with self.lock:
            self.index = max(0, self.index - 1)
            await interaction.response.defer()
            await self.refresh(interaction)

    @discord.ui.button(label="Next", row=1)
    async def next_page(self, interaction, button):
        async with self.lock:
            self.index += 1
            await interaction.response.defer()
            await self.refresh(interaction)

    @discord.ui.button(label="Search", row=1)
    async def search(self, interaction, button):
        await interaction.response.send_modal(Search(self))

    @discord.ui.button(label="View", row=1)
    async def view_rule(self, interaction, button):
        async with self.lock:
            await interaction.response.defer()
            await self.refresh(interaction)

    async def choose_roles(self, interaction, action):
        command = self.command
        if command is None:
            return await interaction.response.send_message(
                "Select a command first.", ephemeral=True
            )
        await interaction.response.send_message(
            f"Select roles to {action} for `{command.qualified_name}`.",
            view=RolePickerView(self.cog, interaction.user.id, command, action),
            ephemeral=True,
        )

    @discord.ui.button(label="Set roles", row=2)
    async def set_roles(self, interaction, button):
        await self.choose_roles(interaction, "set")

    @discord.ui.button(label="Add roles", row=2)
    async def add_roles(self, interaction, button):
        await self.choose_roles(interaction, "add")

    @discord.ui.button(label="Remove roles", row=2)
    async def remove_roles(self, interaction, button):
        await self.choose_roles(interaction, "remove")

    async def edit_rule(self, interaction, action):
        async with self.lock:
            if self.command is None:
                return await interaction.response.send_message(
                    "Select a command first.", ephemeral=True
                )
            await interaction.response.defer()
            await self.cog.apply(context(interaction), self.command, action)
            await self.refresh(interaction)

    @discord.ui.button(label="Reset", row=3)
    async def reset(self, interaction, button):
        await self.edit_rule(interaction, "reset")

    @discord.ui.button(label="Enable", row=3)
    async def enable(self, interaction, button):
        await self.edit_rule(interaction, "enable")

    @discord.ui.button(label="Disable", row=3)
    async def disable(self, interaction, button):
        await self.edit_rule(interaction, "disable")

    async def on_error(self, interaction, error, item):
        if isinstance(error, (commands.CheckFailure, commands.UserInputError)):
            await menu_error(interaction, error)
        else:
            await super().on_error(interaction, error, item)


class CommandPermissions(commands.Cog, name="Command Permissions"):
    def __init__(self, bot):
        self.bot = bot
        self.manager = bot.permissions

    async def apply(self, actor_context, command, action, roles=(), **settings):
        await self.manager.check(*actor_context, self.bot.get_command(f"commandrole {action}"))
        await self.manager.change(*actor_context, command, action, roles, **settings)

    async def change(self, ctx, command, action, roles=(), **settings):
        target = self.manager.resolve(command)
        await self.apply((ctx.guild, ctx.author, ctx.channel), target, action, roles, **settings)
        await reply(ctx, f"Updated permissions for `{target.qualified_name}`.")

    async def show(self, ctx, command):
        saved = await self.manager.rules(ctx.guild.id)
        await reply(ctx, embed=card("Command permissions", describe(command, saved)))

    @gated("administrator")
    @commands.hybrid_group(
        invoke_without_command=True, fallback="menu", extras={"category": "Configuration"}
    )
    @app_commands.autocomplete(command=suggest)
    async def commandrole(
        self, ctx, command: str = "", role: discord.Role = None, restricted: bool = True
    ):
        """Open the command permission editor or use the legacy single-role syntax."""
        if command:
            if role is None:
                await self.manager.check(ctx.guild, ctx.author, ctx.channel, self.role_view)
                return await self.show(ctx, self.manager.resolve(command))
            return await self.change(ctx, command, "add" if restricted else "remove", [role])
        view = CommandEditor(self, ctx.author.id)
        await reply(
            ctx, embed=card("Command permissions", "Select or search for a command."), view=view
        )

    @commandrole.command(name="view")
    @app_commands.autocomplete(command=suggest)
    async def role_view(self, ctx, *, command: str):
        """View built-in permissions, inherited rules, and server defaults for a command."""
        await self.show(ctx, self.manager.resolve(command))

    @commandrole.command(name="set")
    @app_commands.autocomplete(command=suggest)
    async def role_set(
        self,
        ctx,
        command: str,
        role: discord.Role = None,
        second: discord.Role = None,
        third: discord.Role = None,
        policy: Policy = "roles",
        admin_bypass: bool = None,
    ):
        """Replace a command’s policy and allowed roles. Use the menu to select more roles."""
        await self.change(
            ctx,
            command,
            "set",
            [r for r in (role, second, third) if r],
            policy=policy,
            bypass=admin_bypass,
        )

    @commandrole.command(name="add")
    @app_commands.autocomplete(command=suggest)
    async def role_add(
        self,
        ctx,
        command: str,
        role: discord.Role,
        second: discord.Role = None,
        third: discord.Role = None,
    ):
        """Add one or more allowed roles and require a listed role."""
        await self.change(ctx, command, "add", [r for r in (role, second, third) if r])

    @commandrole.command(name="remove")
    @app_commands.autocomplete(command=suggest)
    async def role_remove(
        self,
        ctx,
        command: str,
        role: discord.Role,
        second: discord.Role = None,
        third: discord.Role = None,
    ):
        """Remove allowed roles. An empty role rule still restricts access."""
        await self.change(ctx, command, "remove", [r for r in (role, second, third) if r])

    @commandrole.command(name="reset")
    @app_commands.autocomplete(command=suggest)
    async def role_reset(self, ctx, *, command: str):
        """Clear the command override and use inherited permissions."""
        await self.change(ctx, command, "reset")

    @commandrole.command(name="list")
    async def role_list(self, ctx, configured_only: bool = True):
        """Browse saved overrides or list every command."""
        saved = await self.manager.rules(ctx.guild.id)
        entries = [
            "Server default · "
            + rule_text(saved.get("", Rule(policy="native", admin_bypass=False)))
        ]
        for cmd in sorted(self.bot.walk_commands(), key=lambda item: item.qualified_name):
            name = cmd.qualified_name
            if configured_only and name not in saved:
                continue
            entries.append(f"`{name}` · {rule_text(saved.get(name, Rule()))}")
        await listing(ctx, "Command permissions", entries)

    @commandrole.command(name="disable")
    @app_commands.autocomplete(command=suggest)
    async def role_disable(self, ctx, *, command: str):
        """Disable the command and its descendants, while retaining its saved roles."""
        await self.change(ctx, command, "disable")

    @commandrole.command(name="enable")
    @app_commands.autocomplete(command=suggest)
    async def role_enable(self, ctx, *, command: str):
        """Remove this command’s disable override. Ancestor restrictions still apply."""
        await self.change(ctx, command, "enable")

    @commandrole.command(name="defaults", extras={"authority": "server owner"})
    async def defaults(
        self,
        ctx,
        policy: Policy = None,
        role: discord.Role = None,
        second: discord.Role = None,
        third: discord.Role = None,
        admin_bypass: bool = None,
        reset: bool = False,
    ):
        """View, set, or reset the guild’s default policy and administrator bypass."""
        if reset:
            if any(value is not None for value in (policy, role, second, third, admin_bypass)):
                raise commands.BadArgument("Use reset by itself to clear server defaults.")
            await self.manager.change(ctx.guild, ctx.author, ctx.channel, None, "reset")
        elif policy is not None or admin_bypass is not None:
            roles = [r for r in (role, second, third) if r]
            await self.manager.change(
                ctx.guild,
                ctx.author,
                ctx.channel,
                None,
                "set",
                roles,
                policy=policy,
                bypass=admin_bypass,
            )
        elif any((role, second, third)):
            raise commands.BadArgument("Choose a default policy when setting roles.")
        await self.show(ctx, None)


async def setup(bot):
    await bot.add_cog(CommandPermissions(bot))
