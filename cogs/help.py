from copy import copy
from itertools import product

import discord
from discord.ext import commands

from core.access import gated
from core.permissions import native_permissions
from core.ui import Pages, pages, reply


def category(cmd):
    explicit = cmd.extras.get("category") or (cmd.root_parent or cmd).extras.get("category")
    if explicit:
        return explicit
    cog = cmd.cog.qualified_name
    return "Moderation" if cog == "Staff Operations" else cog


def details(cmd, prefix):
    perms = [flag.replace("_", " ").title() for flag in native_permissions(cmd)]
    authority = cmd.extras.get("authority")
    if authority:
        perms.append(authority)
    if (
        cmd.parent
        and cmd.root_parent.name == "ticket"
        and cmd.name not in {"categories", "panel", "setup", "stats"}
    ):
        perms.append("ticket opener or staff" if cmd.name == "close" else "ticket staff")
    usage = f"{prefix}{cmd.qualified_name} {cmd.signature}".strip()
    args = []
    for param in cmd.clean_params.values():
        if param.required:
            args.append(
                {
                    "member": "@member",
                    "role": "@role",
                    "channel": "#general",
                    "reason": "Rule violation",
                    "amount": "10",
                    "minutes": "5",
                }.get(param.name, param.name)
            )
    example = " ".join([prefix + cmd.qualified_name, *args])
    return (
        f"**{usage}** · `{slash_path(cmd)}`\n{cmd.short_doc or cmd.description}\n"
        f"Permission: {', '.join(perms) or 'Member'} · Example: `{example}`"
    )


def slash_path(cmd):
    suffix = getattr(cmd, "fallback", None)
    return "/" + cmd.qualified_name + (" " + suffix if suffix else "")


def matches(cmd, search, prefix):
    term = " ".join(
        search.strip().casefold().removeprefix("/").removeprefix(prefix.casefold()).split()
    )
    candidates = [slash_path(cmd).removeprefix("/"), cmd.short_doc, category(cmd)]
    path = [*reversed(cmd.parents), cmd]
    candidates.extend(" ".join(names) for names in product(*([c.name, *c.aliases] for c in path)))
    if cmd.root_parent and cmd.root_parent.name in ("info", "utility"):
        candidates.extend((cmd.name, *cmd.aliases))
    return any(term in candidate.casefold() for candidate in candidates)


async def visible(ctx):
    preview = copy(ctx)
    if ctx.guild is not None:
        preview._permission_preview = (
            await ctx.bot.db.get(ctx.guild.id, "security", "emergency", False),
            await ctx.bot.permissions.rules(ctx.guild.id),
        )
    result = []
    for cmd in sorted(ctx.bot.walk_commands(), key=lambda c: c.qualified_name):
        if cmd.hidden:
            continue
        try:
            if await commands.Command.can_run(cmd, preview):
                result.append(cmd)
        except commands.CommandError:
            continue
    return result


class HelpMenu(Pages):
    def __init__(self, ctx, sections):
        self.sections = sections
        all_pages = [p for items in sections.values() for p in items]
        super().__init__(ctx.author.id, all_pages)
        select = discord.ui.Select(
            placeholder="Choose a category",
            options=[discord.SelectOption(label=k) for k in sections],
        )

        async def choose(i):
            self.pages = sections[select.values[0]]
            self.index = 0
            await self.turn(i, 0)

        select.callback = choose
        self.add_item(select)


class General(commands.Cog):
    @commands.hybrid_command(aliases=["commands"])
    async def help(self, ctx, *, search: str = ""):
        """Browse categories or search by command name, alias, or description."""
        prefix = await ctx.bot.db.get(ctx.guild.id, "general", "prefix", ctx.bot.default_prefix)
        sections = {}
        for cmd in await visible(ctx):
            if matches(cmd, search, prefix):
                sections.setdefault(category(cmd), []).append(details(cmd, prefix))
        if not sections:
            return await reply(
                ctx,
                "No available commands match. Try a shorter name or run /help without a search.",
            )
        menu = HelpMenu(ctx, {k: pages(k, v) for k, v in sections.items()})
        await reply(ctx, embed=menu.pages[0], view=menu)

    @gated("manage_guild")
    @commands.hybrid_command(extras={"category": "Configuration"})
    async def prefix(self, ctx, prefix: commands.Range[str, 1, 10]):
        """Set the server's prefix (1–10 visible characters)."""
        if not prefix.isprintable() or any(c.isspace() for c in prefix):
            raise ValueError("Use visible characters without spaces.")
        await ctx.bot.db.put(ctx.guild.id, "general", "prefix", prefix)
        await reply(ctx, f"Prefix saved: {prefix}")


async def setup(bot):
    await bot.add_cog(General())
