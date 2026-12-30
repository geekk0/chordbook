# Deploying chordbook

One small VM, three containers: **Caddy** (HTTPS, certificates) → **backend** → **Postgres**.
Only Caddy publishes ports (80, 443); the database and the app are reachable only inside the
compose network. Tested locally (`DOMAIN=localhost`): HTTPS, HTTP→HTTPS redirect, auth,
backup and restore into a wiped database.

## 1. Server (Oracle Cloud Always Free, Oracle Linux 9 aarch64, user `opc`)

Everything below is in [`setup-oracle-linux.sh`](setup-oracle-linux.sh); run it from your laptop:

```bash
ssh -i ~/.ssh/<key>.key opc@<PUBLIC_IP> 'sh -s' < deploy/setup-oracle-linux.sh
```

What it does, step by step:

```bash
# Docker from Docker's own repository (Oracle Linux 9 is RHEL-compatible) and git
sudo dnf install -y dnf-plugins-core git
sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"   # log out and back in afterwards
docker run --rm hello-world       # sanity check
```

**Open ports 80 and 443 in two places**, otherwise certificates cannot be issued:

1. Oracle console: *Networking → Virtual cloud networks → your VCN → Security → Default
   Security List → Add ingress rules*: source CIDR `0.0.0.0/0`, protocol TCP, destination port
   `80`; add a second rule for `443`.
2. The VM's own firewall (firewalld is on by default and allows only SSH):

```bash
sudo firewall-cmd --permanent --add-service=http --add-service=https
sudo firewall-cmd --reload
```

SELinux stays enforcing. The compose file labels the mounted Caddyfile for it (`:z`), so there
is nothing to switch off.

On Ubuntu images the user is `ubuntu`, packages come from `apt`, and Docker installs with
`curl -fsSL https://get.docker.com | sudo sh`; the firewall is plain iptables
(`sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT`, same for 443, then
`sudo netfilter-persistent save`). For a 1 GB machine (Google e2-micro, Oracle E2.1.Micro) add
swap first: `sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile
&& sudo swapon /swapfile`.

## 2. Domain

Create a subdomain on duckdns.org and point it at the VM's public IP. Check it resolves
(`dig +short yourname.duckdns.org`) before the first start: Caddy asks Let's Encrypt for a
certificate right away, and repeated failures hit rate limits. The IP of an Oracle instance stays
the same as long as the instance exists, so no DDNS updater is needed.

## 3. First start

```bash
git clone <repo-url> chordbook && cd chordbook
cp .env.prod.example .env.prod
# fill in DOMAIN and generate the three secrets:  openssl rand -hex 32
docker compose -f compose.prod.yml --env-file .env.prod up -d --build
docker compose -f compose.prod.yml --env-file .env.prod logs -f caddy   # watch the certificate
```

Open `https://<DOMAIN>`, sign in with `API_TOKEN`. Migrations run on every backend start.

## 4. Updating

```bash
git pull
docker compose -f compose.prod.yml --env-file .env.prod up -d --build
```

## 5. Backups

`deploy/backup.sh` writes a gzipped `pg_dump` to `backups/` and keeps the newest 14.
Schedule it (Oracle Linux: `sudo dnf install -y cronie && sudo systemctl enable --now crond`, then
`crontab -e`):

```
17 3 * * * /home/opc/chordbook/deploy/backup.sh >> /home/opc/chordbook/backups/backup.log 2>&1
```

Backups on the same disk do not survive losing the VM: copy `backups/` somewhere else now and
then (`scp`/`rsync` to your laptop is enough for a personal songbook).

Restore (into a running stack; the dump drops and recreates the tables):

```bash
gzip -dc backups/chordbook-<timestamp>.sql.gz | \
  docker compose -f compose.prod.yml --env-file .env.prod exec -T db psql -U chordbook chordbook
```

## Things to know

- **Importing from Ultimate Guitar from a datacenter IP** may be blocked by their Cloudflare
  even though it works from a home connection. If imports fail with 429 on the server, import
  from the home machine or paste the text instead.
- `/docs` (Swagger) is public; every data endpoint needs the bearer token.
- Known limitation, documented in `app/importers/ssrf.py`: no protection from DNS rebinding.
  Imports are behind the token, so the risk is limited to the owner's own session.
