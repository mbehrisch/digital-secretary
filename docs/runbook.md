# Runbook

One page for when something needs doing on the server. All commands run in
`deploy/` on the server unless said otherwise. Setup from scratch is in
`server-setup.md`.

## Is it healthy?

```sh
docker compose ps                     # every service "healthy"
docker compose logs --tail 100 backend worker
```

The Today screen shows the last backup and the month's Claude cost. A 500
error in the app shows a code such as `error 3f9a1c2b`: find it with
`docker compose logs backend | grep 3f9a1c2b`.

## Restart

```sh
docker compose restart backend worker     # app only
docker compose up -d                      # everything, after a change to .env
```

The worker picks up where it stopped: an item it was reading goes back to the
queue, a draft or chat question it was writing stays waiting.

## Update to a new version

```sh
git pull
docker compose up -d --build
```

## Backup and restore

The backup runs at 03:30 (`systemctl status secretary-backup.timer`). By hand:
`sudo backup/backup.sh`. It stops Neo4j for about a minute.

Restore (the quarterly test, or after a loss):

```sh
sudo backup/restore.sh 2026-12-19     # from NEXTCLOUD_BACKUP_DIR
sudo RESTORE_FROM=/other/folder backup/restore.sh 2026-12-19
```

It checks the checksums, loads the dump, restores the audit log and starts the
stack. Originals are not part of it: they live in Nextcloud and come back with
Nextcloud's own backup.

## Rotate keys

| What | How |
|---|---|
| Claude API key | Create a new key in the Anthropic Console, `ANTHROPIC_API_KEY=... ./init-secrets.sh`, `docker compose up -d worker`, then delete the old key in the Console. |
| Gmail token | Revoke it in your Google account; run the consent step again (`server-setup.md`, section 8). |
| Session secret | Delete `secrets/session_secret`, `./init-secrets.sh`, `docker compose up -d backend`. Everyone logs in again. |
| Neo4j password | Change it in Neo4j (`ALTER CURRENT USER SET PASSWORD`), write it to `secrets/neo4j_password`, `docker compose up -d`. |
| Calendar feed link | On the Calendar screen, make a new link. The old one stops working. |

## Add a user or a passkey

```sh
docker compose exec backend python -m app.cli create-member --email x@example.nl --name Name
docker compose exec backend python -m app.cli enrol-link --email you@example.nl   # new device
docker compose exec backend python -m app.cli list-users
```

Open the printed link on the device that should hold the passkey.

## Claude budget

`SECRETARY_MONTHLY_BUDGET_USD` in `.env` (default 50), then
`docker compose up -d backend worker`. At 80% the Today screen warns; at 100%
reading, drafting and chat pause until the 1st. Keep a spend limit in the
Anthropic Console as well.

## How well is Claude reading?

```sh
docker compose exec backend python -m app.cli reading-report --days 30
```

Counts the letters received in that window, how many were accepted without a
correction, which fields were corrected most, and what reading cost. Once 20
letters are accepted it says whether the M2 gate (18 of 20 read right) is
passed. The same numbers are on the Today screen.
