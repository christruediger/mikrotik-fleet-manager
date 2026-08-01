#!/usr/bin/env bash
#
# MikroTik Fleet Manager — Proxmox LXC Installer
#
# Auf dem PROXMOX-HOST (nicht in einer LXC/VM) ausführen. Legt eine Debian-12-LXC
# an, installiert Docker, kopiert den Projekt-Stack hinein und startet ihn per
# docker compose. Stil und Ablauf angelehnt an die bekannten
# community-scripts.github.io Proxmox-Helper-Scripts.
#
# Nutzung:
#   bash install.sh
#
# Umgebungsvariablen (optional, vor dem Aufruf setzen, um Defaults zu überschreiben):
#   CTID              Container-ID (Default: nächste freie ID)
#   HOSTNAME          Hostname der LXC (Default: mikrotik-fleet-manager)
#   DISK_SIZE_GB      Diskgröße in GB (Default: 20)
#   RAM_MB            RAM in MB (Default: 4096)
#   CORES             CPU-Kerne (Default: 2)
#   BRIDGE            Proxmox-Netzwerkbridge, MUSS im Management-VLAN der
#                     MikroTik-Geräte liegen, damit MNDP-Discovery funktioniert
#                     (Default: vmbr0)
#   VLAN_TAG          Optionaler VLAN-Tag für die Bridge (leer = kein Tag)
#   STORAGE           Proxmox-Storage für Rootdisk (Default: local-lvm)
#   TEMPLATE_STORAGE  Storage für LXC-Templates (Default: local)
#   SOURCE_DIR        Lokaler Pfad zum mikrotik-fleet-manager-Projektordner,
#                      falls dieses Script NICHT aus dem geklonten Repo heraus
#                      aufgerufen wird (Default: Verzeichnis über diesem Script)

set -euo pipefail

# Dieses Script muss auf dem PROXMOX-VE-HOST laufen (nicht innerhalb einer LXC!),
# weil es die LXC per `pct create` selbst anlegt. Klare Fehlermeldung statt
# kryptischem "command not found", falls es versehentlich in einer Container-
# Konsole aufgerufen wird.
if ! command -v pvesh >/dev/null 2>&1 || ! command -v pct >/dev/null 2>&1; then
  echo "FEHLER: 'pvesh'/'pct' wurden nicht gefunden." >&2
  echo "Dieses Script legt die LXC selbst an und muss deshalb auf dem" >&2
  echo "Proxmox-VE-HOST ausgeführt werden (SSH auf die Proxmox-Weboberfläche/-Shell)," >&2
  echo "NICHT in der Konsole einer bereits existierenden LXC." >&2
  echo >&2
  echo "Hast du die LXC bereits manuell angelegt und bist gerade darin eingeloggt?" >&2
  echo "Dann brauchst du dieses Script nicht — folge stattdessen dem Abschnitt" >&2
  echo "'Manuelle Installation (LXC bereits vorhanden)' in README.md." >&2
  exit 1
fi

CTID="${CTID:-$(pvesh get /cluster/nextid)}"
HOSTNAME="${HOSTNAME:-mikrotik-fleet-manager}"
DISK_SIZE_GB="${DISK_SIZE_GB:-20}"
RAM_MB="${RAM_MB:-4096}"
CORES="${CORES:-2}"
BRIDGE="${BRIDGE:-vmbr0}"
VLAN_TAG="${VLAN_TAG:-}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
SOURCE_DIR="${SOURCE_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"

echo "== MikroTik Fleet Manager Installer =="
echo "CTID:        $CTID"
echo "Hostname:    $HOSTNAME"
echo "Bridge:      $BRIDGE ${VLAN_TAG:+(VLAN $VLAN_TAG)}"
echo "Quellordner: $SOURCE_DIR"
echo

if [ ! -f "$SOURCE_DIR/docker-compose.yml" ]; then
  echo "FEHLER: docker-compose.yml nicht in $SOURCE_DIR gefunden. SOURCE_DIR setzen." >&2
  exit 1
fi

# 1. Debian-12-Template sicherstellen
TEMPLATE="debian-12-standard_12.7-1_amd64.tar.zst"
if ! pveam list "$TEMPLATE_STORAGE" | grep -q "$TEMPLATE"; then
  echo "-- Lade Debian-12-Template herunter..."
  pveam update
  pveam download "$TEMPLATE_STORAGE" "$TEMPLATE"
fi

# 2. LXC anlegen (unprivilegiert, mit nesting für Docker)
echo "-- Erstelle LXC $CTID..."
NET_CONFIG="name=eth0,bridge=$BRIDGE,ip=dhcp"
if [ -n "$VLAN_TAG" ]; then
  NET_CONFIG="${NET_CONFIG},tag=${VLAN_TAG}"
fi

pct create "$CTID" "${TEMPLATE_STORAGE}:vztmpl/${TEMPLATE}" \
  --hostname "$HOSTNAME" \
  --cores "$CORES" \
  --memory "$RAM_MB" \
  --swap 512 \
  --rootfs "${STORAGE}:${DISK_SIZE_GB}" \
  --net0 "$NET_CONFIG" \
  --unprivileged 1 \
  --features nesting=1,keyctl=1 \
  --onboot 1

# Der `worker`-Container braucht /dev/net/tun (WireGuard-Overlay, siehe
# ARCHITECTURE.md Abschnitt 11). Unprivilegierte LXCs bekommen dieses Device
# nicht automatisch — ohne diese zwei Zeilen schlägt `docker compose up` beim
# worker-Container später mit "error gathering device information while
# adding custom device /dev/net/tun: no such file or directory" fehl.
modprobe tun 2>/dev/null || true
cat >> "/etc/pve/lxc/${CTID}.conf" << 'EOF'
lxc.cgroup2.devices.allow: c 10:200 rwm
lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file 0 0
EOF

pct start "$CTID"
echo "-- Warte auf Netzwerk..."
sleep 8

# 3. Docker + Compose-Plugin in der LXC installieren
pct exec "$CTID" -- bash -c '
  set -e
  apt-get update
  apt-get install -y ca-certificates curl gnupg
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
'

# 4. Projektdateien in die LXC kopieren
echo "-- Kopiere Projektdateien in die LXC..."
TMP_ARCHIVE="/tmp/mfm-src-$$.tar.gz"
tar --exclude='node_modules' --exclude='.git' --exclude='__pycache__' -czf "$TMP_ARCHIVE" -C "$SOURCE_DIR" .
pct push "$CTID" "$TMP_ARCHIVE" /root/mfm-src.tar.gz
pct exec "$CTID" -- bash -c 'mkdir -p /opt/mikrotik-fleet-manager && tar -xzf /root/mfm-src.tar.gz -C /opt/mikrotik-fleet-manager && rm /root/mfm-src.tar.gz'
rm -f "$TMP_ARCHIVE"

# 5. .env mit generierten Secrets anlegen, falls noch nicht vorhanden
#    (inkl. WireGuard-Serverschlüsselpaar für den Fernzugriffs-Hub, siehe
#    ARCHITECTURE.md Abschnitt 11 — WG_PUBLIC_ENDPOINT muss danach noch
#    manuell in .env auf die öffentliche Adresse des Standorts gesetzt werden).
pct exec "$CTID" -- bash -c '
  set -e
  apt-get install -y --no-install-recommends wireguard-tools >/dev/null
  cd /opt/mikrotik-fleet-manager
  if [ ! -f .env ]; then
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
  fi
'

# 6. Stack starten
echo "-- Starte docker compose Stack..."
pct exec "$CTID" -- bash -c 'cd /opt/mikrotik-fleet-manager && docker compose up -d --build'

LXC_IP=$(pct exec "$CTID" -- hostname -I | awk '{print $1}')

echo
echo "== Installation abgeschlossen =="
echo "LXC-ID:    $CTID"
echo "LXC-IP:    $LXC_IP"
echo "Frontend:  http://${LXC_IP}:8080"
echo "API-Docs:  http://${LXC_IP}:8000/docs"
echo
echo "Zugangsdaten für den ersten Login stehen in /opt/mikrotik-fleet-manager/.env"
echo "(INITIAL_ADMIN_EMAIL / INITIAL_ADMIN_PASSWORD) — bitte nach dem ersten Login ändern."
echo
echo "WICHTIG: Damit MAC-basierte Auto-Provisionierung per MNDP funktioniert, muss"
echo "die Bridge '$BRIDGE' ${VLAN_TAG:+mit VLAN-Tag $VLAN_TAG }im Management-VLAN"
echo "deiner MikroTik-Geräte liegen (Broadcast-Erreichbarkeit erforderlich)."
echo
echo "WICHTIG für Fernzugriff (Geräte übers Internet, nicht im selben VLAN):"
echo "  1. UDP-Port 51820 (WG_LISTEN_PORT) an dieser LXC-IP ($LXC_IP) am Router/"
echo "     Proxmox-Host nach außen freigeben."
echo "  2. In /opt/mikrotik-fleet-manager/.env WG_PUBLIC_ENDPOINT auf die von"
echo "     außen erreichbare Adresse setzen (z.B. vpn.deinefirma.de:51820),"
echo "     danach: docker compose up -d --build (Neustart des Workers)."
echo "  WG-Serverschlüssel und Boot-Bootstrap-Token wurden bereits automatisch"
echo "  generiert und stehen in derselben .env."
echo
echo "Cloudflare Tunnel (Alternative/Ergänzung zur Portfreigabe):"
echo "  Der cloudflared-Sidecar läuft bereits mit, ist aber standardmäßig"
echo "  inaktiv. Tunnel in Cloudflare Zero Trust anlegen und Token unter"
echo "  http://${LXC_IP}:8080/settings eintragen — siehe README.md."
