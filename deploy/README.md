# Deploying KansoOS + KansoVCS to a Namecheap VPS

Recommended VPS OS: **Ubuntu 24.04 LTS** (or Debian 12).

## 1. Point DNS
In Namecheap DNS, create an `A` record for your domain (e.g. `kansoos.org` and/or `www`) pointing to your VPS IPv4 address.

## 2. Push the site from your machine
```bash
bash deploy/push_to_vps.sh root@YOUR_VPS_IP
```

## 3. Run the hardened VPS setup
SSH into the VPS and run:
```bash
ssh root@YOUR_VPS_IP
bash /opt/kansovcs/deploy/vps_setup.sh yourdomain.com
```
This installs PostgreSQL 16, applies `sql/0*.sql`, creates the non-root `kansovcs` user, generates `.env` and `.kansovcs/creds.key`, starts the hardened `systemd` service on `127.0.0.1:8000`, configures Caddy with automatic Let's Encrypt HTTPS, and locks down `ufw` to ports `22`, `80`, and `443`.

## 4. Create your Emperor (admin) account
Run the command printed at the end of `vps_setup.sh` (using a strong password).

## 5. Back up the credential key
Store a copy of `/opt/kansovcs/.kansovcs/creds.key` somewhere safe **outside** the database backups.

## Updating later
```bash
bash deploy/push_to_vps.sh root@YOUR_VPS_IP
ssh root@YOUR_VPS_IP 'systemctl restart kansovcs'
```
