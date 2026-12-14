# Deploy on Railway

1. Put the project files in a Git repository accessible to your Railway project. Select the directory containing `main.py`, `requirements.txt`, `.python-version` and `railway.json` as the service root.
2. Create a Python worker service. Use Python 3.12 and one replica. The start command in `railway.json` is `python -u main.py`. The Procfile also identifies the service as a worker. The bot has no web health route.
3. Add a persistent volume mounted at `/data`. In Variables set `DATABASE_PATH=/data/cosmic.db`, `HOSTING_PLATFORM=railway`, and the private `DISCORD_TOKEN`. Add notification credentials or enable presence only for features you use.
4. Enable the required gateway intents and install the bot in a test guild as described in the README. Stop any other worker using the token before deployment.
5. Deploy and inspect the build and worker logs. Confirm dependency installation, slash synchronization, and a gateway ready message. Try `/help` and `/info ping`.
6. Set a test prefix, restart the service and verify the prefix survives. Create and close a private test ticket, check staff access, and verify a panel button still works after restart. Export a backup to a location outside the service volume.

A volume is required for durable warnings, settings and transcripts. Runtime files written to the ordinary build filesystem may disappear on redeploy. Railway plan limits and volume features depend on the account.


Use the [deployment readiness runbook](DEPLOYMENT_READINESS.md) for preflight and dedicated test-guild setup. Startup inspects the existing command registrations by default. Guild or global synchronization requires an explicit approved mode.
