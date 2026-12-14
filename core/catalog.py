"""Print the command reference for the currently loadable project."""

import asyncio
import tempfile
from pathlib import Path

from cogs.help import category
from core.permissions import native_permissions, owner_recovery
from main import Cosmic


def cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


async def main():
    with tempfile.TemporaryDirectory() as tmp:
        async with Cosmic(Path(tmp) / "catalog.db") as bot:
            await bot.load_project()
            print("# Command reference\n")
            print(
                "Generated from registered hybrid commands. Run `python -m core.catalog` after changing the registry. "
                "The prefix shown here is the default. Angle brackets mark required arguments, square brackets mark optional arguments. "
                "Quote prefix arguments containing spaces. Use Discord’s slash options for typed inputs.\n"
            )
            print(
                "Utility and info subcommands also accept short prefix forms, including `!calc`, `!avatar` and `!ping`. "
                "Command-specific staff role restrictions, channel access, role hierarchy, emergency state and ticket ownership can further limit access. "
                "Use `/help` in your server for filtered results.\n"
            )
            print(
                "Discord’s standard bot API does not expose members’ invoices or private billing history. "
                "`list invoice` is unsupported. Badge lists use only public flags reported by Discord. "
                "`list createpos` ranks current cached members by account creation time, oldest first, breaking ties by ID.\n"
            )
            cmds = sorted(bot.walk_commands(), key=lambda c: (category(c), c.qualified_name))
            previous = None
            for cmd in cmds:
                name = category(cmd)
                if name != previous:
                    print(f"\n## {name}\n")
                    print("| Prefix usage | Slash path | Classification | Access | Function |")
                    print("| --- | --- | --- | --- | --- |")
                    previous = name
                slash = "/" + cmd.qualified_name
                if fallback := getattr(cmd, "fallback", None):
                    slash += " " + fallback
                perms = list(native_permissions(cmd))
                scope = cmd.extras.get("authority")
                if scope:
                    perms.append(scope)
                ticket_staff = (
                    cmd.parent
                    and cmd.root_parent.name == "ticket"
                    and cmd.name not in {"categories", "setup", "panel", "stats"}
                )
                if ticket_staff:
                    perms.append(
                        "opener or ticket staff" if cmd.name == "close" else "ticket staff"
                    )
                if owner_recovery(cmd):
                    classification = "Owner recovery"
                elif scope:
                    classification = "Authority protected"
                elif ticket_staff:
                    classification = "Ticket access"
                elif perms:
                    classification = "Native permission"
                else:
                    classification = "Guild member"
                desc = cmd.short_doc or cmd.description
                if cmd.aliases:
                    desc += " Prefix aliases: " + ", ".join(cmd.aliases) + "."
                print(
                    "| "
                    + " | ".join(
                        cell(x)
                        for x in (
                            f"`!{cmd.qualified_name} {cmd.signature}`".replace(" `", "`"),
                            f"`{slash}`",
                            classification,
                            ", ".join(dict.fromkeys(perms)) or "Member",
                            desc,
                        )
                    )
                    + " |"
                )


if __name__ == "__main__":
    asyncio.run(main())
