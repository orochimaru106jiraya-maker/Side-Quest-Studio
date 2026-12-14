"""Discord application command acknowledgements and errors."""

import logging

import discord
from discord import app_commands

log = logging.getLogger("cosmic")


class CommandTree(app_commands.CommandTree):
    def _from_interaction(self, interaction):
        # Use the same task lifecycle as gateway listeners so a callback can finish
        # its database writes during shutdown.
        self.client._schedule_event(self._invoke, "application_command", interaction)

    async def _invoke(self, interaction):
        try:
            await self._call(interaction)
        except app_commands.AppCommandError as exc:
            await self._dispatch_error(interaction, exc)

    async def interaction_check(self, interaction):
        # Acknowledge before Discord.py resolves the command, runs checks or converts arguments.
        # Autocomplete requires its own response and cannot be deferred.
        if (
            interaction.type == discord.InteractionType.application_command
            and not interaction.response.is_done()
        ):
            try:
                await interaction.response.defer(ephemeral=True)
            except discord.InteractionResponded:
                pass
            except discord.HTTPException as exc:
                log.warning(
                    "Could not acknowledge interaction %s (Discord %s)", interaction.id, exc.code
                )
                return False
        return True

    async def on_error(self, interaction, error):
        if isinstance(error, (app_commands.CommandNotFound, app_commands.CommandSignatureMismatch)):
            message = (
                "This slash command is out of date. Reselect it from Discord’s command picker."
            )
            log.warning(
                "Stale slash route for interaction %s (%s)", interaction.id, type(error).__name__
            )
        elif isinstance(error, app_commands.CheckFailure):
            message = "You do not have permission to run this command."
        else:
            message = "The slash command failed. Check the bot log for details."
            log.error(
                "Slash command failed for interaction %s (%s)", interaction.id, type(error).__name__
            )

        if interaction.is_expired():
            return
        try:
            if interaction.type == discord.InteractionType.autocomplete:
                if not interaction.response.is_done():
                    await interaction.response.autocomplete([])
            elif interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException as exc:
            log.warning(
                "Could not deliver interaction error %s (Discord %s)", interaction.id, exc.code
            )
