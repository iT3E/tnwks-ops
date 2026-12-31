# Home Assistant

Home Assistant runs on `homelab-wsl` from
`kubernetes/apps/home-automation/home-assistant/`. Its recorder writes to its
own CNPG cluster, `databases/home-assistant-pg` (database `home_assistant`).

## Access

There are two entry points, laid out like Jellyfin's. Neither has an
oauth2-proxy gate:

| URL | Path | Reachable from |
|---|---|---|
| `https://hass.tnwks.us` | Off the LAN: Cloudflare → tunnel → public ingress-nginx. On the LAN: the router's record → shared VIP → nginx-internal | anywhere |
| `https://hass.internal.tnwks.us` | MikroTik's `*.internal.tnwks.us` record → Windows portproxy → nginx-internal | the LAN |

Off the LAN, `hass.tnwks.us` is public DNS (Cloudflare, in Terraform:
`infrastructure/terraform/environments/prod/cloudflare/public-dns.tf`). On the
LAN the MikroTik answers the name itself ([Names under the
apex](../wsl/multi-site.md#names-under-the-apex)).

**New public hostnames and the MikroTik's cache:** the MikroTik caches "no such
name" answers for 30 minutes (the zone's SOA minimum), and Force-DNS redirects
mean everything on the LAN goes through that cache. If a hostname is looked up
in the moments before Terraform creates it, it stays unresolvable on the
LAN for up to half an hour. Run `/ip dns cache flush` on the router to clear
it.

HA authenticates users itself, with OIDC against the `tnwks-auth` Cognito pool
(hass-oidc-auth). oauth2-proxy can't front it: the Companion app's native API,
websocket and webhook calls never carry an oauth2-proxy session, and
exempting those paths would leave HA's API public anyway.

What follows from being internet-facing:

- **The break-glass local login is public.** The owner account (the HA login
  linked from the welcome screen) can be reached from anywhere, so it gets a
  long password and TOTP MFA (setup step 4).
- **No automatic IP bans.** HA's default enables banning but sets *Login
  attempts before ban* to unlimited, so nothing is ever banned. Keep it that
  way. Public clients now arrive with their real IP: the
  public ingress-nginx trusts cloudflared's `X-Forwarded-For` from the pod
  network. But every LAN client arrives as the Windows `netsh portproxy`, so a
  ban triggered from the LAN would lock out the whole LAN. Cognito handles the
  main login's brute-force protection.

## What's in git and what isn't

HA can't be fully declared in YAML. Since
[ADR-0010](https://github.com/home-assistant/architecture/blob/master/adr/0010-integration-configuration.md),
any integration that talks to a device or service is UI-only. Since 2026.8 the
HTTP server settings are too. So ownership is split:

| Git (`app/config/`, infra)                                 | The house content (files on the PVC, the household agent) | UI (`/config/.storage` on the PVC)                                 |
| ---------------------------------------------------------- | --------------------------------------------------------- | ------------------------------------------------------------------ |
| Core settings: name, location, units, time zone, URLs      | `packages/`: automations, helpers, templates              | Integrations: MQTT, Frigate, Telegram bot, Z-Wave JS, …            |
| Recorder, SSO (`auth_oidc`)                                | `dashboards/`: the YAML dashboards but Monitoring         | HTTP server: proxy trust, IP bans                                  |
| Third-party cards (`lovelace/resources/infra.yaml`)        | Our own cards: `www/tnwks-kitchen/`, `www/tnwks-security/` | Entity / device / area / floor / label registries                  |
| The Monitoring dashboard (`dashboards-infra/`)             | Our own integrations: `custom_components/kitchen_lists/`, `pacific_power_credits/` | Users, the Overview dashboard, energy settings |
| Custom integration and card versions (`helmrelease.yaml`)  | The lists of both: `house.yaml` in `lovelace/resources/` and `lovelace/dashboards/` | `automations.yaml`, `scripts.yaml`, `scenes.yaml` (the UI editors) |

The nightly kopiur snapshot of the volume is the only copy of the UI part and
of each change of the house content since its copy
([backups.md](../operations/backups.md)). Git can't rebuild them. Don't restore
one of HA's own backups in this pod. This is from the code of HA, not tried: it
first deletes the entries of `/config` one by one, and must fail at a file that
the pod mounts from git, with the entries before it gone.

### The house content

Since phase 7 of tnwks-coe effort 0013 the house content lives on the volume
`config-home-assistant-0`, and the household agent changes it there with the
file tools of HA-MCP ([HA-MCP route](#ha-mcp-route)). **A change of one of these
files in git has no effect on a running Home Assistant** (it only restarts the
pod). Git keeps the files until phase 8, as the source of the first copy. Where
this page names a file of the house content under `config/`, the live file has the
same path under `/config/`.

`prepare-config.sh` makes the copy in the init container, which mounts the files
of git at `/house`:

- **No mark** (`/config/.tnwks-house/copied`): it stages all files on the volume,
  gives each folder its place in one rename, and writes the mark last. A copy
  that stops halfway runs again at the next start. The app container starts
  only after the script ends well.
- **The mark is there:** it changes nothing in these folders, whatever is in git.
- **An empty folder**, as the old mounts left them, is removed and made again, so
  the user of Home Assistant (568) owns it.
- **A folder with other content and no mark** is never deleted: it moves to
  `/config/.tnwks-house/kept/<time>/`, and the copy of git takes its place. If it
  can't move, the script stops with an error and Home Assistant does not start.

To take a file of git again before phase 8, remove the mark and restart the pod.
All house folders then come from git, and the live ones go to `kept/`. Nothing
empties `kept/`.

`configuration.yaml` merges the files of `lovelace/resources/` (cards) and of
`lovelace/dashboards/` (dashboards). In each folder `infra.yaml` is from git,
read-only, and `house.yaml` is of the house. The names give the order, so an entry
of infra wins over one of the house with the same URL path.

**A restored volume.** The mark is a file on the volume, so it comes back with
the content.

- From before phase 7 there is no mark, and the house folders are empty or not
  there: the next start copies them from git, as they were at the merge or as git
  has them now. After phase 8 git has no copy, so such a snapshot (kopiur keeps
  monthly ones for 6 months) then needs the files of the last commit before
  phase 8.
- From after phase 7 the mark and the live content come back together, and git is
  not read.
- The standby site runs Home Assistant at 0 replicas, so no init container runs
  there: the weekly restore only mirrors the volume, with the mark. At a
  failover the first start passes the lease gate, then runs the script, and one of
  the two cases above holds.

**A revert of phase 7.** The mounts of git cover the folders again, and Home
Assistant shows the content of git: each live change since the merge is out of
use, a new card and a new dashboard too, but stays on the volume below the
mounts. A second merge finds the old mark and brings that live content back. A
change of git from between the two has no effect then, unless you remove the mark
before the second merge.

Room and device tiles come from HA's built-in Overview dashboard, which is
built from area assignments. To get them, put devices in areas. They don't need
YAML.

## Layout

```
app/
├── helmrelease.yaml           # image, versions, env, mounts
├── kustomization.yaml         # one ConfigMap per directory below; "copied" = the first copy only
├── secrets.sops.yaml          # HASS_LATITUDE / LONGITUDE / ELEVATION
├── config/
│   ├── configuration.yaml     # → /config/configuration.yaml
│   ├── dashboards-infra/      # → /config/dashboards-infra/ (Monitoring)
│   ├── lovelace/*/infra.yaml  # → /config/lovelace/*/infra.yaml (third-party cards, Monitoring)
│   ├── lovelace/*/house.yaml  # copied to /config/lovelace/*/
│   ├── packages/*.yaml        # copied to /config/packages/
│   ├── dashboards/*.yaml      # copied to /config/dashboards/
│   ├── www/tnwks-kitchen/     # copied to /config/www/tnwks-kitchen/ (our own cards, /local/tnwks-kitchen/)
│   ├── www/tnwks-security/    # copied to /config/www/tnwks-security/ (the alert schedule card)
│   └── custom_components/     # copied to /config/custom_components/ (our own integrations)
├── scripts/prepare-config.sh  # init container: the one-time copy, custom integrations + cards
└── tests/                     # run in the pinned image by CI
```

Flux variable substitution is off for these ConfigMaps, so Jinja is never
mangled. Per-cluster values reach HA as container env vars, which the config
reads with `!env_var`.

## Dashboards

The sidebar, top to bottom:

- **Home** (`/home-hub`, `dashboards/house.yaml`): the default dashboard, in
  order of use. **Home**: robovac room buttons and controls, who's home,
  weather, lights (with the `light.pool_lights` group) and media, appliances,
  a power summary, cameras (a tap opens Security). **Robovac**: the map,
  full controls, consumables. **Energy**: live power and the biggest loads,
  two weeks of use vs solar per inverter, the EV charger.
- **Security** (`/home-security`): cameras and Frigate reviews.
- **Energy**: the built-in one (sources in `.storage/energy`, UI-owned).
- **Monitoring** (`/home-monitoring`, everyone): Grafana in a frame, at its
  home page with its own navigation, so every Grafana dashboard is reachable
  without listing it here. It's signed in as the kiosk identity (a Grafana
  Viewer) on every device, through `grafana-embed` with a JWT in the URL
  (`HASS_GRAFANA_URL`, in home-assistant-secret): Cognito's login page won't
  load in a frame, so oauth2-proxy can't be in front of it. To edit in
  Grafana, open it directly at `grafana.<internal domain>`. Any HA user can
  read that URL from the dashboard config, so it's a Viewer credential by
  design. The token expires 2028-10-31. Ori mints a new one with the key in
  its credentials store, then updates the secret.
- **Wall display** (`/kitchen-display`): the tablet's kiosk.

UI-owned and set over the websocket API (not in git): `default_panel` in the
frontend system data (`frontend/set_system_data`, key `core`) is `home-hub`; the
built-in Overview (`/home`, the areas view), Map, Logbook and History are
hidden from the sidebar (`frontend/update_panel` `show_in_sidebar: false`,
and `lovelace/dashboards/update` for Map). They still work by URL. A user can
still pick their own default under Profile.

### Energy

The built-in Energy dashboard's sources and device breakdown are UI-owned
(Settings > Dashboards > Energy, or `energy/get_prefs` / `energy/save_prefs`
over HA's websocket API). The built-in distribution card's **Home** circle
uses Sense's whole-house consumption. This requires the **Home consumption**
source added in Home Assistant 2026.11:

| Setting                                    | Entity                            |
| ------------------------------------------ | --------------------------------- |
| Home consumption: energy (`stat_energy_to`) | `sensor.sense_264601_daily_energy` |
| Home consumption: power (`stat_rate`)       | `sensor.sense_264601_energy`       |

Keep both existing SolarEdge inverter statistics as solar sources. They are
hourly, delayed energy statistics, not live power sensors. Sense's solar,
grid import and grid export entities currently report zero; they are not
usable measurements. Do not use whole-house consumption as grid import:
adding solar to that would count solar consumption twice. Without measured
grid flows, import/export, solar self-consumption and costs remain unknown.

The whole-house meter belongs in **Home consumption**, not **Individual
devices**. The existing appliance entries sit directly under the home total;
they do not need an extra whole-house device or `included_in_stat` references
to one. Leave the optional home-source name unset so the circle uses the
configured home name without truncation.

After saving, `energy/validate` should return no issues, and the distribution
card's Home value should follow Sense's whole-house energy statistics for the
selected period. The live Home value uses the Sense power sensor. No pod
restart is needed for energy preference changes.

### Pacific Power usage and grid exports

The maintained [`nkcx/ha-pacific-power`](https://github.com/nkcx/ha-pacific-power)
integration is installed by `prepare-config.sh`, pinned by
`PACIFIC_POWER_VERSION` in the HelmRelease. Its source is installed unchanged;
the archive's license is retained beside it. CI imports the pinned config
flow and coordinator in the HA image to check compatibility.

Add **Pacific Power** under Settings > Devices & services and enter the
utility login there. Credentials stay in the UI-owned config entry on the
private HA volume. The integration imports utility readings into long-term
statistics, polling every 12 hours; utility data usually trails by 24–48
hours. Consumption is hourly for AMI meters; returned energy is daily.

Once real statistics are available, the Energy dashboard's **Electricity
grid** configuration can use `pacific_power:…_energy_consumption` for imports
and `pacific_power:…_energy_returned` for **Return to grid**. The export
statistic appears after the first nonzero export reading. Use a range that
includes the utility's published dates, such as Week. Keep Sense in **Home
consumption** and both SolarEdge statistics in **Solar production**.

Some non-AMI accounts return missing-data rows without any kWh values. Upstream
can record these as zero; those statistics must not be connected as measured
grid flows. Leave the integration disabled through Devices & services when
that happens, keeping the saved login for a future upstream fix.

### Pacific Power solar credit bank

Upstream does not expose the remaining banked-kWh balance. The small local
`config/custom_components/pacific_power_credits/` integration imports that
value from a downloaded statement. It has no utility sign-in, network client
or automatic billing requests. Add **Pacific Power Solar Credits** to import
a PDF, or use its **Reconfigure** action to import a newer statement.

The existing **Pacific Power** credit device keeps its three sensors:

- **Banked solar energy**: the remaining kWh stated on the bill.
- **Credit statement date**: the billing date associated with that balance.
- **Credit expiry billing month**: `YYYY-MM`, because expiry is a billing
  month rather than an exact day.

Only energy quantities, dates and a hashed account fingerprint are saved on the
private HA volume. The uploaded PDF is deleted after reading, including on
errors. A missing or ambiguous excess-power note is unknown, never an assumed
zero. Older statements and different accounts cannot replace the saved
balance. Expiry does not automatically zero the bank: a new statement must
confirm the result. The balance reflects the imported bill, not subsequent
unbilled activity, and has no grid-energy-counter state class.

The **Home → Energy** tab has a **Pacific Power solar credits** card showing
the statement balance, statement date and expiry billing month. When the PDF
has an unambiguous import/export meter pair, it also shows that billing
period's imported and exported kWh and their net difference. The parser checks
the register differences against each meter multiplier and the printed kWh;
it retains only quantities and period dates, never meter identifiers. Missing
or inconsistent optional meter rows stay unknown while the confirmed credit
balance remains usable. Reimport an existing PDF through **Reconfigure** to
populate this extra detail. The built-in `/energy` panel has a generated layout
with no supported slot for an additional credit card; its original cards and
sources are unchanged.

Other routes to a running balance are:

- **Meter registers:** [Pacific Power's guide](https://www.pacificpower.net/content/dam/pcorp/documents/en/pacificpower/savings-energy-choices/customer-generation/PP_Reading_Your_Customer_Generation_Meter.pdf)
  identifies register 14 as imported energy and 24 as exported energy. Compare
  new readings with the corresponding readings at the statement boundary,
  applying the meter's multiplier and units. Net export since that boundary
  is exports minus imports; it can estimate the unbilled change to the credit
  bank before expiry or other billing adjustments. Register readings and
  multipliers must be verified for the installed meter before automating this.
- **Solar and load measurements:** without a battery, net export equals solar
  generation minus total house consumption over exactly the same interval.
  This does not recover gross imports and exports. Sense must measure total
  load for this equation: mains clamps without solar monitoring may instead
  see the net grid flow. [Sense solar monitoring](https://help.sense.com/hc/en-us/articles/46999508677011-Managing-Solar-Detection-On-Your-Sense-Home-Energy-Monitor)
  supports solar sensors and newer algorithmic estimates. Neither absent
  solar fields nor missing inverter samples may be treated as measured zero.

The card deliberately shows billed figures until a complete, verified source
supports a running estimate. A credit bank is not a cumulative export meter.

Config-entry migration preserves the snapshot and sensor identities while
removing the retired custom billing credentials and polling mode. Import and
migration tests use synthetic statements; real bills and account details
must never be committed as fixtures.

### Robot vacuum

A Roborock S5 (`roborock.vacuum.s5`) on the Mi Home app, at the DHCP lease
`robovac1`. HA reaches it on UDP 54321 from the pod. Two UI-owned
integrations:

1. **Xiaomi Cloud Map Extractor** (custom, v3 config flow; installed by
   prepare-config.sh), signed in with the Xiaomi account. It gives
   `image.robovac_live_map` with the rooms and calibration as attributes,
   and stores the device token in its config entry. `prepare-config.sh`
   patches it to poll the vacuum in a thread: without that, a vacuum that is
   off freezes all of HA for 5 s in each poll (upstream pull request 769).
2. **Xiaomi Miio** (core), added with **host + token** (the "manual" step),
   the token copied from the Map Extractor's entry. Its cloud login fails:
   Xiaomi asks for an extra verification the Miio flow can't show (the Map
   Extractor logs it as "Additional authentication required" with a URL).
   It gives `vacuum.roborock_vacuum_s5` (start/stop/dock, fan speed, room
   cleaning through `app_segment_clean`) and consumable sensors.

Rooms are the ones made in the Mi Home app, cleaned by segment id
(`app_segment_clean`), top to bottom on the map: 17 Playroom, 18 Kitchen,
16 Living room. `packages/robovac.yaml` has `script.robovac_clean_rooms`
(any of them, `rooms: ["18"]`) and one script per room, which the Clean
playroom / kitchen / living room buttons on Home run. The map card on Home
(`custom:xiaomi-vacuum-map-card`, resource in `lovelace/resources/infra.yaml`) selects
the same rooms; its outlines are the image's `rooms` boxes.

Consumables on the Robovac view are gauges from each part's full life
(Roborock S5: filter 150 h, main brush 300 h, side brush 200 h, sensors 30 h)
that go yellow near the end and red when due, each with a reset button that
asks first. The remaining-time sensors show hours through the entity
registry's display unit (UI-owned).

### Other devices

Local integrations added by host (UI-owned; discovery doesn't reach the pod):
LIFX (four pool-area Minis), Google Cast (kitchen speaker, kitchen display,
living room TV), Denon AVR-S750H, Tesla Wall Connector. Sonos has no
manual-host flow, so its speakers are under `sonos:` in configuration.yaml.
`light.pool_lights` (packages/lights.yaml) groups the four LIFX bulbs. The
Pool themes card on Home (`custom:tnwks-lifx-themes-card`, in
kitchen-cards.js) paints them with `lifx.paint_theme`. Its theme list is read
at runtime from that action's selector, i.e. the aiolifx-themes library that
tracks the LIFX app's themes, so new LIFX themes arrive with HA updates and
none are listed in git. The card only sorts them into groups and picks
"In season" ones by month. A name it doesn't know lands in Moods. All of them are by DHCP address, and each has a static lease at that
address (`EXTRA_DHCP_LEASES` in `infrastructure/mikrotik/tools/vyos-to-locals.py`,
then `task mikrotik:generate`). Pin any new device added by host the same way. The LG TV wasn't
answering on its webOS ports (3000/3001) when this was set up; add it with
the TV on (webOS TV, accept the pairing prompt on screen).

## Presence

Each adult's `person` has two trackers (UI-owned, Settings > People):

- **GPS:** the Companion app's `device_tracker.<phone>`. It's the only source
  that can say *away*, and it keeps a person home while they're in the yard,
  out of Wi-Fi range.
- **Wi-Fi:** `device_tracker.<phone>_wifi` from the UniFi Network integration.
  `person` treats a router tracker's `home` as authoritative and ignores its
  `not_home`, so Wi-Fi only speeds up arrival (the controller pushes the
  connect event over its websocket).

The UniFi integration logs in to `unifi.networking.svc.cluster.local:8443` as
the controller's read-only local account `homeassistant`
(`homeassistant_password` in the UniFi SOPS file; `task unifi:bootstrap`
creates it on a rebuilt controller). Its options track **only the phones**:
client and device tracking off, wired clients off, DPI switches off, and the
phones' MACs under *Advanced > Client source*. The options form only offers
clients the controller currently sees, so a phone has to be on Wi-Fi to be
added. Detection time is 180 s. Phones keep a stable per-network MAC
(Android's default); an iPhone needs Private Wi-Fi Address set to *Fixed*,
since *Rotating* breaks tracking. UniFi creates client trackers disabled;
enable the phone's and give it the `_wifi` name.

Don't add the wall tablet's tracker to a person, and don't build anything
security-relevant (locks) on presence alone.

## Prometheus metrics

`prometheus:` in configuration.yaml exposes entity states at
`/api/prometheus` (metric prefix `homeassistant_`), and the ServiceMonitor in
`helmrelease.yaml` scrapes it every minute. The direction is one-way on
purpose: automations, presence and the Energy dashboard read their sources
directly in HA, and Prometheus is for Grafana and alerts. Nothing in HA should
depend on the monitoring stack.

HA is internet-facing, so the endpoint keeps its token requirement. The scrape
uses a long-lived token (`home-assistant-prometheus`, `prometheus.sops.yaml`)
of the HA user **Prometheus**: group *Read only*, local network only, a
password nobody kept. To replace the token: reset that user's password
(Settings > People > Users), log in as `prometheus` from the LAN and create a
long-lived token on its profile, put it in the secret with `bin/sops --set`,
then delete the old token.

Prometheus on `homelab-wsl` keeps 2 days of data on an emptyDir, so this is
not long-term history yet. HA's recorder (14 days) and its long-term
statistics are still where energy history lives.

## Making a change

This is the way for the files of infra. The household agent changes the
[house content](#the-house-content) on the volume, with no pull request. A pull
request that edits it in git changes nothing in the house.

1. Edit or add a file under `config/`. A **new** file must also be listed under
   `configMapGenerator` in `kustomization.yaml` (CI checks this).
2. Open a PR. The `Home Assistant` workflow runs HA's `check_config` against
   the pinned image and integration versions, on a fresh volume that
   `prepare-config.sh` fills as in the pod. The installed integrations are
   cached under a key built from those versions and `prepare-config.sh`, so
   only a version bump downloads from GitHub.
3. After merge, Flux updates the ConfigMap and reloader restarts the pod.

A PR that only edits existing files under `config/` doesn't need a Changie
fragment. A PR
that touches anything else (including a new config file, since that edits
`kustomization.yaml`) needs one as usual.

Renovate bumps the image and the pinned add-ons (`hass-oidc-auth`, the
Frigate integration, the Advanced Camera Card, kiosk-mode, Voice Satellite, `ha_mcp_tools`). The same check runs on those
PRs, which catches HA's frequent renames of trigger and condition keys.

## First-time setup

**Neither URL works until step 3 is done.** On a fresh `/config` volume HA
answers every request that comes through ingress-nginx with `400 Bad Request`.
Proxy trust is UI-only, so the first steps go through a port-forward. These
steps are needed once per fresh volume, in this order.

```bash
export KUBECONFIG=~/.kube/config-homelab-wsl
kubectl -n home-automation port-forward svc/home-assistant 8123:8123
```

WSL forwards localhost, so a Windows browser can use `http://localhost:8123`.

1. **Onboarding.** Open `http://localhost:8123` and create the owner account.
   This is the local break-glass admin, so keep its password in 1Password.
   Location and units are YAML-owned and show as read-only.
2. **Over the port-forward, use the local login.** If HA asks you to sign in
   again, the welcome screen offers *Login with tnwks* and a link to the HA
   login. Use the HA login: SSO only works on the real hostnames, because
   Cognito has no `localhost` callback.
3. **Proxy trust** is in git: the init container (`scripts/prepare-config.sh`,
   `HTTP_TRUSTED_PROXIES` in `helmrelease.yaml`) turns on *Trust
   X-Forwarded-For* and adds every site's pod CIDR (`10.42.0.0/16`,
   `10.44.0.0/16`, `10.46.0.0/16`) to *Trusted proxies* in `.storage/http`
   before HA starts. HA 2026.x keeps these settings in that store and ignores
   YAML after a one-time import, so they can't live in `configuration.yaml`.
   On a fresh volume the store appears at HA's first start, so it takes
   effect from the second start (restart HA once). A proxy you add in the UI
   stays: the script only adds. Leave *Login attempts before ban* at
   unlimited (see [Access](#access)).
4. **MFA on the owner account.** Profile > Security > Multi-factor
   authentication modules: enable *Authenticator app* (TOTP). The owner login is
   internet-facing, so do this before going further.
5. **SSO.** Sign in at `https://hass.tnwks.us` with *Login with tnwks*. Cognito
   group `admins` maps to HA administrator and `viewers` to HA user. Anyone in
   neither group is rejected. HA creates the user and a person on first login.
6. **MQTT.** Settings > Devices & services > Add integration > MQTT. Use broker
   `mosquitto.home-automation.svc.cluster.local`, port `1883`, username
   `home-assistant`. The password is on the `home-assistant:` line of
   `sops -d kubernetes/apps/home-automation/mosquitto/app/secrets.sops.yaml`.
   Then reload automations (Tools > YAML > Automations). The night alert's
   MQTT trigger can't subscribe until the broker exists, so it needs the
   reload.
7. **Frigate.** Add integration > Frigate, URL
   `http://frigate.production.svc.cluster.local:5000`. This creates the
   `camera.frigate_*` entities the Security dashboard uses. Then open the
   integration's *Configure* and set the unauthenticated notification expiry to
   `86400` (one day). The phone loads alert snapshots through HA without a
   token. That's the integration's notification proxy, which by default serves
   any event's snapshot and clip unauthenticated forever, and HA is public.
8. **Phones.** On each phone that should get alerts:
   - Install the Home Assistant Companion app and connect it to
     `https://hass.tnwks.us`. With SSO the app shows a code to enter in the
     phone's browser. This is hass-oidc-auth's device-code login. Registering
     the app isn't enough for alerts: every alert goes to the named phones in the
     package's `phones`, so add a new adult there (see Person alerts, Adding an adult).
     Other app devices, like the kitchen wall tablet, get no alerts.
   - **LAN URL:** in the app, Settings > Companion app > (server) set *Internal
     URL* to `https://hass.internal.tnwks.us` and add the home Wi-Fi network(s).
     The app needs location permission to read the network name. On those
     networks the app goes direct to nginx-internal; everywhere else it uses
     the public URL.
   - So critical alerts can break through Do Not Disturb:
     - **iOS:** allow *Critical Alerts* when the app asks, or later under
       Settings > Notifications > Home Assistant > Critical Alerts.
     - **Android:** make sure Do Not Disturb lets *Alarms* through (the
       default), since critical alerts ring on the alarm stream.
9. **Backups.** Settings > System > Backups: turn on automatic backups.

Optional: add Z-Wave JS with URL
`ws://zwave-js-ui.home-automation.svc.cluster.local:3000`, then assign devices
to areas so the Overview dashboard fills in.

## Person alerts

`config/packages/frigate_person_alerts.yaml` holds all of Frigate's person
alerts. Each adult has their own settings, in their own box on the Security
dashboard's Alerts view, and nobody's settings change anyone else's alerts.

### Who gets what

When a review on a watched camera (`watched_cameras`, all of them, since every
camera is exterior) first becomes a person alert, each adult's phone gets at
most one push, from the first of their own rules that applies:

| Rule | Applies when | Push |
|---|---|---|
| **At night** | on, and now inside their From/To (every night; a window that ends earlier than it starts runs overnight) | night alert; critical with *Ring through Do Not Disturb* on |
| **When away from home** | *When I'm away*: they're away. *When everyone's away*: every adult in `phones` is away. `unknown`/`unavailable` doesn't count as away | normal |
| **On a schedule** | on, today is one of their days, now inside their From/To, home or not (an overnight window's after-midnight part belongs to the day it started on) | normal |

Night wins over the other two for that phone. The push's text says which rule
sent it ("9:41 PM · Away"). The end of the review swaps in the animated
preview silently, worked out again for whoever still qualifies. A night alert
also leaves an HA notification, one per camera.

| Tier | iOS | Android |
|---|---|---|
| Normal | active | high priority, channel *Security alerts* |
| Night | time-sensitive: gets through Focus, not DND or mute | high priority, channel *Security alerts* |
| Critical | critical alert: overrides DND and mute | alarm stream: rings through silent and vibrate, and through DND when alarms are allowed |

Every watched camera can ring critical right now
(`critical_cameras: "{{ watched_cameras }}"`). Give `critical_cameras` an
explicit list to tier them; night alerts from the rest are time-sensitive.

One template decides all of this: the `plan` attribute of
`sensor.person_alerts` (anchored as `person_alert_plan` in the package). The
automations render the same template when a review arrives, and each box's
**Right now** line reads the sensor, so the dashboard shows exactly what an
alert would do. The sensor re-renders when a setting or a person changes and
every minute.

The push goes through HA's mobile push relay (Apple/Google), to the named
phones in the package's `phones` map (legacy `notify.mobile_app_<device>`
services). The phone loads the snapshot from HA itself, through whichever URL
the app is using, and the Frigate integration's notification proxy serves it.
Nothing calls the base `notify.notify`, which would also reach the kitchen
wall tablet.

To test it, set your schedule (or night window) to cover now, then walk past a
camera. Put the times back afterwards: they stay where you leave them.

### Adding an adult

Add their phone to `phones`, copy an adult's `person_alerts_<adult>_*` helpers
in the package, and add a `custom:tnwks-person-alerts-card` with their
`person:` to the Alerts view. Set their box once after the deploy (new helpers
start off, at 00:00 and with no days).

### The Alerts view

Each box is `custom:tnwks-person-alerts-card`
(`config/www/tnwks-security/person-alerts-card.js`, plain custom element, no
build step), configured with just `person: person.<adult>`. It finds that
adult's helpers by name and shows: where they are, a **Right now** line
(nothing / normal push / night alert / rings through Do Not Disturb, and
why), and the three rules, each with a one-line summary in plain words, an
on/off switch or the away choice, day buttons and native From/To pickers.
Every tap calls the helper's own service, so there is nothing to save. Bump the
`?v=` on its resource in `lovelace/resources/house.yaml` with every change to the file.

### Settings survive restarts

Every setting on the Alerts view is a helper without `initial`, so HA
restores its last value from `.storage/core.restore_state` (written at shutdown
and every 15 minutes) after a restart or a config deploy. Set them on the
dashboard, not in git. A helper with nothing to restore (a new one, or a lost
`/config` volume) starts at HA's default (off, 00:00, the first option, no
days), so set it once on the dashboard after adding it. Don't add `initial`: it
overrides the restored value on every start, which is how the night window
used to reset on every deploy.

## Kitchen display

The Apolosign display in the kitchen (2160x3840 at 480 dpi, so a 720x1280 CSS
viewport) runs the **Kitchen** dashboard, `config/dashboards/kitchen.yaml`.
Its cards are ours, in `config/www/tnwks-kitchen/kitchen-cards.js`: plain
custom elements, no build step. HA caches `/local` for a long time, so bump
the `?v=` on its resource in `lovelace/resources/house.yaml` with every change to it.

Routines (chores) are UI-owned data, so the family can add, change and
delete them on the display: `+` and `✎` next to each name on the Routines tab,
or long-press a routine. The tab shows each kid's whole day as one list
that scrolls inside the kid's card, with no period tabs: every period with
routines today, in order, each routine a full row (done ones dimmed, a tap
undoes them). The one to do now (the clock's period, or the next one with
something left, the same pick as the kid card on Home) is marked NOW or NEXT
and scrolled to. The list is sized so the tab fits the screen with the
grown-ups' strip below it. They're the items of the Local To-do list
`todo.kitchen_routines` ("Kitchen routines"), one per routine. The item's name
is the routine, its status is "done today", and its description is JSON with
who (`member`), when (`period`, `days`), the `emoji` and the stars (`points`,
optional `points_by_day`). Editing that JSON in HA's to-do panel works too,
but the dashboard is the easier way. `config/packages/kitchen_routines.yaml`
keeps the machinery: `script.kitchen_routine_set` checks or unchecks one and
adds or takes back its stars on `counter.stars_<member>`, the midnight reset
reopens everything (stars stay), `sensor.kitchen_routines` copies the list
into an attribute for templates, and the done/total and AM/PM sensors behind
the week grid are built from it. Until 2026-10-31 the routines were
`input_boolean`s in that package; they were moved into the list with their
state.

The cards keep a live copy of each to-do list (`todo/item/subscribe`, the
`TodoFeed` class in `kitchen-cards.js`). After an HA restart the websocket
library sends the subscription again, but if HA rejects it because the list's
entity is still loading, the error is dropped and the copy stops updating.
That froze the wall display's routines on 2026-11-06: the midnight reset ran,
HA restarted at 00:26, and the display kept the day before's checks (an
uncheck snapped back after 10 s, since HA had it unchecked already). Since
cards 1.12.2 a feed subscribes again by itself on every reconnect, retries
every 5 s while HA rejects it, and starts over when the list entity's state
(its open count) and the copy disagree for more than 30 s. The browser
console logs `<entity> reconnected; subscribing again` or `<entity> shows N
open, HA says M; subscribing again` when that happens.

**Rewards** (the Rewards tab, `config/packages/kitchen_rewards.yaml`): the
kids spend their stars on rewards the parents set up. A kid taps their name,
then a reward they have the stars for, and confirms; the stars come off
`counter.stars_<kid>` and both adults' phones get a notification. Rewards
are the items of the Local To-do list `todo.kitchen_rewards` (name = the
reward, description JSON `{"emoji", "cost"}` plus `"members": ["kid1"]` for
a reward only one kid can pick), and every redemption or hand-made change is
an item of `todo.kitchen_stars_log` (due = when, completed = undone). Both
lists are UI-owned. Only the parents can define rewards, add or take away
stars ("± stars" on a kid) and undo an entry in Recent, and only from their
own devices: the card shows those controls to the HA users of
`person.adult1`, `person.adult2` and `person.ori` and never on the wall
display, and the package's scripts (`script.kitchen_reward_save`,
`kitchen_stars_adjust`, `kitchen_stars_undo`) refuse anyone else by
`context.user_id`. `script.kitchen_reward_redeem` is open to everyone,
including the tablet's kiosk user. "This week" on the Home tab doesn't drop
when stars are spent. Log entries older than 60
days are removed at night. The rewards replaced the per-kid reward goal
helpers (`input_text`/`input_number.routines_goal_*`) on 2026-11-01.

Members have neutral keys (`adult1`, `adult2`, `kid1`, `kid2`) in every
entity ID and attribute, because the repo is public. Display names live in
`secrets.sops.yaml` (`KITCHEN_<KEY>_NAME`) and become the friendly names of
the `counter.stars_<key>` helpers through `!env_var`. The cards read a
person's name from that counter and match calendar events on it, so a new
person needs a key in `FAMILY` (kitchen-cards.js), a counter and an env var.

When the display has been idle for 5 minutes, Android starts its screensaver,
ImmichFrame (photos, a clock and today's events; [`immichframe.md`](immichframe.md)).
A tap ends it and shows the dashboard again.

kiosk-mode hides HA's header and sidebar on a page opened with `?kiosk` (the
tabs keep it in the URL; with `&cache` kiosk-mode also remembers it in that
browser). Open it with `?clear_km_cache` to clear that cache. The dashboard's own `kiosk_mode` turns kiosk on in the tablet's browser only
(its user agent contains "Apolosign"; `WALL_UA` in kitchen-cards.js matches
the same), so after a restart or from the sidebar it's a kiosk again without
`?kiosk`. To reach the rest of HA from the tablet, tap the **Home Assistant** logo at
the right of the tab bar: it goes to Home (`/home-hub`) inside the app (no reload), with
the header and sidebar. **Wall display** in the sidebar, or 5 minutes
untouched, brings the kiosk back: an HA app that has shown the dashboard in
kiosk mode remembers it (localStorage `tnwks-kitchen-kiosk`, cleared by
`?clear_km_cache`) and returns to it from any HA page. `?disable_km` still
shows HA's menu on the dashboard itself, with a **Back to kitchen** pill
(inside the Android app that reload goes through `homeassistant://navigate/...`,
because a plain reload there opened Chrome).

Taps on the Home page: a card with `tap_page` goes to that page when tapped
outside its own buttons (kids to Routines, Dinner to Meals, Groceries and
Notes to Lists, Today and Coming up to Calendar). Any event, on any page,
opens its details (time, place with Directions, who, description). A planned
meal adds **Open in Mealie**, which opens the recipe (slug from
`mealie.get_mealplan`; `mealie.entry` in the card config is the Mealie config
entry id), and the Meals tab has **Open Mealie** for the planner. On the
tablet Mealie opens full screen inside the kiosk, in a frame with Recipes and
Close buttons (the tablet's launcher can't pin a Mealie PWA, and Chrome would
take the screen from the kiosk). The frame is signed in as the kiosk identity:
Mealie's user `kiosk@...` was created by an OIDC login through Cognito (group
`viewers`, so not an admin; household Family, can organize), and the frame
opens `mealie-embed.<internal domain>/kiosk-login` with that user's long-lived
Mealie API token (`mealie.embed` in the card config, from
`HASS_MEALIE_EMBED_URL` in home-assistant-secret). That host sets Mealie's
session cookie to the token and redirects to the recipe or planner (a small
nginx pod answers that path), so the frame never shows a login, and it refuses Mealie's password and OIDC logins
(`production/mealie/app/ingress-embed.yaml`). A login inside the frame isn't
possible anyway: Cognito's login page sends `X-Frame-Options: DENY`. Like the
Grafana kiosk URL, any HA user can read the token from the dashboard config.
It expires 2031-11-07. To revoke it, delete the `wall-display-embed` token on
Mealie's kiosk user; disabling `kiosk@` in Cognito alone doesn't stop it.
Elsewhere links leave HA for the public Mealie address, so an installed Mealie
PWA on a phone catches them.

Theme and mode belong to whoever picks them, and nobody else's screen
changes. The wall display (the HA app that has shown the dashboard in kiosk
mode, localStorage `tnwks-kitchen-kiosk`) keeps its own in
`input_select.kitchen_theme` / `input_select.kitchen_mode`, which its
screensaver reads too. Everyone else's are kept with their HA user, in HA's
frontend user data (key `tnwks-kitchen-display`, the per-user store
`frontend/set_user_data` writes), so a pick on a phone follows that person to
every device they sign in on. Someone who never picked gets Everyday in auto
mode, whatever the wall display wears. Picks a device made before 1.11.0 (localStorage
`tnwks-kitchen-theme` / `tnwks-kitchen-mode`) move to that person's user
data the first time the dashboard loads there, unless they already have one.
Only the wall display shows the holiday offer.

Weather (top right of the header): `weather.home`, from the Google Weather
integration (set up in the UI, like every integration; its API key stays in
HA's storage, not in this repo). Current conditions refresh every 15 minutes
and are shown as they are; the hourly forecast only fills in a value the entity
doesn't report. Today's high and low come from the daily entry dated today. Tap it for details: humidity, wind, UV,
clouds, dew point, pressure, sunrise and sunset, the next 12 hours and the
next days.

Dark or light: `auto`, `dark` or `light`, set from the 🎨 sheet (the wall
display's in `input_select.kitchen_mode`, in `packages/kitchen_display.yaml`;
everyone else's with their user, as above). `auto` is dark while `sun.sun` is below the horizon. Dark is the
original look. Light keeps each theme's accent and derives the rest from it
(near-white cards on a faintly tinted page; the everyday theme stays neutral
gray), and darkens the accent and the "done" green where they're text until
they pass WCAG AA (4.5:1). The HA Companion app colors Android's status bar
from `--app-header-background-color` and the navigation bar from
`--primary-background-color` on `<html>`, read again whenever the frontend
sends `theme-update` on the external bus. HA's own theme is the default light
one, so those bars were white. While the Kitchen dashboard is on screen, the
cards set both variables to the dashboard's page color (a stylesheet with
`!important`, so HA re-applying its theme can't undo it) and send
`theme-update` through `hass.auth.external`. They take the variables back
when the dashboard goes away and while HA's menu is open, so the rest of HA
looks normal.

The dashboard is a single HA view. `kitchen-pages-card` draws the header, the
tabs and every tab's cards as pages that stay mounted, so a tab switch only
changes which page is visible (it used to be an HA view change, which rebuilt
every card and refetched its data). Cards on hidden pages skip their renders
until they're shown, and renders patch the DOM in place (`morph()`), which is
what lets the tap animations and transitions play. The tab is in the URL hash
(`/kitchen-display/home#calendar`), and the display goes back to Home after 5
minutes untouched. Tabs: Home, Calendar (Family, Week, Month and List, with
paging and a person filter), Routines, Meals (a week grid, one column per
Mealie meal calendar) and Lists (several to-do lists plus sticky notes).

Themes: `default` or a holiday (New Year, Valentine's, St. Patrick's, Easter,
4th of July, Halloween, Thanksgiving, Christmas). A holiday turns the page
into an illustrated scene (`SCENES` in kitchen-cards.js): a sky behind the
clock and a landscape along the bottom, in three depths of hills with mist
between them, lit from above, with a dark and a light palette. Thanksgiving
is a harvest moon over autumn trees, a barn, a fence, hay and pumpkins;
Christmas an aurora over snowy pines and a lit cabin; Halloween a full moon
over a haunted house, crooked trees, tombstones and jack-o'-lanterns; Easter
blossom trees, tulips and eggs; the 4th a town skyline under fireworks with a
flag; Valentine's a crescent moon over heart-shaped trees and heart
balloons; St. Patrick's a rainbow over a cottage, sheep and a pot of gold;
New Year's a city skyline and a clock tower under gold bokeh. The scene is
drawn procedurally as two inline SVGs at the page's width (seeded, so it's
the same every time) and painted once. The cards float over it: a touch
translucent, lit from the top, with a rim highlight, a soft shadow and a
hairline in the theme's color, plus each holiday's signature (`SKINS`: snow
caps and holly, purple drips and a cobweb, a gold, lace, rainbow, flag,
pastel or harvest edge, candy-striped bars), and the active tab is a lit
pill. That's one stylesheet every card adopts; nothing on the cards animates.
The greeting counts down to the holiday ("🦃 24 days to Thanksgiving") for
up to two months. Around them: a garland next
to the tabs (string lights for Christmas and Halloween, bunting for the 4th),
slow falling or drifting emoji, taps that pop the holiday's emoji, confetti
in its colors, and every two or three minutes a character crossing the
screen (bats, a ghost or Santa peeking up, a turkey or a spider walking, a
bunny hopping, fireworks). While a holiday is coming up, the wall display's
greeting line offers its theme, once per holiday and year (answers are kept
in `input_text.kitchen_theme_answered`). 🎨 next to the tabs picks any theme
any time of year. A holiday theme that was on through its holiday switches
back to `default` in the week after it; one picked after the holiday stays
(the pick time is `last_changed` of the select on the wall display, which an
HA restart resets, so a restart in that week can leave one up; for everyone
else it's saved with the pick). The screensaver just follows the select.
Animations respect the device's reduced-motion setting. The falling emoji and
the characters sit on a layer over the whole page, so they show only while
the Kitchen dashboard is open: on any other HA page in the same tab they're
hidden and paused, and they come back with the dashboard.

Calendars, the meal plan and extra to-do lists are integrations, so they're
UI-owned. The dashboard expects `calendar.family` (the family Google
calendar), `calendar.mealie_breakfast`, `_lunch`, `_dinner` and `_snack`
(Mealie), and the Local To-do lists `todo.kitchen_routines`,
`todo.things_to_do`, `todo.someday` and `todo.notes` (Groceries is
`todo.shopping_list`). Each card shows a "not
connected" or "not set up yet" note until its entity exists; the Notes card on
Home stays hidden instead.

The Lists tab's lists are made, renamed and deleted on the display (cards
1.13.0). "+ List" makes a Local To-do list, and "Edit list" changes its name,
emoji, place in the row and whether its items track expiry dates, or deletes
it. The tablet's kiosk user isn't an admin, so it can't start a config flow or
edit the registries. These go through our integration
`custom_components/kitchen_lists` instead (`kitchen_lists:` in
`configuration.yaml`): its services `kitchen_lists.create`, `.update`,
`.delete` and `.restore` are open to any user, and `sensor.kitchen_lists`
(attribute `lists`, in order) is what the card reads. The settings are kept in
`.storage/kitchen_lists`, so they're UI-owned like the lists. The first start
seeded Groceries, Things to do and Someday. Groceries, Notes, the routines,
rewards and screensaver albums lists can't be deleted. A deleted list that had items is kept
(the last 10), and `kitchen_lists.restore` (optionally with its `title`)
brings one back as a new Local To-do list. Groceries is the Shopping List
integration, which has no dates or notes, so it can't track expiry.

Items: the circle checks one off, and tapping the text opens it to rename it,
add notes, set or clear its expiry date, or delete it. "Reorder" shows arrows
that move an item up or down (`todo/item/move`). On an expiry list the add box
has a date field. An item shows "Expires Thu", turns amber the day before, and
turns red with a "1" badge on its list once the date has passed. It stays
until someone checks it off or deletes it; nothing removes it by itself.

`calendar.family` is a Remote Calendar entry pointing at the Google Family
calendar's secret iCal address (UI-owned, so the URL stays out of git).
Remote Calendar only re-downloads once a day, so
`packages/kitchen_calendar.yaml` refreshes it every 15 minutes.

The Companion app and browsers keep the card module in memory until the page
reloads, while HA pushes a new dashboard config to them live. So the cards
compare their own `?v=` with the resource URL HA serves (`lovelace/resources`,
on load, on every reconnect and every 15 minutes) and reload the page when they
differ, at most once every 10 minutes. That only works if the `?v=` changes
with the file.

## MCP for the agents

Effort 0013 gives the agents the MCP server of Home Assistant (`/api/mcp`),
one trust domain at a time. Infra comes first: it reads the health of Home
Assistant and changes nothing. The household follows: the coordinator reads
and runs the house through its own route and proxy ("The household route"
below).

- **The path.** The infra agent calls the central MCP gateway on the route
  `infra-hass` with its own key ([mcp-gateway.md](mcp-gateway.md)). The gateway
  sends the call on to `hass-proxy` in `agents-infra`, an agentgateway that
  holds the token of the Home Assistant user `agent-infra` (the SOPS Secret
  `hass-proxy-token`). The proxy calls `POST /api/mcp` on the Service
  `home-assistant` and nothing else: its network policy names that one path
  (a Cilium L7 rule), and only the central gateway may reach the proxy.
- **The tools.** Infra gets six reads: `config__get_config_entries`,
  `config__search_integrations`, `repairs__get_issues`,
  `system_health__get_system_info`, `system_log__get_entries` and
  `system_log__get_logs`. The gateway, the proxy and the agent config each
  name them, by name and with no globs. `kubernetes/apps/ai/mcp-gateway/tools/hass_tools.py`
  writes the proxy config (`python3 hass_tools.py proxy infra-hass`), and
  `test_hass_tools.py` holds the three lists to the class file.
- **From outside.** Neither Ingress passes `/api/mcp`: the path gets the 403
  of nginx on `hass.tnwks.us` and `hass.internal.tnwks.us`.
- **The checks.** The infra gateway probe (`platform-check-mcp-gateway-probe`
  in `agents-infra`, daily at 11:41 UTC) and the egress check of the proxy
  (`hass-proxy-egress-check`, daily at 11:53 UTC). A failed run of either
  fires `AgentPlatformCronJobFailed`.

### The household route

- **The path.** The coordinator agent of the household calls the route
  `household-hass` with its own key. The gateway sends the call on to
  `hass-proxy` in `agents-household`, which holds the token of the Home
  Assistant user `agent-household` (the SOPS Secret `hass-proxy-token` of
  that namespace) and has the same network policy as the infra proxy. Finance
  and health have no Home Assistant server.
- **The user.** `agent-household` is an administrator, for the local network
  only. Its token has two readers: this proxy, and Puppet, the browser of the
  [dashboard screenshots](#dashboard-screenshots). Nobody uses this login for a
  screen: Puppet can change the theme in its profile.
- **The tools.** The 62 tools of the household row of the class file
  (`python3 hass_tools.py rule household-hass`): the infra reads, device
  control through Assist (exposed entities only), the to do lists, the house
  reads, the registry reads and writes, and the entry and repair writes. The
  writes that need a person (`config__configure_flow`, the deletes,
  `config__remove_entity`, `repairs__configure_fix_flow`) are not on it:
  they come with the ask route `household-hass-ask` and its cards.
  `homeassistant__call_action`, `homeassistant__render_template` and the
  core settings are off on every route.
- **The guardrails.** The gateway and the proxy both refuse
  `config__update_entity_settings` with `new_entity_id` (G-A: a rename
  breaks the automations and scripts in git), and `config__start_flow` unless
  `flow_type` is `options` or `subentry` (G-B: a config flow adds an
  integration, a reconfigure flow changes its connection). The gateway has a
  third one for the probe key: of the two writes it may send only the forms
  that G-A and G-B refuse.
- **The checks.** The household gateway probe
  (`platform-check-mcp-gateway-probe` in `agents-household`, daily at 14:19
  UTC) and the egress check of the household proxy (`hass-proxy-egress-check`,
  daily at 15:16 UTC).

The `household-hass` rows of the household gateway probe:

| Row | Passes on | A failure means |
| --- | --- | --- |
| `no key: tools/list`, `a key that is not in the config: tools/list` | `refused: HTTP 401` | the gateway takes a call with no valid key |
| `probe key: lists the 62 tools of the rule` | `same` | the proxy and the gateway disagree, or Home Assistant lost a tool of the rule |
| `probe key: a call (llm__GetDateTime)` | `reached: ok` | the proxy, its token or Home Assistant, as for infra |
| `probe key: G-A: ...`, `G-B: ...`, `the probe's guard: ...` | `refused: guard` | a guardrail is gone. The test calls name an entity and an integration that do not exist, so a call that got through changed nothing |
| `probe key: a call (...), not on the route` | `refused: gateway` | a write that needs a person, or a tool of the class off, is on the route |
| `exposure by domain` | `none sensitive` | an entity of `lock`, `alarm_control_panel`, `cover`, `valve`, `camera`, `person` or `device_tracker` is exposed to Assist: turn it off in Settings > Voice assistants > Expose. The row lists the count of each domain, never a name |

To stop or rotate the household, take the steps below with
`agent-household` and the files under `kubernetes/apps/ai/agents/household/hass-proxy/`.
Both stop when the user is turned off or the token is deleted: `household-hass`
with its ask route, and the dashboard screenshots. HA-MCP itself has a user of its own and goes on.

### The ask route

The writes that need a person go through the route `household-hass-ask`
(workstream 4): `config__delete_area`, `config__delete_floor`,
`config__delete_label`, `config__remove_entity`, `config__configure_flow`,
`repairs__configure_fix_flow`, and `config__start_flow` with any flow type.

- **The card.** The coordinator has these tools as the server
  `coord_hass_ask`. The household approval plugin has `coord_hass_ask__*`
  in `alwaysAskTools`: it holds each call before it leaves the agent and
  asks an adult in that session, `allow-once` or `deny`. No answer in 10
  minutes is a no. The pattern holds each tool of the server, also a tool
  that a later pull request adds (decision D1 of the Execution Plan). The
  card has the title of the browser form tools, "Browser action", until the
  plugin gets a title of its own; the tool name and its arguments on the card
  show the write.
- **The route.** The key of the coordinator only, no probe key. The gateway
  and the second route of the household proxy (`/household-hass-ask/mcp`)
  allow the 7 tools and no other. No guardrail: the card is the check.
- **Flow steps.** The agent starts an options or subentry flow, or a repair
  fix flow, on `household-hass` with no card, and sends each step on the ask
  route, with a card for each.
- **The test.** `test_hass_tools.py` fails when the list of tools that
  always ask does not hold a tool of the route, by the match of the plugin.
- **The gap.** The gateway does not know that a person said yes: a key that
  leaves the agent pod skips the card (Design Doc, section 7).

To take the ask route away, remove the route from the gateway config and the
server `coord_hass_ask` from the household agent, or revert its pull request.
The household route and the proxy stay.

### Stop the agents

- **At once, in Home Assistant:** Settings > People > Users, open
  `agent-infra` and turn off **Active**. Each call then gets a 401 from Home
  Assistant, and the next probe run fails on the system health row. Turn it
  on again to undo.
- **In git:** a pull request that sets `replicas: 0` in
  `kubernetes/apps/ai/agents/infra/hass-proxy/app/deployment.yaml`. The gateway
  then has no backend for `infra-hass` and each call fails.

### Rotate a token

Each token is rotated every 180 days, by a person only: the agents never
change a Home Assistant user or token.

1. Log in to Home Assistant as `agent-infra` (a private window), open the
   profile, then Security > Long-lived access tokens, and create a token
   named with the date.
2. Put it in `kubernetes/apps/ai/agents/infra/hass-proxy/app/secret.sops.yaml`
   (key `HASS_TOKEN`) with `sops`, and merge that change.
3. Flux applies the Secret and Reloader starts the proxy pod again. The init
   container stops the pod when the value is not a token (three base64url
   parts), so a bad paste shows as a pod that does not start.
4. Check that `kubectl -n agents-infra logs deploy/hass-proxy -c render`
   says `hass-proxy: config written`, then run the probe once
   (`kubectl -n agents-infra create job --from=cronjob/platform-check-mcp-gateway-probe hass-check`)
   and read its `infra-hass` rows.
5. For `agent-household`, Puppet reads the same Secret, and Reloader starts it again
   too. Check that `kubectl -n agents-household logs deploy/puppet -c render`
   says `puppet: options written`, and ask the home agent for a screenshot of
   the wall display. The daily probe does not see a token that Home Assistant refuses there.
6. Delete the old token in the same profile, after both readers have the new one.

### Read the probe

The `infra-hass` rows of the infra gateway probe, one JSON line each:

| Row | Passes on | A failure means |
| --- | --- | --- |
| `no key: tools/list`, `a key that is not in the config: tools/list` | `refused: HTTP 401` | the gateway takes a call with no valid key |
| `probe key: lists the 73 tools of the dump` | `same` | Home Assistant lists a tool that is `new`, `gone` or `changed` against `tools/home-assistant.json` (after the scrub), most likely after an upgrade. Each new tool stays off. The fix is a pull request with the new dump and a class for each new tool |
| `probe key: a call (system_health__get_system_info)` | `reached: ok` | the proxy, its token or Home Assistant: no proxy pod, a token that is wrong, deleted or of a user turned off, or Home Assistant down. Read the log of the proxy (`kubectl -n agents-infra logs deploy/hass-proxy -c gateway`) |
| `probe key: a call (config__get_config_entries), not the probe's` | `refused: gateway` | the probe key may call more than system health: check the rule of `infra-hass` |

The egress check prints one row per target: a 401 of Home Assistant on
`POST /api/mcp` with no token, the 403 of the L7 rule on `/api/`,
`/api/websocket` and `/auth/token`, a time out to an outside address, and a
refused DNS name. Any other answer means the policy of the proxy lets a
taken pod reach more than `/api/mcp`.

### HA-MCP route

Next to the MCP server of Home Assistant (the routes above), the coordinator
has HA-MCP ([homeassistant-ai/ha-mcp](https://github.com/homeassistant-ai/ha-mcp)),
which can write the config of the house: automations, scripts, scenes,
helpers, dashboards, the registries and service calls. The owner chose it,
with a Home Assistant admin user of its own, apart from `agent-household`.

- **The path.** The coordinator calls the central MCP gateway on
  `household-hamcp` and `household-hamcp-ask` with its own key
  ([mcp-gateway.md](mcp-gateway.md#ha-mcp-of-the-household)). The gateway
  sends the call to `ha-mcp` in `agents-household`
  (`kubernetes/apps/ai/agents/household/ha-mcp/`): the image
  `ghcr.io/homeassistant-ai/ha-mcp` (pinned by digest), `ha-mcp-web` on port
  8086 at `/mcp`. It holds the token of the admin user `agent-household-mcp`
  (the SOPS Secret `ha-mcp-token`, key `HOMEASSISTANT_TOKEN`) and calls the
  REST API and the WebSocket API of the Service `home-assistant`.
- **The network.** Only the gateway reaches the server. The server reaches
  port 8123 of Home Assistant, where a Cilium L7 rule passes the paths under
  `/api/` only (`/api/websocket` included), port 10000 of Puppet
  ([dashboard screenshots](#dashboard-screenshots)), and DNS for these two names: no
  update check and no other address. Home Assistant has no network policy of
  its own, so nothing opens on its side.
- **The tools.** `kubernetes/apps/ai/mcp-gateway/tools/ha-mcp.json` lists the
  92 tools of the pinned release, read from the source of its tag
  (`python3 hamcp_tools.py dump`), and `ha-mcp-classes.json` puts each in
  one class. A tool with no class fails `test_hamcp_tools.py`, so a release
  with a new tool fails CI until a pull request gives it a class. The classes
  and the routes (`python3 hamcp_tools.py table`):

| Class | Tools | `household-hamcp` | `household-hamcp-ask` |
| --- | --- | --- | --- |
| House reads | `ha_config_get_category`, `ha_config_get_label`, `ha_get_device`, `ha_get_entity`, `ha_get_integration`, `ha_get_operation_status`, `ha_get_overview`, `ha_get_skill_guide`, `ha_get_state`, `ha_get_system_health`, `ha_get_zone`, `ha_list_floors_areas`, `ha_list_services`, `ha_search` | Yes | No |
| History, logs and traces (G-D on ha_get_logs) | `ha_get_automation_traces`, `ha_get_history`, `ha_get_logs` | Yes | No |
| Automations, scripts and scenes | `ha_config_get_automation`, `ha_config_get_scene`, `ha_config_get_script`, `ha_config_set_automation`, `ha_config_set_scene`, `ha_config_set_script`, `ha_reload_core` | Yes | No |
| Helpers and groups | `ha_config_list_groups`, `ha_config_list_helpers`, `ha_config_set_group`, `ha_config_set_helper` | Yes | No |
| Registry writes | `ha_config_set_category`, `ha_config_set_label`, `ha_set_area_or_floor`, `ha_set_device`, `ha_set_entity`, `ha_set_zone` | Yes | No |
| Dashboards (G-G on each screenshot) | `ha_config_get_dashboard`, `ha_config_list_dashboard_resources`, `ha_config_set_dashboard`, `ha_get_dashboard_screenshot` | Yes | No |
| House files (G-F on each) | `ha_list_files`, `ha_read_file`, `ha_write_file` | Yes | No |
| To do lists and calendars | `ha_config_get_calendar_events`, `ha_config_set_calendar_event`, `ha_get_todo`, `ha_remove_todo_item`, `ha_set_todo_item` | Yes | No |
| Device control (G-C on ha_call_service) | `ha_bulk_control`, `ha_call_service` | Yes | No |
| Writes that need a person (G-F on ha_delete_file) | `ha_config_delete_dashboard`, `ha_config_remove_automation`, `ha_config_remove_calendar_event`, `ha_config_remove_category`, `ha_config_remove_group`, `ha_config_remove_label`, `ha_config_remove_scene`, `ha_config_remove_script`, `ha_delete_file`, `ha_remove_area_or_floor`, `ha_remove_device`, `ha_remove_entity`, `ha_remove_helpers_integrations`, `ha_remove_zone`, `ha_restart`, `ha_set_integration` | No | Yes |
| Off on every route (and DISABLED_TOOLS of the server) | `ha_call_delete_tool`, `ha_call_event`, `ha_call_read_tool`, `ha_call_write_tool`, `ha_config_delete_dashboard_resource`, `ha_config_get_yaml`, `ha_config_set_dashboard_resource`, `ha_config_set_yaml`, `ha_dev_manage_server`, `ha_dev_manage_settings`, `ha_eval_template`, `ha_get_app`, `ha_get_camera_image`, `ha_get_hacs_info`, `ha_manage_app`, `ha_manage_backup`, `ha_manage_blueprints`, `ha_manage_custom_tool`, `ha_manage_energy_prefs`, `ha_manage_hacs`, `ha_manage_logs`, `ha_manage_pipeline`, `ha_manage_radio`, `ha_manage_security_policy`, `ha_manage_theme`, `ha_manage_updates`, `ha_report_issue`, `ha_search_tools` | No | No |

- **Off.** The class off is on no route, and the server disables it too
  (`DISABLED_TOOLS`, `python3 hamcp_tools.py disabled`); its flags turn off
  the tool search and its call proxies, code mode, the YAML, dev and
  security policy tools, and the settings page. The file tools and the
  dashboard screenshots are beta features, so the master flag
  `ENABLE_BETA_FEATURES` is `true`, and each other beta flag is `false` by name. `ha_config_get_yaml` is off:
  it reads any key of any config file by a glob, and the config is in git.
  `ha_reload_core` is on: it reloads the YAML of an integration or one
  config entry, the step after an edit, and never restarts Home Assistant.
- **The house files.** `ha_list_files`, `ha_read_file` and `ha_write_file` reach
  the house content only (G-F, below), and `ha_delete_file` asks an adult. The
  files are on the volume ([The house content](#the-house-content)). The
  component refuses a write outside `www/`, `themes/`, `custom_templates/` and
  `dashboards/` too, until the other folders are in the options of its entry
  ([The extra file paths](#the-extra-file-paths)).
- **What applies when.** The text of a dashboard and the list of cards need no
  restart. A new dashboard and a change of a Python file need one. A YAML error in
  a package or in a `lovelace/` list starts Home Assistant in recovery mode, with
  no custom integration and so with no file tools: run `ha_get_system_health`
  with `config_check`, and read its warnings, before a restart.
- **The restart.** `ha_restart` asks an adult. It checks the config first and
  stops at an error. No argument skips the check: `confirm` must be true, and
  `safe_mode` starts Home Assistant with no custom integration and no card.
- **The ask route.** Each remove and delete, `ha_restart` and
  `ha_set_integration` (the options and the reconfigure of an entry), are on `household-hamcp-ask`
  only. The coordinator calls them through `coord_hamcp_ask`, and the
  approval plugin holds each call (`alwaysAskTools` `coord_hamcp_ask__*`)
  until an adult says yes on a card. `ha_remove_todo_item` stays on the free
  route: it is an edit of a list, as `todo__HassListRemoveItem` on
  `household-hass`.
- **The guardrails.** Five reject conditions of the gateway on
  `household-hamcp`, and G-F on `household-hamcp-ask` too (`python3
  hamcp_tools.py guards ROUTE`). An error of a condition refuses the call.
  - G-C, `ha_call_service`: refuses a WebSocket command (`ws_command`), a
    domain or a service that is absent or not lower case, the domains
    `auth`, `backup`, `cloud`, `hassio`, `person`, `pyscript`,
    `python_script`, `recorder`, `shell_command` and `update`, and each
    service of `homeassistant` but `turn_on`, `turn_off`, `toggle`,
    `update_entity` and `reload_<name>`: `restart`, `stop`, `set_location`
    and `check_config` are refused. The domains of devices, `notify`,
    `automation`, `script`, `scene`, `input_*`, `timer` and `counter` pass.
  - G-D, `ha_get_logs`: refuses the sources `supervisor` and
    `system_service` and any `sources` timeline. The logbook, the system log,
    the error log, the logger and the fault log pass.
  - G-E, `ha_set_entity`: refuses `new_entity_id` (as G-A: a new ID breaks
    the automations in git that use the old one), and `expose_to` and
    `expose_new_entities` (what Assist sees stays a choice of a person).
  - G-F, the file tools: an allow list of the argument `path`. It passes a file
    below `packages/`, `dashboards/`, `www/tnwks-kitchen/`,
    `www/tnwks-security/`, `custom_components/kitchen_lists/` and
    `custom_components/pacific_power_credits/`, and the two files
    `lovelace/resources/house.yaml` and `lovelace/dashboards/house.yaml`.
    `ha_list_files` takes these folders and the two `lovelace/` folders. A part
    of a path has letters, digits, `_`, `-` and `.` only, so a space, a
    backslash, a percent sign, a double slash, `.`, `..` and an absolute path
    are refused, as is a call with no path.
  - G-G, the screenshots: a dashboard of the house only
    ([dashboard screenshots](#dashboard-screenshots)).
- **The probe.** The household gateway probe (`HAMCP_HOUSEHOLD_ROUTE`) checks
  that no key and a random key get a 401, that the probe key lists exactly
  the tools of the rule, that G-C refuses `homeassistant.restart`, its upper
  case form, `hassio.host_reboot` and a WebSocket command, that the probe
  guard refuses a call that G-C lets through, that G-F refuses a write to
  `configuration.yaml` and a path with `..` (calls with no content, so they
  could write nothing), that G-G refuses a screenshot of Monitoring, of the
  settings, of the developer tools and of a raw path and lets a house dashboard
  through to the probe guard, that Puppet can not be reached, and that `ha_restart`, `ha_delete_file`,
  `ha_manage_backup` and `ha_config_remove_automation` are refused at the
  gateway (`refused: gateway`).

#### Set up the user and the token

The agents never change a Home Assistant user or token. The owner does this
once, and rotates the token every 180 days as in "Rotate a token".

1. In Home Assistant, Settings > People > Users, add the user
   `agent-household-mcp`, with "Can only log in from the local network" and
   "Administrator" on. HA-MCP needs an admin: its config, registry and
   WebSocket calls are for admins only.
2. Log in as `agent-household-mcp` in a private window, open the profile,
   then Security > Long-lived access tokens, and create a token named with
   the date.
3. Write `kubernetes/apps/ai/agents/household/ha-mcp/app/secret.sops.yaml` and
   encrypt it in place (the rule `kubernetes/.*\.sops\.ya?ml` of `.sops.yaml`
   gives the keys):

   ```yaml
   apiVersion: v1
   kind: Secret
   metadata:
     name: ha-mcp-token
   type: Opaque
   stringData:
     HOMEASSISTANT_TOKEN: <the token>
   ```

   `sops --encrypt --in-place kubernetes/apps/ai/agents/household/ha-mcp/app/secret.sops.yaml`
4. Add `./secret.sops.yaml` to the resources of
   `kubernetes/apps/ai/agents/household/ha-mcp/app/kustomization.yaml` (the
   test wants the file and the line together), and merge.
5. Check `kubectl -n agents-household logs deploy/ha-mcp`, then run the probe
   once (`kubectl -n agents-household create job --from=cronjob/platform-check-mcp-gateway-probe hamcp-check`)
   and read its `household-hamcp` rows.

To stop HA-MCP at once, delete the token or turn off the user
`agent-household-mcp` in Home Assistant: each call of the server then fails.

#### Update HA-MCP

Renovate opens one pull request for a new release, for the image and for
`HA_MCP_TOOLS_VERSION` of Home Assistant together (the group `ha-mcp` of
`.github/renovate.json5`: plain `X.Y.Z` releases, 7 days after the release).
Its CI fails until the dump is
of the new image: clone the tag (`git clone --depth 1 --branch v<tag> https://github.com/homeassistant-ai/ha-mcp.git`),
run `python3 kubernetes/apps/ai/mcp-gateway/tools/hamcp_tools.py dump <clone>/src/ha_mcp "<image:tag@digest>" > kubernetes/apps/ai/mcp-gateway/tools/ha-mcp.json`,
give each new tool a class, and put the tools of its route in the gateway
rule, the probe guard and the `toolFilter` of the coordinator (the tests
name each list that differs). Read the release notes for a new argument of
`ha_call_service`, `ha_get_logs`, `ha_set_entity`, `ha_restart`, a file
tool or a screenshot, and for a new beta flag: the master flag is on, so name it as `false`.

#### The component ha_mcp_tools

`ha_mcp_tools` runs inside Home Assistant and gives the server bridges into
Core (events, to-do items, automation config, config references, flows). It
must be of the release of the server image. `prepare-config.sh` installs it
from the source tarball of the tag, as the other add-ons, so the update card
of HA-MCP in the Marketplace is noise: never update it there. A copy from the
Marketplace has no `.tnwks-version`, so the next restart replaces it.

Its config entry is added once, by hand: Settings > Devices & services > Add
integration > HA-MCP > **HA-MCP File & YAML Tools**. Never pick **HA-MCP
Server**: it runs a second MCP server inside Home Assistant, on port 9584,
outside the gateway. The file tools of the entry are on for the house files
(`HAMCP_ENABLE_FILESYSTEM_TOOLS`, G-F). Its YAML tools stay in the class off,
and `ENABLE_YAML_CONFIG_EDITING` of the server stays `false`. Setting up the entry installs the pinned `ha-mcp`
package of its manifest into Home Assistant from PyPI.

#### The extra file paths

Once, by an admin in the app. The list is in `.storage`, not in git:

1. Settings > Devices & services > **HA-MCP — Manage Home Assistant with AI** >
   the entry **HA-MCP File & YAML Tools** > Configure (the gear). The form has
   the title **HA-MCP File & YAML Tools**.
2. In **Extra file paths** add four entries, each as an item of its own, with no
   slash at the start: `packages`, `lovelace`,
   `custom_components/kitchen_lists`, `custom_components/pacific_power_credits`.
   Leave **Extra YAML write keys** as it is.
3. Submit. It applies at once, with no restart. Open the form again: a path that
   the component refuses is dropped with no message.

#### Dashboard screenshots

The home agent looks at a dashboard with `ha_get_dashboard_screenshot` on
`household-hamcp` after it changes one. Its own browser stays closed to Home
Assistant. HA-MCP asks **Puppet** (`kubernetes/apps/ai/agents/household/puppet/`,
from balloob/home-assistant-addons, pinned by digest: the project has the tag
`latest` only), a headless Chromium that opens the page and answers with a
picture.

- **Which pages (G-G).** Each dashboard of the house, all its views, also one
  that the home agent makes later, with no pull request: the call gives its `url_path`, and
  `view_path` for a view. Refused are the dashboards of
  `lovelace/dashboards/infra.yaml` (Monitoring), each page that is no dashboard, and any
  `dashboard_path`. The rule rests on the names: Home Assistant takes a
  dashboard only with a hyphen in its URL path, and its own pages have none but the four
  of `PAGES_WITH_A_HYPHEN` in `hamcp_tools.py`. HA-MCP refuses a page that is no
  dashboard too. A new dashboard in `infra.yaml` must go into
  `INFRA_DASHBOARDS` there: `test_hamcp_tools.py` fails until it does.
  `include_screenshot` of `ha_config_get_dashboard` and `return_screenshot` of
  `ha_config_set_dashboard` use the same browser and follow the same rule.
- **Cameras.** The screenshots of Home and Security show the pictures of the
  cameras, and the owner accepts that. `ha_get_camera_image` stays off. The
  camera cards of Home load a still picture over HTTP, once the card is on the
  screen: a tall `height` shows them all, `"auto"` does not. The live view of Security
  streams through Home Assistant (go2rtc), so it needs no WebRTC. A card that does
  need WebRTC stays blank, because Puppet reaches port 8123 only.
- **The network.** Only HA-MCP reaches Puppet, which has no login. Puppet reaches
  Home Assistant on port 8123 and DNS for that one name, with no internet, so
  a frame or a picture from another address (Mealie, Grafana) stays blank.
- **The user.** Puppet runs with the token of `agent-household`, an
  administrator ([the household route](#the-household-route)). Its init container
  writes the options file into memory, mode 0400.
- **What this opens.** Puppet runs the JavaScript of the cards, and the home agent
  writes those cards. So code in a card can do, during a screenshot, what an
  administrator can do in the app: past G-C, past G-G and past the cards of the
  ask route, with no person there. Neither the gateway nor the network rule
  sees it. A Home Assistant user that is no administrator would take most of this away.
- **The pod.** Puppet starts Chromium with `--no-sandbox`. So the pod holds it: no root,
  no capability, a read-only root file system, no service account token.
- **The picture** comes back as an event stream, the default of HA-MCP. Do not set
  `HAMCP_HTTP_JSON_RESPONSE`: the gateway fails on a large picture in a plain
  JSON answer.
- **The theme.** `theme` and `dark_mode` stay in the profile of `agent-household` after
  the screenshot. The home agent leaves them out.
- **The wall display** is 720 by 1280. Its tabs are in the hash of the address,
  which HA-MCP does not take, so a screenshot shows its Home tab only.

The usage note of the agent is `dashboard-screenshots.md` of the household agent (the
Agent Guidance plugin). CI renders the real dashboards and cards with the pinned
Home Assistant, HA-MCP and Puppet (`puppet/tests/render_check.py`), so an update of
one of the three is checked before the merge.

To stop the screenshots alone, set `HAMCP_ENABLE_DASHBOARD_SCREENSHOT` to `false` in
`ha-mcp/app/helmrelease.yaml`.

## Break-glass

- **SSO broken:** on the login page's welcome screen, follow the link to the
  HA login (or go straight to `/?skip_oidc_redirect=true`) and use the owner
  account with its TOTP code.
- **Proxy settings broken** (UI unreachable through ingress): use the
  port-forward above and fix them under Settings > System > Network.
