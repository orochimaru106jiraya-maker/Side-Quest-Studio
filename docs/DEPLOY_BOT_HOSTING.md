# Deploy on Bot-Hosting.com

1. Select a Linux Python server with Python 3.12 support. Stop the server during initial upload. Upload the project contents into its working directory so `main.py`, `core/`, `cogs/` and `requirements.txt` are siblings. Exclude local virtual environments and credentials.
2. Set the startup Python file to `main.py`. If the panel exposes a startup command, use `python -u main.py`. Enable its requirements-file installation, or run `python -m pip install -r requirements.txt` using the server interpreter. The Railway start configuration is specific to Railway.
3. Set `DISCORD_TOKEN` through private server settings. If the installation only supports files, create a private `.env` beside `main.py` using the example keys. Set `HOSTING_PLATFORM=bot-hosting`.
4. Confirm which storage survives restart, reinstall and plan changes for this server. Set `DATABASE_PATH` inside that persistent directory. For panels that persist the server working directory, `data/cosmic.db` places the database and transcripts below it.
5. Enable Discord intents and stop any worker on another host. Start the server and inspect the console for command synchronization and gateway readiness. Run `/help`, set a prefix, restart, and check the saved prefix and ticket panels.
6. Export SQLite snapshots regularly and download backups and transcripts to independent private storage. Panel reinstall operations can remove server files.


Use the [deployment readiness runbook](DEPLOYMENT_READINESS.md) for preflight and dedicated test-guild setup. Startup inspects the existing command registrations by default. Guild or global synchronization requires an explicit approved mode.
