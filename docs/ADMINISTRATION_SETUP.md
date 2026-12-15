# Administration and moderation setup

Open **/admin setup** or type **.admin setup**. The dot shortcut works even with a custom server prefix. With the configured prefix, `!admin` or `/admin overview` gives a short directory. Prefix setup posts an **Open permission editor** button. Only the requester can use it. The editor, prompts and previews are private and expire.

Administrator permission is required. The bot also checks the existing policies on `admin setup`, `commandrole`, `role setup` and the relevant editing action. If an editor has been restricted, the server owner retains recovery access. Open `/role setup` for the complete command list.

## Set a moderation rule

1. Select **Moderation** and then the individual command, for example **ban**. A category selection alone targets the whole category, including public commands hidden by the staff filter. A group also affects its children.
2. Choose **View** to inspect native requirements, saved roles, inheritance, disabled states, interface and channel restrictions. **Search** matches command names, aliases and descriptions. Searching for `timeout` finds `mute`. Use **Previous** and **Next** to page through matches.
3. Choose **Set roles** to replace the allowed list. Select one or more Discord roles and confirm the scope. **Add roles** extends the list and **Remove roles** subtracts selected roles. A member needs one of the roles in that rule. An empty restricted list remains restricted. Removing the last role never makes the command public.
4. Use **More settings** to allow or block channels and categories or limit access to prefix or slash. Select **View** again after edits. **Disable** and **Enable** control the selected scope. **Reset** removes all overrides there, including channel and interface settings. Inherited restrictions still apply.
5. Select an individual command and **Check member** in the channel being evaluated. Pick a current member. The preview tests prefix and slash rules separately, channel visibility and relevant ticket staff or opener checks. It never invokes the action. Discord command visibility, target hierarchy, bot permissions, room state and confirmations still need checking at execution.

The role list narrows access. For example, a member with an allowed role for ban still needs Ban Members. The bot also needs permission and both actors must rank above the target. Use the read-only preview to check moderation in staging without acting on a member.

## Find the right setting

| Area | What to select or open |
| --- | --- |
| Moderation | Search for ban, kick, mute, unmute, warn, clear or audit. Choose a single action for a narrow rule. |
| Role Management and Server Management | Select role and channel commands. Use `/role config` to inspect actual Discord role permissions. |
| Anti-Nuke, Security and AutoMod | Inspect Anti-Nuke, emergency authority and automatic moderation. Protected scopes require the server owner to change their command policy. |
| Tickets | Configure command access for setup, claim, close, transcript and other actions independently. Select ticket staff and the destination with `/ticket setup`. |
| Voice Management | Control access to setup, publish, panel, edit and transfer. Configure lobby staff and inspect recovery with `/voice setup`. |
| Configuration, Automation, Welcome & Goodbye and Auto Roles | Search for logging, welcome, goodbye, autorole and configuration commands. `/config` opens the settings directory. |
| Community Progression | Configure staff access to XP settings, announcements, exclusions, rewards and resets. See [leveling](LEVELING_SYSTEM.md). |

The menu reads the loaded commands and their real categories. Administrative actions, commands requiring special authority, ticket and voice commands and permission inspection appear in the staff view.

## Reuse roles safely

Under **More settings**, save a reusable role set. Enter a name of up to 32 letters, digits, spaces, underscores or hyphens, starting with a letter or digit. Select up to 25 roles and confirm. The server can store 25 named sets. To reuse one, select a command or category, choose **Apply a reusable role set**, enter its name and confirm. This replaces the selection with a copy of the current IDs. Changing or deleting a saved set leaves applied policies intact. Resave sets containing deleted roles. The list and delete actions are in the same menu.

The actual Discord `@everyone` cannot be a staff assignment. Use native or inherited member access where appropriate. A regular role named Everyone is treated by its own ID. A non-owner administrator can only delegate within their authority to existing unmanaged roles below their highest role. Only the owner may change defaults, administrator bypass and protected groups. A staff assignment cannot grant owner authority or replace ticket staff, room ownership or Discord permissions.

The three entry points use the same [permission manager and storage](COMMAND_PERMISSIONS.md#milestone-7-administration). The admin editor requests confirmation for changes and rechecks access before writing. No existing role or channel rules need to be migrated.
