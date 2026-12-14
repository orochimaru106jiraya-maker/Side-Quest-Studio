import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from discord.ext import commands

from cogs.assignment import RolePanel
from cogs.notifications import Notifications
from core.access import self_role_ok


class Integrations(unittest.IsolatedAsyncioTestCase):
    async def test_privileged_self_role_blocked(self):
        role = MagicMock(permissions=discord.Permissions(manage_roles=True))
        with self.assertRaises(commands.CheckFailure):
            self_role_ok(role)
        view = RolePanel(None, {"items": [{"id": 5, "name": "Art"}], "layout": "buttons"})
        self.assertTrue(view.is_persistent())

    async def test_youtube_response(self):
        cog = Notifications(None)
        cog.data = AsyncMock(
            return_value={
                "items": [{"snippet": {"title": "New", "resourceId": {"videoId": "abc"}}}]
            }
        )
        with patch.dict("os.environ", {"YOUTUBE_API_KEY": "test"}):
            self.assertEqual(
                await cog.recent("youtube", "UC123"),
                [("abc", "New", "https://www.youtube.com/watch?v=abc")],
            )
