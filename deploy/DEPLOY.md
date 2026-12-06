# Deploy Dublin Bike to Azure (HTTPS, phone installable)

Result: `https://<vm-ip>.sslip.io` served by Caddy (automatic Let's Encrypt certificate), Django on gunicorn, PostGIS private.
Only ports 22, 80 and 443 are open. Postgres and pgAdmin are never published to the internet.
Files used: `compose.prod.yaml`, `Caddyfile`, `.env` (made from `.env.prod.example`), `deploy/setup_vm.sh`.
(`compose.azure.yaml` and `cloud-init.yaml` are the old Azure CLI route. The CLI login is blocked, so ignore them.)

## 1. Create the VM in the Azure portal

Sign in at https://portal.azure.com with `C23349901@mytudublin.ie`. Check **Subscriptions** shows "Azure for Students".

**Create a resource > Virtual machine**:

| Setting | Value |
|---|---|
| Subscription | Azure for Students |
| Resource group | create new: `dublinbike-rg` |
| Virtual machine name | `dublinbike` |
| Region | The live VM is in **Switzerland North** (the student subscription did not offer the size in North Europe). Any region where the size is available works. |
| Availability options | No infrastructure redundancy required |
| Security type | Standard |
| Image | Ubuntu Server 24.04 LTS - x64 Gen2 |
| Size | Standard_B2als_v2 (2 vCPU, 4 GiB) on the live VM; Standard_B2s is similar. Use "See all sizes" if hidden. |
| Authentication | SSH public key |
| Username | `azureuser` |
| SSH public key source | Use existing public key: paste `~/.ssh/id_ed25519_dublinbike.pub` (make it once with `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_dublinbike`) |
| Public inbound ports | Allow selected ports: SSH (22), HTTP (80), HTTPS (443) |

Disks: Standard SSD, 30 GiB default is fine. Networking: leave defaults, but check **Public IP** is **Standard SKU / Static** if offered (Static keeps the address, so the sslip.io name never changes). Review + create > Create.

When it is deployed, open the VM and copy the **Public IP address**. Call it `IP` below.
If you did not open 80/443 at creation: VM > Networking > Add inbound port rule > ports `80,443`, TCP, Allow. Do **not** add 5432 or 5050.

On your Mac, the private key must be readable only by you:
```bash
chmod 600 ~/.ssh/id_ed25519_dublinbike
ssh -i ~/.ssh/id_ed25519_dublinbike azureuser@IP true   # the live VM: azureuser@20.250.99.120
```

## 2. Install Docker on the VM
```bash
ssh -i ~/.ssh/id_ed25519_dublinbike azureuser@IP
mkdir -p ~/DublinBike
exit
scp -i ~/.ssh/id_ed25519_dublinbike /Users/ricky/Documents/Labs/DublinBike/deploy/setup_vm.sh azureuser@IP:~/
ssh -i ~/.ssh/id_ed25519_dublinbike azureuser@IP "bash ~/setup_vm.sh"
```
It installs Docker and the compose plugin, adds you to the `docker` group and adds a 2 GB swap file. The last line tells you to log out. The next `ssh` is a fresh login, so it takes effect.

## 3. Copy the project to the VM

From the Mac (data/ is included, the large GTFS zip and local-only folders are not):
```bash
cd /Users/ricky/Documents/Labs/DublinBike
rsync -avz --delete \
  -e "ssh -i ~/.ssh/id_ed25519_dublinbike" \
  --exclude '.git' --exclude '.venv' --exclude 'venv' --exclude '__pycache__' \
  --exclude '.env' --exclude 'staticfiles' --exclude 'data/*.zip' --exclude '.DS_Store' \
  ./ azureuser@IP:~/DublinBike/
```
`--delete` would remove the VM's `.env`, so `.env` is excluded above on purpose. Re-run the same command after any code change, then redo step 5's `up -d --build`.

## 4. Create `.env` on the VM
```bash
ssh -i ~/.ssh/id_ed25519_dublinbike azureuser@IP
cd ~/DublinBike
cp .env.prod.example .env
nano .env
```
Set:
- `POSTGRES_PASSWORD` and `DJANGO_SECRET_KEY` to new long random values (`python3 -c "import secrets; print(secrets.token_urlsafe(50))"`).
- `NTA_API_KEY` to your NTA key (without it the live buses never move).
- Replace `1.2.3.4` with the real IP in `SITE_ADDRESS`, `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` (keep `.sslip.io`, and `https://` on the CSRF line).
- Delete the two commented `CADDY_*` lines or leave them commented.

Example for IP 20.50.60.70:
```
SITE_ADDRESS=20.50.60.70.sslip.io
ALLOWED_HOSTS=20.50.60.70.sslip.io
CSRF_TRUSTED_ORIGINS=https://20.50.60.70.sslip.io
```

## 5. Start it
```bash
cd ~/DublinBike
docker compose -f compose.prod.yaml up -d --build
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs -f web      # Ctrl+C when you see "Listening at"
```
The first build takes a few minutes. The web container runs `migrate` and `collectstatic` on every start, then gunicorn.

## 6. Load the data (once)
```bash
docker compose -f compose.prod.yaml exec web python manage.py load_data
```
This reads the GeoJSON files already in `data/` (stations, lanes, parks, bus stops, bus routes).
Expected: about 115 stations, 1743 lanes, 60 parks, 4339 bus stops, 116 bus routes.
To refresh from the web first (optional): `exec web python scripts/fetch_data.py`, `exec web python scripts/fetch_buses.py`, then `load_data` again. Bike availability is a snapshot from the last `fetch_data` run.
Optional admin user: `docker compose -f compose.prod.yaml exec web python manage.py createsuperuser`.

## 7. Verify
```bash
curl -I https://IP.sslip.io/                      # HTTP/2 200, valid certificate
curl -I http://IP.sslip.io/                       # 308 redirect to https
curl -s https://IP.sslip.io/api/stations/ | head -c 200
curl -sI https://IP.sslip.io/sw.js                # 200, service-worker-allowed: /
curl -s https://IP.sslip.io/manifest.webmanifest
```
Then open `https://IP.sslip.io` in a browser. The map, layers and live buses should load. If the certificate does not appear within a minute, check `docker compose -f compose.prod.yaml logs caddy` (ports 80/443 must be open in the Azure network rules).

Check nothing private is exposed (from your Mac, both must fail or time out):
```bash
nc -vz -w 3 IP 5432
nc -vz -w 3 IP 5050
```

**Phone install:** open the https address in Chrome (Android: menu > Install app / Add to Home screen) or Safari (iPhone: Share > Add to Home Screen). The first visit must be online. Opening it once also caches the page, Leaflet and Bootstrap for offline use.

## Optional: pgAdmin through an SSH tunnel
```bash
docker compose -f compose.prod.yaml --profile tools up -d pgadmin   # on the VM
ssh -i ~/.ssh/id_ed25519_dublinbike -L 5050:127.0.0.1:5050 azureuser@IP   # on the Mac, then open http://localhost:5050
```
pgAdmin is bound to the VM's 127.0.0.1 only. Stop it afterwards: `docker compose -f compose.prod.yaml stop pgadmin`.

## Useful commands
```bash
docker compose -f compose.prod.yaml ps
docker compose -f compose.prod.yaml logs --tail 100 web
docker compose -f compose.prod.yaml logs --tail 20 recorder   # one line every 5 minutes: updated N stations, N snapshots
docker compose -f compose.prod.yaml restart web
docker compose -f compose.prod.yaml down            # stops containers, keeps data volumes
docker compose -f compose.prod.yaml down -v         # DANGER: also deletes the database
```
Containers use `restart: unless-stopped`, so they come back by themselves after the VM is stopped and started.
Caution: a stopped-and-started VM can get a different public IP unless it is Static. If the IP changes, update the three lines in `.env` and run `up -d` again, and the sslip.io address changes with it.

## After the demo (8 December): stop the billing
In the portal: **Virtual machines > dublinbike > Stop** (or `az vm deallocate -g dublinbike-rg -n dublinbike`). Wait until the status says **Stopped (deallocated)**. A plain shutdown from inside Ubuntu does *not* deallocate it and keeps charging compute. Confirm in the portal Overview.
The disk and public IP still cost a little. To remove everything and stop all charges, delete the `dublinbike-rg` resource group.


## Demo login (Part 3)

The map is public. Logging in only adds "My favourites" (a star on station popups). Anyone can register at `/accounts/register/`.
To give the marker a ready-made account, set `DEMO_USER` and `DEMO_PASSWORD` in the VM's `.env` (see `.env.prod.example`), then `docker compose -f compose.prod.yaml up -d`.
The web container runs `python manage.py create_demo_user` at start-up: it creates the user, or resets its password, and skips if either value is empty. No password is stored in git.
Cookies are HTTPS-only on the VM because `compose.prod.yaml` sets `SECURE_COOKIES=True` (session and CSRF cookies both follow it).
The service worker never caches `/accounts/`, `/api/me/` or `/api/my-favourites/`. The current cache is `dublin-bike-v7`; a new version replaces the old one on the first visit.
