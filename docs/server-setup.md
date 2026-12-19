# Server setup

For a Linux server that already runs WireGuard. All commands as a user in the
`docker` group, from the repository checkout (for example `/opt/digital-secretary`).

## 1. Prerequisites

- Docker Engine and the Compose plugin
- Disk encryption on the volume that holds Docker's data and the backups
- SSH by key only
- WireGuard up, with Michael's laptop and phone as peers

## 2. Name and address

1. Find the server's WireGuard address: `ip -4 addr show wg0` (for example `10.8.0.1`).
2. Pick a name, for example `secretary.home.arpa`, and make each device resolve
   it to that address: a hosts-file line, or a DNS entry if your WireGuard
   setup pushes a DNS server.
3. The firewall does not need a new rule: Caddy listens on the WireGuard
   address only, never on the public interface.

## 3. Configure and start

```sh
cd deploy
cp .env.example .env        # SECRETARY_HOST, WIREGUARD_IP, NEXTCLOUD_BACKUP_DIR,
                            # NEXTCLOUD_SECRETARY_DIR, NEXTCLOUD_GID
ANTHROPIC_API_KEY=sk-ant-... ./init-secrets.sh   # secrets in deploy/secrets/
docker compose up -d --build
docker compose ps           # all services healthy
```

## 4. Trust the certificate (once per device)

Passkeys need HTTPS with a trusted certificate. Caddy signs one with its own
local CA. Copy the root certificate off the server:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./secretary-root.crt
```

- macOS: open it, add to the System keychain, set "Always Trust".
- iPhone: AirDrop or mail it, install the profile, then Settings > General >
  About > Certificate Trust Settings and switch it on.
- Android: Settings > Security > Encryption & credentials > Install a certificate > CA.
- Windows: double-click, install to "Trusted Root Certification Authorities".

Then `https://secretary.home.arpa` opens without a warning, on the VPN only.

## 5. Create your account

```sh
docker compose exec backend python -m app.cli create-owner --email you@example.nl --name Michael
```

It prints two things:

- a one-time link (valid 24 hours). Open it on your laptop over the VPN and
  create a passkey. For the phone, make a second link with
  `python -m app.cli enrol-link --email you@example.nl` and open it there.
- an `otpauth://` line for the fallback code. Add it to an authenticator app,
  or keep it on paper in a safe place, then clear the terminal.

Accounts can only be created this way, never from the web app. "Log out
everywhere" in the app invalidates every open session.

## 6. Nightly backup

```sh
sudo cp deploy/backup/secretary-backup.{service,timer} /etc/systemd/system/
sudo sed -i "s|/opt/digital-secretary|$PWD|" /etc/systemd/system/secretary-backup.service
sudo systemctl daemon-reload && sudo systemctl enable --now secretary-backup.timer
```

At 03:30 the script stops Neo4j for the dump (about a minute), starts it again,
and copies the graph dump, the audit log and a checksum file into
`NEXTCLOUD_BACKUP_DIR`. Nextcloud's daily backup then includes them. If
Nextcloud runs on this host, set `NEXTCLOUD_OCC` (for example
`docker exec -u www-data nextcloud php occ`) and `NEXTCLOUD_SCAN_PATH` so the
files show up in Nextcloud right away. Keeps 30 days by default.

## 7. Restore test (M1 gate, then every quarter)

```sh
deploy/backup/restore.sh 2026-12-06
```

Checks the checksums, loads the dump, restores the audit log and starts the
stack. Tested on 6 Dec 2026: a thread deleted after the backup came back.

## 8. Gmail (M2)

The worker reads only messages with the `secretary/*` labels, through the Gmail
API with the read-only scope.

1. In Google Cloud Console, create a project, enable the Gmail API.
2. OAuth consent screen: type "Internal" if the mailbox is Workspace, else
   "External" in testing mode with Michael as test user.
3. Create an OAuth client of type "Desktop app", download the JSON.
4. In Gmail, create filters: mail to `you+taxes@…` gets the label
   `secretary/taxes`, and so on per module.
5. One-time consent, on the laptop (it opens a browser):

   ```sh
   cd worker
   uv run python -m secretary_worker.gmail authorize --client-secret client_secret.json
   ```

   Copy the `gmail_token.json` it writes to `deploy/secrets/gmail_token.json`
   on the server, then `docker compose up -d worker`. The token grants read
   access only; revoke it in your Google account to stop it.

## 9. Originals in Nextcloud and the watched folder (M2)

`NEXTCLOUD_SECRETARY_DIR` is a folder inside Nextcloud's data that the backend
and worker mount at `/data/originals`. Originals go to `Originals/YYYY/MM/`.
Files dropped into its `Inbox/` folder (from the Nextcloud app on a phone, say)
are imported after 10 seconds and moved out; files that could not be imported
go to `Inbox/Not imported/` with a note. Set `NEXTCLOUD_GID` to the group
Nextcloud's files belong to (33, `www-data`, in the official image), and run
Nextcloud's `occ files:scan` for the folder if files do not show up there.

## 10. Claude key and budget (M2)

The worker reads with Claude when `deploy/secrets/anthropic_api_key` holds a
key (`ANTHROPIC_API_KEY=... ./init-secrets.sh` writes it). With an empty file
it uses the fake model, which reads nothing. `SECRETARY_MONTHLY_BUDGET_USD`
pauses reading and drafting for the rest of the month once Claude has cost
that much; the Today screen shows the month so far.

## 11. Calendar feed (M3)

On the Calendar screen, "Subscribe in your calendar" makes a private link to
your open deadlines (ICS, with a reminder three days ahead). Add it in your
calendar app as a subscription. It works over the VPN only; making a new link
stops the old one.
