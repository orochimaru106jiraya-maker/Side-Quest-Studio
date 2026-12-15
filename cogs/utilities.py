import asyncio
import hashlib
import logging
from datetime import timedelta
from time import monotonic

import discord
from discord.ext import commands, tasks

from core.access import gated, require
from core.math import calculate
from core.permissions import delegated
from core.ui import card, listing, reply


class Utility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_load(self):
        self.timers.start()

    async def cog_unload(self):
        self.timers.cancel()
        if task := self.timers.get_task():
            await asyncio.gather(task, return_exceptions=True)

    @tasks.loop(seconds=10)
    async def timers(self):
        for g in self.bot.guilds:
            if g.unavailable:
                continue
            for key, job in (await self.bot.db.jobs(g.id, "timers")).items():
                try:
                    if job["due"] > discord.utils.utcnow().timestamp():
                        continue
                    ch = g.get_channel_or_thread(job["channel"]) or await g.fetch_channel(
                        job["channel"]
                    )
                    await ch.send(
                        f"<@{job['user']}> · Reminder: {job['text']}",
                        allowed_mentions=discord.AllowedMentions(
                            users=[discord.Object(id=job["user"])],
                            everyone=False,
                            roles=False,
                        ),
                    )
                except discord.NotFound:
                    pass
                except (
                    discord.DiscordException,
                    OSError,
                    KeyError,
                    TypeError,
                    ValueError,
                    AttributeError,
                ) as exc:
                    logging.getLogger(__name__).warning(
                        "event=timer_deferred guild=%s error=%s", g.id, type(exc).__name__
                    )
                    continue
                await self.bot.db.drop(g.id, "timers", key)

    @timers.before_loop
    async def before_timers(self):
        await self.bot.wait_until_ready()

    @commands.hybrid_group(invoke_without_command=True, fallback="summary")
    async def utility(self, ctx):
        """Browse everyday server utilities."""
        await listing(
            ctx,
            "Utility",
            [c.qualified_name for c in self.utility.commands if await self.available(ctx, c)],
        )

    async def available(self, ctx, cmd):
        try:
            return await commands.Command.can_run(cmd, ctx)
        except commands.CheckFailure:
            return False

    @utility.command(aliases=["calculator"])
    async def calc(self, ctx, *, expression: str):
        """Calculate a bounded arithmetic expression."""
        await reply(ctx, str(calculate(expression)))

    @utility.command(name="hash")
    async def digest(self, ctx, *, text: str):
        """Calculate the SHA-256 digest of text."""
        await reply(ctx, hashlib.sha256(text.encode()).hexdigest())

    @utility.command()
    async def afk(self, ctx, *, reason: commands.Range[str, 1, 200] = "Away"):
        """Set an AFK message until you next speak."""
        await ctx.bot.db.put(ctx.guild.id, "afk", ctx.author.id, reason)
        await reply(ctx, "AFK status saved.")

    @commands.Cog.listener()
    async def on_message(self, m):
        if not m.guild or m.author.bot:
            return
        prefix = await self.bot.get_prefix(m)
        if m.content.startswith(prefix) and m.content[len(prefix) :].split(" ", 1)[0] in {
            "afk",
            "utility",
        }:
            return
        db = self.bot.db
        if await db.drop(m.guild.id, "afk", m.author.id):
            await m.channel.send(f"Welcome back, {m.author.display_name}. AFK cleared.")
        notices = []
        for member in m.mentions[:5]:
            reason = await db.get(m.guild.id, "afk", member.id)
            if reason:
                notices.append(f"{member.display_name} is AFK: {reason}")
        if notices:
            await m.channel.send("\n".join(notices))

    @utility.command()
    async def timer(
        self, ctx, minutes: commands.Range[int, 1, 10080], *, text: commands.Range[str, 1, 500]
    ):
        """Save a channel reminder due in up to seven days."""
        await ctx.bot.db.put(
            ctx.guild.id,
            "timers",
            ctx.interaction.id if ctx.interaction else ctx.message.id,
            {
                "due": discord.utils.utcnow().timestamp() + minutes * 60,
                "user": ctx.author.id,
                "channel": ctx.channel.id,
                "text": text,
            },
        )
        await reply(ctx, "Reminder scheduled.")

    @utility.command()
    async def poll(self, ctx, question: str, options: str):
        """Create a 24-hour native poll using 2–10 answers separated by |."""
        choices = [s.strip() for s in options.split("|")]
        require(
            2 <= len(choices) <= 10
            and all(0 < len(s) <= 55 for s in choices)
            and 1 <= len(question.strip()) <= 300,
            "Use 2–10 short choices and a short question.",
        )
        poll = discord.Poll(question=question, duration=timedelta(hours=24))
        for choice in choices:
            poll.add_answer(text=choice)
        await ctx.channel.send(poll=poll)
        await reply(ctx, "Poll opened.")

    @utility.command()
    async def report(self, ctx, member: discord.Member, *, reason: commands.Range[str, 1, 800]):
        """Send a member report to the configured staff reporting channel."""
        dest = ctx.guild.get_channel(await ctx.bot.db.get(ctx.guild.id, "logs", "reports"))
        require(dest is not None, "Staff must configure a reports logging channel first.")
        await dest.send(
            embed=card(
                "Member report", f"From {ctx.author.mention} about {member.mention}\n{reason}"
            )
        )
        await reply(ctx, "Report delivered to staff.")

    @utility.command()
    async def rickroll(self, ctx):
        """Share the official Never Gonna Give You Up music video."""
        await reply(
            ctx,
            "Rick Astley · Never Gonna Give You Up\nhttps://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )

    @gated("manage_messages")
    @utility.command()
    async def embed(self, ctx, title: str, *, description: str):
        """Post a branded embed in this channel."""
        await ctx.channel.send(embed=card(title, description))
        await reply(ctx, "Embed posted.")

    @gated("send_tts_messages")
    @utility.command()
    async def tts(self, ctx, *, text: commands.Range[str, 1, 300]):
        """Send a short Discord text-to-speech message."""
        require(
            ctx.channel.permissions_for(ctx.author).send_tts_messages,
            "TTS is restricted in this channel.",
        )
        await ctx.channel.send(text, tts=True)
        await reply(ctx, "TTS message sent.")

    @utility.command()
    async def invite(self, ctx):
        """Get the bot installation URL with basic messaging permissions."""
        url = discord.utils.oauth_url(
            ctx.bot.user.id,
            permissions=discord.Permissions(
                view_channel=True, send_messages=True, embed_links=True, read_message_history=True
            ),
        )
        await reply(ctx, url)

    @utility.command()
    async def enlarge(self, ctx, emoji: discord.PartialEmoji):
        """Show the full Discord CDN image for a custom emoji."""
        require(emoji.id is not None, "Choose a custom emoji.")
        await reply(ctx, str(emoji.url))

    @gated("manage_expressions")
    @utility.command()
    async def steal(self, ctx, emoji: discord.PartialEmoji, name: commands.Range[str, 2, 32]):
        """Copy a custom Discord emoji you have permission to reuse."""
        require(emoji.id is not None, "Choose a custom Discord emoji.")
        created = await ctx.guild.create_custom_emoji(
            name=name, image=await emoji.read(), reason=f"Requested by {ctx.author.id}"
        )
        await reply(ctx, f"Added {created}.")

    @commands.hybrid_group(invoke_without_command=True, fallback="summary")
    async def info(self, ctx):
        """Inspect server and member information."""
        await delegated(ctx, self.serverinfo)

    @info.command(aliases=["users"])
    async def membercount(self, ctx):
        """Display the server member count."""
        await reply(
            ctx,
            f"{ctx.guild.member_count} members · {sum(m.bot for m in ctx.guild.members)} cached bots",
        )

    @info.command()
    async def avatar(self, ctx, member: discord.Member = None):
        """View a member's visible avatar."""
        await reply(ctx, str((member or ctx.author).display_avatar.url))

    @commands.hybrid_group(invoke_without_command=True, fallback="show")
    async def banner(self, ctx, member: discord.Member = None):
        """Fetch the profile banner from Discord."""
        user = await ctx.bot.fetch_user((member or ctx.author).id)
        await reply(ctx, str(user.banner.url) if user.banner else "No profile banner available.")

    @banner.command(name="user")
    async def user_banner(self, ctx, member: discord.Member):
        """Fetch a user's Discord profile banner."""
        await delegated(ctx, self.banner, member)

    @info.command()
    async def servericon(self, ctx):
        """View the server icon."""
        asset = ctx.guild.icon
        await reply(ctx, str(asset.url) if asset else "No asset configured.")

    @info.command()
    async def serverbanner(self, ctx):
        """View the server banner."""
        asset = ctx.guild.banner
        await reply(ctx, str(asset.url) if asset else "No asset configured.")

    @info.command()
    async def botinfo(self, ctx):
        """Display bot identity and the installed discord.py version."""
        await reply(
            ctx,
            embed=card("Cosmic ki baddie", f"{ctx.bot.user} · discord.py {discord.__version__}"),
        )

    @info.command()
    async def stats(self, ctx):
        """Show connected guild and registered command counts."""
        await reply(
            ctx, f"{len(ctx.bot.guilds)} guilds · {len(list(ctx.bot.walk_commands()))} commands"
        )

    @info.command()
    async def serverinfo(self, ctx):
        """Show server ID, age, member count and features."""
        g = ctx.guild
        await reply(
            ctx,
            embed=card(
                g.name,
                f"ID {g.id} · {g.member_count} members · created {discord.utils.format_dt(g.created_at)}\n{', '.join(g.features)}",
            ),
        )

    @info.command()
    async def userinfo(self, ctx, member: discord.Member = None):
        """Show public user and server membership information."""
        m = member or ctx.author
        await reply(
            ctx,
            embed=card(
                m.display_name,
                f"ID {m.id} · top role {m.top_role.mention}\nCreated {discord.utils.format_dt(m.created_at)}\nPublic flags: {', '.join(p for p, v in m.public_flags if v) or 'none reported'}",
            ),
        )

    @info.command()
    async def roleinfo(self, ctx, role: discord.Role):
        """Show position, color and membership count for a role."""
        await reply(
            ctx,
            f"{role.mention} · position {role.position} · {role.color} · {len(role.members)} members",
        )

    @info.command()
    async def boostcount(self, ctx):
        """Display server boost count and tier."""
        await reply(
            ctx,
            f"{ctx.guild.premium_subscription_count or 0} boosts · Tier {ctx.guild.premium_tier}",
        )

    @info.command(name="joined-at")
    async def joined_at(self, ctx, member: discord.Member = None):
        """Show the available server join date."""
        at = (member or ctx.author).joined_at
        await reply(ctx, discord.utils.format_dt(at) if at else "Join date unavailable.")

    @info.command()
    async def ping(self, ctx):
        """Show gateway heartbeat latency."""
        await reply(ctx, f"{ctx.bot.latency * 1000:.0f} ms")

    @info.command()
    async def uptime(self, ctx):
        """Show time since this bot process started."""
        await reply(ctx, str(timedelta(seconds=int(monotonic() - ctx.bot.started))))

    @info.command()
    async def github(self, ctx):
        """Show the Side Quest Studio project repository."""
        await reply(ctx, "https://github.com/orochimaru106jiraya-maker/Side-Quest-Studio")

    @info.command()
    async def vcinfo(self, ctx, channel: discord.VoiceChannel):
        """Show voice channel bitrate, capacity and occupancy."""
        await reply(
            ctx,
            f"{channel.mention} · {channel.bitrate // 1000} kbps · {len(channel.members)} connected · limit {channel.user_limit or 'none'}",
        )

    @info.command()
    async def channelinfo(self, ctx, channel: discord.TextChannel = None):
        """Show channel identity and creation time."""
        ch = channel or ctx.channel
        await reply(ctx, f"{ch.mention} · {ch.id} · {discord.utils.format_dt(ch.created_at)}")

    @info.command()
    async def permissions(self, ctx, member: discord.Member = None):
        """Display a member's effective permissions in this channel."""
        m = member or ctx.author
        effective = ctx.channel.permissions_for(m)
        guild_permissions = m.guild_permissions
        await listing(
            ctx,
            f"Permissions · {m}",
            [
                f"Effective in {ctx.channel.mention}",
                *(
                    f"{p.replace('_', ' ').title()}{' · channel grant' if not getattr(guild_permissions, p) else ''}"
                    for p, enabled in effective
                    if enabled
                ),
            ],
        )

    @commands.hybrid_group(name="list", invoke_without_command=True, fallback="summary")
    async def lists(self, ctx):
        """Show available server directories."""
        await listing(
            ctx,
            "Directories",
            sorted([c.name for c in self.lists.commands if await self.available(ctx, c)]),
        )

    @lists.command(name="admins")
    async def list_admins(self, ctx):
        """List cached members matching admins using exposed Discord data."""
        await listing(
            ctx,
            "admins",
            (m.mention for m in ctx.guild.members if m.guild_permissions.administrator),
        )

    @lists.command(name="boosters")
    async def list_boosters(self, ctx):
        """List cached members matching boosters using exposed Discord data."""
        await listing(ctx, "boosters", (m.mention for m in ctx.guild.members if m.premium_since))

    @lists.command(name="bots")
    async def list_bots(self, ctx):
        """List cached members matching bots using exposed Discord data."""
        await listing(ctx, "bots", (m.mention for m in ctx.guild.members if m.bot))

    @lists.command(name="muted")
    async def list_muted(self, ctx):
        """List cached members matching muted using exposed Discord data."""
        await listing(ctx, "muted", (m.mention for m in ctx.guild.members if m.is_timed_out()))

    @lists.command(name="moderators", aliases=["mods"])
    async def list_moderators(self, ctx):
        """List cached members matching moderators using exposed Discord data."""
        await listing(
            ctx,
            "moderators",
            (
                m.mention
                for m in ctx.guild.members
                if m.guild_permissions.moderate_members or m.guild_permissions.manage_messages
            ),
        )

    @lists.command(name="early")
    async def list_early(self, ctx):
        """List cached members matching early using exposed Discord data."""
        await listing(
            ctx, "early", (m.mention for m in ctx.guild.members if m.public_flags.early_supporter)
        )

    @lists.command(name="activedeveloper")
    async def list_activedeveloper(self, ctx):
        """List cached members matching activedeveloper using exposed Discord data."""
        await listing(
            ctx,
            "activedeveloper",
            (
                m.mention
                for m in ctx.guild.members
                if getattr(m.public_flags, "active_developer", False)
            ),
        )

    @lists.command(name="inrole")
    async def list_inrole(self, ctx, role: discord.Role):
        """List cached members matching inrole using exposed Discord data."""
        await listing(ctx, "inrole", (m.mention for m in ctx.guild.members if role in m.roles))

    @lists.command(name="createdat")
    async def list_createdat(self, ctx):
        """Rank current members by account creation time, oldest first."""
        members = sorted(
            (m for m in ctx.guild.members if m.created_at), key=lambda m: (m.created_at, m.id)
        )
        await listing(
            ctx,
            "createdat",
            [
                f"{i}. {m} · {discord.utils.format_dt(m.created_at, 'd')}"
                for i, m in enumerate(members, 1)
            ],
        )

    @lists.command(name="createpos")
    async def list_createpos(self, ctx):
        """Rank current members by account creation time, oldest first."""
        members = sorted(
            (m for m in ctx.guild.members if m.created_at), key=lambda m: (m.created_at, m.id)
        )
        await listing(
            ctx,
            "createpos",
            [
                f"{i}. {m} · {discord.utils.format_dt(m.created_at, 'd')}"
                for i, m in enumerate(members, 1)
            ],
        )

    @lists.command(name="joinedat")
    async def list_joinedat(self, ctx):
        """Rank current members by server join time."""
        members = sorted(
            (m for m in ctx.guild.members if m.joined_at), key=lambda m: (m.joined_at, m.id)
        )
        await listing(
            ctx,
            "joinedat",
            [
                f"{i}. {m} · {discord.utils.format_dt(m.joined_at, 'd')}"
                for i, m in enumerate(members, 1)
            ],
        )

    @gated("ban_members")
    @lists.command(name="bans")
    async def list_bans(self, ctx):
        """List accounts currently banned in this guild."""
        await listing(
            ctx, "Bans", [f"{e.user} · {e.user.id}" async for e in ctx.guild.bans(limit=None)]
        )

    @lists.command(name="roles")
    async def list_roles(self, ctx):
        """List server roles by hierarchy."""
        await listing(ctx, "Roles", [r.name for r in reversed(ctx.guild.roles)])

    @lists.command(name="emojis")
    async def list_emojis(self, ctx):
        """List custom server emojis."""
        await listing(ctx, "Emojis", [f"{e} {e.name}" for e in ctx.guild.emojis])


async def setup(bot):
    await bot.add_cog(Utility(bot))
