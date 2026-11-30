# Blog Deployment Checklist — Halo / WordPress on a VPS

*By **chenwinny** — self-hosting enthusiast. I run 12+ services on my own cloud server, including the exact blog setup in this checklist.*

A practical, end-to-end checklist for deploying a self-hosted personal blog
(Halo or WordPress, via Docker) on a fresh VPS, with your own domain and HTTPS.

This is the exact checklist used for client blog deployments.
Companion script: [`check-server.sh`](./check-server.sh) verifies that a
server is ready before you start.

> Recommended baseline: Ubuntu 22.04 / 24.04 LTS, 1+ CPU, 2 GB+ RAM,
> 20 GB+ disk. A $5–10/month VPS is more than enough for a personal blog.

---

## 1. Server prep

- [ ] Log in as root (or a sudo user) and update the system:
  `apt update && apt upgrade -y`
- [ ] Set the timezone: `timedatectl set-timezone <Your/Timezone>`
- [ ] Create a non-root sudo user for daily work; disable root SSH login later (see §6)
- [ ] (Optional but recommended) Add 1–2 GB swap on small instances:
  `fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile`
  and persist it in `/etc/fstab`
- [ ] Run `./check-server.sh` — OS, RAM, disk, ports 80/443 and Docker status all green

## 2. Docker

- [ ] Install Docker Engine + Compose plugin (official Docker apt repo, not the distro package)
- [ ] `systemctl enable --now docker`
- [ ] Verify: `docker run hello-world` and `docker compose version`
- [ ] Create a dedicated directory for the blog, e.g. `/opt/blog`, and keep the
  `docker-compose.yml` there under version control or in your notes

## 3. Blog — pick ONE

### Option A: Halo (lightweight, modern)

- [ ] Compose service using the official `halohub/halo` image
- [ ] Persist data with a named volume or a bind mount to `./halo-data`
- [ ] Map the container port (8090) to localhost only — the reverse proxy in §5 faces the internet
- [ ] Start: `docker compose up -d`, then open the installer and create the admin account

### Option B: WordPress (largest theme/plugin ecosystem)

- [ ] Compose services: `wordpress` + `mariadb` (or `mysql`), each with persistent volumes
- [ ] Set strong database passwords in an `.env` file (never commit it)
- [ ] Map WordPress to localhost only; reverse proxy in §5 faces the internet
- [ ] Start: `docker compose up -d`, finish the web installer, create the admin account

## 4. Domain & DNS

- [ ] In your DNS provider, add an **A record**: `@` (and `www` if wanted) → your server's public IP
- [ ] Wait for propagation and verify from outside the server:
  `dig +short yourblog.com` must return your server IP
- [ ] Confirm the server can be reached on ports 80/443 (cloud firewall / security group open)

## 5. Reverse proxy & HTTPS

- [ ] Install Nginx (host) or Caddy as the reverse proxy in front of the blog container
- [ ] Proxy `yourblog.com` → `http://127.0.0.1:<blog port>`; set `X-Forwarded-*` headers
- [ ] Get a free Let's Encrypt certificate: `certbot --nginx -d yourblog.com -d www.yourblog.com`
- [ ] Verify auto-renewal: `certbot renew --dry-run` succeeds and the systemd timer / cron is active
- [ ] Force HTTP → HTTPS redirect and check the padlock in a browser (no mixed-content warnings)

## 6. Security hardening

- [ ] SSH: key-based login only (`PasswordAuthentication no`), root login disabled
- [ ] Firewall (ufw): allow only 22, 80, 443 — `ufw enable`
- [ ] Fail2ban installed and watching SSH (and the blog login page if applicable)
- [ ] Change every default password; the blog admin password is unique and stored in a password manager
- [ ] Enable automatic security updates (`unattended-upgrades`)
- [ ] Remove the installer's test accounts / sample posts

## 7. Backups

- [ ] Back up BOTH the blog data volume **and** the database (a files-only copy is not a backup)
- [ ] Nightly scheduled backup (cron or systemd timer), keep at least 7 daily copies
- [ ] Copy backups off-server (object storage, another machine, or your PC) — same-disk copies don't count
- [ ] **Test a restore once** on a scratch container before you need it for real

## 8. Final checks & handover

- [ ] `https://yourblog.com` loads fast, certificate valid, admin login works
- [ ] Publish one test post, view it logged-out, then delete it or keep it as a welcome post
- [ ] Set site name, tagline, timezone and comment policy
- [ ] Hand over: blog URL, admin URL + credentials, server login method, backup location,
  and a reminder to **change the admin password and rotate the SSH key/password** after delivery

---

## Troubleshooting quick hits

| Symptom | First thing to check |
|---|---|
| Domain doesn't open | DNS A record + propagation (`dig +short`), cloud firewall on 80/443 |
| Certbot fails | Domain must already resolve to this server; port 80 must be reachable |
| 502 Bad Gateway | Blog container running? `docker compose ps` / `docker compose logs` |
| Blog works on IP but not domain | Reverse-proxy `server_name` and DNS, in that order |

---

*Maintained by **chenwinny**, alongside a Fiverr blog-deployment service (Halo / WordPress on your own VPS, with HTTPS): [fiverr.com/zwinchen](https://www.fiverr.com/zwinchen). Issues and improvements welcome.*
