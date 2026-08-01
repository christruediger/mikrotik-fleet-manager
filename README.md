# Mächtige Flotte · Macht IoT

Selbst gehostetes, mandantenfähiges Management-Tool für MikroTik-Infrastrukturen
(Router, Switches, WLAN-APs) — verwaltbar sowohl im lokalen Netz als auch übers
Internet an beliebigen Standorten. Siehe [ARCHITECTURE.md](./ARCHITECTURE.md) für
Design und Datenmodell.

Funktionsumfang:

- Mandanten (Organisationen) mit rollenbasiertem Zugriff (Admin/Netadmin/Viewer)
- Geräteverwaltung inkl. Standort/Einbauort-Zuordnung
- **Fernzugriff übers Internet** per WireGuard-"Dial-Home"-Overlay — Geräte müssen
  nicht im selben VLAN wie der Server hängen (Abschnitt 11)
- **Rollout-Manager** für Masseninbetriebnahme (z.B. 300 Access Points an einem Tag):
  Bulk-Vorregistrierung, Namens-Templating, "Alle jetzt ausrollen" (Abschnitt 12)
- MAC-basierte Provisionierung (manuell, L2-Discovery via MNDP, Zero-Touch-Callback
  übers Internet)
- Multi-Site-Dashboard mit Status-Übersicht je Standort
- VLAN-Katalog + klick-bunte Port-Zuweisung, Bulk-Rollout auf Gerätegruppen
- Port-Nachverfolgung (welcher Client hängt/hing an welchem Port)
- Firmware-Rollout mit Canary-Strategie, automatischem Backup und Rollback — auch als
  Push auf alle passenden Geräte ohne feste Gruppe
- Backup & Austauschgeräte-Workflow (RMA): defektes Gerät ersetzen, Konfiguration wird
  automatisch aufs neue Gerät übertragen
- Topology-Map auf Basis von MNDP/LLDP-Nachbarschaftserkennung
- Audit-Log aller Änderungen

## Schnellstart (lokal / Test)

```bash
cp .env.example .env
# .env anpassen: Secrets, DB-Passwort, WireGuard-Schlüssel setzen (siehe unten)
docker compose up -d --build
```

Backend: http://localhost:8000/docs (OpenAPI)
Frontend: http://localhost:8080

Erster Login: Beim ersten Start wird automatisch ein `platform_admin`-User aus
`INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` (siehe `.env.example`) angelegt.

## Fernzugriff einrichten (WireGuard)

Damit Geräte an fremden Standorten (nicht im Management-VLAN) erreichbar sind:

1. Serverschlüsselpaar generieren (auf dem Proxmox-Host oder irgendeiner Linux-Maschine
   mit `wireguard-tools`):
   ```bash
   wg genkey | tee wg_private.key | wg pubkey > wg_public.key
   ```
2. In `.env` eintragen: `WG_SERVER_PRIVATE_KEY`, `WG_SERVER_PUBLIC_KEY`.
3. `WG_PUBLIC_ENDPOINT` auf deine öffentlich erreichbare Adresse setzen (z.B.
   `vpn.deinefirma.de:51820`), inkl. DynDNS falls nötig.
4. Am Proxmox-Host/Router: **UDP-Port `WG_LISTEN_PORT` (Standard 51820) nach außen
   freigeben**, weitergeleitet an die LXC. Der `worker`-Container läuft mit
   `network_mode: host`, das WireGuard-Interface hängt also direkt an der LXC —
   keine zusätzliche Docker-Portfreigabe nötig.
5. Bei der Vorregistrierung eines Geräts (einzeln oder im Rollout-Manager)
   `connectivity_mode: wireguard_overlay` wählen (Standard) — das Gerät bekommt
   dann automatisch bei der Provisionierung ein WireGuard-Interface samt Peer
   eingerichtet und ist danach an jedem Internetanschluss erreichbar.

## Zugriff von außen per Cloudflare Tunnel (Alternative zur Portfreigabe)

Statt Port 8080/8000 am Router freizugeben, kann die Web-UI/API auch über einen
Cloudflare Tunnel erreichbar gemacht werden — genau wie im Mächtigen Monitoring
per Settings-Toggle in der Web-UI verwaltet, kein manuelles Starten von `cloudflared`
nötig:

1. In [Cloudflare Zero Trust](https://one.dash.cloudflare.com/) → **Networks →
   Tunnels** einen neuen Tunnel anlegen (Typ "Cloudflared") und den
   angezeigten **Tunnel-Token** kopieren.
2. Als **Public Hostname** im Tunnel eintragen: Service `HTTP`, URL
   `frontend:80` (interner Docker-Servicename — nicht `localhost`).
3. In der Fleet-Manager-Web-UI unter **Einstellungen → Cloudflare Tunnel**
   (nur für Plattform-Admins sichtbar) den Token einfügen und **"Tunnel
   aktiv"** aktivieren, dann speichern.
4. Der mitgelieferte `cloudflared`-Sidecar-Container holt sich den Sollzustand
   automatisch vom Backend (alle 15s) und startet/überwacht den Tunnel-Prozess
   selbst. Status (verbunden / Fehler) wird in derselben Einstellungsseite
   live angezeigt.

Technischer Hintergrund: Der Sidecar hat keinen Docker-Socket-Zugriff und
braucht keine Extra-Rechte — er kommuniziert nur per HTTPS-Polling mit dem
internen, nicht öffentlich erreichbaren Backend-Endpunkt
(`/api/internal/cloudflared/*`, abgesichert über `INTERNAL_API_TOKEN`). Das
Cloudflare-Tunnel-Token selbst liegt verschlüsselt in der Datenbank (siehe
`FERNET_KEY`) und verlässt das interne Docker-Netzwerk nie im Klartext.

## Masseninbetriebnahme mit dem Rollout-Manager

Für Rollouts wie "300 HAP AX für ein Krankenhaus an einem Tag":

1. Geräte kurz an ein Büro-/Lager-Netz hängen (Staging), in dem die LXC per
   MNDP-Broadcast erreichbar ist.
2. Im Rollout-Manager (`/rollout-manager`) erscheinen sie automatisch als "im
   Staging-Netz erkannt".
3. MACs übernehmen, Namensschema (z.B. `HAP-AX-{seq:03d}`), Zielstandort und
   Gerätegruppe wählen → "Vorregistrieren".
4. "Alle jetzt ausrollen" klicken — jedes Gerät wird parallel provisioniert
   (Identity, Passwort, WireGuard-Dial-Home, Backup).
5. Geräte verschicken/einbauen. Sobald sie an einem Internetanschluss hängen, sind
   sie automatisch wieder online — keine Vor-Ort-Konfiguration nötig.

Für Geräte ohne vorheriges Staging (0-Touch ab Werk) siehe ARCHITECTURE.md
Abschnitt 12, Punkt 2 (`BOOT_BOOTSTRAP_TOKEN`).

## Installation auf Proxmox (LXC)

Auf dem Proxmox-Host ausführen:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/<dein-repo>/mikrotik-fleet-manager/main/proxmox/install.sh)"
```

Oder lokal, wenn du das Repo bereits kopiert hast:

```bash
bash proxmox/install.sh
```

Das Script legt eine Debian-12-LXC an, installiert Docker, kopiert den Stack hinein und
startet ihn. Details siehe [proxmox/install.sh](./proxmox/install.sh) (Kommentare im
Script). Denk nach der Installation an die UDP-Portfreigabe für WireGuard (siehe oben).

## Manuelle Installation (LXC bereits vorhanden)

`proxmox/install.sh` legt die LXC selbst per `pct create` an und muss deshalb
**auf dem Proxmox-Host** laufen (nicht in der Container-Konsole — dort gibt es
`pvesh`/`pct` nicht). Wenn du die LXC schon manuell angelegt hast (z. B. über
die Proxmox-Weboberfläche) und gerade darin eingeloggt bist, überspringst du
einfach die Container-Erstellung und führst den Rest von Hand aus:

1. **Docker + Compose-Plugin installieren** (Debian 12 LXC, als root):
   ```bash
   apt-get update
   apt-get install -y ca-certificates curl gnupg
   install -m 0755 -d /etc/apt/keyrings
   curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
   chmod a+r /etc/apt/keyrings/docker.asc
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
   apt-get update
   apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin wireguard-tools
   systemctl enable --now docker
   ```
2. **`.env` mit generierten Secrets anlegen** (im Projektordner, z. B.
   `/root/mikrotik-fleet-manager`):
   ```bash
   cd /root/mikrotik-fleet-manager
   cp .env.example .env
   SECRET_KEY=$(openssl rand -hex 32)
   FERNET_KEY=$(python3 -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())" 2>/dev/null || docker run --rm python:3.11-slim python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
   POSTGRES_PW=$(openssl rand -hex 16)
   WG_PRIV=$(wg genkey)
   WG_PUB=$(echo "$WG_PRIV" | wg pubkey)
   BOOT_TOKEN=$(openssl rand -hex 24)
   INTERNAL_TOKEN=$(openssl rand -hex 24)
   sed -i "s#^SECRET_KEY=.*#SECRET_KEY=${SECRET_KEY}#" .env
   sed -i "s#^FERNET_KEY=.*#FERNET_KEY=${FERNET_KEY}#" .env
   sed -i "s#^POSTGRES_PASSWORD=.*#POSTGRES_PASSWORD=${POSTGRES_PW}#" .env
   sed -i "s#^WG_SERVER_PRIVATE_KEY=.*#WG_SERVER_PRIVATE_KEY=${WG_PRIV}#" .env
   sed -i "s#^WG_SERVER_PUBLIC_KEY=.*#WG_SERVER_PUBLIC_KEY=${WG_PUB}#" .env
   sed -i "s#^BOOT_BOOTSTRAP_TOKEN=.*#BOOT_BOOTSTRAP_TOKEN=${BOOT_TOKEN}#" .env
   sed -i "s#^INTERNAL_API_TOKEN=.*#INTERNAL_API_TOKEN=${INTERNAL_TOKEN}#" .env
   ```
   Danach in `.env` noch von Hand setzen: `WG_PUBLIC_ENDPOINT` (öffentliche
   Adresse für Fernzugriff, z. B. `vpn.deinefirma.de:51820`) sowie optional
   `INITIAL_ADMIN_EMAIL`/`INITIAL_ADMIN_PASSWORD`.
3. **Stack starten:**
   ```bash
   docker compose up -d --build
   ```
4. Web-UI unter `http://<LXC-IP>:8080` erreichbar, API-Docs unter
   `http://<LXC-IP>:8000/docs`. Login mit `INITIAL_ADMIN_EMAIL`/
   `INITIAL_ADMIN_PASSWORD` aus der `.env`.

Wichtig: Der `worker`-Container braucht `network_mode: host` + `NET_ADMIN` +
`/dev/net/tun` (für MNDP-Discovery und WireGuard) — das ist in
`docker-compose.yml` bereits so hinterlegt. `nesting=1,keyctl=1` reicht dafür
**nicht**; unprivilegierte LXCs bringen `/dev/net/tun` nicht automatisch mit.

Falls `docker compose up` beim `worker`-Container mit
`error gathering device information while adding custom device "/dev/net/tun":
no such file or directory` abbricht, auf dem **Proxmox-HOST** (nicht in der
LXC!) folgendes ausführen:

```bash
modprobe tun
cat >> /etc/pve/lxc/<CTID>.conf << 'EOF'
lxc.cgroup2.devices.allow: c 10:200 rwm
lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file 0 0
EOF
pct stop <CTID>
pct start <CTID>
```

`<CTID>` durch die tatsächliche Container-ID ersetzen (in der Proxmox-Weboberfläche
sichtbar, oder `pct list`). Danach in der LXC prüfen: `ls -l /dev/net/tun` sollte
existieren, dann `docker compose up -d --build` erneut ausführen.
`proxmox/install.sh` setzt das bei einer automatisierten Neuinstallation ab
sofort selbst.

## Updates einspielen

Statt bei jedem Update ein ZIP hoch- und runterzuladen, per Git aktualisieren
— danach reicht ein `git pull` auf der LXC.

### Erstsetup (einmalig)

1. Privates Repo bei GitHub/GitLab anlegen (z.B. `macht-iot/mikrotik-fleet-manager`).
2. Lokal auf deinem Mac im Projektordner:
   ```bash
   git init
   git add .
   git commit -m "Initial commit"
   git branch -M main
   git remote add origin git@github.com:<dein-account>/mikrotik-fleet-manager.git
   git push -u origin main
   ```
   `.gitignore` ist schon vorhanden und schließt `.env`, `node_modules`,
   `__pycache__`, `dist` und `*.db` aus — Secrets landen also nie im Repo.
3. Auf der LXC das bisherige `/root/mikrotik-fleet-manager2` (o.ä.) EINMALIG
   durch einen echten Git-Checkout ersetzen. Deine bestehende `.env` bleibt
   erhalten, da sie nicht Teil des Repos ist:
   ```bash
   cd /root
   cp mikrotik-fleet-manager2/.env /root/env-backup
   mv mikrotik-fleet-manager2 mikrotik-fleet-manager2.bak   # Sicherheit, kann später gelöscht werden
   git clone git@github.com:<dein-account>/mikrotik-fleet-manager.git mikrotik-fleet-manager2
   cp /root/env-backup mikrotik-fleet-manager2/.env
   ```
   Für den `git clone` per SSH braucht die LXC einen eigenen SSH-Key mit
   Lese-Zugriff aufs Repo (Deploy-Key bei GitHub/GitLab anlegen — reicht mit
   Read-only-Rechten). Alternativ HTTPS mit Personal-Access-Token.

### Laufender Workflow

Auf dem Mac (oder wo auch immer weitergebaut wird): committen und pushen wie
gewohnt.

Auf der LXC, für jedes Update:

```bash
cd /root/mikrotik-fleet-manager2
bash scripts/update.sh
```

Das Script (`scripts/update.sh`) macht `git pull`, warnt, falls ein Update
neue Variablen in `.env.example` eingeführt hat, die in deiner lokalen `.env`
noch fehlen (genau das Szenario, das beim Cloudflare-Tunnel-Feature mit
`INTERNAL_API_TOKEN` passiert ist), und baut/startet danach
`docker compose up -d --build` neu. Nur Container mit geänderten Images
werden neu gebaut — Docker cached den Rest.

Für automatisierte Nightly-Updates ließe sich das Script auch per `cron`
einplanen; angesichts der Größe der Codebasis empfehle ich aber, Updates
bewusst manuell anzustoßen, statt sie unbeaufsichtigt laufen zu lassen.

## Netzwerkvoraussetzungen

- Für lokale MNDP-Discovery (Staging, Geräte im selben Netz) sollte die LXC im
  **Management-VLAN** hängen (UDP 5678, Broadcast).
- Für Fernzugriff: UDP `WG_LISTEN_PORT` (Standard 51820) muss von außen erreichbar
  sein (Portfreigabe am Router/Proxmox-Host).
- Ausgehender HTTPS-Zugriff zu `upgrade.mikrotik.com` für automatischen
  Firmware-Download (optional, sonst manueller Upload).
- RouterOS-API-SSL (TCP 8729) bzw. SSH (TCP 22) muss von der LXC zu den Geräten
  erreichbar sein — entweder direkt (LAN) oder über den WireGuard-Tunnel (Fernzugriff).

## Projektstruktur

```
backend/    FastAPI-App, SQLAlchemy-Modelle, Celery-Worker, RouterOS-/WireGuard-Integration
frontend/   React/Vite-Oberfläche im Macht-IoT-Design
proxmox/    Proxmox-LXC-Installer
docker-compose.yml
```

## Entwicklungsstatus

Voll funktionsfähiges Grundgerüst mit vollständig implementierter Kernlogik für
Provisionierung (lokal + Fernzugriff), VLAN-Rollout, Firmware-Rollout/Rollback,
Rollout-Manager und RMA-Workflow. LDAP/OIDC-Login und verteiltes Polling bei sehr
großen Flotten (>500 Geräte) sind als nächste Ausbaustufen in ARCHITECTURE.md
Abschnitt 10 vorgesehen.
