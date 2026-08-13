# MikroTik Fleet Manager — Architektur

Ein selbst gehostetes, mandantenfähiges Management-Tool für MikroTik-Infrastrukturen
(Router, Switches, Wireless-APs), ausgelegt auf 100+ Geräte über mehrere Kunden hinweg.
Läuft als Docker-Compose-Stack in einer Proxmox-LXC, analog zu einem HA-Monitoring-Setup.

## 1. Grobarchitektur

```
                         ┌─────────────────────────┐
                         │   Frontend (React/Vite)  │
                         │   nginx :443              │
                         └──────────────┬────────────┘
                                         │ /api (proxy)
                         ┌──────────────▼────────────┐
                         │   Backend API (FastAPI)    │
                         │   JWT-Auth, Tenant-Scoping  │
                         └───┬──────────┬─────────┬───┘
                              │          │         │
                    ┌─────────▼──┐ ┌─────▼────┐ ┌──▼──────────┐
                    │ PostgreSQL │ │  Redis   │ │ Celery Worker │
                    │ (Daten)    │ │ (Broker) │ │ (Polling,     │
                    └────────────┘ └──────────┘ │ Discovery,    │
                                                  │ Rollouts)     │
                                                  └──────┬────────┘
                                                          │ RouterOS API/REST,
                                                          │ SSH, MNDP (UDP 5678)
                                                  ┌───────▼────────┐
                                                  │  MikroTik-Geräte │
                                                  └─────────────────┘
```

Zustandslose Backend/Frontend-Container, alle Nutzdaten in Postgres, Hintergrundjobs
(Polling, Discovery, Firmware-Rollouts) laufen als Celery-Tasks über Redis als Broker.
Diese Architektur ist von Anfang an auf Skalierung ausgelegt — weitere Celery-Worker
können horizontal hinzugefügt werden, wenn die Gerätezahl wächst.

## 2. Mandantenmodell (Multi-Tenancy)

Eine Instanz, mehrere **Organisationen** (Kunden). Jede Ressource (Site, Device, VLAN,
Firmware-Job, User) hängt an genau einer `organization_id`. Ein Row-Level-Scoping in
`app/deps.py` sorgt dafür, dass jede Query automatisch auf die Organisation(en) des
angemeldeten Nutzers eingeschränkt wird. Es gibt zusätzlich eine globale
`platform_admin`-Rolle (du), die orgübergreifend sieht.

Rollen pro Organisation: `org_admin`, `netadmin` (voller Gerätezugriff), `viewer`
(read-only, z. B. für Kunden-Stakeholder).

## 3. Datenmodell (Kern-Entitäten)

- **organization** — Kunde/Mandant
- **user** — gehört zu einer oder mehreren Organisationen (m:n über `org_membership`
  mit Rolle), lokale Auth + optional TOTP
- **site** — physischer Standort eines Kunden (Adresse, Geo-Koordinaten optional)
- **placement** — konkreter Einbauort innerhalb eines Standorts (Rack, Etage, Raum,
  Mast/Pole für Outdoor-APs) — jedes Gerät MUSS einer `placement` zugeordnet sein
- **device** — MikroTik-Gerät: Identity, Modell, Seriennummer, MAC (Primärschlüssel für
  Discovery), aktuelle RouterOS-Version, Management-IP/Verbindungsmethode
  (API/API-SSL/SSH), Status (online/offline/provisioning/degraded), `placement_id`
- **device_group** — freie Gruppierung (z. B. "Alle APs Standort München") für
  Bulk-Aktionen (VLAN-Rollout, Firmware-Rollout)
- **vlan** — VLAN-Katalog pro Organisation/Site (VLAN-ID, Name, Zweck/Farbe)
- **device_port** — physische/logische Interfaces eines Geräts
- **vlan_assignment** — verknüpft `device_port` ↔ `vlan` (tagged/untagged/PVID),
  historisiert für Audit & Rollback
- **firmware_version** — gecachte RouterOS-Versionen (Channel: stable/long-term/
  testing), lokal vorgehaltene `.npk`-Dateien (Auto-Download + manueller Upload)
- **rollout_job** — Firmware- oder Config-Rollout auf eine `device_group`: Strategie
  (Canary-Anzahl, Wartezeit, Health-Check-Kriterium), Status pro Gerät, automatischer
  Rollback bei Fehlschlag
- **device_snapshot** — Backup/Export (`/system backup` + `/export`) vor jedem Update,
  Basis für Rollback
- **topology_link** — Kante zwischen zwei Geräten/Ports (Uplink-Beziehung), gespeist aus
  MNDP/LLDP/CDP-Discovery + manueller Korrektur, Grundlage der Topology-Map
- **discovery_event** — rohe MNDP/Boot-Provisioning-Events, bevor ein Gerät final
  zugeordnet ist
- **audit_log** — jede schreibende Aktion (wer, was, wann, an welchem Gerät)

## 4. Provisionierung neuer Geräte (Kombination aller drei Mechanismen)

1. **Manuelle Vorregistrierung**: Netzwerktechniker trägt MAC + Ziel-`placement` +
   Ziel-`device_group`/Config-Template vorab im Tool ein → Status `pending`.
2. **L2-Discovery (MNDP)**: Der `mndp_listener`-Service lauscht auf UDP 5678 im
   Management-VLAN und empfängt die MikroTik Neighbor Discovery Broadcasts
   unkonfigurierter Geräte (Werksidentity "MikroTik", Default-IP oder nur
   link-local/MAC erreichbar). Treffer wird mit `pending`-Einträgen per MAC
   gematcht.
3. **Zero-Touch Boot-Script**: Für Standorte ohne L2-Erreichbarkeit vom Server aus wird
   optional ein kleines RouterOS-Script (`/system script` + `/system scheduler` on
   first boot, per Netinstall-Konfigurationsdatei vorinstalliert) genutzt, das sich
   aktiv beim Backend meldet (HTTPS-Callback mit MAC + Werks-Token).
4. Sobald ein Match gefunden ist, übernimmt `provisioning_service`:
   - Verbindung per MAC-Telnet/API (Default-Zugang) oder Callback-Session
   - Setzt `/system identity` = konfigurierter Gerätename (wird direkt aufs Gerät
     geschrieben, sichtbar in Winbox/RouterOS)
   - Wendet Basis-Härtung an (neues Passwort, deaktiviert unnötige Dienste,
     aktiviert API-SSL)
   - Wendet VLAN-Template der Zielgruppe an
   - Setzt Status auf `active`, erzeugt initialen `device_snapshot`

## 5. VLAN-Rollout

VLANs werden pro Organisation/Site katalogisiert. Über die UI wird ein VLAN (oder ein
VLAN-Set) einer `device_group` zugewiesen ("gemeinsamer VLAN-Rollout") → erzeugt einen
`rollout_job` vom Typ `config`, der pro Gerät die Portzuordnung über die RouterOS-API
setzt, mit Trockenlauf-Vorschau (Diff) und demselben Snapshot/Rollback-Mechanismus wie
Firmware-Rollouts.

## 6. Firmware-Rollout mit Rollback

1. Backend lädt bei Bedarf `.npk` automatisch von `upgrade.mikrotik.com` (mit lokalem
   Cache in Postgres/Objektspeicher), alternativ manueller Upload.
2. `rollout_job` wird auf einer `device_group` gestartet mit Canary-Parametern
   (z. B. "erst 2 Geräte, dann 10 Minuten warten, dann Rest").
3. Pro Gerät: `device_snapshot` (Backup + Export) → Upload `.npk` → Reboot → Health-Check
   (Ping + API erreichbar + Interfaces up) innerhalb Timeout.
4. Schlägt der Health-Check fehl oder bleibt das Gerät nicht erreichbar → automatischer
   Rollback: vorheriges RouterOS-Backup wird zurückgespielt (`/system backup load`)
   bzw. bei reinen Config-Änderungen der vorherige Export erneut angewendet; Job wird
   pausiert, Canary-Phase wird nicht fortgesetzt, Alarm im Dashboard + optional Webhook
   an bestehendes Monitoring.

## 7. Topology-Map

`topology_service` kombiniert MNDP-Nachbarschaftsdaten sowie (falls aktiviert) LLDP/CDP
von RouterOS ("/ip neighbor") zu `topology_link`-Einträgen. Die Frontend-Topology-Map
(reactflow) rendert Geräte als Knoten (gruppiert nach Site/Placement) und Uplinks als
Kanten; manuelle Korrektur/Fixierung einzelner Links ist möglich, da Discovery nicht
immer 100 % zuverlässig ist (z. B. bei VLAN-getrennten Managementnetzen).

## 8. Sicherheit

- JWT (kurze Lebensdauer) + Refresh-Token, optional TOTP-2FA
- Passwörter der MikroTik-Geräte werden verschlüsselt (Fernet, Key aus ENV/Vault)
  gespeichert, nie im Klartext geloggt
- API-Zugriff auf Geräte ausschließlich über API-SSL (Port 8729) wo verfügbar, SSH als
  Fallback mit Host-Key-Pinning
- Audit-Log für alle schreibenden Aktionen, unveränderlich (append-only)
- Rollen-basierte Rechte pro Organisation, kein Cross-Tenant-Zugriff

## 9. Deployment

Docker-Compose-Stack (Postgres, Redis, Backend, Celery-Worker, Celery-Beat, Frontend/
nginx) in einer Proxmox-LXC. `proxmox/install.sh` erstellt die LXC (Debian 12, Docker),
klont/kopiert den Stack und startet ihn — analog zu gängigen Proxmox-Helper-Scripts.

## 10. Erweiterungspfad (nicht Teil des MVP, aber vorgesehen)

- LDAP/OIDC-Login (Auth-Layer ist bereits austauschbar gebaut)
- Wireless-spezifische Ansichten (CAPsMAN-Übersicht, Client-Zahlen, Signalqualität)
- Webhook/Integration in bestehendes HA-Monitoring (Alarme, Zustände)

---

# Phase 2 — Fernzugriff übers Internet, Rollout-Manager, RMA & Rebranding

Die folgenden Abschnitte beschreiben die Erweiterung von einem LAN-gebundenen Tool zu
einem Fleet-Manager, der Geräte über beliebige Standorte im Internet verwaltet — inkl.
Rollout für 300+ Geräte an einem Tag (Krankenhaus-Szenario) und UniFi-Controller-artigem
Funktionsumfang.

## 11. Fernzugriff: WireGuard-"Dial-Home"-Overlay

**Problem:** MNDP-Discovery und direkter API/SSH-Zugriff funktionieren nur, wenn Server
und Gerät im selben L2-Segment hängen. Für Standorte übers Internet (z. B. ein
Krankenhaus, das nicht im Management-VLAN der Zentrale hängt) braucht es einen anderen
Mechanismus, der auch hinter NAT/Firewalls funktioniert.

**Lösung:** Jedes Gerät bekommt bei der Provisionierung ein WireGuard-Interface mit
einem vom Server generierten Schlüsselpaar und baut aktiv (`persistent-keepalive`, vom
Gerät ausgehend) einen Tunnel zu einem zentralen **VPN-Hub** auf, der auf dem
Proxmox-Host mit öffentlich erreichbarer UDP-Portfreigabe (Standard 51820) läuft. Da die
Verbindung vom Gerät initiiert wird, ist keine Portfreigabe am Kundenstandort nötig.

- Overlay-Subnetz: konfigurierbar (Default `10.77.0.0/16`), jedes Gerät bekommt eine
  feste `/32`-Adresse aus einem einfachen sequenziellen Pool (`app/services/ip_pool.py`).
- Der Hub läuft im `worker`-Container (der ohnehin `network_mode: host` nutzt, siehe
  Abschnitt 9/Deployment) mit `NET_ADMIN`-Capability und verwaltet das `wg0`-Interface
  direkt über die `wg`/`wg-quick`-CLI (`app/services/wireguard_hub.py`).
- **Provisionierung läuft für beide Rollout-Wege identisch ab** (siehe Abschnitt 4):
  entweder im Staging-Netz (L2, siehe Abschnitt 12) oder direkt am Zielstandort über den
  öffentlich erreichbaren Zero-Touch-Boot-Callback-Endpunkt. In beiden Fällen wird als
  letzter Provisioning-Schritt das WireGuard-Interface aufs Gerät geschrieben; danach
  läuft jeglicher weiterer Zugriff (Polling, VLAN-/Firmware-Rollout) über die
  Overlay-IP statt über die lokale Management-IP.
- `Device.connectivity_mode` unterscheidet `lan_direct` (klassisch, gleiches VLAN) und
  `wireguard_overlay` (Fernzugriff) — der RouterOS-Client (`routeros_client.py`) braucht
  dafür keine Änderung, da er ohnehin nur eine IP+Port anspricht (jetzt eben die
  Overlay-IP statt der lokalen IP).
- Health-Check/Monitoring erkennt zusätzlich den WireGuard-Handshake-Zeitstempel
  (`wg show wg0 dump`) als zweites Signal neben dem API-Ping — so lässt sich
  unterscheiden zwischen "Tunnel down" (Gerät/Internet am Standort weg) und "Tunnel up,
  RouterOS-API antwortet nicht" (Gerät intern gestört).

## 12. Staging/Rollout-Manager (schnelle Masseninbetriebnahme, z. B. 300 HAP AX)

Zwei unterstützte Wege, die sich kombinieren lassen:

1. **Staging-Workflow (empfohlen, Standardfall):** Geräte hängen vor dem Versand kurz in
   einem Büro-/Lager-Netz (klassische MNDP-Discovery wie in Abschnitt 4). Der neue
   **Rollout-Manager** (`/rollout-manager` im Frontend) zeigt alle im Staging-Netz
   erkannten, noch nicht zugeordneten Geräte live an. Der Techniker markiert sie in
   einem Rutsch, vergibt ein Namensschema (`HAP-AX-{seq:03d}`), wählt Zielkunde/Site/
   VLAN-Template/Gerätegruppe — ein Klick auf "Alle jetzt ausrollen" provisioniert alle
   ausgewählten Geräte parallel (Celery-Gruppe, ein Task pro Gerät) inkl. WireGuard-Setup.
   Die Geräte werden anschließend verschickt und funktionieren am Zielstandort, sobald
   sie an einen Internetanschluss gehängt werden — keine Vor-Ort-Konfiguration nötig.
2. **0-Touch ab Werk (Zusatzoption für Geräte ohne Staging):** Der bereits vorhandene
   `POST /api/discovery/boot-callback`-Endpunkt (Abschnitt 4, Punkt 3) ist jetzt über das
   Internet erreichbar. Ein auf dem Gerät vorinstalliertes Boot-Script (z. B. per
   Netinstall/Golden-Image vor Auslieferung aufgespielt) meldet sich beim ersten Boot mit
   MAC + einem geteilten Bootstrap-Token; matched das gegen eine Vorregistrierung, läuft
   derselbe Provisioning-Flow wie beim Staging, nur ohne vorherigen L2-Kontakt.

Beide Wege münden im selben `provisioning.py`, sodass Firmware-Rollout, VLAN-Rollout,
Monitoring etc. identisch funktionieren, unabhängig vom Onboarding-Weg.

## 13. Multi-Site-Dashboard, Klick-bunte VLAN-Zuweisung, Port-Tracking, RMA

Angelehnt an den gewünschten Funktionsumfang eines UniFi-Controllers:

- **Multi-Site-Dashboard:** `/api/dashboard/overview` aggregiert Status (OK/Warnung/
  Down), Geräteanzahl und letzte Aktivität je Site — Kartenansicht im Stil des
  bestehenden "Mächtigen Monitoring".
- **Klick-bunte VLAN-Zuweisung:** Jedes Gerät bekommt eine visuelle Port-Matrix (statt
  nur Bulk-Rollout per Formular) — farbige Kacheln je Port, Klick öffnet eine
  VLAN-Auswahl, Änderung wird sofort über die RouterOS-API gesetzt und im Audit-Log
  vermerkt. Farben kommen aus dem VLAN-Katalog (`Vlan.color`).
- **Port-Nachverfolgung:** Das Polling liest zusätzlich die Bridge-Host-Tabelle
  (`/interface/bridge/host`) und ARP-Tabelle (`/ip/arp`) aus und speichert, welche
  MAC/IP wann auf welchem Port zuletzt gesehen wurde (`PortClientObservation`) — Klick
  auf einen Port zeigt aktuelle und historische Clients.
- **Backup & Austauschgeräte-Workflow (RMA):** Fällt ein Gerät aus, registriert der
  Techniker das Ersatzgerät (MAC) und verknüpft es über "Gerät ersetzen" mit dem
  defekten Gerät. Der Service `rma_service.py` spielt die letzte bekannte
  Konfiguration (Identity, VLAN-Zuweisungen, WireGuard-Peer, Platzierung,
  Gruppenzugehörigkeit) automatisch auf das neue Gerät und markiert das alte als
  `decommissioned`. Kein manuelles Nachkonfigurieren vor Ort nötig.

## 14. Design-System "Macht IoT"

Übernommen aus macht.gmbh/2026 und dem bestehenden "Mächtigen Monitoring"
(monitoringnew.macht.gmbh), 1:1 als CSS-Variablen im Frontend:

```
--bg: #0b1014        --panel: #151c22      --panel2: #1e2830
--border: #2a363f     --text: #e6ecef       --muted: #8a9aa5
--accent: #2aa198     --accent2: #3fd8cc
--ok: #3ecf8e          --warn: #f5b13f       --down: #f55f5f
```

Logo: das bekannte gefaltete "M"-Mark (zwei Polygone, mono + Akzentfarbe), gleiche
Wortmarke "Mächtige Flotte · MACHT IOT · NETWORK ENGINEERS" nach dem Muster
"Mächtiges Monitoring · MACHT IOT · SMART HOME ENGINEERS". Große, selbstbewusste
Headline-Typografie auf Login/Dashboard (im Stil der Website), sonst funktionales
dunkles Dashboard-UI mit farbigen Status-Rahmen an Karten, wie im bestehenden
Monitoring-Tool.

## 15. Cloudflare-Tunnel (Zugriff von außen, UI-gesteuert)

Wie im bestehenden "Mächtigen Monitoring" lässt sich der Zugriff von außen
alternativ zur klassischen Portfreigabe/WireGuard-Route auch per Cloudflare
Tunnel realisieren — komplett per Settings-Toggle in der Web-UI verwaltet,
ohne dass Nutzer manuell `cloudflared` auf der LXC starten müssen.

**Bausteine:**

- `cloudflared_settings` (Singleton-Tabelle): `enabled` (bool),
  `tunnel_token_encrypted` (Fernet-verschlüsselt, wie Geräte-Passwörter),
  `connector_running` (vom Sidecar zuletzt gemeldeter Ist-Zustand),
  `last_error`.
- `GET/PUT /api/settings/cloudflared` — nur für `platform_admin` (siehe
  `deps.require_platform_admin`), liefert/setzt Soll-Zustand + Token; das
  Token wird nie im Klartext zurückgegeben (nur `token_configured: bool`).
- `/api/internal/*` — **bewusst getrennter Router**, NICHT Teil der
  öffentlichen API-Fläche. Liefert das entschlüsselte Token im Klartext an
  den Sidecar zurück, daher ausschließlich über das interne Docker-Netzwerk
  erreichbar (kein Ingress-/Compose-Port nach außen) und zusätzlich per
  gemeinsamem `X-Internal-Token`-Header (`INTERNAL_API_TOKEN`, getrennt vom
  JWT-Auth-System) abgesichert:
  - `GET /api/internal/cloudflared/desired-state` → `{enabled, tunnel_token}`
  - `POST /api/internal/cloudflared/status` → Sidecar meldet
    `{running, last_error}` zurück, landet in `connector_running`/`last_error`.
- **`cloudflared`-Sidecar-Container** (`deployment/cloudflared/`): eigenes,
  schlankes Python-Image mit dem `cloudflared`-Binary. Ein kleiner
  Supervisor (`supervisor.py`) pollt alle 15s den Soll-Zustand und
  startet/stoppt `cloudflared tunnel run --token <token>` als Subprozess
  entsprechend. Bewusst **kein Docker-Socket-Zugriff**, kein `NET_ADMIN`,
  keine eingehenden Ports — nur eine ausgehende HTTPS-Verbindung zu
  Cloudflare plus Polling gegen das interne Backend-API.
- Frontend: `/settings` (nur im Nav-Menü für Plattform-Admins sichtbar)
  zeigt Live-Status (aus/wartet/verbunden, inkl. Fehlertext), Token-Eingabe
  und den Aktiv-Schalter; pollt alle 10s.

Damit bleibt die Trennung sauber: Das öffentlich erreichbare Frontend/Backend
kennt das Tunnel-Token nur verschlüsselt in der DB, der einzige Ort, an dem es
entschlüsselt existiert, ist die kurzlebige interne Antwort an den Sidecar —
der wiederum keinerlei Zugriff auf Docker, Host oder andere Container hat.

## 16. Team-/Nutzerverwaltung (Rollen pro Organisation)

Das Rollenmodell (`OrgRole`: `org_admin`/`netadmin`/`viewer`, in
`app/models/org.py`, durchgesetzt via `deps.require_role`) existierte bereits
im Datenmodell, aber ohne Verwaltungsoberfläche. Ergänzt:

- **Rollen (UI-Bezeichnung):** Admin (`org_admin`, volle Kontrolle inkl.
  Nutzerverwaltung), Techniker (`netadmin`, Geräte/VLANs/Rollouts/
  Provisionierung, keine Nutzerverwaltung), Read-only (`viewer`, nur ansehen).
- **Endpoints** (`app/routers/orgs.py`, alle org-admin-gated über
  `_require_org_admin`): `GET /{org_id}/members` (Liste),
  `PATCH /{org_id}/members/{membership_id}` (Rolle ändern),
  `DELETE /{org_id}/members/{membership_id}` (entfernen),
  `POST /{org_id}/members/{membership_id}/reset-password` (Einmal-Passwort
  neu erzeugen). `POST /{org_id}/invite` erzeugt bei neuen Nutzern ein
  zufälliges Einmal-Passwort (`security.generate_temp_password`) und gibt es
  **einmalig** in der API-Antwort zurück — es gibt (noch) keinen
  SMTP-/E-Mail-Versand, der einladende Admin muss es außerhalb des Tools
  weitergeben.
- **Schutz vor Aussperrung:** Der letzte verbleibende `org_admin` einer
  Organisation kann weder degradiert noch entfernt werden
  (`_count_org_admins`-Check in beiden Endpoints).
- **Self-Service:** `POST /api/auth/change-password` erlaubt jedem
  eingeloggten Nutzer, sein eigenes Passwort zu ändern (verlangt aktuelles
  Passwort, Mindestlänge 8 Zeichen).
- **Audit-Log:** Einladen, Rollenänderung, Entfernen und Passwort-Reset
  werden über `services/audit.log_action` protokolliert (sichtbar unter
  `/audit`).
- **Frontend:** `/team` (Mitgliederliste, Einladen-Formular, Rolle per
  Dropdown ändern, Entfernen, Passwort zurücksetzen — Nav-Eintrag nur für
  `org_admin`/Plattform-Admin sichtbar) und `/account` (Passwort ändern,
  für jeden eingeloggten Nutzer sichtbar).

**Bekannte Grenzen (nächste Ausbaustufe):** kein E-Mail-Versand für Einladung/
Passwort-Reset (Einmal-Passwörter müssen manuell weitergegeben werden), keine
Frontend-Oberfläche für 2FA-Aktivierung (Backend-Endpoints `/api/auth/2fa/*`
existieren bereits, aber ungenutzt im Frontend).

## 17. WLAN-Verwaltung

Direkte Einzelkonfiguration je Access Point (kein CAPsMAN — bewusste
Design-Entscheidung, siehe unten), über die RouterOS-7-wifiwave2-API
(`/interface/wifi`), analog zum UniFi-Modell: der Controller (unser Tool)
entscheidet, jeder AP bekommt seine Konfiguration einzeln gepusht, kein AP
ist von einem anderen AP als "Master" abhängig.

**Datenmodell** (`app/models/wifi.py`):
- `WifiNetwork` — SSID-Vorlage pro Organisation (Name, SSID, Security-Modus,
  verschlüsselte Passphrase, optionale VLAN-Verknüpfung, Band, Hidden/
  Client-Isolation-Flags). Eine Vorlage kann auf beliebig vielen APs
  ausgerollt werden.
- `ApRadioConfig` — physische Funkeinstellungen eines Geräts pro Band
  (Kanal, Kanalbreite, Sendeleistung). Enthält bewusst `radio_interface_name`
  und `channel_band_string` als manuell zu pflegende Felder (z. B. "wifi2" /
  "5ghz-ax") statt automatischer Erkennung — RouterOS-Interface-Namen und
  Chipsatz-Bandstrings unterscheiden sich je Gerätemodell, ein falscher
  automatischer Rateversuch wäre riskanter als eine einmalige manuelle
  Ersteinrichtung pro Modell.
- `ApSsidAssignment` — welche SSID auf welchem AP aktiv sein soll.
- `FloorPlan` / `ApMapPosition` — Grundriss-Bild pro Standort + Pixel-Position
  je AP darauf (Basis der Drag&Drop-Karte im Frontend).
- `SiteWifiSettings` — Kanal-Pool pro Standort/Band für die Kanalplanung
  (Default eine verbreitete, meist unkritische Auswahl; bewusst kein
  hartkodiertes regulatorisches Kanal-Set, da Länder-/DFS-Vorschriften
  variieren — der Admin trägt die für seine Region zulässigen Kanäle ein).

**RouterOS-Anbindung** (`app/services/routeros_client.py`): `list_wifi_radios`,
`configure_wifi_interface` (SSID/Security/Datapath, physisch oder virtuelles
Multi-SSID-Interface via `master-interface`), `configure_wifi_channel`,
`disable_wifi_interface`, `remove_wifi_interface`. Property-Pfade entsprechen
RouterOS 7.15/7.16 (stable) — bei Abweichungen vor produktivem Rollout gegen
ein reales Gerät verifizieren (`/interface/wifi print detail`). Nur
wifiwave2-fähige Geräte unterstützt, nicht das alte `/interface/wireless`.

**Push-Ablauf** (`app/services/wifi_service.py` + `push_wifi_config_task` in
`app/tasks.py`, läuft wie jede RouterOS-Schreiboperation ausschließlich im
`worker`-Container): pro aktivem Radio wird zuerst der Kanal konfiguriert,
danach werden alle zugewiesenen, zum Band passenden SSIDs ausgerollt — die
erste direkt auf dem physischen Interface, weitere als virtuelle
Multi-SSID-Interfaces (`<radio>-vap1`, `<radio>-vap2`, ...). Fehler auf
einzelnen Radios/SSIDs brechen den restlichen Push nicht ab, sondern werden
gesammelt in `ApRadioConfig.last_push_error` gespeichert und im Frontend
angezeigt.

**Kanalplanung** (`plan_channels_for_site`): einfache Greedy-Heuristik auf
Basis der Grundriss-Pixel-Abstände zwischen AP-Positionen (kein Meter-Maß,
keine Kalibrierung) — APs mit vielen "nahen" Nachbarn werden zuerst
eingeplant und bekommen jeweils den ersten Kanal aus dem Standort-Pool, der
bei keinem bereits zugewiesenen nahen Nachbarn verwendet wird. Kein
vollständiger Graph-Färbungs-Optimierer und kein Spektrum-Scan — pusht die
berechneten Kanäle außerdem nicht automatisch aufs Gerät, sondern nur in die
Datenbank, damit der Admin das Ergebnis vor dem Rollout sieht.

**Frontend** (`/wifi`): SSID-Verwaltung, pro AP Radio-Konfiguration (Interface-
Name/Bandstring/Kanal/Breite) und SSID-Zuweisung per Klick-Chips, Grundriss-
Upload mit "AP anklicken → auf Karte loslassen"-Platzierung (vereinfachtes
Drag&Drop ohne zusätzliche Bibliothek), Button für automatische Kanalplanung.

**Bekannte Grenzen (nächste Ausbaustufe):** kein automatisches Aufräumen
verwaister virtueller Multi-SSID-Interfaces, wenn eine SSID-Zuweisung entfernt
wird (nächster Push überschreibt/ergänzt, löscht aber alte `-vapN`-Interfaces
nicht automatisch); kein Live-Client-Count/Signal-Stärke-Overlay auf der
Karte; Kanalplanung nutzt keine echten Scan-/Interferenzdaten.

## 18. Pflicht-Setup eigener Zugangsdaten beim ersten Login

`User.must_change_password` wird `True` gesetzt bei: initialem
Admin-Bootstrap (`app/main.py :: on_startup`), Einladung eines neuen Nutzers
mit automatisch generiertem Einmal-Passwort (`routers/orgs.py :: invite_user`)
und Admin-Passwort-Reset für ein Mitglied (`.../reset-password`). Die
Login-Antwort (`TokenResponse.must_change_password`) transportiert das Flag an
den Client.

`POST /api/auth/complete-setup` (neues Passwort + optional Name) ist bewusst
so gebaut, dass es **kein aktuelles Passwort** verlangt — der Nutzer hat sich
gerade erst per Login damit authentifiziert. Nutzbar nur, solange das Flag
gesetzt ist (sonst 400), damit dieser Weg nicht als Umgehung des normalen,
passwortpflichtigen `change-password`-Endpoints missbraucht werden kann. Nach
erfolgreichem Setup (oder normalem `change-password`) wird das Flag auf
`False` gesetzt.

Frontend: `RequireAuth` in `App.tsx` leitet bei gesetztem Flag zwingend auf
`/setup-account` um, egal welche Route ursprünglich angesteuert wurde — erst
nach abgeschlossenem Setup ist der Rest des Tools erreichbar.

**Nebenbei gefundener und gefixter Bug:** `UserOut.model_validate(user)` in
`routers/auth.py` crashte bei jedem `/api/auth/me`-Aufruf für einen Nutzer mit
mindestens einer Organisations-Mitgliedschaft (`ValidationError`, da
`User.memberships` rohe `OrgMembership`-ORM-Objekte liefert, deren Form nicht
zu `MembershipOut` passt — `organization_name` existiert dort nicht direkt).
Betraf jeden echten Login-Vorgang im Produktivbetrieb, nicht nur das neue
Setup-Feature. Gefixt durch einen `_user_out()`-Helper, der `UserOut` manuell
statt über automatische ORM-Attribut-Validierung baut.
