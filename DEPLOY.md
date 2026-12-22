# Launch Guide — `verifysignature.in` (BigRock + GitHub + Oracle Cloud + Cloudflare)

This guide connects your new domain **`verifysignature.in`** to your existing Oracle Cloud VM (the same server hosting `myspeedpost.org`), fronted by Cloudflare SSL and automated via GitHub.

---

## Step 1 — BigRock: Complete Mandatory `.in` Verification
In your BigRock dashboard (`myorders.bigrock.in/orders/manage/verifysignature.in/domain`):
1. Click **Resend Email** and verify your email address.
2. Complete **eKYC Verification via Digio** (mandatory for `.in` domains so NIXI/BigRock does not place the domain on `clientHold`).

---

## Step 2 — Push Project to GitHub
Run these commands inside `D:\Sign Validate` (after creating an empty repository `verifysignature` on GitHub):
```powershell
git remote add origin https://github.com/<YOUR_GITHUB_USERNAME>/verifysignature.git
git branch -M main
git push -u origin main
```

---

## Step 3 — Cloudflare DNS & SSL Setup
1. Log in to **Cloudflare** → **Add a Site** → enter `verifysignature.in` → select the **Free** plan.
2. Add two DNS records pointing to your Oracle Cloud VM's **Public IP** (same IP as `myspeedpost.org`):
   - **Type:** `A` | **Name:** `@` | **IPv4:** `<ORACLE_VM_PUBLIC_IP>` | **Proxy status:** Proxied (Orange cloud)
   - **Type:** `A` | **Name:** `www` | **IPv4:** `<ORACLE_VM_PUBLIC_IP>` | **Proxy status:** Proxied (Orange cloud)
3. Copy the **2 Cloudflare Nameservers** shown (e.g. `xxx.ns.cloudflare.com`, `yyy.ns.cloudflare.com`).
4. Go back to **BigRock → Name Servers** → replace `dns1.bigrock.in .. dns4.bigrock.in` with those 2 Cloudflare nameservers and save.
5. In Cloudflare **SSL/TLS → Overview**, select **Full (Strict)** (after running Certbot on Oracle in Step 4), and turn ON **Always Use HTTPS** under **SSL/TLS → Edge Certificates**.
   > Note: Cloudflare Free allows up to **100 MB** per HTTP request, so our 25 MB PDF uploads work out of the box.

---

## Step 4 — Oracle Cloud VM Setup (Alongside `myspeedpost.org`)
SSH into your Oracle Cloud VM and run:

```bash
# 1. Clone repo (isolated folder & container, port 8010 so myspeedpost.org is untouched)
sudo mkdir -p /opt/verifysignature
sudo chown $USER:$USER /opt/verifysignature
git clone https://github.com/<YOUR_GITHUB_USERNAME>/verifysignature.git /opt/verifysignature
cd /opt/verifysignature

# 2. Start container (auto-restarts on reboot, read-only root FS + persistent /data for stats)
docker compose up -d --build
curl http://127.0.0.1:8010/api/health
```

Now configure Nginx for `verifysignature.in`:
```bash
# Ubuntu/Debian Nginx:
sudo cp /opt/verifysignature/nginx.conf.example /etc/nginx/sites-available/verifysignature.in
sudo ln -s /etc/nginx/sites-available/verifysignature.in /etc/nginx/sites-enabled/

# (On Oracle Linux / RHEL instead, use /etc/nginx/conf.d/verifysignature.in.conf)

sudo nginx -t && sudo systemctl reload nginx

# Issue Let's Encrypt SSL cert so Cloudflare Full (Strict) works end-to-end:
sudo certbot --nginx -d verifysignature.in -d www.verifysignature.in
```

---

## Option B (Recommended if using Cloudflare Tunnel like `myspeedpost.org`)
If your Oracle VM runs `cloudflared` (no Nginx/ports 80/443), deploy with a dedicated Cloudflare Tunnel:
1. In **Cloudflare → DNS → Records**, delete the placeholder `127.0.0.1` `A` records for `verifysignature.in` and `www`.
2. In **Cloudflare Zero Trust → Networks → Tunnels → Create a tunnel** (`verifysignature`), copy the `TUNNEL_TOKEN`.
3. Add two **Public Hostnames** in that tunnel:
   - `verifysignature.in` → Type `HTTP`, URL `signvalidate:8000`
   - `www.verifysignature.in` → Type `HTTP`, URL `signvalidate:8000`
4. On the Oracle VM:
   ```bash
   echo "CLOUDFLARE_TUNNEL_TOKEN=<YOUR_TOKEN>" > /opt/verifysignature/.env
   cd /opt/verifysignature
   sudo docker compose -f docker-compose.yml -f docker-compose.tunnel.yml up -d --build
   ```

---

## Step 5 — Auto-Deploy on `git push` (GitHub Actions)
A workflow is already included at `.github/workflows/deploy.yml`.
In your GitHub repo → **Settings → Secrets and variables → Actions**, add:
- `ORACLE_HOST`: Your Oracle VM Public IP
- `ORACLE_USER`: Your SSH username (e.g. `ubuntu` or `opc`)
- `ORACLE_SSH_KEY`: Your private SSH key (`.pem` / `id_ed25519` contents)

Once added, every `git push` to `main` automatically pulls, rebuilds Docker, and verifies `/api/health` on Oracle Cloud!
