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
cp .env.example .env        # set SECRETARY_HOST, WIREGUARD_IP, NEXTCLOUD_BACKUP_DIR
./init-secrets.sh           # random Neo4j password in deploy/secrets/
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
5. The one-time consent step and where the token is stored arrive with M2.
