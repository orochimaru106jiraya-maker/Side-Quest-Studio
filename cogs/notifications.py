import asyncio
import logging
import os
import re
from time import monotonic

import aiohttp
import discord
from discord.ext import commands, tasks

from core.access import gated, require
from core.permissions import delegated
from core.ui import card, confirmed, listing, reply

log = logging.getLogger(__name__)


def configured(provider):
    keys = (
        ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET")
        if provider == "twitch"
        else ("YOUTUBE_API_KEY",)
    )
    return all(os.getenv(k) for k in keys)


class Notifications(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.token = None
        self.expiry = 0

    async def cog_load(self):
        self.http = aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=15))
        self.poll.start()

    async def cog_unload(self):
        self.poll.cancel()
        if task := self.poll.get_task():
            await asyncio.gather(task, return_exceptions=True)
        await self.http.close()

    @gated("manage_guild")
    @commands.hybrid_group(invoke_without_command=True, fallback="config")
    async def setnotif(self, ctx):
        """Show configured stream and upload notifications."""
        await delegated(ctx, self.list_notifications)

    async def save(self, ctx, provider, account, channel, title, color):
        regex = r"[a-zA-Z0-9_]{1,25}" if provider == "twitch" else r"UC[A-Za-z0-9_-]{22}"
        require(re.fullmatch(regex, account), "Enter a Twitch login or a YouTube UC channel ID.")
        if provider == "twitch":
            account = account.lower()
        await ctx.bot.db.put(
            ctx.guild.id,
            "notifications",
            f"{provider}/{account}",
            dict(channel=channel.id, title=title, color=color.value),
        )
        msg = "Subscription saved."
        if not configured(provider):
            msg += f" Configure {provider} API credentials on the host to activate polling."
        await reply(ctx, msg)

    @setnotif.command(name="twitch")
    async def twitch(
        self,
        ctx,
        account: str,
        channel: discord.TextChannel,
        title: str = "Now live",
        color: discord.Color = discord.Color.purple(),
    ):
        """Subscribe to twitch announcements in a channel."""
        await self.save(ctx, "twitch", account, channel, title, color)

    @setnotif.command(name="youtube")
    async def youtube(
        self,
        ctx,
        account: str,
        channel: discord.TextChannel,
        title: str = "New upload",
        color: discord.Color = discord.Color.purple(),
    ):
        """Subscribe to youtube announcements in a channel."""
        await self.save(ctx, "youtube", account, channel, title, color)

    @setnotif.command(name="list")
    async def list_notifications(self, ctx):
        """List notification subscriptions and destinations."""
        await listing(
            ctx,
            "Notifications",
            [
                f"{k} → <#{v['channel']}>"
                for k, v in (await ctx.bot.db.entries(ctx.guild.id, "notifications")).items()
            ],
        )

    @setnotif.command(name="reset")
    async def reset(self, ctx):
        """Remove the server's notification subscriptions."""
        await confirmed(ctx, "Remove all subscriptions?")
        for section in ("notifications", "notif_seen"):
            await ctx.bot.db.clear(ctx.guild.id, section)
        await reply(ctx, "Subscriptions cleared.")

    async def data(self, method, url, **kwargs):
        async with self.http.request(method, url, allow_redirects=False, **kwargs) as response:
            if response.status != 200:
                raise aiohttp.ClientResponseError(
                    response.request_info,
                    response.history,
                    status=response.status,
                )
            return await response.json()

    async def twitch_stream(self, account):
        client = os.environ["TWITCH_CLIENT_ID"]
        for attempt in range(2):
            if monotonic() >= self.expiry:
                token = await self.data(
                    "POST",
                    "https://id.twitch.tv/oauth2/token",
                    data={
                        "client_id": client,
                        "client_secret": os.environ["TWITCH_CLIENT_SECRET"],
                        "grant_type": "client_credentials",
                    },
                )
                self.token = token["access_token"]
                self.expiry = monotonic() + max(0, token["expires_in"] - 60)
            try:
                payload = await self.data(
                    "GET",
                    "https://api.twitch.tv/helix/streams",
                    params={"user_login": account},
                    headers={"Client-ID": client, "Authorization": "Bearer " + self.token},
                )
            except aiohttp.ClientResponseError as exc:
                if exc.status != 401 or attempt:
                    raise
                self.expiry = 0
            else:
                if payload["data"]:
                    stream = payload["data"][0]
                    return [(stream["id"], stream["title"], "https://www.twitch.tv/" + account)]
                return []

    async def recent(self, provider, account):
        if provider == "twitch":
            return await self.twitch_stream(account)
        payload = await self.data(
            "GET",
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet", "playlistId": "UU" + account[2:], "maxResults": 10},
            headers={"X-Goog-Api-Key": os.environ["YOUTUBE_API_KEY"]},
        )
        items = {}
        for entry in payload["items"]:
            info = entry["snippet"]
            if vid := info.get("resourceId", {}).get("videoId"):
                items.setdefault(
                    vid, (vid, info["title"], "https://www.youtube.com/watch?v=" + vid)
                )
        return list(items.values())

    async def deliver(self, guild_id, key, cfg, channel, provider, recent):
        db = self.bot.db
        if not recent or await db.get(guild_id, "notifications", key) != cfg:
            return
        previous = await db.get(guild_id, "notif_seen", key)
        if provider == "youtube" and not previous:
            # Establish a baseline for a new subscription without announcing older videos.
            await db.put(guild_id, "notif_seen", key, recent[0][0])
            return
        pending = []
        for item in recent:
            if item[0] == previous:
                break
            pending.append(item)
        for item_id, title, url in reversed(pending):
            if await db.get(guild_id, "notifications", key) != cfg:
                return
            embed = card(cfg["title"], title)
            embed.url = url
            embed.color = discord.Color(cfg["color"])
            await channel.send(embed=embed)
            await db.put(guild_id, "notif_seen", key, item_id)

    @tasks.loop(minutes=5)
    async def poll(self):
        recent_by_account = {}
        for g in self.bot.guilds:
            if g.unavailable:
                continue
            for key, cfg in (await self.bot.db.jobs(g.id, "notifications")).items():
                provider = "unknown"
                try:
                    name, account = key.split("/")
                    if name not in ("youtube", "twitch") or not account:
                        raise ValueError("Unknown subscription")
                    provider = name
                    if not configured(provider) or not (ch := g.get_channel(cfg["channel"])):
                        continue
                    if key not in recent_by_account:
                        recent_by_account[key] = await self.recent(provider, account)
                    await self.deliver(g.id, key, cfg, ch, provider, recent_by_account[key])
                except (
                    aiohttp.ClientError,
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    AttributeError,
                    discord.DiscordException,
                ) as exc:
                    log.warning(
                        "Notification polling failed for %s in %s (%s)",
                        provider,
                        g.id,
                        type(exc).__name__,
                    )

    @poll.before_loop
    async def before_poll(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Notifications(bot))
