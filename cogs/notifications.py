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
                raise ValueError(f"Provider returned HTTP {response.status}")
            return await response.json()

    async def latest(self, provider, account):
        if provider == "twitch":
            client = os.environ["TWITCH_CLIENT_ID"]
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
            payload = await self.data(
                "GET",
                "https://api.twitch.tv/helix/streams",
                params={"user_login": account},
                headers={"Client-ID": client, "Authorization": "Bearer " + self.token},
            )
            if payload["data"]:
                stream = payload["data"][0]
                return stream["id"], stream["title"], "https://www.twitch.tv/" + account
        else:
            payload = await self.data(
                "GET",
                "https://www.googleapis.com/youtube/v3/playlistItems",
                params={"part": "snippet", "playlistId": "UU" + account[2:], "maxResults": 1},
                headers={"X-Goog-Api-Key": os.environ["YOUTUBE_API_KEY"]},
            )
            if payload["items"]:
                info = payload["items"][0]["snippet"]
                vid = info["resourceId"]["videoId"]
                return vid, info["title"], "https://www.youtube.com/watch?v=" + vid

    @tasks.loop(minutes=5)
    async def poll(self):
        for g in self.bot.guilds:
            for key, cfg in (await self.bot.db.entries(g.id, "notifications")).items():
                provider, account = key.split("/")
                if not configured(provider) or not (ch := g.get_channel(cfg["channel"])):
                    continue
                try:
                    item = await self.latest(provider, account)
                    if not item:
                        continue
                    previous = await self.bot.db.get(g.id, "notif_seen", key)
                    if previous == item[0]:
                        continue
                    if previous or provider == "twitch":
                        embed = card(cfg["title"], item[1])
                        embed.url = item[2]
                        embed.color = discord.Color(cfg["color"])
                        await ch.send(embed=embed)
                    await self.bot.db.put(g.id, "notif_seen", key, item[0])
                except (
                    aiohttp.ClientError,
                    TimeoutError,
                    ValueError,
                    KeyError,
                    discord.HTTPException,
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
