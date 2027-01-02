# Changelog

Notable changes to this repository, newest first. Each PR adds a Changie
fragment under `.changes/unreleased/`; merging to `main` releases them.

## v2.894.0 - 2027-01-02

### Added

* A Job that asks each public route of site 1 from inside the cluster and compares the answers with the rule list (kubernetes/apps/networking/envoy-gateway/route-checks/). It only reads, it has test routes of its own, and it goes away after its run.

## v2.893.0 - 2027-01-02

### Changed

* ski-dev: a newer preview of pull request 78 of the ski planner

## v2.892.0 - 2027-01-02

### Changed

* ski-dev: the dev site shows the open pull request 78 of the ski planner

## v2.891.1 - 2027-01-02

### Fixed

* The failover test of the edge asks a new proxy from before its port opens: it reads the address from the CiliumEndpoint of the pod. A wrong first answer is always a FAIL.

## v2.891.0 - 2027-01-02

### Changed

* ski-planner: the bare address opens the new page

### Fixed

* networking: the failover test of the edge may remove its own route again. The ConfigMap of its script no longer has a name that the role lists.

## v2.890.0 - 2027-01-02

### Changed

* ski-dev: the dev site shows the open pull request 76 of the ski planner, and its bare address opens the new page

## v2.889.0 - 2027-01-02

### Changed

* ski-elevation: suspended again after its run that makes the 3D ground of three invented places

## v2.888.1 - 2027-01-02

### Fixed

* ski-elevation: the right hashes of the Python libraries, a library of the system that they need, and log parts that can be read whole. One run on 2 January at 16:40 UTC

## v2.888.0 - 2027-01-02

### Changed

* ski-elevation: suspended again after its run that makes the 3D ground of three invented places

## v2.887.0 - 2027-01-02

### Changed

* ski-elevation: one run on 2 January at 13:25 UTC, which makes the 3D ground of three invented places

## v2.886.0 - 2027-01-02

### Changed

* The suspended job ski-elevation-try can make the 3D ground of three invented places, with the command of the ski planner that is not released yet. It may reach three more hosts (aerial photos and Python libraries), and its memory limit is 2 GiB. It does not run before one more pull request

## v2.885.0 - 2027-01-02

### Added

* A Job that tests on the live public Gateway of site 1 that one of the two controller pods is enough when a proxy restarts (kubernetes/apps/networking/envoy-gateway/test-9/). It has a role and an admission rule of its own, and it goes away after its run.

## v2.884.0 - 2027-01-02

### Changed

* ski-dev: the dev site runs release 0.43.0 of the ski planner

## v2.883.0 - 2027-01-02

### Changed

* ski-elevation: suspended again after its last run, which passed with a limit of 5 m

## v2.882.0 - 2027-01-02

### Changed

* ski-elevation: the third run once more, on 2 January at 06:40 UTC, and its log stays for 3 hours

## v2.881.0 - 2027-01-02

### Changed

* ski-elevation: suspended again after its third run

## v2.880.0 - 2027-01-02

### Removed

* agents: the vault servers of main, finance and infra are gone (effort 0017, WS10), with their MCP gateway routes, keys, probes and network policies, the volumes and claims of the old vaults in agents-main, agents-finance and agents-household, the vault backups of main and finance (the old snapshots stay in their repositories) and the mount of the old vault in the infra gateway. Each agent has its notes in its workspace. The exports, their claims in storage and all files stay

## v2.879.0 - 2027-01-02

### Added

* Routes of the Gateway API for the other 24 public route objects, on site 1. The routes of today stay as they are.

## v2.878.0 - 2027-01-02

### Changed

* ski-elevation: a third and last run, on 2 January at 05:10 UTC, with survey marks on the ground only

## v2.877.0 - 2027-01-02

### Changed

* ski-elevation: suspended again after its second run

## v2.876.0 - 2027-01-02

### Added

* Kustomize components that give a route of the Gateway API its access rule (kubernetes/components/edge-route), and the first route that uses them, of echo-server.

## v2.875.0 - 2027-01-02

### Changed

* ski-elevation: a second run with another tile, on 2 January at 04:20 UTC, which tests a limit of 5 m

## v2.874.0 - 2027-01-02

### Changed

* ski-elevation: the elevation try is suspended again after its one run

## v2.873.0 - 2027-01-02

### Changed

* ski-dev: the dev site runs release 0.39.0 of the ski planner and shows the backcountry screen with invented places

## v2.872.1 - 2027-01-02

### Fixed

* Two tests no longer fail at random: the setup of the household share policies and the request checks of the seal endpoint

## v2.872.0 - 2027-01-02

### Added

* Envoy Gateway v1.10.1 on site 1 with a public Gateway, its policies, a test route, alerts and a runbook (docs/operations/envoy-gateway.md). It gets no traffic.

## v2.871.0 - 2027-01-01

### Added

* The cluster server of infra can show the state of Gateway API objects on both sites: get, list and watch in the namespaces that it already reads.

## v2.870.0 - 2027-01-01

### Changed

* The restore test of the household shares is off the list again: all three passed on 2026-12-31

## v2.869.0 - 2027-01-01

### Changed

* ski-elevation: one run of the elevation try, on 2 January at 03:07 UTC

## v2.868.0 - 2027-01-01

### Added

* The CRDs of the Gateway API v1.6.1 (standard channel) and of Envoy Gateway v1.10.1 on both sites, as two HelmReleases from the published charts, pinned by digest. No uninstall, rollback or upgrade of them deletes a CRD.
* A namespace of its own has a suspended job that will measure one public elevation tile against known survey marks, for the ski planner. It can reach the store of the tile and nothing else. It waits for a release of the app, and the app uses nothing of it.

## v2.867.0 - 2027-01-01

### Changed

* ski-planner: the live site and its collector run release 0.34.0

## v2.866.0 - 2027-01-01

### Changed

* ski-dev: the dev site runs release 0.34.0 of the ski planner

## v2.865.0 - 2027-01-01

### Removed

* The empty namespace ski-preview, which the dev site of the ski planner left, with its read rights and its LEAVING entry

## v2.864.0 - 2027-01-01

### Changed

* ski-planner: the test of the models is suspended again after its one run

## v2.863.0 - 2027-01-01

### Changed

* Each config that called the internal host of an app with a name under the apex uses that name now: the links of the alerts, the addresses that Grafana, Immich and Home Assistant give out, and the sign-out and sign-in addresses. The internal hosts stay.

## v2.862.0 - 2027-01-01

### Added

* GitHub: the rulesets, the environments and the release App variable of the public repository tnwks-ski-planner

## v2.861.0 - 2027-01-01

### Changed

* ski-planner: the live site and its collector run release 0.25.2

## v2.860.0 - 2027-01-01

### Changed

* things-api: the storefront backend runs release 0.3.0, the first one built from the new public repository. It brings stripe-go 87.3.0, go-mail 0.8.2, x/image 0.49.0 and pgx 5.14.1. There is no database migration in it.

## v2.859.0 - 2027-01-01

### Changed

* ski-planner: the test of the models runs one time, on 1 January 2027 at 10:07 UTC

## v2.858.0 - 2027-01-01

### Changed

* ski-planner: the suspended test of the models uses release 0.24.1, tells a reached limit of the plan from a model that did not pass, and can be started for one day only

## v2.857.0 - 2027-01-01

### Changed

* The live ski planner runs 0.24.1: clearer avalanche wording and a model step, both still off

## v2.856.0 - 2027-01-01

### Changed

* The uptime probes ask seven more apps for their names under the apex. The probes of Alertmanager, Prometheus and Pyrra are new, and run from homelab-wsl-02.

## v2.855.0 - 2027-01-01

### Added

* A suspended test of three local models and Claude Sonnet on the model bridge for the summary of the ski planner, with a gateway key of its own that lists only these four. The Sonnet name comes off the key before the app gets a second user

## v2.854.0 - 2027-01-01

### Added

* The Deploy workflow gives a new public repository its first copy of the privacy denylist (docs/operations/github.md)

### Changed

* The public repositories tnwks-finance-sync and tnwks-packing-api have secret scanning (docs/operations/github.md)

## v2.853.1 - 2027-01-01

### Fixed

* The live ski planner runs 0.23.1: corrections of the daily score of the forecasts

## v2.853.0 - 2027-01-01

### Changed

* The uptime probes ask nine more apps for their names under the apex, two of them (Frigate and Z-Wave JS UI) for the first time. An alert message with no dashboard link of its own links to Grafana at its name under the apex.

## v2.852.0 - 2026-12-31

### Changed

* ski-dev: the preview site of the ski planner is now the dev site, at ski-dev.home.arpa; ski-preview.home.arpa stops. A release reaches dev on its own, and the live site by a pull request that waits for a merge by hand

## v2.851.0 - 2026-12-31

### Changed

* The uptime probes ask eleven LAN-only apps and the sign-in server for their names under the apex, seven of them for the first time. The links of Alertmanager, Prometheus and Sonarr use those names too.

## v2.850.0 - 2026-12-31

### Added

* Pyrra: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Z-Wave JS UI: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Frigate: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Firefly III: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Grafana: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* changedetection: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Transcriber: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* UniFi: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* The Wazuh dashboard: a name under the apex next to the internal one, with the sign-in at the entry host under the apex.
* Immich: a name under the apex next to the internal one.
* On the LAN, the router answers the names under the apex of Home Assistant, Jellyfin and the household UI.

### Removed

* The test name under the apex of the router, with its lines in the record test and its runbook.

## v2.849.0 - 2026-12-31

### Added

* Alerts for the collector of the ski planner, when a run is 3 hours late, when no run was stored for 24 hours, and when its storage fails again and again.

## v2.848.0 - 2026-12-31

### Added

* On the LAN, the router leads the host of the sign-in server under the apex to its own VIP on the internal controller. The internal host stays.

## v2.847.0 - 2026-12-31

### Added

* A name under the apex for the LAN-only apps of site 2, next to the internal one: ImmichFrame, the kitchen screensaver, Prowlarr, qBittorrent, Radarr, the ski planner and Sonarr.

### Removed

* The CNAME test record under the apex of the router, with its check in the record test.

## v2.846.0 - 2026-12-31

### Added

* The internal Ingresses of the sign-in server, Jellyfin, Home Assistant and the household UI also have the hosts under the apex. The internal hosts stay.

## v2.845.0 - 2026-12-31

### Changed

* The ski planner and its preview site run 0.22.0: the daily score of the forecasts starts with two public reference towns

## v2.844.0 - 2026-12-31

### Removed

* aws and cloudflare: the plan gate files of changes that are applied

## v2.843.0 - 2026-12-31

### Added

* The Cognito app client of Immich also holds its callbacks and its logout URL under the apex, and the client of the sign-in server the landing page of Grafana there. The internal URLs stay.

## v2.842.0 - 2026-12-31

### Added

* A name under the apex for the LAN-only apps of site 1, next to the internal one: Alertmanager, blackbox-exporter, the Grafana kiosk host, Hajimari, the Mealie kiosk host, the Obsidian database and Prometheus. A check of the record test holds both names of an app to the same Ingresses and paths.

### Changed

* Encrypted Client Hello is off for the main zone, and the Cloudflare module takes settings for one zone (zone_settings).

## v2.841.0 - 2026-12-31

### Changed

* The repositories tnwks-finance-sync and tnwks-packing-api are public, things-api gets the new public repository tnwks-things-api, and the two transcriber repositories have secret scanning (docs/operations/github.md)

## v2.840.0 - 2026-12-31

### Changed

* The repositories tnwks-transcriber and tnwks-transcriber-web are public (docs/apps/transcriber.md), so their Actions run as those of the other public repositories

## v2.839.0 - 2026-12-31

### Changed

* The page and the collector of the ski planner run in two pods and log in to the database, which holds the results, so a new page stops nothing

## v2.838.0 - 2026-12-31

### Changed

* ski-planner: the live site runs release 0.19.0

## v2.837.1 - 2026-12-31

### Fixed

* The infra browser opens the ski planner with its port, since Chrome turns plain http with no port into https (docs/apps/browserless.md)

## v2.837.0 - 2026-12-31

### Changed

* ski-preview: the page shows release 0.19.0 of the ski planner in place of a branch

## v2.836.0 - 2026-12-31

### Added

* The browser of the infra agent may open one site inside, the ski planner, by its exact name and to its pod only (docs/apps/browserless.md)

## v2.835.0 - 2026-12-31

### Changed

* The seal makes the model key of the ski planner, so nobody types it

## v2.834.0 - 2026-12-31

### Removed

* mikrotik: the plan gate file of the router record of the ski preview, which is applied

## v2.833.0 - 2026-12-31

### Changed

* The workflow agents run tnwks-workflow-agents 0.17.0, so each run writes its model calls and tokens for the AI Usage board

### Fixed

* ci: the inventory of outside sources names the three GitHub addresses that came to main while its pull request was open (the CRD program of the edge lab and the terrain check of the ski planner), as sources without a copy, so the check outside_sources passes again (effort 0023, WS1)

## v2.832.1 - 2026-12-31

### Fixed

* ci: a running privacy check of a pull request is not cancelled by an edit of its title or text, so no cancelled check stays on the commit and stops an automatic merge

## v2.832.0 - 2026-12-31

### Added

* The board AI Usage shows what the agents use, by trust domain, conversation, tool and workflow run, with two alerts, for a plan week on pace to pass its limit and for tool calls that fail

## v2.831.0 - 2026-12-31

### Added

* Terraform CI: a root can have a plan role and no apply role (owner_applied), so CI plans it and only the owner applies it. The state root makes such a role for prod/source-copies (effort 0023)

### Changed

* ski-planner: the build of the router data has a memory limit of 4 GiB in place of 8 GiB; monitoring: NodeContainerMemoryNearLimit also covers worker 2 of homelab-wsl-02, past 95% of its 13 GiB

## v2.830.0 - 2026-12-31

### Added

* ci: an inventory of outside sources (infrastructure/outside-sources/inventory.yaml) lists what this repository takes from GitHub, in 13 classes with their method of copy, and the CI check outside_sources fails when a file names a GitHub address that it does not cover (effort 0023, WS1). The inventory also names 5 sources that stay without a copy, each with its reason

### Changed

* Terraform drift: the nightly check is on again for prod/cloudflare, prod/github, prod/healthchecks, prod/mikrotik and prod/unifi after their state moves (effort 0018, task 7.1).

## v2.829.0 - 2026-12-31

### Changed

* PyYAML 6.0.5 and AWS provider 6.75.0 in the locks of the two bootstrap roots

## v2.828.0 - 2026-12-31

### Added

* Seal targets for the database login and the model key of the ski planner, with recipients for each copy

### Changed

* The infra gateway runs agent image 0.41.0, whose seal plugin makes database logins

## v2.827.0 - 2026-12-31

### Added

* A preview site of the ski planner at http://ski-preview.home.arpa, with samples only and no egress

## v2.826.0 - 2026-12-31

### Changed

* ski-planner: the terrain check is suspended again. Its run on 31 December 2026 broke and gave no result

## v2.825.0 - 2026-12-31

### Changed

* ski-planner: the terrain check runs one time, on 31 December 2026 at 14:07 UTC

## v2.824.0 - 2026-12-31

### Added

* Admission policies for Envoy Gateway on both WSL clusters: one permitted Lua script, and no check with failOpen.

### Removed

* The public Ingress objects of seven apps on homelab-wsl-02, where no controller serves their class. The apps keep their public routes on homelab-wsl and their internal routes on both sites.

## v2.823.0 - 2026-12-31

### Added

* ski-planner: a suspended CronJob that can run the open terrain model on one square near Mt. Hood and compares it with a public map (effort 0024, phase 4). Site 2 only, at most 8 GiB of memory and 12 hours. The app does not use the result.

## v2.822.0 - 2026-12-31

### Changed

* The model bridge keeps up to 24 live conversations, not 16, so fewer of them end early and send their whole context again

## v2.821.1 - 2026-12-31

### Fixed

* The metrics of the personal agents keep the name of the agent, the tool and the reason of a failed tool call, which all read other before

## v2.821.0 - 2026-12-31

### Changed

* The sign-in server answers 401 at the path "/" when a request has no session, so that Envoy Gateway can ask it for a session. Each other path answers as before.

## v2.820.0 - 2026-12-31

### Added

* A list of the access rule of each route of both sites (kubernetes/apps/networking/envoy-gateway/rules.yaml), and a test that compares it with the routes in git.

## v2.819.0 - 2026-12-31

### Changed

* Cilium 1.20.6 on homelab-wsl

## v2.818.0 - 2026-12-31

### Changed

* Ski planner 0.9.0: the new page at /next/ lists all resorts with their forecasts and drives

## v2.817.0 - 2026-12-31

### Changed

* Cilium 1.20.6 on homelab-wsl-02

## v2.816.0 - 2026-12-31

### Added

* agents: a restore test of the shares of the coordinator, finance and health, listed for one run on the first nightly snapshots after the switch (effort 0017). It restores each snapshot into a scratch volume and compares it with the live share, read only. The state of each check Job holds the verdict.

## v2.815.0 - 2026-12-31

### Changed

* Edge proxy lab at site 2: one Job is now the upgrade test of Envoy Gateway, and the last run of the live version is its control

## v2.814.1 - 2026-12-31

### Fixed

* The MCP gateway probe no longer fails when a restart of Home Assistant changes the order of the values of an enum, and a failed run of the Valheim archive job goes after a day

## v2.814.0 - 2026-12-31

### Changed

* Alertmanager 0.35.1, tuppr 0.5.18, local-path-provisioner 0.0.39 and cel-go 0.33.5

## v2.813.0 - 2026-12-31

### Changed

* The merge check covers tnwks-ski-planner: an agent merge there needs a green Merge gate, and no longer a review on each pull request

## v2.812.0 - 2026-12-31

### Changed

* The household agent and its restore-test checks move to tnwks-agent-image 0.39.0, OpenClaw 2026.12.24

## v2.811.0 - 2026-12-31

### Changed

* Ski planner 0.3.0: a new page at /next/ with a 3D map of Crystal Mountain, beside the old page

## v2.810.0 - 2026-12-31

### Changed

* Ski planner 0.2.0: snow in inches, the snow reports of Mt. Bachelor and Mt. Spokane (two new hosts in its network policy) and a new pick rule

## v2.809.1 - 2026-12-31

### Security

* Secret scanning and push protection are on for the public repository tnwks-ski-planner

## v2.809.0 - 2026-12-31

### Changed

* The repository tnwks-ski-planner is public (docs/apps/ski-planner.md), so its Actions run on the free minutes of public repositories

## v2.808.0 - 2026-12-31

### Changed

* The infra agent and its workspace-backup restore-test check move to tnwks-agent-image 0.39.0, OpenClaw 2026.12.24

## v2.807.0 - 2026-12-31

### Added

* Edge proxy lab at site 2: steps for a refusal by default, 18 listeners, rewrites with regular expressions, body limits and leader election

## v2.806.0 - 2026-12-31

### Changed

* Mealie runs on homelab-wsl-02, to free memory on a homelab-wsl worker: homelab-wsl keeps it at 0, its database a replica.

## v2.805.2 - 2026-12-31

### Fixed

* Firefly: the Passport keys are writable files, so its data clean-up runs to the end at each start; the rehearsal on a copy is removed

## v2.805.1 - 2026-12-31

### Fixed

* Household agent: its Mealie tools follow Mealie to either WSL site

## v2.805.0 - 2026-12-31

### Added

* Firefly: a rehearsal of its own data clean-up on a scratch copy of the database, removed again when the result is read

## v2.804.0 - 2026-12-31

### Added

* Edge proxy lab at site 2: one-shot Jobs that test an edge proxy with an external sign-in check, on made-up data

## v2.803.1 - 2026-12-31

### Security

* Ansible tooling updates in one change: wcmatch 13.0 (security), ansible-lint 26.11.1 and a new digest of the ubuntu build image of the Coral shim

## v2.803.0 - 2026-12-31

### Changed

* Updates of the platform apps in one change: Python 3.15.3 in the last five manifests, workflow agents 0.15.0, git gate 0.9.0 and Mealie MCP 0.2.0

## v2.802.0 - 2026-12-31

### Changed

* Move the model bridge and the Trivy operator of homelab-wsl to worker 1, to free memory on worker 2.

## v2.801.0 - 2026-12-31

### Removed

* MikroTik Terraform: the plan gate file of the ski planner router record is gone; the record is applied

## v2.800.0 - 2026-12-31

### Removed

* Remove the browser of homelab-wsl. The infra and household agents use the one on homelab-wsl-02.

## v2.799.0 - 2026-12-31

### Added

* Ski planner, a test version on the home network (docs/apps/ski-planner.md): one pod on homelab-wsl-02 reads the forecasts and serves the page at ski.internal.tnwks.us. No public name, no login, no database and no Secret.

## v2.798.0 - 2026-12-31

### Removed

* Edge proxy lab at site 2: the one-shot Jobs that compared edge proxies on made-up data have finished and are removed

## v2.797.0 - 2026-12-31

### Changed

* Edge proxy lab at site 2: one more run that logs how each edge proxy reads more forms of a path, on made-up data

## v2.796.0 - 2026-12-30

### Changed

* Edge proxy lab at site 2: one more form of an edge proxy, Traefik with the Gateway API, on made-up data

## v2.795.0 - 2026-12-30

### Changed

* Edge proxy lab at site 2: a valid address for the closed path, and a second run of Traefik with encoded slashes off

## v2.794.0 - 2026-12-30

### Changed

* kopiur 0.11.7, and its CRDs now move with the chart on an upgrade
* Edge proxy lab at site 2: each test pod stays 30 minutes after its end, so the logs of its containers can be read

## v2.793.0 - 2026-12-30

### Changed

* The household agent runs agent image 0.38.1 (OpenClaw 2026.12.22) and uses the browser at homelab-wsl-02 (browserless-site2). No agent uses the browser of homelab-wsl now

## v2.792.0 - 2026-12-30

### Changed

* The Valheim server has no password; only its allowed client network can join

## v2.791.0 - 2026-12-30

### Added

* Edge proxy lab at site 2: one-shot Jobs that compare edge proxies with an external sign-in check, on made-up data

## v2.790.0 - 2026-12-30

### Changed

* A lost database of the ski planner is restored from its backup. The patch that made an empty one at the first start is removed

## v2.789.0 - 2026-12-30

### Changed

* CI: the observability tests parse YAML with the C loader, a test file that the test map does not know runs on every pull request, and a new app no longer makes the map stale. The four longest test files have a runner of their own

## v2.788.0 - 2026-12-30

### Changed

* The infra agent runs agent image 0.38.1 (OpenClaw 2026.12.22) and uses the browser at homelab-wsl-02 (browserless-site2). Household still uses the one of homelab-wsl

## v2.787.0 - 2026-12-30

### Added

* Ski planner, the platform only (docs/apps/ski-planner.md): the private repository tnwks-ski-planner, the namespace ski-planner on homelab-wsl-02 with deny by default, its database with a standby on homelab-wsl and a backup, and a Valhalla router with a CronJob that builds its road data each month. No public name and no web service yet.

## v2.786.0 - 2026-12-30

### Changed

* Merge check: a new image of the live agents, and with it a new OpenClaw version, waits for the owner

## v2.785.0 - 2026-12-30

### Added

* A second browser for the agents at homelab-wsl-02 (browserless-site2), beside the one of homelab-wsl. No agent uses it yet

## v2.784.0 - 2026-12-30

### Changed

* Diagram render server of the infra agent: image tnwks-diagram-mcp 0.4.0, with the current coe-diagram kit of tnwks-coe.

## v2.783.1 - 2026-12-30

### Fixed

* UniFi Network Application 10.6.111

## v2.783.0 - 2026-12-30

### Changed

* Prowler 5.55.0, with its check catalogue. The scan lists do not change

## v2.782.0 - 2026-12-30

### Changed

* Terraform providers: cloudflare 5.30.0, and aws 6.75.0 in prod/aws

## v2.781.4 - 2026-12-30

### Fixed

* Python 3.15.3 in the check, backup and helper pods. The share check Job of the household gets a new name, since a finished Job can not take a new image

## v2.781.3 - 2026-12-30

### Fixed

* Routine updates in one change: kube-prometheus-stack 93.11.1 and rclone 1.76.1

## v2.781.2 - 2026-12-30

### Fixed

* The dashboard screenshots of the home agent show the local time, and its guidance says how to look at a picture

## v2.781.1 - 2026-12-30

### Fixed

* Routine updates in one change: cloudflared 2026.12.2, reflector 10.0.81, playwright 1.66.1, ruff 0.17.8, and new digests of the python and actions-runner images. The storage check Job gets a new name, since a finished Job can not take a new image

## v2.781.0 - 2026-12-30

### Added

* The home agent can take a screenshot of a house dashboard (ha_get_dashboard_screenshot of HA-MCP) and see whether a change looks right. A new app, Puppet in agents-household, renders the page. Only HA-MCP reaches it, and it reaches Home Assistant only. The gateway refuses Monitoring and each page that is no dashboard. The merge starts the MCP gateway, HA-MCP and the household agent again.

## v2.780.0 - 2026-12-30

### Changed

* The owner merges fewer pull requests. The tier file of the merge check keeps the controls only (what decides a merge, what an agent may do, GitHub and AWS identity, unproven SOPS files); the model reviews the rest, and a flag gets a second review

## v2.779.1 - 2026-12-30

### Fixed

* household agent: the start check reads the hash of the coordinator key from the route coordinator-vault, since its key on household-browser is gone

## v2.779.0 - 2026-12-30

### Removed

* playwright-mcp: the household coordinator uses the native browser only, and the unused route main-browser is gone; finance and health keep the Playwright browser

## v2.778.0 - 2026-12-30

### Changed

* The house content of Home Assistant (packages, dashboards but Monitoring, our own cards and integrations, and the lists of them) lives on its volume, where the household agent changes it. The init container copies it from git one time, and from then on a change of these files in git has no effect. Third-party cards and the Monitoring dashboard stay in git, in lovelace/*/infra.yaml and dashboards-infra/. The merge restarts Home Assistant.

## v2.777.0 - 2026-12-30

### Added

* The household agent can list, read and write the files of the house content through HA-MCP (guardrail G-F, an allow list of paths), and it can delete such a file or restart Home Assistant after an adult says yes on a card. Git still mounts these files read-only, so a write works only after the content moves to the volume.

## v2.776.0 - 2026-12-30

### Changed

* Renovate may have 25 pull requests open instead of 12, and our own images have no limit, so pull requests that wait for a review no longer block the queue

## v2.775.0 - 2026-12-29

### Changed

* The dummy target of the seal has a domain of its own (test) and holds the file before the last one, for the last build check of sealed files (effort 0012, task 7.2)

## v2.774.1 - 2026-12-29

### Fixed

* household: the memory search of the three agents no longer lowers the rank of a workspace note by the age of its file (evergreen on the root entry).

## v2.774.0 - 2026-12-29

### Added

* seal: the target openai-cost-admin-key, so the admin key of the OpenAI cost job is typed in the masked prompt.

## v2.773.2 - 2026-12-29

### Fixed

* The daily check of the model keys leaves out a name that points at a model the key lists (agents-lab for the key of infra)

## v2.773.1 - 2026-12-29

### Fixed

* observability: the OpenAI cost job names the missing scopes of an HTTP 403, and says when its key is not an admin key.

## v2.773.0 - 2026-12-29

### Changed

* agents: the coordinator, finance and health move to mode remote of OpenShell in one step, each with its share as its workspace (effort 0017). The start of the pod copies the old workspaces beside the notes, makes the three sandboxes again on the shares with the sandbox image, and proves each one before the gateway starts. The vault tools of the coordinator and of finance go away, as the notes are in the workspace, and the daily backup leaves the workspaces to the snapshots of the shares. The household pod now needs the NFS server to start

## v2.772.0 - 2026-12-29

### Added

* agents-household: one pinned snapshot of each workspace share and of the state volume agent-state before the switch of the three agents (effort 0017)

### Removed

* The purge test of the secret store of the infra agent, after its run passed (effort 0012, task 5.3)

## v2.771.0 - 2026-12-29

### Removed

* ai: the three shared Secrets of LiteLLM and the model bridge. Each value has a file of its own, and each reader uses it.

## v2.770.1 - 2026-12-29

### Fixed

* Both homelab-wsl workers get a memory limit of 17 GiB: at 15 GiB worker 2 sat at its limit, swapped and stalled the site

## v2.770.0 - 2026-12-29

### Added

* **govee2mqtt**: bridge the Govee outdoor lights into Home Assistant over MQTT, through the Govee cloud API (homelab-wsl only). The init container of mosquitto adds its MQTT user.

## v2.769.0 - 2026-12-29

### Changed

* agents: the restore test of the household notes is a template again, with a placeholder for the name of each snapshot.

## v2.768.0 - 2026-12-29

### Changed

* agents: the restore test of the household notes is out of the list after its pass on 2026-12-28, and its check has the image of the gateway (0.37.1).

## v2.767.0 - 2026-12-29

### Added

* agents: two targets of the seal for govee2mqtt, the key of the Govee cloud API (govee2mqtt-api-key) and the password of its MQTT user (govee2mqtt-mqtt-password, two copies).

## v2.766.1 - 2026-12-28

### Fixed

* The household agent and its restore-test check move to tnwks-agent-image 0.37.1, still on OpenClaw 2026.12.21. The mute button of web Talk now keeps a muted microphone muted when the voice changes during a call, and it also mutes split Talk. The infra agent already runs this image.

## v2.766.0 - 2026-12-28

### Added

* agents: a restore test of the notes of the coordinator and of finance, listed for one run (effort 0017). It restores one nightly snapshot of each share into a scratch volume and compares it with the live share, read only. The state of each check Job holds the verdict.

## v2.765.0 - 2026-12-28

### Added

* merge check: a file that the seal made leaves the hard tier on the proof of its record in the write guard; any other SOPS file still goes to the owner.

## v2.764.0 - 2026-12-28

### Added

* agents: the first real target of the seal, the key of infra at the model bridge (bridge-key-infra), with its two copies.

## v2.763.0 - 2026-12-28

### Added

* docs: the yearly drill with the owner keys, on the bridge key of infra.

## v2.762.0 - 2026-12-28

### Added

* agents: a daily job rewrites the store table of the infra gateway (VACUUM FULL), before the base backup of its database.

## v2.761.0 - 2026-12-28

### Added

* write-guard, merge check: the store of the seal records is on, and the merge check gets their read through the provider seal-records. Each sealed file still goes to the owner.

## v2.760.0 - 2026-12-28

### Changed

* LiteLLM and the model bridge read one Secret for each value (docs/apps/litellm.md, "Secrets"). The ensure-keys sidecar and the daily key check read a folder with one key file for each alias, and the models and limits of each alias are in plain git (DECLARED in ensure_keys.py). bin/split-model-secrets makes the files from the older ones and compares each value.

## v2.759.1 - 2026-12-28

### Fixed

* agents-infra: the purge test waits for its database before its first step.

## v2.759.0 - 2026-12-28

### Added

* agents-infra: a purge test of the store of the gateway for one run (effort 0012, task 5.3): a new empty database cluster with a retention of one day, a test gateway and a Job, with dummy values only.

## v2.758.0 - 2026-12-28

### Changed

* LiteLLM rolls with RollingUpdate: the new pod is ready before the old one stops. It was Recreate, the default of the chart, so each rollout had a short time with no gateway. The change itself restarts no pod.

## v2.757.0 - 2026-12-28

### Removed

* github: the plan gate file of the agent/ branch ruleset, which is applied

## v2.756.2 - 2026-12-28

### Fixed

* ci: the recorder of the test map leaves out the temporary folders that a test deletes, so the map is not stale after each run

## v2.756.1 - 2026-12-28

### Fixed

* The infra agent and its workspace-backup restore-test check move to tnwks-agent-image 0.37.1, still on OpenClaw 2026.12.21. The mute button of web Talk now keeps a muted microphone muted when the voice changes during a call, and it also mutes split Talk. The household agent follows in a separate change.

### Security

* github: a ruleset on the agent/ branches of tnwks-ops, so only the App of the infra agent, the release App and admins create or update one

## v2.756.0 - 2026-12-28

### Added

* write-guard: a store for the seal records of effort 0012 that a restart keeps, and a read of the records for the merge check, on a port of its own with a bearer of its own. Both are off: the Component seal-records turns them on.

## v2.755.0 - 2026-12-28

### Added

* agents-household: the storage of the workspace shares of the coordinator, finance and health (effort 0017): the NFS export /agents-household-health, volumes, claims, link checks and nightly snapshots, the admission policies that pick the claim by pod name and image, and a one-shot read only check Job that ends itself with a partial result after 45 minutes. The init container sandbox-guard of the household gateway deletes a sandbox that is not proved to come from the image of the config, before mode mirror can use it, with one deadline of 5 minutes. Flux never deletes the claim of the health share, nor nfs-agents-infra, nfs-vault-main, nfs-vault-finance and nfs-vault-infra: a person deletes a retired claim by hand. A volume that is being deleted can lose its finalizers with no row in the NFS rule, and CI now runs the cases of that rule on a throwaway API server. No sandbox uses a share yet. The NFS server and the household gateway restart

## v2.754.0 - 2026-12-28

### Changed

* agents: `share-move.sh in-place` and `share-back.sh` move the workspaces of more than one agent onto shares that hold notes, and back (effort 0017, scripts only; no agent runs them yet). Neither goes through a link, also not at a name that the scripts keep for themselves, and both check names and special files on both sides before the first write. `sandbox-reset.sh` sets the creation source that OpenClaw checks, refuses a bare delete of each protected sandbox, and has a read only `check`. The runbook says to leave the sandbox of an agent on a share as it is and to ask the owner. The merge restarts the infra gateway once, as its ConfigMap of scripts changes; its move is done, so both steps skip

## v2.753.1 - 2026-12-28

### Fixed

* The policy check of the infra agent has a private /tmp, so a check that runs again in the same pod does not stop the start.

## v2.753.0 - 2026-12-28

### Changed

* github: the plan gate of prod/github is back to its default (no change, no import). plan-gate.toml listed the 2 deletes of the openai-cost environment, which Deploy 52214429403 applied.

## v2.752.0 - 2026-12-28

### Changed

* observability: the OpenAI cost snapshot runs as the CronJob openai-cost in monitoring on homelab-wsl, with its key in SOPS. The workflow and its GitHub environment are gone.

## v2.751.1 - 2026-12-28

### Fixed

* The standby Postgres clusters look for new WAL in S3 every 5 minutes, not every 5 seconds, which cuts the S3 request cost. A standby can be about 10 minutes behind its primary.

## v2.751.0 - 2026-12-28

### Added

* security: the operator playbook of the Wazuh agents can register an agent again that the manager does not know any more (wazuh_agent_reenroll=true): it stops the agent, enrolls it with a new token and --force-enroll, and starts it again.

### Fixed

* ansible: the collections come from their own GitHub repositories, each pinned to the commit of its release, so the Ansible jobs run while Ansible Galaxy is down.

## v2.750.0 - 2026-12-28

### Changed

* The dummy target of the seal tool has a new value, typed into the masked prompt. Nothing applies it.

## v2.749.0 - 2026-12-28

### Added

* Cloud Cost board: an OpenAI tab with the organization's month-to-date and today's spend, the spend by line item and an allocation of the realtime voice cost to each agent, from a four-hourly read of the OpenAI Costs API (openai-cost-metrics workflow, GitHub environment openai-cost whose read-only admin key is set by hand, docs/operations/openai-cost.md).

## v2.748.0 - 2026-12-28

### Changed

* The household agent moves to OpenClaw 2026.12.21, and its Dreaming config goes, because OpenClaw retired Dreaming. Existing notes stay.

### Fixed

* The policy check of the household agent has a private /tmp, because OpenClaw 2026.12.21 refuses one that is writable by all, and the agent did not start.

## v2.747.0 - 2026-12-28

### Added

* The infra agent can ask for a secret value in a masked prompt of OpenClaw, and gets only the name of the entry.

## v2.746.1 - 2026-12-28

### Fixed

* security: the Wazuh manager keeps its key store, queue, logs and CVE database on volumes of their own, each mounted at its root. A restart of the kubelet emptied the subPath mounts, and the manager then knew no agent.

## v2.746.0 - 2026-12-28

### Added

* The first file from the seal tool of the infra agent, for its dummy target. Nothing applies it.

## v2.745.0 - 2026-12-28

### Changed

* The one time policy check Job of the household runs again, with the exact config, network rules and limits of the step that failed. The household agent does not restart.

## v2.744.0 - 2026-12-27

### Added

* A one time Job in the household namespace runs the policy check of OpenClaw 2026.12.21 and logs its masked error. The household agent stays on its version and does not restart.

## v2.743.1 - 2026-12-27

### Fixed

* The household agent goes back to OpenClaw 2026.12.14, because its policy check fails on 2026.12.21 and the pod does not start.

## v2.743.0 - 2026-12-27

### Changed

* The household agent moves to OpenClaw 2026.12.21, and its Dreaming config goes, because OpenClaw retired Dreaming. Existing notes stay.

## v2.742.0 - 2026-12-27

### Added

* agents-infra: the seal tool of the infra agent with one dummy target, and the seal record of the write guard on (effort 0012). A test compares the recipients of each target with the first rule of .sops.yaml that matches its path.

## v2.741.0 - 2026-12-27

### Changed

* The infra agent moves to OpenClaw 2026.12.21, and its Dreaming config goes, because OpenClaw retired Dreaming. Existing notes stay. The nightly link check of its share stays

## v2.740.1 - 2026-12-27

### Fixed

* The household session check reads the live config with admin access, so it compares the default receive, the sends and the visibility again instead of failing on each run; its lab runs the household image.

## v2.740.0 - 2026-12-27

### Changed

* Merge check: the AWS identity module and the Terraform bootstrap roots are in the hard tier, so each change of them goes to the owner (effort 0012)

## v2.739.0 - 2026-12-27

### Added

* The AWS session of the seal of the infra agent runs each 15 minutes (effort 0012).

## v2.738.1 - 2026-12-27

### Fixed

* Home Assistant no longer freezes for 5 seconds in each poll of the robot vacuum when the vacuum is off

## v2.738.0 - 2026-12-27

### Added

* write-guard: the guard side of the seal record of effort 0012, off by default. When on, it takes the digests of a seal from the seal plugin and refuses a sealed file of tnwks-ops, written through the MCP gateway, that matches none.

## v2.737.2 - 2026-12-27

### Fixed

* The auth-keys step of the infra and household gateways no longer stops the start of an OpenClaw update that migrates the database

## v2.737.1 - 2026-12-27

### Fixed

* The uptime probes of site 2 no longer ask the name of the lab (lab-agents), which is started and stopped by hand, so a stopped lab raises no alert and uses no error budget

## v2.737.0 - 2026-12-27

### Added

* agents-infra: the refresher of the AWS session of the seal (effort 0012), suspended until its certificate and its profile exist. It gets a one-hour session that encrypts with the SOPS key and decrypts nothing, for the Gateway container only.

## v2.736.0 - 2026-12-27

### Changed

* The infra and household gateways no longer run the doctor at each start; the gateway migrates its state itself, with 30 minutes to start

## v2.735.0 - 2026-12-27

### Changed

* The lab is off again and uses the small model on the plan, not Bedrock, after the test of OpenClaw 2026.12.21

## v2.734.0 - 2026-12-27

### Added

* A one-time Job in the lab that checks three OpenClaw versions for the HTTP 400 of new and compacted sessions

## v2.733.1 - 2026-12-27

### Fixed

* The lab page no longer hangs on the sign-in check some time after the pod starts

## v2.733.0 - 2026-12-26

### Changed

* The lab runs OpenClaw 2026.12.21 at 1 replica, to test new sessions through the plan

## v2.732.2 - 2026-12-26

### Fixed

* Valheim keeps its world on the volume root, not a subPath that a kubelet restart empties, and loads the world of before 2026-12-22 again

## v2.732.1 - 2026-12-26

### Fixed

* Valheim restarts once to load its new server password; Reloader missed the change because the Secret and its annotation landed together

## v2.732.0 - 2026-12-26

### Changed

* Valheim has a new server password, and Reloader restarts the server when its Secret changes

## v2.731.0 - 2026-12-26

### Changed

* The name agents-lab points at the plan entry of infra, for the test of OpenClaw 2026.12.21 in the lab

## v2.730.0 - 2026-12-26

### Added

* Home Assistant installs the Voice Satellite integration (2026.9.13), which runs wake word detection and Assist inside a dashboard that is already open. It does nothing until a satellite is added and assigned to a browser.

## v2.729.4 - 2026-12-26

### Fixed

* The browser of the infra and household agents shows pages at the size of its window, not 800x600, and in the home time zone, not UTC.

## v2.729.3 - 2026-12-25

### Fixed

* security: the start hook of the Wazuh indexer waits up to 3 hours for a yellow cluster, in place of 30 minutes, because the replay of one large shard after a hard stop can take longer than 30 minutes.

## v2.729.2 - 2026-12-25

### Fixed

* security: the start hook of the Wazuh indexer waits up to 30 minutes for a yellow cluster, in place of 5, so a slow recovery of the shards after a hard stop no longer ends in a restart loop. The writes of the hook keep 300 seconds, from the yellow cluster on.

## v2.729.1 - 2026-12-25

### Security

* agents: the read servers of infra at site 2 have the role view in the namespace security (pods, logs, events, workloads, ConfigMaps) and the read of its Cilium policies, so infra can repair the security platform. No Secret, no exec and no patch right.

## v2.729.0 - 2026-12-24

### Changed

* The Mealie server of the household runs tnwks-mealie-mcp 0.1.1 (same server and tools as 0.1.0).

## v2.728.0 - 2026-12-24

### Added

* AWS: the Roles Anywhere role and profile tnwks-rolesanywhere-sops-seal, which may only assume the encrypt-only role iam-role-sops-seal (effort 0012)

## v2.727.0 - 2026-12-24

### Added

* AWS identity: the role iam-role-sops-seal encrypts new SOPS files with the SOPS key and decrypts none (effort 0012)

### Changed

* Terraform CI roles: the apply role of bootstrap/aws-identity may make and delete the role iam-role-sops-seal (effort 0012)

## v2.726.0 - 2026-12-24

### Added

* The coordinator of the household gets the 60 Mealie tools (recipes, meal plans, shopping lists) as coord_mealie.

## v2.725.0 - 2026-12-24

### Added

* The Mealie server of the household (mealie-mcp in agents-household), its gateway route household-mealie with 60 tools for the coordinator, its daily egress and privacy check, and its rows in the gateway probe (tnwks-coe effort 0021).

## v2.724.0 - 2026-12-23

### Changed

* merge check: tnwks-mealie-mcp, the twelfth public repository with the review ruleset, joins the lists, so that the reviewer App reviews its agent pull requests (design 0011 v1.3).

## v2.723.0 - 2026-12-23

### Changed

* The workflow agents run tnwks-workflow-agents 0.12.3: the merge check fails closed when CODEOWNERS and the tier file differ, and the drift check names each repository of the reviewer App that no list names (design 0011 v1.3).

## v2.722.0 - 2026-12-23

### Changed

* home-assistant, kitchen-screensaver: Weather on the dashboards and the kitchen screensaver comes from Google Weather instead of met.no; the kitchen header shows its current temperature instead of one interpolated from the hourly forecast.

## v2.721.0 - 2026-12-22

### Changed

* The household agent, its restore-test check and the scratch-share runbook move to tnwks-agent-image 0.35.1, which adds a mute button to web Talk calls and stays on OpenClaw 2026.12.14.

## v2.720.1 - 2026-12-22

### Security

* Flux admission: a policy holds the Flux MCP server of the infra agent to the fields that its tools change, at both sites.

## v2.720.0 - 2026-12-22

### Added

* Phase 6 of effort 0017: the household gateway moves the stores of the families state and agent of coordinator, finance and health to its database cluster openclaw-household-pg, with the init step port of infra phase 4 (the port key openclaw-port.json, the DSN in each container that runs OpenClaw with the gateway key, the marks on agent-state, the anchor check of the daily backup for the three agents) and the egress rule to the cluster on 5432. policy-check and automations-sync read the port key and get no DSN.

## v2.719.0 - 2026-12-22

### Removed

* mealie-pg-restore: the copy of mealie-pg is gone after its restore drill passed (69 of 69 recipes, tnwks-coe effort 0021). The restore steps in docs/operations/backups.md are now for the cluster of each app, with the standby on the other site.

## v2.718.0 - 2026-12-22

### Changed

* Mealie v3.33.0, an upstream security release, from v3.31.0, pinned by digest (tnwks-coe effort 0021). Its database migrations do not go back: the way back is a restore of mealie-pg (docs/operations/backups.md).

## v2.717.1 - 2026-12-22

### Fixed

* mealie-pg-restore: the copy of mealie-pg for the restore drill of tnwks-coe effort 0021 has its own Flux Kustomization on homelab-wsl. It was in a folder that no Kustomization of that cluster applies, so it was never made. It also names the Postgres image of mealie-pg.

## v2.717.0 - 2026-12-22

### Changed

* The infra agent and its workspace-backup restore-test check move to tnwks-agent-image 0.35.1: OpenClaw 2026.12.14, the same release as 0.27.1, with the patch series that adds a mute button to web Talk calls, and the OpenShell CLI 0.1.13. The household agent follows in a separate change.

## v2.716.0 - 2026-12-22

### Added

* mealie-pg-restore: a throwaway copy of mealie-pg on homelab-wsl, restored to 2026-12-22 04:32 UTC, for the restore drill of tnwks-coe effort 0021. It archives no WAL and a later change removes it.

## v2.715.1 - 2026-12-22

### Fixed

* write guard: the expected list holds privacy / pr of tnwks-mealie-mcp, which its ruleset requires. Without the line the guard refuses each merge there, and test_write_guard.py fails on main.

## v2.715.0 - 2026-12-22

### Changed

* Agents: the household agents (coordinator, finance and health) run on Claude Opus 5.6 through the model bridge (entries claude-opus-bridge-main, -finance and -health), with thinking high as before; workflows and the Bedrock entries stay on Claude Opus 5.5.

## v2.714.0 - 2026-12-22

### Changed

* github: the plan gate of prod/github is back to its default (no change, no import). plan-gate.toml listed the 8 creates of the rulesets and environments of tnwks-mealie-mcp, which Deploy 50970216385 applied.

## v2.713.0 - 2026-12-22

### Added

* github: the rulesets main, review and release-tags and the environments release and privacy of iT3E/tnwks-mealie-mcp, as on tnwks-calendar-mcp, now that the release App is installed on it (tnwks-coe effort 0021); the plan gate of prod/github lists their 8 creates.

## v2.712.0 - 2026-12-22

### Changed

* Agents: the infra agent runs on Claude Opus 5.6 (claude-opus-5-6 on the model bridge, entry claude-opus-bridge-infra), with thinking high as before; agents-infra-bedrock and the other trust domains stay on Claude Opus 5.5. The plan use counters of Vector list the new model.

## v2.711.2 - 2026-12-21

### Fixed

* The database of the infra agent is restored to 2026-12-21 19:15:25 UTC, just before OpenClaw 2026.12.17 moved its agent store to schema 48, so the infra agent can run OpenClaw 2026.12.14 (tnwks-agent-image 0.27.1) again. The new timeline archives to openclaw-infra-pg-g2. The folder openclaw-infra-pg keeps the data written after the target.

## v2.711.1 - 2026-12-21

### Fixed

* The infra agent and its workspace-backup restore-test check go back to tnwks-agent-image 0.27.1 (OpenClaw 2026.12.14). On the Claude plan, the model bridge got HTTP 400 "Third-party apps now draw from your extra usage" for each new or compacted session with the system prompt of OpenClaw 2026.12.17 (openclaw/openclaw#228360). The agent store keeps schema 48, whose reader floor of 43 lets 2026.12.14 (schema 47) admit it.

## v2.711.0 - 2026-12-21

### Added

* github: a new public repository iT3E/tnwks-mealie-mcp, the image source of the recipe server of the household (tnwks-coe effort 0021); the plan gate of prod/github lists its 2 creates.

## v2.710.0 - 2026-12-21

### Changed

* The infra agent and its workspace-backup restore-test check move to tnwks-agent-image 0.35.0 (OpenClaw 2026.12.17 with the patch series of the image, which adds a mute button to web Talk calls). The household agent follows in a separate change.

## v2.709.0 - 2026-12-21

### Changed

* The household ha-mcp server and its Home Assistant component ha_mcp_tools move from 9.4.0 to 9.5.0 together. The 92 tools are unchanged; only the image of the tool dump moves.

## v2.708.0 - 2026-12-21

### Added

* Home Assistant installs ha_mcp_tools, the component of the household ha-mcp server, from a Renovate pin (v9.4.0, the release of the server), and Renovate moves the ha-mcp image and the component in one PR.

## v2.707.0 - 2026-12-21

### Changed

* calendar-mcp: the proxy no longer calls the hosted Calendar MCP server of Google, which needs a form approval for a write to a shared calendar. Its new backend calendar-api, a standard library MCP server in the same pod, serves the 5 tools with the same tool and argument names on the Calendar API v3, with the token that the proxy adds; no delete tool, no guest field, sendUpdates=none. Egress: www.googleapis.com and oauth2.googleapis.com.

## v2.706.0 - 2026-12-21

### Changed

* Household coordinator: dashboard and screen tools allowed (agent and sandbox lists, policy.jsonc and its hash), so it can arrange dashboard tabs and widgets and open Control UI panes.

## v2.705.0 - 2026-12-21

### Changed

* The lab (agents-lab, site 2) is off again after the test of the POC pwa-talk-mute: replicas 0. The image pin and the Talk config stay for the next POC.

## v2.704.0 - 2026-12-21

### Added

* household agent: the coordinator gets the family calendar, server coord_calendar on the mcp-gateway route household-calendar with 5 tools. list_calendars (read only) is allowed on the route and the proxy for the coordinator, not the probe; G-1 to G-3 let it through. The guidance calendar.md tells the coordinator to find the family calendar by its name and use its ID; no calendar ID in git.

## v2.703.1 - 2026-12-21

### Fixed

* The lab Control UI signs in again: the gateway of agents-lab accepts its ui-proxy sidecar on 127.0.0.1 (gateway.auth.trustedProxy.allowLoopback), which OpenClaw refused as trusted_proxy_loopback_source.

## v2.703.0 - 2026-12-21

### Changed

* The lab (agents-lab, site 2) runs the POC pwa-talk-mute: tnwks-agent-image-lab:pwa-talk-mute-96460f7 by digest, at 1 replica until the test ends.

## v2.702.0 - 2026-12-21

### Added

* calendar-mcp and mcp-gateway: the SOPS Secrets with the family calendar ID (and the test calendar ID, not listed yet), so the household-calendar route opens.

## v2.701.0 - 2026-12-21

### Changed

* calendar-mcp and the mcp-gateway route household-calendar: an init container writes the family calendar ID into the rules at the start (config/render.py), from the optional SOPS Secrets calendar-mcp-calendar-id and mcp-gateway-calendar-id, and a second one loads the result with agentgateway --validate-only. On a missing or bad ID the proxy stops and the gateway keeps the placeholder, so only the calendar route refuses; the probe of the household checks that G-1 refuses the placeholder (alert CalendarRenderFailed). Git holds a placeholder only. search_events is dropped from the proxy, the route and the tests: 4 tools remain.

## v2.700.0 - 2026-12-21

### Changed

* The agents-lab key of LiteLLM lists gpt-realtime-2.1 beside agents-lab, so the lab can call the realtime model. Its spend limit stays at 10 US dollars per 30 days.

## v2.699.0 - 2026-12-21

### Added

* agent-platform Vector: count the failed requests of the Code Mode bridge of the agents (patterns mcp_namespace_invalid and code_mode_bridge of homelab_agent_channel_error_lines_total), with zero series; no word of the line leaves the node.

## v2.698.0 - 2026-12-21

### Added

* Talk in the lab (agents-lab, site 2): the openai realtime provider through LiteLLM on the LAN bridge (LITELLM_REALTIME_URL in the cluster-settings of site 2), with the key agents-lab as OPENAI_API_KEY. The key needs gpt-realtime-2.1 in its models in keys.json.

## v2.697.0 - 2026-12-21

### Added

* agents: calendar-mcp in agents-household and the gateway route household-calendar (tnwks-coe effort 0014, WS2 tasks 2.1 and 2.2, hosted design). The proxy is agentgateway v1.7.0 in front of the hosted Calendar MCP server of Google (/mcp/v1self), with backendAuth gcp from the mounted key file of the Secret calendar-mcp-google. It and the route allow 5 tools by name and no delete tool, and refuse other calendars, guest fields, and an update that does not turn off update emails. Its network rule lets in the MCP gateway only and lets out calendarmcp.googleapis.com and oauth2.googleapis.com on 443 only, with a daily egress check. The family calendar ID is a placeholder until the owner gives it, so the route refuses each call until then.

## v2.696.0 - 2026-12-21

### Removed

* The plan gate of the MikroTik root for the router record of lab-agents.internal.tnwks.us, after its apply. The plan of the root is back to no change.

## v2.695.0 - 2026-12-21

### Changed

* agents: the household default receive is always, so the sessions of an agent (the coordinator's included) may message each other with sessions_send; the session check compares the live default with openclaw.json instead of never

## v2.694.0 - 2026-12-21

### Changed

* State move: cleanup of all roots is done (cleanup).

## v2.693.0 - 2026-12-21

### Changed

* calendar-mcp: the Secret calendar-mcp-google now holds the OAuth sign-in of the dedicated agent account (authorized-user.json) for the hosted Google Calendar MCP server, replacing the service account key. Not referenced by a Kustomization yet.

## v2.692.0 - 2026-12-21

### Added

* The lab trust domain agents-lab at site 2, a disposable OpenClaw gateway for POC tests of patched builds, off by default (replicas 0 in git), with its own OpenShell sandbox gateway, the Agent Sandbox controller at site 2, the model name agents-lab on a small Bedrock model, read-only access for the infra read servers, the alert LabRunningTooLong, and the router record of lab-agents.internal.tnwks.us on the shared VIP of site 2. Its Secret and its LiteLLM key are made by the owner.
* The Secret of the lab agent (agents-lab, site 2) and its LiteLLM key agents-lab, which lists the model name agents-lab only and has a spend limit of 10 US dollars per 30 days. The lab stays off (replicas 0).

## v2.691.0 - 2026-12-21

### Removed

* HCP Terraform workspaces of the 7 moved roots (tnwks-ops-aws-identity, tnwks-ops-aws-prod, tnwks-mikrotik-prod, tnwks-unifi-prod, tnwks-healthchecks-prod, tnwks-cloudflare-prod, tnwks-github-prod) and their import blocks: their states are on S3 (effort 0018 cleanup). tnwks-ops-aws-init stays.
* Stale references to the removed pilot agent go from the LiteLLM docs and config comment, the mover admission comment and the agent platform tables. The ClusterRepository agents keeps agents-pilot in allowedNamespaces until the pilot's snapshots are gone; only its comment changes.

## v2.690.0 - 2026-12-21

### Changed

* Terraform: prod/aws has no plan-gate.toml again after the household backup role got cnpg-household/ (Deploy applied 0 added, 3 changed, 0 destroyed; effort 0017 task 4.4)

## v2.689.0 - 2026-12-21

### Removed

* HCP Terraform: the step cleanup of the state move deletes the 7 workspaces of the moved roots, then the repository secret TF_API_TOKEN (effort 0018). tnwks-ops-aws-init stays.

## v2.688.0 - 2026-12-21

### Changed

* Backups: the household backup role gets the prefix cnpg-household/ and the list for the HeadBucket check again (revert of tnwks-ops 3207, the change of 3193), now that prod/aws is on S3, so the WAL archive of openclaw-household-pg works (effort 0017 task 4.4)

## v2.687.0 - 2026-12-21

### Changed

* The seven other public repositories leave the ask list of the write guard, now that their review rulesets are live (design 0011 v1.3). Only the five private repositories stay. The spent plan gate file of the root prod/github is removed.

## v2.686.0 - 2026-12-21

### Added

* infra agent: allow the sessions tool in the sandbox, so the agent can set the label, icon and color of a session

## v2.685.0 - 2026-12-21

### Added

* The nine other public repositories get the review ruleset of design 0011 v1.3, which requires one approval on the last push and a code owner review. app-repo-template had no ruleset before.

### Changed

* Household agent: tools.exec.mode full, so dashboard widgets get their declared network access (for example api.weather.gov) by default instead of a rejection; exec stays in the sandbox and elevated stays off.

## v2.684.0 - 2026-12-21

### Changed

* The merge check and its reviews also run on the nine other public repositories (design 0011 v1.3), each with its tier file on main. The provider profile allows the same calls there as on github-workflows. The repositories stay on the ask list of the write guard until their review rulesets are live.

## v2.683.0 - 2026-12-21

### Changed

* Terraform prod/aws: the 3 roles of the management account (tnwks-budget-action, tnwks-grafana-budget-reader, tnwks-security-audit) carry the permissions boundary of the CI roles, by name; plan-gate.toml lists the 3 updates (effort 0018).

## v2.682.0 - 2026-12-21

### Added

* calendar-mcp: the Google service account key of effort 0014 as a SOPS Secret in agents-household (calendar-mcp-google). Not referenced by a Kustomization yet, so Flux applies nothing until WS2 wires it in.

## v2.681.0 - 2026-12-21

### Changed

* prod/cloudflare: reset the plan gate (no plan-gate.toml, so no change and no import) now that the Rocket Loader update of PR 3251 has applied (Deploy run 50641779548, 4 changed).

## v2.680.0 - 2026-12-20

### Changed

* github-workflows leaves the ask list of the write guard, now that its review ruleset is live (design 0011 v1.3). The test of the ask list subtracts the repositories with that ruleset and checks it in the root prod/github. The spent plan gate file of that root is removed.

## v2.679.0 - 2026-12-20

### Changed

* prod/aws, prod/unifi and prod/mikrotik: reset the plan gate (no plan-gate.toml, so no change and no import) after their state moves to S3 (handoffs 3238, 3250, 3253) and the #3041 restore (3257). prod/cloudflare keeps the gate of #3259 for the Rocket Loader update.

## v2.678.0 - 2026-12-20

### Changed

* infra git gate: v0.7.0 (from v0.5.0), and GATE_ALLOW_WORKFLOWS lists iT3E/tnwks-ops, so the agent's agent/* pushes there may change .github/workflows/ (the owner still merges those, hard tier)

## v2.677.0 - 2026-12-20

### Added

* github-workflows gets the review ruleset of design 0011 v1.3, which requires one approval on the last push and a code owner review. The ruleset is now one local, review_ruleset, that tnwks-agent-image also uses.

## v2.676.0 - 2026-12-20

### Changed

* The merge check also reviews the agent pull requests of github-workflows, an approval on a model yes and a comment with the reason when the head goes to the owner (design 0011 v1.3). Its provider profile allows the review calls there.

## v2.675.1 - 2026-12-20

### Fixed

* prod/mikrotik: the code of 3041 comes back after the state move (the apex CNAME probe record, in dns-sites.tf), with its 2 plan-gate residuals: the create of the record and the update of routeros_move_items.dns_static.

## v2.675.0 - 2026-12-20

### Changed

* CI: the infra agent's own PRs plan their Terraform roots like the owner's (same job, same runner), so its changes show a plan before the Merge gate. The plan-agent job, which planned nothing, is gone

### Fixed

* Cloudflare: the plan gate of prod/cloudflare allows the Rocket Loader update on the 4 zones (residual list instead of the move mode), so the apply of PR 3251 runs; nothing else may change

## v2.674.0 - 2026-12-20

### Changed

* The run receiver, its jobs and the providers job move to tnwks-workflow-agents 0.8.0, and the providers job sets GITHUB_APP_HELD_PERMISSIONS to contents write. The reviewer App holds it so that GitHub counts its approval (design 0011 v1.3), and the drift check no longer reports it.

## v2.673.0 - 2026-12-20

### Changed

* State move: move of prod/mikrotik is done (move-mikrotik-2).

## v2.672.0 - 2026-12-20

### Changed

* State move: move of bootstrap/aws-identity is done (move-aws-identity-2).

## v2.671.1 - 2026-12-20

### Fixed

* Cloudflare: Rocket Loader off on the zone. It rewrote the script tags of the pages it served and added its own loader, which the CSP of the OpenClaw widget sandbox blocks, so the household dashboard widgets ran none of their code (placeholder text only)

## v2.671.0 - 2026-12-20

### Added

* observability: ObservabilityIngressNameFlapping alerts on a shared-VIP name whose probe passes and fails by turns (4 changes in 30 minutes, for 15 minutes), such as one ingress replica with stale DNS sockets

## v2.670.0 - 2026-12-20

### Changed

* The write guard no longer asks the owner for a merge of infra in tnwks-agent-image (design 0011 v1.3). Its review ruleset on main asks for the approval of the reviewer App, CODEOWNERS sends its owner-only paths to the owner, and the guard still asks for a green Merge gate there.

## v2.669.0 - 2026-12-20

### Changed

* State move: move of prod/unifi is done (move-unifi-2).

## v2.668.2 - 2026-12-20

### Fixed

* The router resolves through Google's DNS-over-HTTPS (dns.google) instead of Cloudflare's. cloudflare-dns.com now serves an SSL.com certificate chain that RouterOS 7.25 does not trust, so every lookup on the LAN failed.
* state move: bootstrap/aws-identity takes its baseline after the remote run of step0-cleanup and resumes as move-aws-identity-2.
* state move: prod/mikrotik resumes as move-mikrotik-2 with the Google DNS-over-HTTPS settings the router already has.

## v2.668.1 - 2026-12-20

### Fixed

* state move: the prod/unifi move resumes as move-unifi-2 on github-workflows v1.18.3, which compares check_results in the form that the Terraform v4 writer gives a pushed state.

## v2.668.0 - 2026-12-20

### Changed

* State move: move of prod/cloudflare is done (move-cloudflare).

## v2.667.1 - 2026-12-20

### Fixed

* The household Gateway container gets OPENAI_API_KEY (the coordinator LiteLLM key) for realtime Talk; it sat on the auth-keys init container (effort 0019).

## v2.667.0 - 2026-12-20

### Changed

* prod/github: reset the plan gate (no plan-gate.toml, so no change and no import) after its two applies: the 9 ruleset entries of the privacy / pr required check (PR 3213 and 3216, applied by Deploy 50593438204) and the tnwks-agent-image/review ruleset entry of PR 3240 (applied by Deploy 50594195468).

## v2.666.0 - 2026-12-20

### Changed

* bootstrap/aws-identity: the state moves from HCP Terraform to the S3 state bucket (step move-aws-identity, effort 0018).
* prod/mikrotik: the state moves from HCP Terraform to the S3 state bucket (step move-mikrotik, effort 0018); the code of #3041 waits for the first apply on S3.

## v2.665.0 - 2026-12-20

### Changed

* prod/unifi: the state moves from HCP Terraform to the S3 state bucket (step move-unifi, effort 0018).

## v2.664.0 - 2026-12-20

### Added

* The household Gateway gets realtime Talk for the coordinator, gpt-realtime-2.1 through LiteLLM on the agents-coordinator key (gateway-relay, agent consult, low thinking), the same setup as infra (effort 0019).

## v2.663.0 - 2026-12-20

### Changed

* The agents-coordinator key of LiteLLM lists gpt-realtime-2.1, so realtime Talk of the household coordinator gets past the key check (effort 0019).

## v2.662.0 - 2026-12-20

### Added

* tnwks-agent-image gets a review ruleset on main (design 0011 v1.3, the pilot), one approving review on the last push, the review of the code owners on the owner-only paths and stale approvals dismissed on a push. Admins and the release App bypass it, and Renovate bypasses it so its automerge works as before.

## v2.661.0 - 2026-12-20

### Changed

* CI: the first map of the observability test reads (.github/ci/test-deps/observability.json, from main run 50583519929), so a pull request runs only the observability test files that read what it changed.

## v2.660.0 - 2026-12-20

### Changed

* prod/cloudflare: the state moves from HCP Terraform to the S3 state bucket (step move-cloudflare, effort 0018).

## v2.659.0 - 2026-12-20

### Changed

* prod/github: the plan gate lists the 9 ruleset changes of the privacy / pr required check (3 creates, 6 updates, PR 3213), which the gate refused with no file.
* State move: move of prod/aws is done (move-aws-5).

## v2.658.0 - 2026-12-20

### Changed

* The merge check reviews each agent head on tnwks-agent-image (design 0011 v1.3), an approval of the reviewer App on a model yes and a comment with the reason when the head goes to the owner. Its token gets pull requests write, and its provider profile allows the review calls on that repository only. The run receiver, its jobs and the providers job move to tnwks-workflow-agents 0.7.1, which allows that token.

## v2.657.2 - 2026-12-20

### Fixed

* state move: the prod/aws move resumes as move-aws-5 on github-workflows v1.18.2, which compares the key with the checked version in the form that the Terraform v4 writer gives a pushed state.

## v2.657.1 - 2026-12-20

### Fixed

* The agents-infra key of LiteLLM lists gpt-realtime-2.1, so realtime Talk of the infra voice spike gets past the key check (ensure_keys refused the key while keys.json lacked it).

## v2.657.0 - 2026-12-20

### Changed

* CI: a pull request runs only the observability tests whose files read what it changed (ci.yaml passes bin/ci-changes --select to observability.yaml as tests). Main runs every test, records what each test file reads, and the job test deps builds the map (artifact test-deps-map) and fails when a read is not in the map of main.
* The infra voice spike tries realtime Talk, the OpenAI speech-to-speech model gpt-realtime-2.1 through LiteLLM (gateway-relay, agent consult), for a faster first answer than split speech to text and voice.

## v2.656.2 - 2026-12-20

### Fixed

* prod/aws: the move resumes as move-aws-4 on actions/terraform v1.18.1, whose push-state leaves the terraform_version stamp of the push out of its compare (effort 0018).

## v2.656.1 - 2026-12-20

### Fixed

* The daily LiteLLM key check (key_check.py) takes the models of each agent key from PINNED in ensure_keys.py, which it now loads from its ConfigMap, so an agent entry of keys.json with only its alias and its key passes. An agent entry that lists other models than PINNED fails the check before any call, and every other entry keeps its form.

## v2.656.0 - 2026-12-20

### Added

* CI: test selection for observability/tests. bin/ci-changes --select chooses the test files whose entry in a generated map (.github/ci/test-deps/observability.json) matches a changed file; observability/tests/conftest.py deselects the rest and, with TNWKS_TEST_DEPS_OUT, records what each test file reads; bin/ci-test-deps builds the map from those reads and checks it on main. Inert until ci.yaml passes --select and the map is committed.

### Changed

* CI: the four labs of phase 4 of the native browser of infra are a test file each, with their helpers in observability/tests/infra_native_browser_lab.py, so pytest-xdist runs them at once. In one file they ran one after the other, 20 of the 23 minutes of the others part of the observability tests, which set the time of each pull request that turns on observability.

## v2.655.0 - 2026-12-20

### Changed

* The voice (Talk) replies of the infra agent think at low, for a faster first answer; typed chat keeps its thinking level.

## v2.654.0 - 2026-12-20

### Changed

* The LiteLLM ensure-keys sidecar takes the models of each agent key (the aliases of AGENT_KEYS) from PINNED in ensure_keys.py when its entry in keys.json has no models field, so keys.json can hold only the alias and the key of an agent and a model change needs no SOPS edit. An agent entry that lists other models is still refused, and every other entry keeps its form.

## v2.653.0 - 2026-12-20

### Changed

* The voice-tts model of LiteLLM, the voice of the infra voice spike, is ElevenLabs (eleven_v4_turbo) instead of OpenAI.

## v2.652.2 - 2026-12-20

### Fixed

* prod/aws: the providers start from the profile of the job and chain to the prod organization role (contract C8), with no HCP Terraform variable, and the move resumes as move-aws-3 (effort 0018).

## v2.652.1 - 2026-12-20

### Fixed

* The expected list of the write guard has the privacy / pr status of each repository whose ruleset requires it since the privacy / pr change (tnwks-agent-image and the repositories on privacy_pr_ruleset), and the guard test reads the checks of a shared ruleset, so agent merges there are no longer refused.

## v2.652.0 - 2026-12-20

### Changed

* Merge check: it also checks the agent pull requests of github-workflows (design 0011, phase 3): the schedule, the job template, the token of the providers job and the GitHub provider profile.

## v2.651.1 - 2026-12-20

### Fixed

* The speech to text of the infra voice spike reaches LiteLLM, a private cluster address, through an openai provider entry with the private-network opt-in.
* Terraform: the variable tfc_aws_dynamic_credentials of prod/aws defaults to null, so a plan outside HCP Terraform (the move check of prod/aws to S3) no longer stops at "No value for required variable"; the providers do not read it (effort 0017 task 4.4)

## v2.651.0 - 2026-12-20

### Changed

* GitHub Terraform: the main ruleset of every repository with the privacy environment requires the commit status privacy / pr from GitHub Actions (local.privacy_pr_ruleset): tnwks-calendar-mcp, tnwks-agent-image, tnwks-model-bridge, tnwks-workflow-agents, tnwks-host-mcp, tnwks-vault-mcp, tnwks-diagram-mcp, tnwks-git-gate and github-workflows, as on tnwks-sandbox-image. tnwks-model-bridge, tnwks-workflow-agents and github-workflows get their first main ruleset, the release App one (design 0010 in tnwks-coe, OQ-003; docs/operations/github.md)

## v2.650.2 - 2026-12-20

### Fixed

* prod/aws: the move resumes as move-aws-2; the check job of state-move.yaml runs without an environment again, so its OIDC subject matches the plan roles (effort 0018).

## v2.650.1 - 2026-12-20

### Fixed

* CI's prod-account login chains from the tnwks-root profile (role-chaining with AWS_PROFILE), so Terraform and state-move jobs with a prod role no longer fail with Could not load credentials from any providers

## v2.650.0 - 2026-12-20

### Added

* The infra agent gets split-mode Talk for the voice spike of effort 0019, with speech to text and text to speech through LiteLLM.

## v2.649.0 - 2026-12-20

### Changed

* Backups: the household backup role does not get the prefix cnpg-household/ and the list for the HeadBucket check yet (tnwks-ops 3193 held back), so that prod/aws on main matches its HCP state for the move to S3; a revert after the handoff of prod/aws brings them back (effort 0017 task 4.4)

## v2.648.1 - 2026-12-20

### Fixed

* The plan roles of modules/aws-state trust the subject environment:state-move, so the check job of state-move.yaml (in that environment since #3131) can log in again

## v2.648.0 - 2026-12-19

### Changed

* prod/aws: the state moves from HCP Terraform to the S3 state bucket (step move-aws, effort 0018).

## v2.647.0 - 2026-12-19

### Added

* The LiteLLM secret holds the OpenAI and ElevenLabs keys for the voice spike of effort 0019.

## v2.646.0 - 2026-12-19

### Added

* The backup role of the household trust domain also reaches the prefix cnpg-household/ of the backup bucket, with the list for the HeadBucket check of barman-cloud, for the CloudNativePG cluster of the household gateway (effort 0017 WS4, tnwks-ops 3030).
* Agents: the CloudNativePG cluster of the household gateway, openclaw-household-pg in agents-household (Kustomization agents-household-db), the same as the one of the infra gateway, with its WAL archive and base backups under cnpg-household/ in its own barman folder openclaw-household-pg with 30 days of retention, 10Gi of storage and a 2Gi memory limit for its three agents, and the household backup refresher writing its session into agents-household (effort 0017 WS4 task 4.4, tnwks-ops 3030). No gateway uses it before phase 6.

### Fixed

* agents-infra: the daily backup now checks and logs the anchors of the database (state and agent, with their schemas) and keeps the port marks beside the archive; the anchors were never missing from the archive. A failed check fails the day once and keeps its archive as .unchecked.tar.gz, so the next start does not make it again. The runbook has the restore step of the anchors (daily-backup.sh --anchor-restore) and says that the restore Job does not apply to a gateway on PostgreSQL

## v2.645.0 - 2026-12-19

### Changed

* The merge check runs release 0.6.0 of the workflow agents, and the step file and the domain file of the state move leave the hard tier on its proof state_move.

## v2.644.0 - 2026-12-19

### Changed

* prod/mikrotik: the plan gate lets the next apply make the LAN-only CNAME probe of #3041, whose apply failed during the HCP Terraform outage.

## v2.643.0 - 2026-12-19

### Added

* The workflow Required checks posts "Required checks (shadow)" through the GitHub App tnwks-required-checks on each pull request, from the jobs of the four required checks (shadow mode, required by no ruleset), with github-workflows v1.16.1.

## v2.642.2 - 2026-12-19

### Security

* The jobs Check, Discard and Handoff of state-move.yaml take TF_API_TOKEN and the release App's key from the environment state-move, which deploys from main only, instead of repository secrets.

## v2.642.1 - 2026-12-19

### Security

* Write guard: an agent merge in tnwks-agent-image also needs a green Merge gate of the reviewer App on the head (design 0011, phase 3), besides the approving review of the owner.

## v2.642.0 - 2026-12-19

### Changed

* prod/github and prod/healthchecks: the plan gate is back to its default (no file), after the state move and the first S3 apply.

## v2.641.0 - 2026-12-19

### Changed

* prod/github: the plan gate lists the 62 changes of the first apply on S3 (2 imports of state-admin, 60 creates), in place of move mode.

## v2.640.0 - 2026-12-19

### Changed

* prod/github adopts the state-admin environment and its main branch policy, made by hand for step 0 of the state move.
* prod/github gets back the code of 3102, 3130, 3134 and 3135 (taken out for the state move), next to the state-admin imports; the first Deploy on S3 creates those resources.

## v2.639.0 - 2026-12-19

### Changed

* State move: move of prod/github is done (move-github-5).

## v2.638.0 - 2026-12-19

### Removed

* agents-infra: the restore test of the database of infra (effort 0017, task 5.8), after its run of 2026-12-19 passed (restore-check result=ok): the restore cluster openclaw-infra-pg-restore, its check Job, their policies and the Kustomizations agents-infra-db-restore-test and agents-infra-db-restore-check; the runbook keeps the procedure and the last run

## v2.637.0 - 2026-12-19

### Changed

* agents: the infra gateway keeps the rollback copies of its PostgreSQL stores that update and Doctor take before a migration in restore_<uuid> schemas on its CloudNativePG cluster (database.postgres.recoveryCaptures server), in place of SQLite exports on the agent-state claim. The backup of the database is the barman-cloud backup of the cluster.

## v2.636.0 - 2026-12-19

### Changed

* Merge check: it also checks the agent pull requests of tnwks-agent-image (design 0011, phase 3): the schedule, the job template, the token of the providers job and the GitHub provider profile.

## v2.635.1 - 2026-12-19

### Fixed

* State move of effort 0018: the move of prod/github resumes as move-github-5, with main.tf and modules/github at the code of their last apply, so its plan holds only no-ops; the changes of 3102, 3130, 3134 and 3135 come back after the handoff.

## v2.635.0 - 2026-12-19

### Changed

* agents: the household coordinator runs the automations tool with no approval card (owner decision). The card held each job add and update, and a job whose prompt made the card description longer than 512 characters was refused outright.

## v2.634.9 - 2026-12-19

### Fixed

* prod/github has a new GitHub token (classic, repo scope only, with a new data key); the old one gets 401, which stopped the state move's plan.

## v2.634.8 - 2026-12-19

### Fixed

* agents-infra: the restore check of the database (effort 0017, task 5.8) gives the product private directories for /home/node/data and /tmp (subPath directories made 0700 by the anchors step), so memory status no longer refuses its config because an emptyDir is writable by group or others; the product step always prints how many lines it dropped, and keeps the path of a config issue whose message it drops

## v2.634.7 - 2026-12-19

### Fixed

* Terraform workflow: the comment of the plan-agent job says that the Merge gate, not the owner label check, gates the merge of an agent pull request.

## v2.634.6 - 2026-12-19

### Fixed

* GitHub operations doc: the Actions event policy is needed only for pull_request_target; workflows on workflow_run, schedule or workflow_dispatch run without it.

## v2.634.5 - 2026-12-19

### Fixed

* State move of effort 0018: prod/github takes its baseline after the 3 state writes of 2026-12-04 that had no green apply job (a hand state rm and 2 failed Deploy attempts), and resumes as move-github-3.

## v2.634.4 - 2026-12-19

### Security

* Owner label no longer holds a pull request of the App of the main agent for the ask first class or its content, and a gate label of that App no longer counts on any pull request: on tnwks-ops the Merge gate, which the write guard requires, decides agent pull requests (design 0011, phase 2)

## v2.634.3 - 2026-12-19

### Security

* The write guard refuses a merge in a repository of its new gate list (gate-repositories.txt, first entry tnwks-ops) whose head has no Merge gate check run of the reviewer App (rule merge-gate-missing), and each such merge while an entry of the list does not resolve (gate-list-unresolved): the gate of design 0011 is now required on tnwks-ops (phase 2)

## v2.634.2 - 2026-12-19

### Fixed

* agents-infra: the restore check of the database (effort 0017, task 5.8) prints why memory status failed (its error output) and why memory index failed, with each line dropped that holds the key of the model gateway or the password of the database, or that may hold another credential; it counts the refusal of an anchor that holds SQLite data (cannot switch engines) as an anchor refusal; the pods of the restored cluster ship their logs to Loki; and Flux replaces the check Job when an edit changes its template

## v2.634.1 - 2026-12-19

### Fixed

* State move of effort 0018: the move of prod/github resumes as move-github-2, on actions/terraform v1.17.4, which prints the evidence table to the log.

## v2.634.0 - 2026-12-19

### Changed

* State move of effort 0018: prod/github moves from HCP Terraform to S3 (step move-github).

## v2.633.0 - 2026-12-19

### Changed

* State move: step0-cleanup of bootstrap/state is done (step0-cleanup).
* State move: move of prod/healthchecks is done (move-healthchecks-3).

## v2.632.2 - 2026-12-19

### Fixed

* State move of effort 0018: the move of prod/healthchecks resumes as move-healthchecks-3, on actions/terraform v1.17.3, which keeps the lineage of the checked version.

## v2.632.1 - 2026-12-19

### Fixed

* State move of effort 0018: the move of prod/healthchecks resumes as move-healthchecks-2, on actions/terraform v1.17.2, which counts a key with no object as empty.

## v2.632.0 - 2026-12-19

### Changed

* State move of effort 0018: prod/healthchecks moves from HCP Terraform to its key in the state bucket (S3 backend with the lock file, required_version 1.11, plan gate in move mode).

## v2.631.0 - 2026-12-19

### Added

* The state move of effort 0018: the step 0 cleanup entry in .github/ci/state-move.toml, and step0_role = null in bootstrap/aws-identity, so the run of aws-identity that the entry starts deletes the temporary role of step 0 and its policy.

## v2.630.0 - 2026-12-19

### Changed

* State move: step0 of bootstrap/state is done (step0-11).

## v2.629.0 - 2026-12-19

### Changed

* The infra and household agents, their restore-test checks and the scratch-share runbook move to tnwks-agent-image 0.27.1 (host-approval removes a job the scheduler holds as a watcher with no card, and a full watcher update passes only on a stored watcher).

## v2.628.3 - 2026-12-19

### Fixed

* Step 0 of the state move resumes as step0-11, while the trust that step0-10 renewed is still valid, so the login of the temporary role does not wait on IAM.

## v2.628.2 - 2026-12-18

### Fixed

* Step 0 of the state move resumes as step0-10: with the bucket policy on, the read of the key by the temporary role is refused, and the apply role reads it instead; the boundary check gets the root of bootstrap/state.

## v2.628.1 - 2026-12-18

### Fixed

* The daily backup of the agents keeps 2 archives on the state volume instead of 7 (the nightly Kopia snapshot to S3 holds the older days), and its instruction check now hashes the workspace of each agent (infra workspace-infra; household workspace-coordinator, workspace-finance and workspace-health) instead of a path that no agent uses, where it found no file. A missing workspace now fails the check, so AgentInstructionCheckStale fires. A test ties the list to the agents of each product config.

## v2.628.0 - 2026-12-18

### Added

* The merge check workflow agent (effort 0011, phase 1): its agent entry and Job template in the run receiver, a schedule each 5 minutes, the provider github-merge-check from the reviewer App with checks write and actions, contents, pull requests and metadata read, its admission rules and sandbox policy (codeload.github.com with no credential), the tier file .github/merge-tiers.toml, the marked blocks of the model route agents-workflows in LiteLLM, the alerts MergeCheckStale and WorkflowModelUseHigh, and the image of the workflow agents at 0.5.1, whose run job sends the privacy terms in the request body; the Secret write-guard-terms in agents-workflows, a byte copy of the SOPS file of the write guard that bin/privacy-terms (task privacy:sync, or guard) keeps the same

## v2.627.0 - 2026-12-18

### Changed

* The infra and household agents, their restore-test checks and the scratch-share runbook move to tnwks-agent-image 0.26.1 (OpenClaw v2026.12.14; host-approval lets an agent pause a watcher, or add several in one plan, with no card).

## v2.626.2 - 2026-12-18

### Fixed

* Step 0 of the state move resumes as step0-9: its remote run renews a trust of the temporary role that is still valid, so the login no longer waits on IAM.

## v2.626.1 - 2026-12-18

### Fixed

* agents-infra: the daily backup stages its scratch on the state volume, not in the 2Gi tmp emptyDir, so the pod is no longer evicted at each backup

## v2.626.0 - 2026-12-18

### Changed

* The condition watchers of the infra agent may name each read tool of the github server (watcherTools), so a watcher that reads a file, a commit or a job log no longer takes a card.

## v2.625.0 - 2026-12-17

### Added

* agents-infra: the restore test of the database cluster of infra (effort 0017, task 5.8), listed for one run: the last backup of openclaw-infra-pg into a new cluster openclaw-infra-pg-restore that reads the archive and writes none, and a check Job that copies only the two anchors of the gateway read only, reports the tables and rows of the restored cluster, runs memory index and memory status on it, and prints result=ok or result=failed (each copied anchor must hold its identity only, and the files of memory status must equal the rows of the index in the schema of the anchor); it never touches the live cluster

## v2.624.1 - 2026-12-17

### Fixed

* Step 0 of the state move resumes as step0-8: aws-identity grants the CI roles of bootstrap/state the list of the trail bucket, so the refresh finds it, and renews the trust of the temporary role.

## v2.624.0 - 2026-12-17

### Changed

* observability: the phase 4 lab cases of infra that pass on a real database (recover-lock on the gateway key after the port, memory status after the port, recover-lock on the port key after a stop between the families, and the port that resumes) are real tests now; the resume of an interrupted port and the gateway-key policy-check diagnostic stay expected failures (effort 0017)

## v2.623.4 - 2026-12-17

### Fixed

* Step 0 of the state move resumes as step0-7: the description of the temporary role changes, so the remote run of aws-identity has the one in-place update that step 0 needs.

## v2.623.3 - 2026-12-17

### Fixed

* A root of the state move may set a later baseline_before; aws-identity does, for the version that step0-4 wrote, and step 0 resumes as step0-6.

## v2.623.2 - 2026-12-17

### Fixed

* Step 0 of the state move resumes as step0-5: the remote run only renews the expiry of the temporary role, and the write goes on from the state already in its key to the bucket policy and the handoff.

## v2.623.1 - 2026-12-17

### Fixed

* The prod account email of aws-identity is sensitive again, so plans never print it, and step 0 of the state move runs again as step0-4 without the 2 sensitivity-only updates.

## v2.623.0 - 2026-12-17

### Changed

* The infra and household agents run tnwks-agent-image 0.25.0 (OpenClaw 2026.12.13, and the host-approval readTools and watcherTools keys), with both restore-test checks and the scratch runbook on the same tag and digest.
* The infra agent runs its six host read tools with no card on the profile agent (host-approval readTools), and adds or updates a condition watcher of the scheduler with no card when the watcher reads GitHub only (watcherTools). Each host write and each other automations call keeps the card.

## v2.622.4 - 2026-12-17

### Security

* The write guard refuses a merge whose green Merge gate check run of the reviewer App (app 5740538) has no record of the inputs of the default branch, a record with no blob for the tier file, a record that is not one JSON object, a format other than merge-check/main-inputs/v1, another branch, or files whose blobs differ from the default branch now (rules merge-gate-record and merge-gate-stale)

## v2.622.3 - 2026-12-17

### Fixed

* Step 0 of the state move runs again as step0-3: its remote run may also plan the updates named in remote_updates, and the plan check prints what each update or replace changes, by name and policy shape, never a value.

## v2.622.2 - 2026-12-17

### Fixed

* The ask list test of the write guard keeps tnwks-agent-image as an asked repository by the design, now that Renovate no longer merges its updates by itself. The list in git does not change, and the observability tests pass on main again.

## v2.622.1 - 2026-12-17

### Fixed

* The plan check of the state move names the attributes of each change it refuses, without values, and step 0 runs again under the id step0-2.

## v2.622.0 - 2026-12-17

### Changed

* The infra and household agents run tnwks-agent-image 0.25.0 (OpenClaw 2026.12.13, and the host-approval readTools and watcherTools keys), with both restore-test checks and the scratch runbook on the same tag and digest.
* Renovate no longer automerges tnwks-agent-image. It still opens the PR at any time when a release is cut, first in the queue after cloudflared, and the owner merges it.

## v2.621.0 - 2026-12-17

### Added

* agents (infra): the cluster server of infra reads the sandboxes (agents.x-k8s.io) in agents-infra and agents-workflows: get, list and watch, by a role of its own (read-access/app/sandboxes.yaml), so the status of a sandbox that the OpenShell gateway refuses can be read; a test pins the role and its two bindings.

## v2.620.0 - 2026-12-17

### Changed

* agents: the infra agent shows each approval card only in the session that asked (approvals.plugin.mode "session", no targets), so a web UI turn no longer also sends the card to the Telegram direct chat of the owner (agent image 0.22.1 or later)

## v2.619.1 - 2026-12-17

### Security

* The environment required-checks (main only, with the client ID of the GitHub App tnwks-required-checks) on tnwks-ops, tnwks-agent-image and tnwks-sandbox-image, for the App's key, and the App's ID as a local. No ruleset changes yet.

## v2.619.0 - 2026-12-17

### Added

* The GitHub environment state-admin for the admin apply of the state move. The owner approves, admins cannot bypass it, and it takes deployments from main only.

## v2.618.1 - 2026-12-17

### Fixed

* observability: the sandbox alert and the heartbeat check hold. AgentSandboxToolsFailing fires on failed sandbox tool calls while no sandbox command completes (Alloy keeps openclaw.exec.duration_ms by target and outcome; a failed tool call reads other), because a Code Mode cell passes when the command in it fails. agent-heartbeat-check matches a completed run with a sandbox command that follows it in time, as the product writes each openclaw.exec as a trace of its own, and SERVICES names infra (its automation Sandbox heartbeat). AgentTurnNotEnded waits 2 hours on webchat, where infra turns wait on CI.

## v2.618.0 - 2026-12-17

### Changed

* agents: the archive of the state at each start of an agent pod (archive-state.sh) leaves out the copies of a database that Doctor keeps before a migration (*.pre-startup-migration-*, the .postgres.bak directories too), and the SQLite copies that the port of the databases keeps (recovery/database-port), and keeps a count of archives in place of 14 days: the newest 5, the first of each of the newest 3 releases, and each archive with a pin (<archive>.keep).

## v2.617.0 - 2026-12-17

### Added

* The state move of effort 0018: the step 0 entry in .github/ci/state-move.toml (bootstrap/state, with the temporary role from aws-identity). The push to main that adds it runs step 0.

## v2.616.4 - 2026-12-17

### Fixed

* The step 0 cleanup of the state move expects bootstrap/state on state-admin, as step 0 leaves it, and both step 0 steps stop once bootstrap/aws-identity has moved.

## v2.616.3 - 2026-12-17

### Security

* The release GitHub App's key and TF_API_TOKEN move from repository secrets to environments that deploy from main only (release on each repository that releases with the App, state-move on tnwks-ops), so a workflow pushed to another branch can not read them.

## v2.616.2 - 2026-12-17

### Fixed

* write-guard: a merge in a private repository on a plan with no rulesets passes the rules read again: GitHub answers it 403 "Upgrade to GitHub Pro or make this repository public to enable this feature", which the guard now reads as no rules (any other failed read still refuses); a failed read of GitHub logs its path, without names, and its HTTP status

## v2.616.1 - 2026-12-17

### Fixed

* observability: a broken agent sandbox now shows. Alloy declares the service names of the agents that run now (household and infra; pilot, finance and main were gone, so every agent metric read job=undeclared and the agent alerts on job saw nothing), keeps the tool calls of the product (openclaw.tool.execution.duration_ms: exec and skills_read by name, the rest as other, and the class of the error on a failed call) and the model names of household and infra. New alerts AgentSandboxToolsFailing (each sandbox tool call of an agent failed for 25 minutes) and AgentMetricsUndeclared (an agent sends under a name that Alloy does not declare), with runbook sections and promtool cases; the agent-metrics test checks household and infra again.

## v2.616.0 - 2026-12-17

### Added

* agents: phase 4 of infra (effort 0017, task 5.6): the stores of the families state and agent move to the database cluster openclaw-infra-pg; the init step port (shared/scripts/database-port.sh) after recover-lock and before doctor, the port key openclaw-port.json and the database key in openclaw.json, the progress mark and the marker on agent-state, the DSN from openclaw-infra-pg-app in each OpenClaw container of the infra pod (policy-check by a patch of the infra app), and the egress rule to the cluster on TCP 5432

## v2.615.0 - 2026-12-17

### Added

* Terraform step 0 of effort 0018: the permissions boundary of the CI roles, made first in bootstrap/state, which no CI role may delete; the boundary on each of the 16 CI roles; the plan and apply roles of bootstrap/aws-identity and bootstrap/state, whose plan roles trust main only and whose apply roles trust only their environments and may not change their own policies; an input that holds the bucket policy back, and a bucket policy that leaves deletes to the SSO admin role and only the bucket settings to the apply role of bootstrap/state; bin/terraform-state-copy, which copies the local state into its key and reads it back; bin/terraform-boundary-check, which simulates each CI role against the boundary; in aws-identity, the temporary role of step 0 with a time limit, the guards of the prod account, its email from the Organizations API, and Terraform 1.5 or later; the 2 bootstrap roots as members of the terraform group in domains.toml with backend move, which terraform.yaml does not run; and backend values move and state-admin in the CI checks.

## v2.614.0 - 2026-12-17

### Added

* State move of effort 0018: .github/scripts/state-move.py (select the step, the gate of step 0, the handoff checks and writes, the records), with tests, and .github/ci/state-move.toml with the roots; the alerts of the HCP Terraform run count go with its workflow; docs on the state move, on terraform validate, and on the roots that terraform.yaml runs (backend local only).

## v2.613.2 - 2026-12-17

### Fixed

* agents: the doctor steps of infra and household no longer add the config key agents.defaults.heartbeat, which OpenClaw 2026.12.12 retired, so their doctor reads its config again. The daily check of the platform stays the automation job that the doctor made of the key, in the state of each gateway; the heartbeat check test names those two gateways. A lab runs the doctor of the pinned image on the config of each gateway, with a control run that keeps the retired key.

## v2.613.1 - 2026-12-16

### Fixed

* The infra agent gateway uses the standard resource profile instead of the automatic lean one, so a failed background usage refresh no longer replaces the shared worker host and fails unrelated tool calls and turns (openclaw/openclaw#219387).
* agents: the lock step (shared/scripts/recover-lock.sh) fails when the product answers gateway recover-lock --json with an error that is not null or with ok false, and logs the message of the product on one line, cut to 300 characters, with the user and password of a URL and the value of any password parameter masked; before, such a reply read as no lock and the step passed. Tests run the recover-lock step of infra and household as kustomize renders it on a fake product; one real-product lab runs the rendered step of infra (the config of household has no database key, so the fake-product tests cover its step).

## v2.613.0 - 2026-12-16

### Changed

* The infra and household agents run tnwks-agent-image 0.22.1 (OpenClaw 2026.12.12), with both restore-test checks and the scratch runbook on the same tag and digest.

## v2.612.2 - 2026-12-16

### Security

* write-guard: a merge counts a check run or commit status of GitHub Actions only when a run of its expected workflow made it for the head of the pull request (rule 3, expected-checks.txt): a check run must be a job of an Actions run on the head, and the privacy / pr status must name a successful privacy-pr.yaml run of the default branch after the Privacy run of the head; an untied green never hides a red, and a required check of GitHub Actions with no entry refuses (merge-check-origin, merge-expected)

## v2.612.1 - 2026-12-16

### Security

* write-guard: an agent pull request goes into the default branch only (rule 3, pr-base): the guard refuses a create_pull_request whose base is not the default branch of the repository, an update_pull_request that gives another base, and a merge of a pull request whose base is not the default branch; a default branch or base that GitHub does not give refuses

## v2.612.0 - 2026-12-16

### Changed

* ci: the infra agent's Terraform PRs no longer wait in the external-contributions environment; on a PR of the agent that plans a Terraform root, only the owner's own owner/approved counts

## v2.611.1 - 2026-12-16

### Security

* home-assistant: update Home Assistant from 2026.12.0 to 2026.12.2 (ghcr.io/home-operations/home-assistant, digest pinned) for the security fix of the 2026.12 patch releases.

## v2.611.0 - 2026-12-16

### Changed

* host-mcp: the infra server policy lets a carded run-command use sudo on site 1 (operator gets privileged on prod, profile agent approvalPolicy auto)

## v2.610.1 - 2026-12-16

### Fixed

* model-bridge 0.5.0: a new conversation waits for a free slot (BRIDGE_QUEUE_SECONDS, default 120) instead of an instant 529; the idle time counts from the caller, so a tool call that waits ends as idle instead of an orphan model call; an error in the end of a conversation no longer ends the bridge or its drain

## v2.610.0 - 2026-12-16

### Removed

* agents: the one-shot psql check Job of effort 0017, task 4.3 (issue 3030), after its run on 2026-12-16 at 05:34Z (13 steps ok, DBCHECK result=PASS); Flux prunes the Job and its two network rules

## v2.609.1 - 2026-12-16

### Fixed

* model-bridge: 16 live conversations instead of 8, with the memory request (1536Mi), limit (4Gi) and /tmp size (2Gi) to match, so a fan-out of agent sessions no longer gets an instant 529 when every slot has a call in work; BRIDGE_IDLE_SECONDS 900 -> 3600, so a session that waits long on a tool keeps its conversation

## v2.609.0 - 2026-12-16

### Changed

* host-mcp: approval-gated sudo for the host server user on site 1 (role wsl_host_mcp_user, host_mcp_agent_sudo) and the infra server policy that lets a carded run-command use it

## v2.608.0 - 2026-12-16

### Added

* agents: the psql checks of effort 0017, task 4.3 (issue 3030), as a one-shot Job in agents-infra (kubernetes/apps/ai/agents/infra/db-check/): read-only SELECTs as the runtime role of openclaw-infra-pg, with the app Secret only, and two network rules for TCP 5432 between the check pod and the instances only; listed for one run, then reverted

## v2.607.0 - 2026-12-16

### Changed

* GitHub Terraform: the privacy standard is one flag per repository, privacy_environment (environment privacy from main and v* tags) with privacy_release_tags (tag ruleset release-tags), on for the nine public template repositories; the tag ruleset only where the release App is installed

## v2.606.0 - 2026-12-16

### Changed

* agents restore tests: the finance template holds the placeholder snapshot vault-SET-ME again, and a test pins it while the test is out of the list; the infra workspace restore check has a test and a runbook note for a cache tag rewritten after the snapshot (content,dirs, cache-dirs below the expected count, run again after the next snapshot).

## v2.605.0 - 2026-12-16

### Changed

* agents-infra: the backup of the day of the infra gateway leaves out its workspace (BACKUP_NO_WORKSPACE=1, effort 0017 task 5.11). The workspace is the share, whose backup is the kopiur SnapshotPolicy workspace, proven by the restore test of task 5.10. The other gateways are unchanged.

## v2.604.0 - 2026-12-16

### Added

* Terraform CI: the plan gate of effort 0018 (`.github/scripts/terraform-plan-gate.py`, with tests): no `plan-gate.toml` or `mode = "move"` fails each change and each import, and a residual list allows the creates, updates, deletes, replaces and imports it names, with the `replace` addresses of a rotation change in the same file; `bin/terraform-state-compare`, which compares 2 state versions of a root by hash and prints only names and equal or differ; the `plan_gate` and role fields of the Terraform roots in `domains.toml`, with prod/aws as a `local` root and its 2 sessions and no replace list; drift off for prod/github until the rebuild is done; the mask of the SOPS values of prod/unifi; and a Renovate hold on prod/aws until its plan has a read-only session.

## v2.603.0 - 2026-12-16

### Changed

* agents-infra: the workspace restore test is a template again (snapshot workspace-SET-ME; effort 0017, task 5.10, PR 3 of 3). Its check skips the inside of the cache folders of the share as kopia does (a CACHEDIR.TAG with the cachedir signature, not a link, older than the snapshot; cache-dirs=), checks the live hash by path (unhashed=), and fails with work-full at its first write when the work volume has no room.

## v2.602.0 - 2026-12-15

### Added

* agents-infra: CloudNativePG backups for openclaw-infra-pg (effort 0017 WS4). The WAL archive and the daily base backup go under the prefix cnpg-infra/ of the backup bucket with barman serverName openclaw-infra-pg, using the session of the infra backup role that tnwks-ops 3096 delivers into agents-infra; the Kustomization now also waits for the barman-cloud plugin and that refresher. S3 egress for the cluster pods. Needs tnwks-ops 3062 applied first.

## v2.601.0 - 2026-12-15

### Added

* agents-infra: the restore test of the infra workspace share (effort 0017, task 5.10, PR 1 of 3). A Restore of the snapshot workspace-20261214102500 into a scratch claim, and a check Job that compares it with the live share, file by file, with its folders and links, for the entries older than the snapshot; a folder of the share that the check can not read or search fails it. workspace-restore-check joins the restore checks of the observability rules.

### Removed

* agents-infra: the restore test of the infra workspace share is no longer listed (effort 0017, task 5.10, PR 2 of 3). Flux prunes the Restore, the check Job and the scratch claim workspace-restore-test with its copy of the share; the files of the test stay in git.

## v2.600.0 - 2026-12-15

### Added

* Backups: the infra backup role also reaches the exclusive prefix cnpg-infra/, through the new optional extra_prefixes of a prefixed backup role, and may list the bucket with no prefix (new optional allow_head_bucket) so that the HeadBucket check of barman-cloud passes, for the CloudNativePG archive of the infra gateway (effort 0017 WS4)
* kopiur-system: the refresher of the infra backup role also writes its session into agents-infra (Secret aws-backup-sts-agents-infra, a placeholder until its first run), with a Role there for get and patch on that Secret only (effort 0017 WS4). The CloudNativePG backups of openclaw-infra-pg come in a later change.

## v2.599.2 - 2026-12-15

### Fixed

* scheduling: frigate requests 1500m CPU and 3Gi memory instead of 5 CPUs and its 8Gi limit, and a descheduler Balance profile moves pods from a worker above 70% of its pod limit (KubeletTooManyPods on worker 1)

## v2.599.1 - 2026-12-15

### Fixed

* checks: the isolation CronJobs no longer probe the sandbox gateways of agents-main and agents-finance, removed on 2026-12-09; a test holds the domain list to the gateways in git

## v2.599.0 - 2026-12-15

### Added

* Terraform: the bootstrap/state root makes the S3 bucket for the state of each root, its policy, a plan role and an apply role with GitHub OIDC for each CI root, and a trail of the object reads and writes of the bucket. The owner applies it by hand.

## v2.598.0 - 2026-12-14

### Changed

* The infra and household agents run tnwks-agent-image 0.21.0 (OpenClaw 2026.12.10), with the household restore-test check and the scratch runbook on the same tag and digest.

## v2.597.0 - 2026-12-14

### Added

* Agents: the CloudNativePG cluster of the infra gateway, openclaw-infra-pg in agents-infra: two instances on two nodes, a synchronous standby (dataDurability preferred), PostgreSQL 17 pinned by digest, the extensions vector, pg_trgm and unaccent, and a runtime role with no superuser and a limit of 40 connections. The backups follow once the infra backup role reaches cnpg-infra/ (effort 0017 WS4)

## v2.596.1 - 2026-12-14

### Security

* Agents: new browser devices of the infra and household Control UI no longer get operator.approvals from deviceAutoApprove, so they can not see approvals that have no reviewer binding (OpenClaw 2026.12.6 and later).

## v2.596.0 - 2026-12-14

### Changed

* agents: phase 3 of effort 0017 for infra; the namespace agents-infra gets the workspace share label, and the gateway runs the init steps copy-in and sandbox-reset once (shared/scripts/share-move.sh, sandbox-reset.sh) to move the workspace and the vault notes onto the share; OpenShell mode remote, prune 0/0, no vault tools

## v2.595.0 - 2026-12-14

### Added

* agents: infra links existing GitHub issues as sub-issues. sub_issue_write of github-mcp-server v2.2.0 joins the writes of infra-github and infra-github-ask, the --tools list of github-mcp and the tool lists of the infra agent. The write guard gives it the checks of issue_write and rule 8: the methods add, remove and reprioritize only, never replace_parent, and a remove or reprioritize only of a sub-issue of the parent, read with the read token of the guard, which now also reads Issues. Accepted residual: an add may put an issue with no parent, from any repository the token reaches, under a parent in an allowed repository. The merge restarts github-mcp, the write guard, the MCP gateway (rolling) and the infra and household agent pods.

## v2.594.0 - 2026-12-14

### Added

* agents: the workspace share policies of a sandbox (task 5.1 of effort 0017). MutatingAdmissionPolicy agents-sandbox-workspace-share points the volume workspace of an OpenShell workload pod at the claim workspace-share, and ValidatingAdmissionPolicy agents-sandbox-workspace-guard refuses the pod otherwise. Both bind to namespaces with the label agents.home.arpa/workspace-share, which no namespace has yet, so nothing changes before a phase labels one.

## v2.593.0 - 2026-12-13

### Removed

* nfs-server: the scratch export /agents-scratch of task 5.0 of effort 0017 is removed, with its volume and mounts in deploy/nfs-server, the claim storage/nfs-agents-scratch (local-path, reclaim Delete, emptied after the test) and the row nfs-ws-scratch of the NFS admission policy. The merge restarts deploy/nfs-server (Recreate). This corrects the entry of PR 3054: the test resources it removed came from PRs 3044 and 3046 to 3053 (3051 to 3053 were the runbook PRs).

## v2.592.0 - 2026-12-13

### Removed

* agents-infra: the test resources of task 5.0 of effort 0017 are removed (PRs 3044 and 3046 to 3049): the Kustomizations workspace-scratch, sandbox-scratch, sandbox-scratch-admission, scratch-test-4 and link-test, with their class-list entries and the inventory row of the scratch gateway. The test passed. The scratch export of nfs-server and its admission row stay for a later PR, because that change restarts the NFS server of the share of infra.

## v2.591.2 - 2026-12-13

### Fixed

* docs: the scratch share runbook runs its pod as uid 1000, as the agent, so OpenSSH finds its user. A new step R empties the scratch share before step 0, which now refuses a share that is not empty; the cleanup empties the share, prep() clears an old state directory, and C3 refuses without a passed step 0 and warns on an empty list.

## v2.591.1 - 2026-12-13

### Fixed

* docs: the scratch share runbook reads the ls result from the stub log with a JSON parse. The old grep stopped at the first escaped quote and printed only a backslash, so step 2a could not show PREFLIGHT-0017.

## v2.591.0 - 2026-12-13

### Added

* docs: a manual runbook for the scratch share re-create test of effort 0017 (task 5.0), with agent turns on a loopback stub model, no startup trace and full outputs, run by the owner from the host after the last harness run stopped at its pre-flight.

## v2.590.0 - 2026-12-13

### Changed

* agents: the household agents (coordinator, finance, health) think at level high by default (thinkingDefault), as the infra agent does. Before, they had no setting and the product used medium for Claude.

## v2.589.3 - 2026-12-13

### Fixed

* agents-infra: the scratch test runs a fourth time as the Job scratch-test-4. HTTP /tools/invoke never offers ls, read or write in OpenClaw 2026.12.1, so each phase now runs one embedded agent turn against a loopback stub model, after a pre-flight turn with the sandbox off. The scratch config takes the roster shape and migration markers of infra, so startup changes nothing

## v2.589.2 - 2026-12-13

### Fixed

* agents-infra: the scratch test runs again as the Job scratch-test-3. The scratch config gets the Skill Workshop migration marker that infra has, so startup no longer writes the config (scratch-test-2 exited 78 under OPENCLAW_CONFIG_READONLY). Each phase runs the throwaway gateway on a writable copy and logs what OpenClaw changed in it; a gateway failure prints the last warn and error lines of the file log

## v2.589.1 - 2026-12-13

### Fixed

* agents-infra: the scratch test runs again as the Job scratch-test-2. Its work, temp, home and workspace directories are Memory emptyDirs (mode 1777), since OpenClaw refuses its state, temp and log roots under the open root of a disk emptyDir. On a gateway failure it prints the exit code and the OpenClaw file log

## v2.589.0 - 2026-12-13

### Added

* agents-infra: two one-off Jobs for effort 0017. scratch-test runs the task 5.0 runbook of the scratch share; link-test runs exit check 2 of the link check on the share of infra. A revert PR removes them

## v2.588.1 - 2026-12-11

### Fixed

* Tempo: stop the OOM kills. Drop the chart default 1 GiB memory ballast, set GOMEMLIMIT to 1300MiB and raise the memory limit to 1536Mi (request 512Mi).

## v2.588.0 - 2026-12-10

### Added

* agents: the start archive skips the share and stays on the state file system, the instruction check hashes only regular files with a time limit, a CI test of the gateway invariants, and the link check CronJob of the share of infra (effort 0017, WS2, phase 1)
* agents-infra: a scratch NFS share (/agents-scratch) and a scratch OpenClaw gateway for the sandbox-reset test of effort 0017, task 5.0. The gateway is off before the owner runs the test; a revert PR removes it

## v2.587.0 - 2026-12-10

### Changed

* storage: the NFS admission rules nfs-pod-volumes and nfs-persistent-volumes deny (effort 0017, phase 2)

## v2.586.0 - 2026-12-10

### Added

* DNS: a LAN-only probe on the router of site 1, cname-probe under the apex as a static CNAME to the test name apex-test, through a new local apex_cnames in dns-sites.tf; check 7 of the record test: a CNAME points at a LAN-only entry (effort 0016, WS3).

## v2.585.1 - 2026-12-10

### Fixed

* storage: export-perms of the NFS server uses find -user, which BusyBox find supports, and logs count failed instead of 0 when find fails (effort 0017, phase 2)

## v2.585.0 - 2026-12-10

### Added

* storage: the NFS share /agents-infra of the infra agent with its volume, claim and backup, the squash of /vault-main and /vault-finance to uid 10001 and NfsBackingDiskUsageHigh (effort 0017, phase 2)

## v2.584.0 - 2026-12-09

### Removed

* Agents: the main agent (agents-main): Flux no longer applies its agent pod and config, sandbox gateway, platform checks, read servers (cluster, Flux, Terraform, code host, host, and the site 2 copies), read access and the token job of its GitHub App; bin/main-app-key and bin/main-mcp-key are gone, and the tests of those parts with them. The share /vault-main with its vault server and nightly backup, and the fetch proxy of the shared browser, stay for the household.

## v2.583.0 - 2026-12-09

### Changed

* TLS: the default certificate of the internal controller has the name set of option A on both sites (common name the apex; names the apex, its wildcard and the internal wildcard) in the shared certificate file; the patch of site 1 in kubernetes/clusters/wsl/apps.yaml goes, with the same spec, so only site 2 orders a new certificate (effort 0016, WS4, task 4.5).

## v2.582.1 - 2026-12-09

### Fixed

* household-hamcp guardrails: a field sent as null counts as absent, so G-C and G-E no longer refuse every call of a client that fills in the schema defaults; G-E also refuses entity_id_parts.

## v2.582.0 - 2026-12-09

### Added

* household: HA-MCP (homeassistant-ai/ha-mcp 9.4.0) for the coordinator, with its own Home Assistant admin user, behind the MCP gateway routes household-hamcp (guardrails G-C, G-D, G-E) and household-hamcp-ask (each call asks an adult)

## v2.581.0 - 2026-12-09

### Changed

* TLS: on site 1 the default certificate of the internal controller gets the name set of option A (common name the apex; names the apex, its wildcard and the internal wildcard) through a patch in kubernetes/clusters/wsl/apps.yaml that replaces the names; check 4 of the record test also refuses a name that a wildcard of the same certificate covers (effort 0016, WS4, site 1 first).

## v2.580.0 - 2026-12-09

### Removed

* Agents: the standalone finance agent (agents-finance): Flux no longer applies its agent scaffold, state volume, sandbox gateway and platform checks, and the inventory drops them. The share /vault-finance with its claims, vault server and nightly backup, firefly-mcp, the move files and the repository agents-finance stay for the finance agent of the household.

## v2.579.1 - 2026-12-09

### Fixed

* Revert the site 1 patch that added the apex and its wildcard to the default certificate of the internal controller. The ACME server refused the new order because the internal name is redundant with the apex wildcard in the same request. The old certificate kept serving.

## v2.579.0 - 2026-12-09

### Removed

* Agents: the legacy pilot agent (namespace agents-pilot): its Flux Kustomizations, sandbox gateway, Signal daemon and volumes, the read and alert entries of infra and main, its admission entries, the agents-pilot model alias and embeddings entry of the model gateway, and its parts in the observability inventory. Its shared scripts and its snapshots in the repository agents stay.

## v2.578.0 - 2026-12-09

### Changed

* TLS: the default certificate of the internal controller on site 1 also names the apex and its wildcard, through a patch in kubernetes/clusters/wsl/apps.yaml; check 4 of the record test reads the patched names (effort 0016, WS4, site 1 first).

## v2.577.0 - 2026-12-09

### Changed

* The git gate runs v0.5.0, in which an exact rename adds no line to the denylist check; the path check still sees both the old and the new path.

## v2.576.0 - 2026-12-09

### Added

* Router DNS: the first name under the apex, the LAN-only test name apex-test on the shared VIP of site 1 with its dummy AAAA, and the runbook of its checks in docs/wsl/multi-site.md (effort 0016, WS2).

## v2.575.0 - 2026-12-09

### Added

* Router DNS: the empty map of app names under the apex (`apex_apps` in dns-sites.tf), six record checks on both sites in test_internal_dns_records.py, the empty `APEX_PROBES` list of the probe inventory, and a runbook in docs/wsl/multi-site.md (effort 0016, WS1).

## v2.574.0 - 2026-12-08

### Added

* monitoring: the alert AgentGatewayWriteIopsHigh (warning) fires when the agent container of a gateway pod writes more than 300 times a second for 30 min. The likely cause is the OpenShell mirror copy of a large workspace; the runbook starts with the file count of the workspace (tnwks-coe effort 0017).

## v2.573.0 - 2026-12-08

### Added

* tempo: the metrics-generator runs with the local-blocks processor only, so TraceQL metrics queries (rate, count, quantile over time) work. No span-metrics or service-graph series reach Prometheus.

## v2.572.0 - 2026-12-08

### Changed

* infra-grafana: the Tempo tools of the Grafana server of infra are on (owner decision 2026-12-08). infra reads every trace, those of agents-household, agents-finance and agents-main too; the Loki and Prometheus matchers stay.

## v2.571.0 - 2026-12-08

### Added

* GitHub Terraform: tnwks-calendar-mcp gets the environment privacy (main and v* tags only) and the tag ruleset release-tags (only the release App creates, moves or deletes a v* tag), as tnwks-sandbox-image has, so its first files can take privacy_environment of app-repo-template v0.16.0; the status privacy / pr is required later, once privacy-pr.yaml is on main (effort 0014 in tnwks-coe).

### Fixed

* agents: the household gateway probe passes again (effort 0013). The probe-only guardrail of the route household-hass held every tool, so the 10 tools that are not on the route were refused by the guardrail before the tool rule, and the probe rows that want the refusal of the gateway failed. The guardrail now holds only the 62 tools of the route, and a test keeps it to that list.

## v2.570.0 - 2026-12-08

### Changed

* The gateway of the infra agent gets a memory limit of 6Gi (was 4Gi) and a request of 3Gi (was 2Gi). It ran at its own memory-pressure threshold, and its SQLite worker locked up and killed turns. The agent pod restarts once.

## v2.569.0 - 2026-12-08

### Changed

* The git gate runs v0.4.0, which proxies clones and fetches straight to GitHub with no mirror, so a large repository no longer fills the disk of the gate; the mirror of a push is bounded by a size check and a disk watch.

## v2.568.0 - 2026-12-08

### Changed

* The git gate may reach api.github.com on 443 (and its DNS name), so gate v0.4.0 can read the size of a repository before it builds the mirror of a push.

## v2.567.0 - 2026-12-08

### Changed

* git gate v0.3.0: no allow list, so git reaches what the GitHub MCP tools reach (clone any repository on github.com, push agent/* branches where the App of infra may push); the sandbox policy of infra lets git reach the gate on any path

## v2.566.0 - 2026-12-08

### Changed

* git gate: serves every repository the GitHub root names in plain text (17 public, 11 private), not only tnwks-git-gate; the private repositories named in SOPS stay off the public allow list

## v2.565.0 - 2026-12-07

### Changed

* GitHub Terraform: the main ruleset of tnwks-sandbox-image requires the commit status privacy / pr from GitHub Actions, which privacy-pr.yaml of github-workflows posts on a PR head after it checks the PR with the list; on a PR, privacy / privacy passes without the list (design 0010 in tnwks-coe, OQ-003; docs/operations/github.md)

## v2.564.0 - 2026-12-07

### Changed

* GitHub Terraform: every repository deletes the head branch of a merged pull request (delete_branch_on_merge now defaults to true in the github module, an account standard)

## v2.563.1 - 2026-12-07

### Fixed

* GitHub Terraform: the environment privacy of github-workflows deploys from main only. A run had created it with no deployment policy, so a workflow of any branch could read its PRIVACY_TERMS

## v2.563.0 - 2026-12-07

### Added

* Infra git gate: the sandboxes of infra clone and push through a gate in agents-infra (ghcr.io/it3e/tnwks-git-gate 0.2.0) that holds the token of the App, serves an allow list (iT3E/tnwks-git-gate for now) and lets only agent/* pushes through; the sandbox policy of infra allows git to the gate only (docs/apps/git-gate.md).

## v2.562.0 - 2026-12-07

### Added

* Household agents: the Control UI and its widget sandbox on public hosts (agents and agents-sandbox on the public domain) through the cloudflared tunnel, with the same sign-in check and group as the internal hosts; the public ingress controller refuses ExternalName backends like the internal one

## v2.561.0 - 2026-12-07

### Added

* household agent: agent image 0.20.0 and the ClawHub plugin better-prompt (the Better button of the Control UI composer), loaded from the image, with conversation access granted in plugins.entries

## v2.560.0 - 2026-12-07

### Added

* github: the main ruleset of iT3E/tnwks-git-gate (local.release_app_ruleset), now that the release App is installed on it (tnwks-coe effort 0010).

## v2.559.0 - 2026-12-07

### Added

* infra agent: agent image 0.20.0 and the ClawHub plugin better-prompt (the Better button of the Control UI composer), loaded from the image, with conversation access granted in plugins.entries

## v2.558.0 - 2026-12-07

### Added

* GitHub Terraform: an environment takes tag_patterns (its deployment policies of tags); tnwks-sandbox-image gets the environment privacy (main and v* tags only) and the tag ruleset release-tags (only the release App creates, moves or deletes a v* tag); task privacy:sync also sets the PRIVACY_TERMS secret of the environment privacy where a public repository has it, and keeps the repository secret (design 0010 in tnwks-coe, OQ-003; docs/operations/github.md).

## v2.557.0 - 2026-12-07

### Added

* github: a new public repository iT3E/tnwks-git-gate, the image source of the git gate of the agents: git http-backend with a pre-receive hook that checks each push of a sandbox before it forwards it to GitHub (tnwks-coe effort 0010).

## v2.556.0 - 2026-12-07

### Changed

* infra and household agents: agent image 0.19.0 with the OpenShell CLI 0.1.10, the version of the gateways
* Infra sandbox: the OpenShell workload image of infra is ghcr.io/it3e/tnwks-sandbox-image 0.1.0 (python:3.13-slim plus git, pytest, PyYAML, ruff, kustomize and kubeconform) instead of python:3.13-slim; a Renovate regex manager reads the pin in openclaw.json, and its source repository joins the ask list of the write guard (docs/apps/agent-platform.md, docs/operations/renovate.md).

## v2.555.0 - 2026-12-07

### Added

* github: the main ruleset of iT3E/tnwks-sandbox-image (local.release_app_ruleset), now that the release App is installed on it (tnwks-coe effort 0010).

## v2.554.0 - 2026-12-07

### Changed

* Infra token job: the token of the code host server asks for Workflows write, and the ceiling of drift of both tokens holds it, after the owner granted Workflows (Read and write) on the infra App. Infra can push workflow files on branches and open pull requests; the write guard rule merge-workflow-review holds the merge for the owner. The read token of the guard stays read-only.

## v2.553.0 - 2026-12-07

### Added

* github: a new public repository iT3E/tnwks-sandbox-image, the image source of the sandbox of the agents: python slim (the image the sandboxes run today) with git and the test tools of the repositories (tnwks-coe effort 0010).

## v2.552.1 - 2026-12-07

### Security

* Write guard: on infra-github, a merge in any repository whose pull request changes a file under .github/workflows/ needs the approving review of the owner at the head (refusal merge-workflow-review). The guard reads the files of the pull request with its own token, each page, and refuses when that read fails. This comes before the Workflows permission of the infra App, so infra can push workflow files on branches and open pull requests but not merge them alone.

## v2.552.0 - 2026-12-07

### Changed

* agents-household, agents-finance and agents-pilot: the sandbox gateway moves to OpenShell 0.1.10 (chart and images from quay.io/ai-openshell), as agents-infra and agents-main did. Every gateway is then on one release, so the agent image can take the 0.1.10 CLI.

## v2.551.2 - 2026-12-07

### Fixed

* Browserless memory limit 6Gi (4Gi before) for its 4 browsers: at 4Gi it sat at the limit on 2026-12-06 and re-read its files from the shared sdd, as at 2Gi on 2026-12-05 (docs/apps/browserless.md).

## v2.551.1 - 2026-12-07

### Fixed

* Infra Grafana server reads ai: its Loki and Prometheus matchers, the guard of the probe key on infra-grafana and the probe of infra hide agents-household, agents-finance and agents-main only, as the read of ai for infra (owner decision 2026-12-04, ai-read.yaml) asked. ai had stayed hidden in Grafana by mistake.

## v2.551.0 - 2026-12-07

### Added

* agents: the coordinator of the household reaches the Home Assistant writes that need a person (a delete of an area, floor, label or entity, each config or repair flow step, and a config flow start of any type) through the new route household-hass-ask (effort 0013, workstream 4). The household approval plugin holds each call of the server coord_hass_ask (alwaysAskTools coord_hass_ask__*) until an adult says yes on a card; the gateway and a second route of the household proxy allow only those 7 tools, for the coordinator key only. Runbook: docs/apps/home-assistant.md, "The ask route".

## v2.550.0 - 2026-12-07

### Changed

* github: tnwks-calendar-mcp gets the pull request ruleset on main, with the release App as bypass actor (tnwks-coe effort 0014).

## v2.549.0 - 2026-12-07

### Changed

* Infra native browser: the cluster profile launches as the household one does (headed Chrome, no automation flag, no stealth, 1920x1080, en-US, WebGL on SwiftShader), with the infra proxy; with the default launch, Cloudflare's challenge never let a page through (docs/apps/browserless.md).

## v2.548.0 - 2026-12-07

### Added

* github: a new public repository iT3E/tnwks-calendar-mcp, the image source of the calendar server of the household (tnwks-coe effort 0014).

## v2.547.0 - 2026-12-07

### Changed

* Memory dreaming on the infra and household agents runs at 03:00 Pacific time (America/Los_Angeles) instead of 03:00 UTC.

## v2.546.0 - 2026-12-07

### Added

* household agents: HTML dashboard widgets get their sandbox origin, agents-sandbox.internal.tnwks.us (mcp.apps.sandboxOrigin, MCP Apps stay off), the form of infra. Its own Ingress with the same sign-in and group (household) as the Control UI, to the sandbox port of the sign-in check, which sends it on to the sandbox listener of the gateway (18790) with no identity header. The agent policy admits the sign-in check alone on that port too. A router record for the new host and its inventory entry.

## v2.545.0 - 2026-12-06

### Added

* Windows hosts: windows_exporter collects process and pagefile; homelab-wsl keeps private bytes, private working set, handles and CPU time of each process (no command line label), so a host short of memory shows which process grew

## v2.544.0 - 2026-12-06

### Added

* infra agent: HTML dashboard widgets get their sandbox origin, infra-agents-sandbox.internal.tnwks.us (mcp.apps.sandboxOrigin, MCP Apps stay off). Its own Ingress with the same sign-in and group as the Control UI, to a new sandbox port of the sign-in check (ui-proxy), which sends it on to the sandbox listener of the gateway (18790) with no identity header. The agent policy admits the sign-in check alone on that port too. The household sign-in check gets the same route, not wired yet (no Ingress, no agent port). A router record for the new host (dns-sites.tf) and its inventory entry.

## v2.543.0 - 2026-12-06

### Changed

* Household native browser: WebGL on SwiftShader (the pod has no GPU, and pages saw no WebGL), and the stealth of Browserless off, since its defaults claim Windows on a Linux host while the other signals say Linux. Headed Chrome, no automation flag, 1920x1080, en-US and the proxy stay (docs/apps/browserless.md).

## v2.542.1 - 2026-12-06

### Fixed

* Household native browser would not start: a Chrome that outlived its Browserless session held the persistent profile /profiles/household, and each later launch exited (Opening in existing browser session). The launch drops userDataDir, and Browserless no longer mounts the profiles volume (kept, unmounted), which also restarts it and stops the left-over Chrome. Headed Chrome, stealth and the other flags stay (docs/apps/browserless.md).

## v2.542.0 - 2026-12-06

### Changed

* agents: the household agents (coordinator, finance, health) declare a 400k context window (was 200k) on their Opus models, agents-coordinator, agents-finance and agents-health, the same as the infra agent, so compaction starts near 340k tokens instead of 150k; maxTokens stays 32000.

## v2.541.0 - 2026-12-06

### Changed

* Household native browser: asks only as the coordinator Playwright server does (askTools, not alwaysAskTools; owner request), and launches less like a bot: headed Chrome with Browserless stealth, no automation flag, a 1920x1080 window on a 1920x1080 Xvfb screen, en-US, and a persistent profile on a new Browserless volume browserless-profiles (Recreate) (docs/apps/browserless.md).

## v2.540.0 - 2026-12-06

### Added

* agents: the coordinator of the household reads and runs Home Assistant through its MCP server (effort 0013, workstream 3). A proxy, hass-proxy in agents-household, holds the token of the Home Assistant user agent-household and reaches only POST /api/mcp; the central MCP gateway has the route household-hass with the 62 tools of the household row and the guardrails G-A (no rename of an entity ID) and G-B (only options and subentry flows), which the proxy runs too. The writes that need a person stay off until the ask route. The household gateway probe, now daily at 14:19 UTC, checks the rule, the guardrails and the refused writes, and fails when an entity of a sensitive domain is exposed to Assist; a daily egress check shows what the proxy pod can reach. Runbook: docs/apps/home-assistant.md, "The household route".

## v2.539.0 - 2026-12-06

### Changed

* household agent: a background review of the skill workshop waits only for its own chat to be idle (TNWKS_SKILL_WORKSHOP_REVIEW_PER_SESSION)

## v2.538.0 - 2026-12-06

### Changed

* infra and household agents: agent image 0.18.0; on infra a background review of the skill workshop waits only for its own chat to be idle (TNWKS_SKILL_WORKSHOP_REVIEW_PER_SESSION)

## v2.537.0 - 2026-12-06

### Added

* agents: the infra agent reads the health of Home Assistant through its MCP server (effort 0013, workstream 2). A proxy, hass-proxy in agents-infra, holds the token of the Home Assistant user agent-infra and reaches only POST /api/mcp; the central MCP gateway has the route infra-hass with the six reads of the infra row, and the agent has them as the server hass. The infra gateway probe holds the tool list of Home Assistant to the dump in git each day, so a new or changed tool after an upgrade fails it, and a daily egress check shows what a proxy pod can reach. The probes of the other domains try infra-hass and get a 401. Runbook: docs/apps/home-assistant.md, "MCP for the agents".

## v2.536.0 - 2026-12-06

### Changed

* infra agent: back to the default log level after the skill workshop test

## v2.535.1 - 2026-12-06

### Fixed

* Household agents can read images in their vaults, such as screenshots. The four vault routes of the MCP gateway allow read_media_file, and the coordinator and the finance agent of the household list it on coord_vault and fin_vault.

## v2.535.0 - 2026-12-06

### Added

* Household native browser for the coordinator only: a household profile on the shared Browserless through the household fetch proxy, each call of the browser tool asks an adult (alwaysAskTools), finance and health deny the tool and keep their own Playwright servers, operator.admin for both adults of the Control UI by the include of the owner Secret agent-identity-scopes, and Browserless at 4 browsers (docs/apps/browserless.md).

## v2.534.0 - 2026-12-06

### Changed

* infra agent: debug logging (file and console) for a short test of the skill workshop background review; to be reverted after the test

## v2.533.0 - 2026-12-06

### Changed

* agents: the seed of the share of the coordinator ran (result=ok, 177 notes) and is out of the list; the coordinator calls the three write tools of coord_vault too

## v2.532.1 - 2026-12-06

### Fixed

* Infra agent browser tool: agents.defaults.sandbox.browser.allowHostControl true, since every session of infra is sandboxed and the tool refused with Host browser control is disabled by sandbox policy. No sandbox browser of its own (docs/apps/browserless.md).

## v2.532.0 - 2026-12-06

### Changed

* agents: the seed of the share of the coordinator runs from the household (household/vault-seed, listed for its one run with the owner's decisions on its four findings), not from the legacy main agent

## v2.531.0 - 2026-12-06

### Changed

* The infra agent drives the native browser with its own browser tool, with no prompt: browser leaves tools.deny, the sandbox and agent deny lists and the policy denyTools, and joins the alsoAllow lists (policy hash updated). The browser MCP servers stay denied, and the Browserless rails hold: fetch proxy only, no private network, evaluate off (docs/apps/browserless.md).

## v2.530.2 - 2026-12-06

### Fixed

* The daily backup of the infra agent runs on a copy of its config, so the include of identity-scopes.json no longer fails each backup and keeps the pod not ready

## v2.530.1 - 2026-12-05

### Fixed

* Browserless for the native browser spike: TIMEOUT 0 instead of -1, since v2.65 timed out each CDP connection at once with -1 (Remote CDP websocket handshake timeout in the Browser panel), and DEBUG without the debug and trace levels, whose launch line printed the token (docs/apps/browserless.md).

## v2.530.0 - 2026-12-05

### Changed

* windows patching: the unapproved install count leaves out the installs whose update history service ID is the Microsoft Store (windows_patch_store_service_id of the role), and an install with no service ID still counts; the Store installs are counted apart in tnwks_windows_patch_store_installs with their titles, with no alert; the textfile publishes the installed WSL version (tnwks_windows_patch_wsl_version_info), and WindowsWslChangedOutsideWindow fires when it changes with no patch window open in the last 2 hours; the status task runs each hour, and a window whose request names no WSL change stops before its marker when WSL changed since the last textfile

## v2.529.0 - 2026-12-05

### Added

* agents: the seed Job of the main share (main/vault-seed), not listed until the owner puts his vault on the state volume of main; the coordinator lists the read tools of coord_vault only until the seed

## v2.528.0 - 2026-12-05

### Added

* infra and household agents: self-learning with the skill workshop in their sandboxed runs (agent image 0.17.0, TNWKS_SKILL_WORKSHOP_SANDBOXED on the gateway, autonomous mode auto with channel notices)

## v2.527.1 - 2026-12-05

### Fixed

* Native browser spike on infra: allow the Browserless Service host in browser.ssrfPolicy.allowedHostnames, since OpenClaw checks a remote CDP host against the browser SSRF policy and refused the private Service address (Remote CDP for profile cluster is not reachable). No other private host is allowed (docs/apps/browserless.md).

## v2.527.0 - 2026-12-05

### Added

* Home Assistant MCP (effort 0013, workstream 1): the scrubbed tools/list dump of 2026.12.0 (73 tools), the class of each tool and the tools of each route (infra-hass 6, household-hass 62, household-hass-ask 7), hass_tools.py for the rule and guardrails of each route, and its CI test; both Ingresses of Home Assistant refuse /api/mcp.

## v2.526.0 - 2026-12-05

### Changed

* Native browser spike moves from the main agent (it runs no pod) to the infra agent: the browser plugin of infra attaches to Browserless over CDP through the fetch proxy of infra, the Browserless network policy lets in infra only, and the one user of the infra Control UI gets operator.admin per connection by gateway.auth.identityScopes from an owner sops Secret, for the Browser panel and Take control. Main loses its browser config (docs/apps/browserless.md).

## v2.525.0 - 2026-12-05

### Added

* Terraform Cloud run count: an hourly workflow counts the runs created in the tnwks-ops organization since the 1st (UTC) and pushes them to the Pushgateway; TerraformCloudRunsNearLimit (80% of 50), TerraformCloudRunsAlmostExhausted (90%) and TerraformCloudRunsStale alert before the monthly run cap, and docs/operations/ci.md explains what makes a run and what to do near the limit.

## v2.524.0 - 2026-12-05

### Added

* Native browser spike for the main agent: a Browserless pod in ai behind its own network policy (in from main's agent pod only, out to main's fetch proxy only), and the OpenClaw browser plugin of main attached to it over CDP for the Control UI Browser panel and Take control. The agent's browser tool stays denied, evaluate is off (docs/apps/browserless.md).

## v2.523.0 - 2026-12-05

### Added

* Infra may run host writes, each only after the owner allows its approval card: the infra-host route lets in run-command, open-session, close-session, signal-process and sftp-upload beside the six reads, and infra allows them as host__ tools in its sandbox list, its agent entry and its policy. privileged-command, reload-config and the file tools of the server pod stay refused, and main-host keeps the six reads. The profiles of the host server of infra become operator on prod with approvalPolicy deny (a change of the Secret by the owner), so the server still refuses a destructive or privileged command.

## v2.522.0 - 2026-12-05

### Added

* host-mcp (agents-infra): a container audit ships the audit line of the host server of infra to Loki, kept 90 days (retention_stream of its stream, the rest 14 days); the server adds the entropy layer of its redactor, and the platform agent ships that line with its command as the server redacted it, with the fields of the record only, so the write tools may later go on the route infra-host

## v2.521.2 - 2026-12-05

### Fixed

* mcp-gateway: the route coordinator-vault targets the vault server of main, the one writer of /vault-main, until agents-main goes (WS8 step 8.7); the household had no vault server, so coord_vault failed on each turn

## v2.521.1 - 2026-12-05

### Fixed

* The household web app lets the second adult sign in, now that their UI login replaces the pending placeholder.

## v2.521.0 - 2026-12-05

### Changed

* Agent image 0.16.1 for each agent: host_call of host-approval gives its result text in the details too, so a Code Mode cell of infra sees the output of a host server tool.

## v2.520.0 - 2026-12-05

### Changed

* Agent image 0.16.0 for each agent. Infra allows the new host_call tool of host-approval (tools.sandbox.tools.alsoAllow, the infra entry and its policy): a web UI turn, which gets no host__ tools, runs a host server tool through it, and the hook decides each call as the host__ call it names, so a gated call asks the owner in the chat that asked.

## v2.519.2 - 2026-12-05

### Fixed

* The viewer account of Cognito is in the household group, so the second adult can open the web app of the household agents.

## v2.519.1 - 2026-12-05

### Fixed

* The write guard of infra scans with the betterleaks config of tnwks-ops, which allowlists the placeholder line of the Cognito invitation template and the temporary password references of cognito.tf, so a whole write of cognito.tf is no longer refused.

## v2.519.0 - 2026-12-05

### Changed

* Kitchen display Routines tab lists each kid's whole day as full rows that scroll inside the card, and drops the week sticker grid and the reward goal (cards 1.15.0)

## v2.518.0 - 2026-12-05

### Added

* household agents: ask_user, pdf, progress_card, show_widget with canvas, skills_search, skill_library, skill_workshop, sessions_create, agents_list, agents_wait, suggest_task and dismiss_task for coordinator, finance and health; the document-extract plugin on the household and infra so pdf can extract text

## v2.517.0 - 2026-12-05

### Added

* GitHub: the public iT3E/.github repository and its pull_request_template.md (What, Why, Notes, a bullet under each), managed by Terraform: the default PR template of every repository of the account; the github module gains auto_init for repositories it creates.

## v2.516.0 - 2026-12-05

### Added

* infra agent: web_search through the Brave plugin with the search key of main (O29), and canvas in the sandbox allowlist so show_widget leaves the default sandbox deny

## v2.515.1 - 2026-12-05

### Fixed

* agents: the auth-keys step of infra and the household pastes the LiteLLM key only when its sha256 differs from the last paste (or no profile is saved). Each paste was a new sign-in to OpenClaw, so every pod start broke each saved automation with "signed in again or replaced": the dreaming jobs, the heartbeat jobs and the finance jobs.

## v2.515.0 - 2026-12-05

### Changed

* Agent image 0.15.0 for each agent. Infra sets the new host-approval key webAgentTurnSessions to the Control UI session of the owner: a turn that infra starts itself there (the end of a sub-agent, the wake of a watcher) now gets an approval card for a promptTools tool instead of a refusal; host server calls of such a turn stay refused.

## v2.514.0 - 2026-12-05

### Added

* infra agent: allow ask_user, progress_card, sessions_create, suggest_task, dismiss_task, agents_list, agents_wait, skills_search, skill_library, skill_workshop, pdf and show_widget in the sandbox tool policy and the policy file

## v2.513.0 - 2026-12-05

### Added

* Diagram render server for the infra agent (agents-infra/diagram-server, image tnwks-diagram-mcp), behind the MCP gateway on the new route infra-diagram with the read-only tools render and kit and no egress

## v2.512.0 - 2026-12-05

### Changed

* Home Assistant 2026.12.0 (from 2026.11.2), ahead of the MCP Server work of effort 0013

## v2.511.0 - 2026-12-05

### Changed

* Agent image 0.14.0 for each agent. Infra loads its new pause plugin: the pause tool waits up to 55 s in the gateway with no sandbox lease, and an exec that sleeps 5 s or more, or sleeps in a while or until loop, is refused. In the mirror mode each exec holds the workspace lease of the agent until it ends, so a poll loop of exec sleep made the tools of every other infra session wait.

## v2.510.0 - 2026-12-05

### Changed

* Kitchen display Routines tab shows each kid's whole day in one list (the current period as full rows, the rest as tappable emoji) instead of Morning/Afternoon/Evening tabs (cards 1.14.0)

## v2.509.0 - 2026-12-04

### Changed

* Write guard: infra writes to the repositories of the ask list on infra-github and infra-github-edit like any other repository (branch, push, pull request, comment, rerun). A merge there on infra-github also needs the approving review of the owner at the head (rule 3, merge-owner-review), since it releases an image or action that tnwks-ops takes by automerge. infra-github-ask is unchanged.

## v2.508.0 - 2026-12-04

### Added

* agents: the household coordinator has the automations tool, each call behind an approval card of an adult (host-approval alwaysAskTools)

## v2.507.0 - 2026-12-04

### Added

* agents: the infra agent has the automations tool, each call behind an approval card of the owner (host-approval promptTools)

## v2.506.1 - 2026-12-04

### Fixed

* GitHub: angular-sandbox, bookbot, bootdev-astroids, flask-blog and hass-config are private, as on GitHub, with no scanning and no ruleset. The GitHub apply failed on reading their rulesets.

## v2.506.0 - 2026-12-04

### Added

* GitHub: the repository tnwks-diagram-mcp, the diagram server of the agents (public, release App ruleset and variable, as tnwks-vault-mcp).

## v2.505.0 - 2026-12-04

### Added

* Alerts ClusterPodCapacityLow, PodsUnschedulable and NamespacePodShareHigh: warn when the schedulable nodes run out of pod slots, when pods can not be scheduled, and when one namespace holds over a fifth of the slots (the agents-infra sandbox pile-up of 2026-12-04).

## v2.504.4 - 2026-12-04

### Fixed

* agents: household dreaming on again and the git jobs weekday-check and weekly-review back, so they are created on the current inference accounts

## v2.504.3 - 2026-12-04

### Fixed

* agents: household dreaming off and the git jobs weekday-check and weekly-review removed for one rollout, so the jobs stuck on an unmigrated inference account go; a second change puts them back

## v2.504.2 - 2026-12-04

### Fixed

* agents: infra dreaming on again, so memory-core creates its managed job on the current inference account

## v2.504.1 - 2026-12-04

### Fixed

* agents: infra dreaming off for one rollout, so memory-core removes its managed job, which was stuck on an unmigrated inference account; a second change turns it back on

## v2.504.0 - 2026-12-04

### Changed

* agents: the infra read servers have view in agents-household at site 1, logs included, with no patch right there

## v2.503.1 - 2026-12-04

### Fixed

* OpenShell agents use one sandbox per agent instead of one per session, and the GitHub token jobs get a platform-critical PriorityClass, so finished subagents can no longer fill the nodes and starve token renewal.

## v2.503.0 - 2026-12-04

### Removed

* CI: the merge notice is gone (merge-notice.yaml, its tests and its docs). It was to post each merge of the agent App to the owner on Telegram, but the secrets of its environment were never set, so every merge of the App failed it and opened an issue. The owner did not want it

## v2.502.2 - 2026-12-04

### Fixed

* windows patching: the daily status keeps the titles of the unapproved installs it counts (the first 10, newest first), the textfile publishes them as tnwks_windows_patch_unapproved_install_info, and WindowsPatchUnapprovedInstall lists them next to the count

## v2.502.1 - 2026-12-04

### Fixed

* agents: the write guard of infra gives the right reason for the exact arguments of a rerun (rule 7): the guard reads only method, owner, repo and run_id, so no other argument reaches the server. The pinned GitHub MCP server decodes the arguments of a typed tool case sensitively, so the old reason (Go matches a key in any case) was wrong

## v2.502.0 - 2026-12-04

### Changed

* agents: the infra read servers have view in ai at both sites, logs included, with no patch right there

## v2.501.0 - 2026-12-04

### Added

* agents: infra may rerun a GitHub Actions run of a pull request (actions_run_trigger on github_write and github_ask). The write guard admits only the methods rerun_failed_jobs and rerun_workflow_run, with the arguments method, owner, repo and run_id exactly, on a run of a pull_request event off the default branch (rule 7). The server token asks for Actions write, the guard token for Actions read, and the ceiling of drift has Actions write: the owner grants it to the App before this merges

## v2.500.1 - 2026-12-04

### Fixed

* The household keys (agents-coordinator, agents-household-finance) list their recall models in the encrypted key file, so they match the lists pinned in ensure_keys.py and the household can recall on claude-haiku-bridge-main

## v2.500.0 - 2026-12-04

### Changed

* photo archive, M3: the archive bucket gets a default retention of 365 days in COMPLIANCE mode for each new object version, the upload and extend roles lose pilot/, the seed has no pilot export, and the audit turns on the alert on versions with no lock

## v2.499.0 - 2026-12-04

### Added

* agents: active memory recalls on each eligible turn (mode always) for main, finance and the household too; main and finance recall on Claude Haiku 5.5 on the model bridge of their trust domain (claude-haiku-bridge-main, claude-haiku-bridge-finance), and the household (one trust domain) on the bridge of the coordinator (claude-haiku-bridge-main), with Sonnet on the bridge and both on Bedrock (agents-household-haiku-bedrock and -sonnet-bedrock for the household) to switch to.

## v2.498.1 - 2026-12-04

### Fixed

* agents: on infra-grafana the gateway probe of infra expects the guard of the route, not the rule of the gateway, to refuse a call of the probe key off its counts. Since the counts came in, the gateway sends the calls of the probe key on there, and the guard refuses them; the probe failed on that row each day (AgentPlatformCronJobFailed, AgentPlatformCheckStale)

## v2.498.0 - 2026-12-03

### Added

* agents: the active memory of the infra agent recalls on each eligible turn (mode always) on Claude Haiku 5.5 on the model bridge (the Claude plan, claude-haiku-bridge-infra), with Sonnet 5.5 on the bridge and both on Bedrock (agents-infra-haiku-bedrock, agents-infra-sonnet-bedrock) as names to switch to; only the infra key lists them, and the plan usage metrics count Haiku and Sonnet.

## v2.497.0 - 2026-12-03

### Changed

* agents: the infra agent declares a 400k context window (was 200k) on both of its models, agents-infra and agents-infra-bedrock, so compaction starts near 340k tokens instead of 150k; maxTokens stays 32000.

## v2.496.0 - 2026-12-03

### Changed

* agents-infra and agents-main: the sandbox gateway moves to OpenShell 0.1.10 (chart and images from quay.io/ai-openshell), ahead of the other trust domains, for GitHub App tokens that the gateway mints.

## v2.495.0 - 2026-12-03

### Changed

* github: secret scanning and push protection on every public repository, and the pull request ruleset (with the release App as bypass) on tnwks-host-mcp and tnwks-vault-mcp.

## v2.494.0 - 2026-12-03

### Changed

* agents: Code Mode on infra and the household goes to the default limits for output (maxOutputBytes 64 KiB) and pending tool calls (maxPendingToolCalls 16); timeoutMs stays 30000.

## v2.493.0 - 2026-12-03

### Removed

* agents: the temporary SPK-13 rig leaves site 2 (namespace agents-spk13, its two Flux Kustomizations, the read and Flux rights of the infra agent there, and its test and admission entries); the folder kubernetes/apps/ai/agents/spk13 is no longer built.

## v2.492.0 - 2026-12-03

### Changed

* agents: Code Mode on for infra and the household (tools.codeMode with the QuickJS executor, timeoutMs 30000, memoryLimitBytes 64 MiB, maxOutputBytes 16 KiB, maxPendingToolCalls 8), after the SPK-13 rig on site 2 (ADR-049). The household coordinator bot gets both adults as approvers, so a card for an outward call reaches the chat. Rollback: tools.codeMode back to false.

## v2.491.0 - 2026-12-03

### Changed

* agents: the SPK-13 rig on site 2 runs its cmnode wave again (runner spk13-runner-cmnode-r2). The runner also copies each result line into the tg-stub log of its variant, so the results outlive the runner pod.

## v2.490.0 - 2026-12-03

### Added

* agents: the infra agent gets a second model, agents-infra-bedrock (Claude Opus on Bedrock through the Roles Anywhere credentials of LiteLLM), in its model picker and /model for one session at a time; each session still starts on agents-infra (the bridge), and only the infra key lists the new name.

## v2.489.0 - 2026-12-03

### Changed

* agents: the SPK-13 rig on site 2 runs its house wave again (runner spk13-runner-house-r3). The cmhouse gateways open the finance and health homes with a sidecar, as production does, and give the coordinator account approvers; the runner fixes the r2 scoring and adds the H2b case.

## v2.488.0 - 2026-12-03

### Changed

* agents: the SPK-13 rig on site 2 moves from its infra wave to its house wave again (gateways cmhouse and cmhouse-spawn, runner spk13-runner-house-r2), with the cell helper of #2877.

## v2.487.0 - 2026-12-03

### Changed

* agents: the SPK-13 rig on site 2 reruns its infra wave (spk13-runner-infra-r5) with a cell helper that calls MCP tools by their camelCase guest names, and its runner pods stay up 25 min after the run so their logs can be read.

## v2.486.0 - 2026-12-02

### Changed

* agents: the SPK-13 rig on site 2 moves to its optional cmnode wave (Code Mode with the node executor, gateway cmnode, runner spk13-runner-cmnode-r1).

## v2.485.0 - 2026-12-02

### Changed

* agents: the SPK-13 rig on site 2 moves to its house wave (gateways cmhouse and cmhouse-spawn, runner spk13-runner-house-r1).

## v2.484.4 - 2026-12-02

### Fixed

* agents: the infra variants of the SPK-13 rig send their approvals to the Telegram approver (mode targets), which host-approval accepts without paired web devices; the infra wave runs again as run 4.

## v2.484.3 - 2026-12-02

### Fixed

* agents: the infra variants of the SPK-13 rig get their Telegram token, their policy file and their guidance file, so the infra agent answers; the infra wave runs again as run 3.

## v2.484.2 - 2026-12-02

### Fixed

* agents: the gateways of the SPK-13 rig listen on the pod network (bind lan, token auth), so its runner reaches them; the infra wave runs again as run 2.

## v2.484.1 - 2026-12-02

### Fixed

* agents: the quota of the SPK-13 rig names services.loadbalancers (a resource of the API), so cluster-apps-wsl-02 applies again, and the run child of the rig opts out of Flux substitution, so the gateways keep the ${MCP_KEY_*} and Telegram references that they resolve from their env.

## v2.484.0 - 2026-12-02

### Added

* agents: a temporary rig for spike SPK-13 (Code Mode with the QuickJS executor) on site 2, in the namespace agents-spk13. It runs stand-ins with fake keys only (model, MCP servers, Telegram); the infra agent can read the namespace and operate its two Flux Kustomizations.

## v2.483.0 - 2026-12-02

### Added

* agents: infra gets edit_file, which changes part of a file on a branch: the exact old text and the new text of each change, against the blob it read. A third container of the github-mcp pod serves it with the token of the proxy, and the write guard (path /edit) scans the whole file that results.

## v2.482.0 - 2026-12-02

### Added

* agents: the agents run agent image 0.13.0 (OpenClaw 2026.12.1). The infra agent lists the paired devices of the owner (webApproverDeviceIds) and shows plugin cards in the session that asked too (approvals mode both), and its host prompt is in its read guidance, on each channel.

## v2.481.1 - 2026-12-02

### Fixed

* The model bridge 0.4.4: a rebuilt conversation names its earlier tool calls as the engine has the tools, so the model no longer calls a tool by a name the engine does not have. Before, a rebuild often ended as an orphan model call, and the next call was rebuilt again, four or five times in a row, each time with the whole context.

## v2.481.0 - 2026-12-02

### Added

* agents: the infra agent writes its vault (write_file, edit_file, create_directory through infra-vault), and the seed Job of the infra share is out of the list after its run

## v2.480.1 - 2026-12-02

### Fixed

* agents: the write guard judges only the newest run of each check (app and name) of a head before a merge, as branch protection does, so a stale failed run of an earlier event no longer refuses a green pull request

## v2.480.0 - 2026-12-02

### Added

* agents: the seed of the infra share runs once, from the infra notes on the state volume of the infra agent, with the decisions of the owner on its two findings

## v2.479.1 - 2026-12-02

### Fixed

* photo-archive: the seed Job copies a zip of more than 256 MiB without the multi-thread copy of rclone (`--multi-thread-streams 0`). That copy reads the new object back (a HEAD) after the upload, whatever `--s3-no-head` says, so the first try of each large zip failed on the 403 of the upload role although the zip was complete. The multipart upload of the S3 backend still checks the MD5 of each part and the ETag of the whole

## v2.479.0 - 2026-12-02

### Added

* agents: the seed Job of the infra share, the seed Job of finance in agents-infra, not listed until the owner puts the infra notes on the state volume of the agent

## v2.478.0 - 2026-12-02

### Added

* agents: the infra agent mounts its share read only at /vault, indexes its notes, and gets the six read tools of the vault through the route infra-vault

## v2.477.0 - 2026-12-02

### Added

* agents: the vault server of infra on its share, behind the route infra-vault of the MCP gateway with the key of the infra agent, and the nightly backup of the share to the repository of infra

## v2.476.0 - 2026-12-02

### Changed

* docs: the README is rewritten for the two WSL sites (homelab-wsl and homelab-wsl-02), with a banner and three hand-drawn Excalidraw views (GitOps flow, the two sites, the change paths) under docs/diagrams/, built with the coe-diagram kit in sketch style.

## v2.475.0 - 2026-12-02

### Changed

* agents: the agents run agent image 0.12.0. Its host-approval plugin logs the shape of a turn that the requester check stops (key names and booleans only), so a Control UI turn shows what OpenClaw passes it.

## v2.474.1 - 2026-12-02

### Fixed

* The model bridge 0.4.3: a call whose history the agent compacted in a tool round is rebuilt from the short history, so a compaction makes the context smaller. Before, the bridge went on with the engine of the long history, the compactions of the infra agent had no effect, and long runs stopped with a context overflow. A conversation that ends with a waiting tool call no longer makes one more model call with the whole history.

## v2.474.0 - 2026-12-02

### Added

* agents: a vault share for the infra trust domain, the NFS export /vault-infra on a claim of its own, and its two volumes and claims in agents-infra on the list of the NFS admission rule

## v2.473.0 - 2026-12-02

### Changed

* ci: the infra agent approves its own pull requests: on a PR whose author is its App, the App's owner/approved counts as the owner's, after the final push and when only the App and the owner pushed to the branch.

## v2.472.0 - 2026-12-02

### Added

* agents: the agents run agent image 0.11.0, and the owner can approve the ask tools of the infra agent from its Control UI (webApproverId).

## v2.471.1 - 2026-12-02

### Fixed

* The code host server of the infra agent reads the logs of Actions jobs. Its network policy allows DNS and 443 to the storage accounts of GitHub's Actions results, where the API redirects a read of a job's log; before, every read of a log failed at DNS.

## v2.471.0 - 2026-12-02

### Added

* agents: the approval plugin cuts a long text result of the listed read tools of infra and finance to 4,000 characters, and of each other tool of infra and of each household agent (coordinator, finance, health) to 40,000 (under the 50,000 at which the model engine saves a result to a file of its own): its start and its end, with one note that gives the original size and how to read the rest, before the next model call of the run and before the store (resultCaps of plugins.entries.host-approval; agent image 0.10.0 or later).

### Changed

* agents: every agent image pin (main, finance, household, infra and pilot, with their jobs) moves from agent image 0.9.0 to 0.10.0, whose approval plugin reads resultCaps; OpenClaw stays at 2026.11.13.

## v2.470.0 - 2026-12-02

### Added

* agents: the infra and household gateways prune old tool results after an idle hour (agents.defaults.contextPruning, mode cache-ttl, ttl 1h, the TTL of the prompt cache writes), the Agent Guidance plugin adds a short read guidance to each prompt of infra and of finance (narrow logs and lists, small pages, totals from the summary tools, and how to read a cut result), and web fetch of infra may read up to 36,000 characters of a page (tools.web.fetch.maxCharsCap).

## v2.469.0 - 2026-12-02

### Added

* agents: infra reads code through search_code of the GitHub server (read only, on infra-github-read, by exact name), and its cluster server reads the Cilium network policies (ciliumnetworkpolicies) at both sites in the namespaces where it has the role view, with no cluster-wide binding and no read of the cluster-wide Cilium policies.

## v2.468.1 - 2026-12-01

### Fixed

* windows patching: the cancel reads a window task with no trigger as no trigger, and every count of a list that can be null in the patch play, the role and the executor leaves the null out

## v2.468.0 - 2026-12-01

### Changed

* Step 13 of the move of the finance agent into the household. The finance bot and both jobs of finance in the household are on, and the old finance agent leaves the heartbeat check, which passes with an empty list until the household and infra have a heartbeat run.

## v2.467.0 - 2026-12-01

### Changed

* Step 9 of the move of the finance agent into the household. The finance entry of the household calls the finance routes (fin_firefly, and fin_vault again) with the key of the household finance agent, and its memory search covers the vault seed that the hand-over copies. The household pod mounts no NFS share.

## v2.466.0 - 2026-12-01

### Changed

* Step 3 of the move of the finance agent into the household. The old finance agent is at zero replicas, a fresh snapshot of its state runs once, and the coordinator of the household sends to the health agent only until step 9.

## v2.465.2 - 2026-12-01

### Fixed

* monitoring: a boot of a Windows patch window no longer pages the scrape alerts of its host. While WindowsPatchWindowRecent fires for a host (its window was open in the last 25 minutes), Alertmanager holds WindowsHostDown, SmartctlExporterDown and CoralDetectorDown of that host, as it already holds SecurityHostUnreachable, by instance and k8s_cluster. A host that stays away still pages 25 minutes after its last sample of an open window, and the patch alerts and WindowsHostRestarted are never held (docs/operations/windows-patching.md)

## v2.465.1 - 2026-12-01

### Fixed

* photo-archive: the seed Job takes the rate of a copied zip only when the zip is large enough to measure (300 s or more at the cap), and never more than the cap. A small first zip measured only the start of rclone, so its low rate refused the large zip after it each night

## v2.465.0 - 2026-12-01

### Added

* agents: the Flux server of infra at each site runs in write mode. The routes infra-flux and infra-flux-site2 add four writes by exact name (reconcile, suspend, resume and patch), and a patch guard at the MCP gateway admits the patch only as the restart of a Deployment, StatefulSet or DaemonSet. Each Flux server gets patch, and no other verb, on the Flux kinds and those workloads in the namespaces of its read rights only, and the approval plugin of infra asks the owner before each of the eight tools (docs/apps/agent-platform.md)

## v2.464.0 - 2026-12-01

### Added

* agents: the infra agent gets GitHub writes behind a write guard. The route infra-github-read holds the 17 reads with no guard. The routes infra-github and infra-github-ask hold 13 writes by exact name, and the MCP gateway sends each of their requests, whole and without the key, to the new write guard in agents-infra, which refuses a privacy term or a key form anywhere in the call, a write to a default branch, a merge with no green checks of the expected head, a link write, a reach to another person, and a name in another case. Writes in the 11 repositories of the ask list, which a CI test derives from the automerge rules, go only through infra-github-ask, where the approval plugin asks the owner on Telegram. The token of the code host server gets write on Contents, Pull requests and Issues; bin/privacy-terms writes the denylist Secret of the guard (docs/apps/write-guard.md)

## v2.463.0 - 2026-12-01

### Added

* agents: the gateway probe of infra counts, on infra-grafana, the Prometheus series (namespace, exported_namespace and pod_namespace, datasource prometheus-global) and the Loki lines of the last hour of each namespace that the Grafana server hides (agents-household, agents-finance, agents-main, ai), and passes only on an empty count or zero. A guard on the route lets the probe key send those exact counts and nothing else, so a broken matcher returns a number and never a row; the keys of the agent pass. The Grafana server sets GRAFANA_ORG_ID=1

## v2.462.0 - 2026-12-01

### Changed

* agents: the token job of infra takes the GitHub App of the infra agent (App ID 6002650) and its own key, asks for a token of each repository of the installation, and writes a second, read only token for the write guard of the route infra-github into the Secret github-guard-token. The token of the code host server stays read only, with Checks and Commit statuses read. The alerts InfraGithubTokenStale and InfraGithubAppDrift watch the job (docs/apps/github-token.md)

## v2.461.0 - 2026-12-01

### Added

* github: a ruleset main on nine public repositories with no checks of their own (hass-config, vyos-config, nixos-dotfiles, mac-dotfiles, dotfiles, angular-sandbox, bookbot, bootdev-astroids, flask-blog): each change of the default branch needs a pull request, and the owner, as admin, may push past it (docs/operations/github.md)

## v2.460.2 - 2026-12-01

### Fixed

* agents: the Grafana server of infra allows the Host grafana-mcp.agents-infra.svc.cluster.local, the host name of the gateway target without the port, as the MCP gateway sends it. A test holds the allowed Host to the target of the route infra-grafana

## v2.460.1 - 2026-12-01

### Fixed

* The count script of the finance move tries each read of the gateway and each memory search up to three times, 10 seconds apart, and a failed count names one fixed cause word. The move lab waits for the owner of the state to let go before an offline step, and shows the gateway log next to a failed count.

## v2.460.0 - 2026-12-01

### Added

* The infra agent gets a read-only Grafana server: mcp-grafana v2.4.0 in agents-infra, behind the MCP gateway on the route infra-grafana, with 26 reads. Its Loki and Prometheus matchers leave out agents-household, agents-finance, agents-main and ai, and the tools that go around them are off. It reads Grafana as a Viewer service account. The gateway probes list and refuse the new route.

## v2.459.0 - 2026-12-01

### Added

* The infra agent gets web_fetch through a fetch proxy of its own in agents-infra, a copy of the household proxy (a CONNECT to port 443 of a public address only, with the host log on the pod). Web search stays off until the search key of infra is in place.

## v2.458.0 - 2026-12-01

### Changed

* The dry run of the hand-over of the finance move runs once. The household restores the newest nightly snapshot of the finance agent into a scratch claim on worker 1, and a check Job prints its counts. Two later changes take it out.

## v2.457.0 - 2026-12-01

### Changed

* agents: the agents run agent image 0.9.0 (OpenClaw 2026.11.13).

## v2.456.0 - 2026-12-01

### Added

* github: the variable RELEASE_APP_CLIENT_ID on github-workflows, app-repo-template, tnwks-model-bridge, tnwks-workflow-agents, tnwks-host-mcp and tnwks-vault-mcp, so their release job pushes with the release GitHub App. tnwks-host-mcp and tnwks-vault-mcp are imported into the root (docs/operations/github.md)

## v2.455.0 - 2026-12-01

### Added

* The templates of the move of the finance agent into the household (the scan, the count script, the copy, the rename gateway, the snapshot of the scratch volume, the Restore by identity, the check and the hand-over), not listed, with their tests and a container lab of the move on a synthetic state.

## v2.454.0 - 2026-12-01

### Changed

* ci: Owner label and the merge notice take the App of the infra agent (tnwks-infra-agent[bot], MAIN_AGENT_APP in owner-label-check.py) as the App of the agent: its PRs follow the rules of that App, and each of its merges posts a notice to the owner (docs/operations/ci.md)

## v2.453.0 - 2026-12-01

### Added

* aws: activate the cost allocation tag tnwks:app in the management account, so the bills split out the photo archive

## v2.452.0 - 2026-12-01

### Changed

* The finance backup repository allows the household namespace for the dry run and the move of the finance agent only, until step 13 of the move.

## v2.451.1 - 2026-12-01

### Fixed

* agents: the household and infra agent pods reach fcm.googleapis.com, so the Control UI sends Web Push notifications to Chrome on Android

## v2.451.0 - 2026-12-01

### Added

* The gateway probes of finance, the household and main try each infra-* route of the MCP gateway with their own probe key and pass on a 401 only; a test holds the lists equal to the infra routes of the gateway config, and a static test holds that each infra route takes the keys of the infra domain only.

## v2.450.0 - 2026-12-01

### Changed

* The infra agent gets a system prompt in its Telegram direct chat that says what the host is (the Windows hosts and WSL distros of the host tools, never its sandbox or a cluster node) and that a host command goes through host__read-command, which asks the owner for a command off the read list.

## v2.449.0 - 2026-11-30

### Removed

* The Control UI of the main agent (its Ingress, Service, sign-in check and router record); the main agent runs no pod. The test of the sign-in check and its lab run on the proxy of the household.

## v2.448.0 - 2026-11-30

### Added

* agents: the restore test of the household state runs once, on its first snapshot

## v2.447.0 - 2026-11-30

### Added

* agents: the Control UI of the infra agent at infra-agents.internal.tnwks.us, for the owner only
* agents: the nightly backup of the household agent state

### Fixed

* The memory index step of the infra agent indexes the agent infra.

## v2.446.1 - 2026-11-30

### Fixed

* agents: the policy check tries a failed policy command once more, as its explain step does

## v2.446.0 - 2026-11-30

### Added

* agents: the infra agent runs at one replica, and its state volume has a nightly backup to the repository agents-infra

## v2.445.0 - 2026-11-30

### Added

* homelab-wsl-02 watches the patch windows of the site 1 host: it keeps that host's `tnwks_windows_patch_*` series and boot time, and loads the patch alerts and `WindowsHostRestarted`. homelab-wsl holds its own alerts about that host while it has the federated heartbeat of that watch from site 2, so one event gives one alert. A patch window of a host and the 25 minutes after it hold SecurityHostUnreachable of that host (WindowsPatchWindowRecent).

## v2.444.0 - 2026-11-30

### Changed

* agents: the main agent runs no pod, and its config has no infra tool; the infra agent has them

## v2.443.0 - 2026-11-30

### Added

* agents: the Control UI of the household agents, signed in through the group household

## v2.442.1 - 2026-11-30

### Fixed

* agents: the auth-keys step of the household tries recover, paste and order together

## v2.442.0 - 2026-11-30

### Added

* agents: the code host server of infra and the token job of its App in agents-infra, behind the MCP gateway on the route infra-github, the server and job of main with the names of infra and the same App key

## v2.441.0 - 2026-11-30

### Added

* agents: the household agent runs one pod, on the test bots

## v2.440.0 - 2026-11-30

### Added

* agents: the Secret of the infra agent holds the token of the infra Telegram bot (the owner made the bot)

## v2.439.0 - 2026-11-30

### Added

* agents: the platform Vector counts the error lines of the chat channel and the refuse line of the approval plugin of the infra agent, as it does for main

## v2.438.1 - 2026-11-30

### Fixed

* agents: the auth-keys step of the infra agent recovers the state lease after each failed order step and tries it again, three times at the most, as the household does

## v2.438.0 - 2026-11-30

### Added

* agents: the stub finance server of the household test entry, and the household finance key on the stub route only until the move

### Changed

* agents: the checks of the household run at 14:49, 15:04 and 15:19 UTC

## v2.437.0 - 2026-11-30

### Added

* agents: the restore test of the household state, a template for one run

## v2.436.0 - 2026-11-30

### Added

* agents: the browser form tools of the household agents ask an adult at each call

## v2.435.0 - 2026-11-30

### Changed

* agents: a failed add of automations-sync names a code of a fixed set (add-superseded, add-invalid, add-timeout, add-gateway, add-output, add-other) on the line of its job

### Fixed

* agents: the policy check tries a failed sandbox explain once more after 5 seconds, fails closed on a second failure with its exit code, and never tries again on an answer that fails the check

## v2.434.0 - 2026-11-30

### Added

* agents: the platform checks and the gateway probe of the household trust domain

## v2.433.1 - 2026-11-30

### Fixed

* agents: automations-sync tries an add again, up to five tries with a pause of 2 to 16 seconds, while the gateway is still publishing the model runtime of its agents after start

## v2.433.0 - 2026-11-30

### Added

* agents: the sandbox gateway and the fetch proxy of the household trust domain

## v2.432.1 - 2026-11-30

### Fixed

* agents: the daily gateway probe of the infra read routes runs at 11:41 UTC

## v2.432.0 - 2026-11-30

### Changed

* agents: the agents run agent image 0.8.0 (OpenClaw 2026.11.12). Its household mode adds an always-ask list; main, finance and pilot keep the host mode.

## v2.431.0 - 2026-11-30

### Added

* agents: the infra agent in agents-infra at zero replicas, with its state volume, its network policy, its Secret and config, and its keys at the model gateway and the MCP gateway

## v2.430.0 - 2026-11-30

### Added

* agents: the checks of agents-infra, with a gateway probe that lists the tools of each read route of infra with a key of its own (client infra-probe, list only), gets a 401 on the routes that are not its own, and tries each infra server straight; platform_checks.py takes READ_ROUTES and REFUSED_ROUTES for it

## v2.429.0 - 2026-11-30

### Added

* agents: the share of the vault of the coordinator in the household trust domain, two volumes and their claims on the export of the vault of main, on the list of the NFS admission rule

## v2.428.0 - 2026-11-30

### Added

* agents: the household agent at replicas 0, with the values check, the policy check, the auth-keys step for its three agents and the sync container
* agents: the household trust domain agents-household, with the config of its one gateway for the coordinator, finance and health (the tool lists, the sandbox policy, the policy file, the Home overrides and the jobs) and its two Secrets, and no pod yet

## v2.427.0 - 2026-11-30

### Added

* litellm: ensure-keys deletes the other keys of each agent alias of the household and infra trust domains before it makes the key of the file (LiteLLM takes one key for each alias), so a new value retires the old one; an agent entry with no value is refused and deletes nothing

## v2.426.0 - 2026-11-30

### Added

* agents: the host server of infra in agents-infra, behind the MCP gateway on the route infra-host, the host server of main with the names of infra and the same Secret values

## v2.425.0 - 2026-11-30

### Added

* agents: the infra trust domain agents-infra, with its sandbox gateway and the cluster, Flux and Terraform read servers of main on the infra-* routes of the MCP gateway, and the site 2 copies of the cluster and Flux servers

## v2.424.0 - 2026-11-30

### Added

* windows patching: the mode arm-check runs the plan and the checks of an arm on the host, with no approval, and stages nothing

## v2.423.0 - 2026-11-30

### Added

* agents: the alerts AgentSessionCheckFailed and AgentSessionCheckStale with their rule tests and runbook, and the household and infra namespaces in the isolation rows of the platform checks, where a gateway name that does not resolve passes until those domains are built

## v2.422.0 - 2026-11-30

### Added

* homelab-wsl-02: the photo archive is listed: the sessions of its three roles, the nightly seed (the pilot export only, under pilot/), the lock extension, the weekly audit, and the Pushgateway for their metrics (#2705)

## v2.421.0 - 2026-11-30

### Added

* agents: automations-sync takes an agentId for each job, and with a homes.json in the config it writes the Home overrides from git and runs the session check each hour (session-check result= lines); a config with neither runs as before

## v2.420.0 - 2026-11-30

### Added

* Backups: the ClusterRepositories agents-household and agents-infra (step 4 of docs/operations/backups.md, "The finance repository"), each with its own prefix, session and password, granted to kopiur-system and its own trust domain only. Kopia creates each repository at its first bootstrap.

## v2.419.1 - 2026-11-30

### Fixed

* The arm of a Windows patch window reads a pending restart from the registry keys of Component Based Servicing and Windows Update: a remote logon can not create the Windows Update system info object. The plan refuses an offered list with a pending restart

## v2.419.0 - 2026-11-30

### Added

* Backups: homelab-wsl lists the Kopia repositories of the household and infra agent domains (step 3 of docs/operations/backups.md, "The finance repository"): their certificates, passwords, sessions and refreshers. The ClusterRepositories follow in step 4.

## v2.418.0 - 2026-11-30

### Added

* photo-archive: the three Roles Anywhere certificates of its Jobs on homelab-wsl-02 (upload, extension, audit), as SOPS Secrets of the refresher; the app is not listed on a cluster yet (#2705)

## v2.417.0 - 2026-11-30

### Added

* Backups: the Kopia repositories of the household and infra agent domains, in git and not yet listed in the cluster (step 2 of docs/operations/backups.md, "The finance repository"). Each has its own prefix (kopiur-household/, kopiur-infra/), certificate, password, session, refresher and a grant for its own namespace only, with maintenance and refresh times off the other repositories.

## v2.416.0 - 2026-11-30

### Changed

* agents: the pilot agent is stopped (replicas 0) to free memory on the second worker for the household and infra agent domains. Its state volume, its snapshots, its Secrets, its test bot and its sandbox gateway stay; the heartbeat check no longer lists openclaw-agents-pilot. Set replicas back to 1 to start it again.

## v2.415.0 - 2026-11-30

### Added

* agents: the CI checks of the controls of the household and infra agents (their tool lists, servers, approvals, fetch proxy and read bindings, on fixtures until their configs are in git), and the policy check of an agent pod as a Kustomize Component that no pod takes yet

## v2.414.0 - 2026-11-30

### Added

* LiteLLM: the model names and keys of the household and infra agent domains. New entries claude-opus-bridge-health and claude-opus-bridge-infra (with the bridge keys BRIDGE_KEY_HEALTH and BRIDGE_KEY_INFRA), the embeddings entries of the coordinator, health and infra agents, and the names agents-coordinator (bridge key main), agents-health and agents-infra. One virtual key for each agent (agents-coordinator, agents-household-finance, agents-health, agents-infra), each limited to its own model name and embeddings name, with the model lists pinned in ensure_keys.py. The daily key check also sends each of these keys to each name that is not its own, and each call must be refused. Vector counts the plan tokens of the health and infra domains under their own domain label.

## v2.413.0 - 2026-11-30

### Added

* photo-archive: the Job that extends the Object Lock of each version twice a year (with the one-time cap test of phase 2), the weekly audit of the S3 Inventory and the done records, their alerts and the notice that an export can go from Drive, and a Loki rule on the trail for a change of the archive bucket settings, with the Loki ruler on homelab-wsl-02; the Jobs are not listed on a cluster yet (#2706)

## v2.412.0 - 2026-11-30

### Added

* MCP gateway: the clients and routes of the household and infra agent domains. The clients coordinator, household-finance and health (the three agents of the household pod, each with its own key), household-probe, infra and infra-host. The routes coordinator-vault, household-browser, and infra-cluster, infra-flux, infra-cluster-site2, infra-flux-site2, infra-terraform, infra-github and infra-host, each the route of main of the same server at the server in agents-infra. The finance agent of the household is on the routes finance and finance-vault with its own key. The old clients main and finance stay. The network policy lets in the household and infra agent pods and the household probe, and reaches their servers.

## v2.411.0 - 2026-11-30

### Added

* Backups and sign-in of the household agent domains: the roles and prefixes of the backup repositories of the household and infra trust domains (entries agents-household and agents-infra of rolesanywhere_backups_prefixed, prefixes kopiur-household/ and kopiur-infra/, each exclusive to its role in the bucket policy), step 1 of each repository, and the Cognito group household for the web app of the household agents, with the admin user in it. The certificates, passwords, sessions and repositories come in later steps, in the order of docs/operations/backups.md.

## v2.410.0 - 2026-11-30

### Changed

* agents: the agents run agent image 0.7.0 (OpenClaw 2026.11.12). Its approval plugin keeps the host mode on these pods; the new household mode stays off.

## v2.409.0 - 2026-11-30

### Changed

* Model bridge 0.4.1: it serves the trust domains health and infra, with their own bridge keys (BRIDGE_KEY_HEALTH and BRIDGE_KEY_INFRA in model-bridge-secret), and stops at its start when two trust domains share a key. The release also brings the dependency updates since 0.3.0. No model gateway entry uses the two new keys yet.

## v2.408.0 - 2026-11-30

### Added

* photo-archive: the namespace, the refresher of its three AWS sessions, and the nightly seed Job that copies each new Takeout zip file from Drive to the archive bucket by range reads of its index, with its metrics; not listed on a cluster yet (#2705)

## v2.407.0 - 2026-11-30

### Added

* homelab-wsl-02: the cluster settings of the photo archive, its two buckets and the Roles Anywhere profiles and roles of its three Jobs (#2705)

## v2.406.0 - 2026-11-30

### Changed

* The media apps run on site 2 only.

## v2.405.0 - 2026-11-30

### Added

* photo-archive: bin/photo-archive-restore (plan, request, status, download, import) restores one prefix of the archive with the restore role and drills it into a test user of Immich with a pinned immich-go, the task aws:photo-archive-restore-profile, and the runbook docs/operations/photo-archive.md with the privacy policy of the Google OAuth app (#2707)

## v2.404.0 - 2026-11-30

### Added

* The AWS parts of the photo archive (modules/aws/photo-archive): an archive bucket with Object Lock and versions on and no default retention yet, an inventory bucket with a weekly S3 Inventory of all versions and their lock fields, and four Roles Anywhere roles (upload, extend, audit, restore). The bucket policy denies the four roles each delete, legal hold and change of the bucket settings, and caps each retention at 400 days

## v2.403.0 - 2026-11-30

### Changed

* A dry run of a Windows patch window may have an empty list: the plan and the arm accept it for a dry run only, and the window opens and closes its marker, installs nothing, and clears its request and trigger

## v2.402.0 - 2026-11-30

### Changed

* frigate: limit the camera stream port to its clients

## v2.401.0 - 2026-11-30

### Added

* flux: error alerts on site 2.

## v2.400.0 - 2026-11-30

### Added

* frigate: a network policy for its pods

## v2.399.0 - 2026-11-30

### Added

* zwave-js-ui: the sign-in gate and a network policy

## v2.398.2 - 2026-11-30

### Fixed

* The plan search, the plan read and the restore of a Windows patch window wait for their task by its name: a variable that differed from the task name parameter only in case replaced it, and the wait failed

## v2.398.1 - 2026-11-30

### Fixed

* The window task of windows_patch has its Enabled setting in the place that Task Scheduler writes it back, so a check after an apply shows no change

## v2.398.0 - 2026-11-30

### Changed

* bin/site-failover removes each kopiur Restore that it makes once the Restore completes, and the manual restore steps of docs/operations/backups.md and the agent platform runbook remove the Restore once it is Completed
* A restore drill removes its Restore when it ends: the standby restore writes the result of each PVC (creation time, phase, Ready time) into the ConfigMap kopiur-system/standby-restore-results first, and the observability collector reads those rows, with the drill Restores that are still there, as the restore evidence. A timed-out drill is a failed drill

## v2.397.0 - 2026-11-30

### Changed

* The accounts that echo-server kept in the namespace default on site 1, for its move to selfhosted, go, and default is a namespace of the class again. A last day of an entry of LEAVING is at most 14 days ahead

## v2.396.0 - 2026-11-30

### Added

* windows: the window of Windows patching on the host (role windows_patch): the executor, its SYSTEM tasks with no request staged, and the hold of the drained tasks while a window is open

## v2.395.0 - 2026-11-30

### Changed

* echo-server moves from the namespace default to selfhosted on site 1. A child outside the class that leaves a namespace keeps its accounts there, and the namespace stays outside the class, for one pull request (LEAVING in classlist.py, docs/operations/flux-lockdown.md, "A child that leaves a namespace"). Each entry has a last day in LEAVING_UNTIL, after which a test fails until the entry goes

## v2.394.0 - 2026-11-30

### Added

* windows patching: the rule file of each host, the plan script that selects the exact list from what a host offers (with its tests), the playbook of the patch modes (check, arm, cancel, restore), the patch alerts of slice 2 (WindowsPatchWindowOpen, WindowsPatchWindowFailed, WindowsPatchWindowLong, WindowsPatchUnapprovedInstall, WindowsRebootPendingOutsideWindow), WindowsHostRestarted skips a boot in an open window, and Alertmanager holds LanServiceUnreachable and PeerSiteUnreachable of a site while its window is open. The patch workflow lands separately.

## v2.393.2 - 2026-11-30

### Fixed

* ansible-hosts: applies and checks queue in separate concurrency groups per site, so a pull request check can no longer cancel a pending apply of main

## v2.393.1 - 2026-11-29

### Fixed

* Windows hosts: the owner's account may change and delete all of the host folder of the backups (tnwks_win_dir_acl, new option editor), so "Sync with Google Drive" in Google Drive for desktop can sync it both ways. The rights of the account of the distro are as before.

## v2.393.0 - 2026-11-29

### Added

* Windows hosts: the local start time of a patch window (windows_patch_start_local) in the encrypted host variables of each host.

## v2.392.0 - 2026-11-29

### Added

* github: the environments patch-site1 and patch-site2 of tnwks-ops, the approval of each Windows patch window: the owner as the one reviewer, no admin bypass, protected branches only.

## v2.391.0 - 2026-11-29

### Changed

* Windows hosts: the windows_updates brake on Windows Update is on for site 1 too, so both hosts have the same policy.

## v2.390.1 - 2026-11-29

### Fixed

* security: the Wazuh agent roles hold a play to one host only in the enrollment playbook (wazuh_agent_single_host_guard), so the standing host plays run them, and the roles after them, on each host of a group; a removal (wazuh_agent_state=absent) skips the check of the package record, and then fails when the Windows service or the WSL package stays; and prepare-enrollment.py publishes the agent group files only from a clean checkout at origin/main, fetched first.

## v2.390.0 - 2026-11-29

### Added

* Backups: an alert, DesktopBackupStale, when no run of a desktop backup timer (the switch config, the copy of the gdrive-sync export) succeeded for 36 hours. Each timer writes .last-success after a good run, and the SYSTEM task tnwks-backup-status of role windows_backups writes when each folder last succeeded to the textfile collector of windows_exporter.

## v2.389.0 - 2026-11-29

### Changed

* kustomize-controller of homelab-wsl runs with --default-service-account=default, as on homelab-wsl-02: a Flux Kustomization that names no account applies nothing (step 2e of docs/operations/flux-lockdown.md, "The flag")

## v2.388.1 - 2026-11-29

### Fixed

* security: the Wazuh findings monitors search the last 24 hours by @timestamp, the time the engine received the event of a finding, so they take a finding that the indexer writes late; they group by rule ID and agent name, and the WazuhFinding alert carries both in the label rule_agent (the agent name is the system of the registry, its wazuh_agent). The indexer sets plugins.alerting.max_actionable_alert_count to -1 (a node setting), so a run with more than 50 alerts still sends each one on its own. The settings role reads wazuh.agent.name on the findings streams, so step 1 and step 2 of the settings each run once under a new Job name.

## v2.388.0 - 2026-11-29

### Added

* The admission policy flux-child-scope has the rule ingress-snippet: children outside the "ask first" class may not set a snippet annotation of ingress-nginx (nginx.ingress.kubernetes.io/<name>-snippet) on an Ingress

## v2.387.3 - 2026-11-29

### Fixed

* Backups: the switch config and the copy of the gdrive-sync export write to a host folder, C:\ProgramData\tnwks-backups (new role windows_backups), that the account of the site 1 distro can write and the owner's account can read, so Google Drive for desktop backs it up; no timer mounts the Drive any more. tnwks_win_dir_acl takes named readers (reader).

## v2.387.2 - 2026-11-29

### Security

* ingress-nginx: both controllers refuse snippet annotations and each annotation above the risk level High (allow-snippet-annotations "false", annotations-risk-level "High", the defaults of v1.15.1, spelled out); a test holds that no manifest has a snippet annotation.

## v2.387.1 - 2026-11-29

### Fixed

* security: the GeoIP sync of the Wazuh manager is off (analysisd.geo_sync_interval=0 in a mounted internal options file), so the manager makes no call to the vendor's cloud. The engine keeps the GeoIP databases of the package, and vulnerability detection still reads its feed from the indexer.

## v2.387.0 - 2026-11-29

### Added

* Security platform: the runbook has a section for WazuhFinding and the four alerts of the Wazuh indexer settings (active-response channel, its count, indices off their retention policy, their count), and each of the five alerts links to its section (runbook_url); the findings monitors send the link, so the settings Job runs again under its new name.

## v2.386.0 - 2026-11-29

### Changed

* ingress: the Ingresses with a snippet annotation get standard annotations instead, before snippets go off on the controllers. grafana-embed and the Firefly API set the sign-in headers (and, on grafana-embed, Authorization) from the answer of the controller's own health location, so the client's copy never passes, and grafana-embed refuses /login through a deny-all Ingress. mealie-embed refuses its logins the same way, and a small nginx pod answers /kiosk-login. The logout button of the Wazuh dashboard goes through an Ingress of its own to a small nginx pod that sends it to the JWT logout and expires the manager cookies. The old Ombi name is a permanent redirect of its own Ingress, to the home page of the new name.

## v2.385.1 - 2026-11-29

### Fixed

* Security registry: the Wazuh catalogue and the generated Wazuh map name v5.0.0-rc2, the release that runs, whose SCA policies have the same check IDs; the CIS tags keep their source, v4.14.10, as tags_release, because the 5.0 policies carry no cis_csc_v8 tag.

## v2.385.0 - 2026-11-29

### Added

* security: the Cloudflare account lists the source prowler in the registry, so the late-result rule covers its Prowler runs (late after 36 hours) and the board shows the source.

## v2.384.0 - 2026-11-29

### Added

* Windows hosts: a windows_updates role puts the brake on Windows Update (no automatic install or restart, no drivers, the feature release pinned, no Store app updates, an explicit Defender definition interval, no deadline or maintenance window value), on for site 2 first; a WindowsHostRestarted alert fires for every restart of a Windows host.

## v2.383.1 - 2026-11-29

### Fixed

* 03-sops-keys.yml creates the decryption Secrets of Flux that each WSL site names (sops-age-class and sops-age-apps) from the key files of the site, checked against the public keys of git, and makes no key; the bootstrap and recovery docs name those key files

## v2.383.0 - 2026-11-29

### Removed

* The old Flux key of each WSL site (the key of the Secret sops-age) leaves every rule of .sops.yaml, and a Flux Kustomization outside the "ask first" class may decrypt with sops-age-apps only; the encrypted files follow with sops updatekeys (docs/operations/flux-lockdown.md, "The old key (step 3)")

## v2.382.0 - 2026-11-29

### Changed

* monitoring: the memory limit of kube-state-metrics is 256M, up from 153M (a Cilium agent roll took it over the old limit when its watches started again), and the limit of the audit reader is 256 MiB on each cluster that lists it, up from 192 MiB (on homelab-wsl it used 177.9 MiB while it sent the backlog of a planned stop of 1 hour 50 minutes).

## v2.381.0 - 2026-11-29

### Changed

* things-api: the two Ingresses of the old API path are removed, so the old API path reaches the sites nginx through the catch-all of the sites Ingress and gets the 308 to /things/api with the same rest of the path and the same query. The Stripe webhook on the old path keeps going to things-api through a small Ingress of its own, things-api-old-webhook, until the webhook URL in the Stripe dashboard names the new path.

## v2.380.0 - 2026-11-29

### Changed

* sites: the sites nginx answers the old path of the things pages with a 308 to the same rest of the path and the same query under /things/. The redirect is one file in the things-api folder, which the sites nginx includes. The old API paths keep their Ingresses to things-api until the next change.

## v2.379.0 - 2026-11-29

### Changed

* things-api: its database is named things_api. The things-api-db Kustomization sets CNPG_DATABASE to things_api, the database was renamed in place with ALTER DATABASE (same data, owner and backups), and the app connects with POSTGRES_DB things_api. The app was stopped for the rename and runs again with one replica.

## v2.378.0 - 2026-11-29

### Changed

* Security platform: the canary test ends; each switch of the canary is off, and the test Role of Trivy Operator is gone.

## v2.377.0 - 2026-11-29

### Changed

* homelab-wsl: the parent of the apps and each Flux child of the "ask first" class decrypt with the class key (sops-age-class), and each child outside the class with the apps key (sops-age-apps), as on homelab-wsl-02; the root stays on sops-age until step 2d-root (docs/operations/flux-lockdown.md, "The decryption Secrets")

## v2.376.0 - 2026-11-29

### Changed

* The planned stop of the audit sink of homelab-wsl ends: the sink gets its address again (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.375.0 - 2026-11-29

### Changed

* Prowler: the stop test ends; the run of the AWS management account runs again each day.

## v2.374.0 - 2026-11-29

### Changed

* homelab-wsl: each of the 30 Flux Kustomizations outside the "ask first" class applies as its own account flux-child-<name>, and each of their 25 HelmReleases as flux-release-<name>, as on homelab-wsl-02 (docs/operations/flux-lockdown.md, "The own accounts")

## v2.373.0 - 2026-11-29

### Changed

* homelab-wsl: the root Flux Kustomization and each Flux Kustomization of the "ask first" class name the account kustomize-controller, the user they apply as today, so their rights do not change, as on homelab-wsl-02 (docs/operations/flux-lockdown.md, "The class account")

## v2.372.0 - 2026-11-29

### Changed

* Security platform: the canary test of the host check ends; the switch is off on both Windows hosts.

### Removed

* cilium: the image pre-pull DaemonSet cilium-prepull and its Flux Kustomization go from both WSL clusters, now that both run Cilium 1.20.5. The Flux admission class lists and the Renovate rule for its files go with it.

## v2.371.0 - 2026-11-29

### Changed

* The planned stop of the audit sink of homelab-wsl starts: the sink gets an address that no host answers, and the Job vector-planned-stop-load writes marked requests for 3 hours. Its end is the revert of this change (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.370.0 - 2026-11-29

### Changed

* cilium: homelab-wsl upgrades Cilium from 1.19.4 to 1.20.5 (the chart pins each image by digest), after homelab-wsl-02, so both WSL sites run 1.20.5; homelab-ms-01's settings move with them. docs/wsl/lan-exposure.md names the fix cilium/cilium#49645 in 1.20.5 and the new Lease name of the L2 announcer (cilium/cilium#48138).

## v2.369.0 - 2026-11-29

### Added

* homelab-wsl gets an account for each Flux child outside the class, bound to the role flux-child in the namespaces where the child applies objects, as homelab-wsl-02 has; no child names one yet (docs/operations/flux-lockdown.md, "The accounts")

## v2.368.0 - 2026-11-29

### Changed

* cilium: homelab-wsl-02 upgrades Cilium from 1.19.4 to 1.20.5 (the chart pins each image by digest), the first of the two WSL sites; 1.20.5 carries the L2 announcer fixes cilium/cilium#49645 and cilium/cilium#47579. The Cilium HelmRelease gives an upgrade 15 minutes before Flux rolls it back, and Renovate tracks CILIUM_VERSION again (# renovate comment, one PR per minor).

## v2.367.0 - 2026-11-29

### Changed

* cilium: homelab-wsl upgrades Cilium from 1.19.4 to 1.19.11, the latest patch of 1.19, after homelab-wsl-02 and before the upgrade to 1.20.5; the chart pins each image by digest, and Envoy goes from 1.36.6 to 1.38.9.

## v2.366.0 - 2026-11-29

### Changed

* The planned stop of the second router log sink of homelab-wsl ends: the sink gets its address again (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.365.0 - 2026-11-29

### Changed

* things-api: the app now builds its links on the new path /things (the Stripe success and cancel pages and the order link in mails), and sends mail as "Things <things@...>". One rolling update. Links of earlier mails use the old path, which still serves until the redirect step ends.

## v2.364.0 - 2026-11-29

### Changed

* The planned stop of the second sink of the router log of homelab-wsl starts, for 30 minutes: the sink gets an address that no host answers and drops when its buffer is full, while the router log goes on to the Loki of homelab-wsl. Its end is the revert of this change (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.363.0 - 2026-11-29

### Changed

* cilium: homelab-wsl-02 upgrades Cilium from 1.19.4 to 1.19.11, the latest patch of 1.19, before the upgrade to 1.20.5 (the Upgrade Guide: always update to the latest patch release of the current version first); the chart pins each image by digest, and Envoy goes from 1.36.6 to 1.38.9. The Cilium HelmRelease gives an upgrade 15 minutes, and a failed upgrade rolls back to the last good release once and then stays failed until a person resets it (upgrade.remediation retries 0, remediateLastFailure).

## v2.362.0 - 2026-11-29

### Added

* cilium: both WSL clusters run cilium-prepull (Flux Kustomization, wait), a DaemonSet that pulls the agent and Envoy images of Cilium 1.19.11 and 1.20.5 onto every node before those upgrades and keeps them there; it only sleeps, as nobody (UID 65534) with no capability, and goes again once both sites run 1.20.5. The Flux admission class lists name the new Kustomization.

## v2.361.0 - 2026-11-29

### Added

* Security platform: the canary of the host check, one test finding of high severity for the alert path on each Windows host, on for one test.

## v2.360.0 - 2026-11-29

### Added

* Security platform: the canary, one test finding of high severity for the alert path of Prowler, the API checks and Trivy Operator, on for one test.

## v2.359.0 - 2026-11-29

### Added

* things-api: the storefront API also answers on its new path, /things/api, through two new Ingresses, things-api and things-api-admin (the admin one behind the same sign-in). The Ingresses of the old path stay, as they are, until the redirect step.

## v2.358.0 - 2026-11-29

### Changed

* The planned stop of the audit sink of homelab-wsl-02 ends: the sink gets its address again (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.357.0 - 2026-11-29

### Changed

* things-api: the Deployment and the Service of the old name are gone, and the Secret of the app is now things-api-secret. The Deployment things-api rolls once for the new Secret name. The Ingresses keep their names and send to things-api, as before.

## v2.356.0 - 2026-11-28

### Added

* monitoring: each WSL site probes the LAN bridge of the other one through the blackbox exporter (job lan-bridge-probe: the internal ingress and the peer Prometheus of each site, and MQTT, LiteLLM and RTSP of homelab-wsl), with an answer of each service, not a TCP connect; LanServiceUnreachable (critical, 5 minutes) pages when an address stops answering while the Windows host of its site answers, Alertmanager holds it behind WindowsHostDown and SecurityHostUnreachable and holds PeerSiteUnreachable behind its probe of port 9090, homelab-wsl-02 runs the blackbox exporter (no ingress, no WAN ping), and docs/wsl/lan-exposure.md has the runbook.

## v2.355.1 - 2026-11-28

### Fixed

* trail-copy: an S3 request of the trail copy is tried again on a reset connection, a timeout, a temporary DNS failure, or an answer of 429 or 5xx, with up to 4 tries and the full jitter of the AWS SDKs. A run whose S3 request still fails ends with its counts and the kind of the fault on its last line, and the next run takes the same files. Each .bad file is in the log at the moment it is set aside, and a run that sets one aside fails its Job at once (podFailurePolicy), so KubeJobFailed fires one time for it

## v2.355.0 - 2026-11-28

### Changed

* things-api: the two Ingresses of the storefront API send to the Service things-api. Their names, paths and annotations stay. The Deployment and Service of the old name get no traffic now, and the next step removes them.

## v2.354.0 - 2026-11-28

### Added

* things-api: a Deployment and a Service named things-api, with the label things-api, run next to the ones of the old name. They run the same release with the same settings. No traffic goes to them yet: the Ingresses still send to the old Service.

## v2.353.0 - 2026-11-28

### Changed

* The planned stop of the audit sink of homelab-wsl-02 starts: the sink gets an address that refuses each connection, and the Job vector-planned-stop-load writes marked requests for 3 hours. Its end is the revert of this change (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.352.0 - 2026-11-28

### Changed

* Prowler: the stop test of the source prowler; the run of the AWS management account is suspended until the test ends.

## v2.351.0 - 2026-11-28

### Added

* Each security sink of the Vector aggregator reads its own Loki address (SECURITY_LOKI_AUDIT_ENDPOINT, SECURITY_LOKI_ROUTEROS_ENDPOINT), so a planned stop of one sink on one cluster is one line of cluster-settings. The load of a planned stop of the audit sink (planned-stop/, ks-planned-stop.yaml) is a Job that a cluster lists for the time of its stop only (kubernetes/apps/monitoring/vector/README.md, "A planned stop of a security sink")

## v2.350.0 - 2026-11-28

### Changed

* things-api: the storefront backend runs release 0.2.0 from its new image path, ghcr.io/it3e/tnwks-things-api, pinned by digest. The release has the new names in the code, and its mail subjects and sign-off say "Things". The Deployment sets each setting itself, so the new defaults change nothing here.

## v2.349.0 - 2026-11-28

### Changed

* homelab-wsl has an address for each security sink of the Vector aggregator in cluster-settings (SECURITY_LOKI_AUDIT_ENDPOINT, SECURITY_LOKI_ROUTEROS_ENDPOINT), the same TLS path as SECURITY_LOKI_ENDPOINT. Nothing reads them yet

## v2.348.0 - 2026-11-28

### Added

* monitoring: the alert WazuhIndexerVolumeNearFull warns when the indices of the Wazuh indexer on homelab-wsl-02 take more than 80% of the request of its claim for an hour. It reads the index stats that the security converter serves against the claim in kube-state-metrics, because the class local-path enforces no size and gives the volume no series of its use. WazuhIndexStatsFailing warns when the converter can not read those index stats for an hour while its read of the results passes, so the first alert does not go blind. A promtool fixture for each case, and a section in the security platform runbook for each alert.

## v2.347.1 - 2026-11-28

### Fixed

* agents: a failed pass of automations-sync comes again after 60 s, then twice as long each time up to an hour, so the pass at a pod start that the OpenClaw 2026.11.10 gateway refuses before its startup inspection no longer leaves the jobs unsynced and AgentAutomationsSyncFailed firing for an hour.

## v2.347.0 - 2026-11-28

### Changed

* The Flux admission policy refuses a HelmRelease outside the "ask first" class that names no account when the account of a child applies it (homelab-wsl-02 now; homelab-wsl with its step 2c), so it can not run as helm-controller (docs/operations/flux-lockdown.md, "The policy")

## v2.346.0 - 2026-11-28

### Added

* Prowler: the daily run of the Cloudflare account, with the owner's read-only token in a SOPS Secret and its review date in a Lease.

### Fixed

* Firefly: new personal access tokens for the finance agent proxy and finance-sync after the 6.7.12 update, and the proxy notes name the framework of 6.7.12.

## v2.345.0 - 2026-11-28

### Changed

* homelab-wsl-02: kustomize-controller runs with --default-service-account=default, so a Flux Kustomization that names no account applies nothing; each Kustomization of the site names one (docs/operations/flux-lockdown.md, "The flag")

## v2.344.0 - 2026-11-28

### Changed

* renovate: track the version- tags of Firefly III (7 days after release, every update reviewed and approved by the owner) and the console-v tags of peloton-to-garmin (3 days after release)

## v2.343.0 - 2026-11-28

### Changed

* firefly: run Firefly III 6.7.12, pinned by tag and digest; it migrates the database on start and replaces the OAuth tables, so each API client needs a new personal access token

### Fixed

* observability: the records homelab:ai_plan_* take a reading only from the series that holds the newest one. A Vector pod that got a new IP kept its old series under the same pod name, so the old use of a window (99% of the week) outlived its reset and ModelPlanNearLimit kept firing.

### Security

* healthchecks and GitHub Terraform: each provider reads its credential through an ephemeral resource, so a run never writes it to state.

## v2.342.1 - 2026-11-28

### Security

* Cloudflare Terraform: the provider reads its credentials from their own SOPS file through an ephemeral resource, so a run never writes them to state.

## v2.342.0 - 2026-11-28

### Changed

* agents: the agents run agent image 0.5.4 (OpenClaw 2026.11.10). The heartbeat moves to a job that doctor makes, doctor runs before the plugin install, a lock step recovers the state lock of a pod that did not stop cleanly, and the root of each agent-state volume gets the sticky bit.

## v2.341.0 - 2026-11-28

### Changed

* peloton-to-garmin: both instances run console-v6.1.0, pinned by tag and digest, with the data directory on the PVC, the Service on the metrics port and the removed upload strategy setting gone

## v2.340.1 - 2026-11-28

### Fixed

* Ansible Hosts: on a miss of the controller cache key, restore the newest older cache, drop its unpacked files that carry no version, and key the cache on both rehearsal roles that fill it too.
* frigate: run Frigate 0.18.3, pinned by tag and digest; the config and the zmq detector protocol of the Windows Coral server are unchanged

## v2.340.0 - 2026-11-28

### Added

* security: the first list of accepted findings, encrypted, with an end date for each line; Flux makes the Secret security-accepted-findings on homelab-wsl-02

## v2.339.0 - 2026-11-27

### Added

* security: the alert SecurityWazuhReadFailing fires when the converter can not read the Wazuh indexer for 15 minutes, and Alertmanager holds SecurityResultLate of the source wazuh while it fires; SecurityWazuhValuesUnknown fires when the Wazuh state has an SCA result or a severity that is not of the pinned release; the converter counts a severity that is not of the release as high, with its own series; SecurityHostUnreachable keeps firing for 20 minutes after the host comes back

## v2.338.0 - 2026-11-27

### Changed

* homelab-wsl-02: each Flux Kustomization of the "ask first" class decrypts with the class key (Secret sops-age-class), and each one outside the class with the apps key (Secret sops-age-apps); the root moves to the class key in a later step, and sops-age stays on the site (docs/operations/flux-lockdown.md, "The decryption Secrets")

## v2.337.0 - 2026-11-27

### Changed

* security: the two Windows hosts and the two WSL distros list the source wazuh in the registry, so SecurityResultLate watches the time of the last result of each Wazuh agent (late after 30 minutes), with behind_site on the systems of site 1

## v2.336.1 - 2026-11-27

### Fixed

* WorkerContainerMemoryNearLimit on homelab-wsl warns past 98% for 15m and is critical past 99% for 2m (was 90%/5m and 95%/2m): a worker's working set counts file cache that grows into the limit, so the old thresholds fired with half the memory reclaimable.

## v2.336.0 - 2026-11-27

### Changed

* homelab-wsl-02: each Flux Kustomization outside the "ask first" class runs as its own account flux-child-<name>, and each of their HelmReleases as flux-release-<name>, with the role flux-child in their own namespaces (docs/operations/flux-lockdown.md, "The own accounts")

## v2.335.0 - 2026-11-27

### Changed

* homelab-wsl: each worker node container gets 15 GiB instead of 13 GiB (memory_nodes, set live by task talos:memory:wsl), and the site-1 capacity alerts follow it; both workers had sat past 90% of 13 GiB since 2026-11-22.

## v2.334.0 - 2026-11-27

### Added

* The main agent reads site 2: copies of its cluster and Flux servers run at site 2 as their own accounts there (the role view in each namespace of site 2 but ai and security), behind the central MCP gateway on the routes main-cluster-site2 and main-flux-site2, through global Services that have no endpoint at site 1; no key of site 2 is at site 1 (docs/apps/mcp-gateway.md, "Site 2")

## v2.333.0 - 2026-11-27

### Changed

* homelab-wsl-02: the root Flux Kustomization and each Flux Kustomization of the "ask first" class name the account kustomize-controller, the user they apply as today, so their rights do not change (docs/operations/flux-lockdown.md, "The class account")

## v2.332.0 - 2026-11-27

### Added

* homelab-wsl-02 gets an account for each Flux child outside the class (flux-child-<name> in flux-system for a Kustomization, flux-release-<name> in its namespace for a HelmRelease), bound to the new role flux-child in the namespaces where the child applies objects; no child names one yet (docs/operations/flux-lockdown.md, "The accounts")

## v2.331.0 - 2026-11-27

### Changed

* security: the vulnerabilities line of the Wazuh source always has the severity high and counts the vulnerabilities at high or critical, 0 when an agent has none of those, so SecurityFindingNew reads it at each value; medium and low stay in homelab_security_wazuh_vulnerabilities

## v2.330.0 - 2026-11-27

### Added

* security: the converter reads the Wazuh indexer as its read-only user (the result of each SCA check, the vulnerabilities and the time of the last report of each agent, and the size of each index) and serves them as the source wazuh, by the agent name that systems.yaml maps to each system; it also serves the count file of indices off their retention policy, with two alerts on it

## v2.329.0 - 2026-11-27

### Changed

* flux: rename the Flux Kustomization of things-api to the name of its folder; its objects stay, with a new owner label

## v2.328.0 - 2026-11-27

### Added

* monitoring: a network policy for Grafana, on both sites; it admits the known clients of the Grafana pod on its port

## v2.327.0 - 2026-11-27

### Added

* The Flux class key and apps key of each WSL site are recipients in .sops.yaml next to the old ones: the files of the "ask first" class under kubernetes/ get the class keys, the files of the apps outside the class the apps keys and no class key (docs/operations/flux-lockdown.md); the admission break-glass now covers the binding flux-child-pods and names the kube context on each command

## v2.326.0 - 2026-11-27

### Added

* The admission policy flux-child-scope also matches the accounts of the Flux children outside the class (flux-child-<name> in flux-system and flux-release-<name> in the namespace of a HelmRelease): each child may name only its own account, the account of a HelmRelease writes the storage of its own release, and the new policy flux-child-pods keeps each pod off these accounts (docs/operations/flux-admission.md)

## v2.325.2 - 2026-11-27

### Fixed

* The checks of the agent platform try the gateway port of the main agent from each trust domain and from each sandbox, and a straight row of a sandbox, and the row through the supervisor in the probe of the finance app, now pass on one value only.

## v2.325.1 - 2026-11-27

### Fixed

* dns: a DNS record for the Control UI of the main agent, on the shared VIP of site 1; a test holds each internal Ingress host of site 1 to a site record of the router

## v2.325.0 - 2026-11-26

### Changed

* Manage the Wazuh agent of the site 1 WSL distro through the Ansible Hosts workflow.

## v2.324.0 - 2026-11-26

### Changed

* bin/flux-admission-check also sends a Kustomization outside the class with the decryption Secret sops-age-class, names the rules that each test object must fail, prints the rules that it failed, and exits 1 when an object fails another rule; the count of the read rises by at least 11 (docs/operations/flux-admission.md)

## v2.323.0 - 2026-11-26

### Changed

* bin/flux-admission-check also sends a Secret of type helm.sh/release.v1, a Secret of type kubernetes.io/service-account-token and a HelmRelease with a release name, so the live check covers the rules secret-types and helmrelease-spec; the count of the read rises by at least 10 (docs/operations/flux-admission.md)

## v2.322.1 - 2026-11-26

### Fixed

* Run the main agent on agent image 0.5.2, where the browser form tools run only in the direct chat of the approver.

## v2.322.0 - 2026-11-26

### Changed

* The admission policy flux-child-scope also covers the release fields of a HelmRelease: the rule helmrelease-spec refuses spec.releaseName, spec.targetNamespace and spec.storageNamespace on a HelmRelease outside the class (docs/operations/flux-admission.md)

## v2.321.0 - 2026-11-26

### Added

* agents-main: a sign-in check in front of the Control UI of main, the one pod that reaches its gateway port; it asks the sign-in server for each request and sets the user of the request from its answer only; the internal ingress controller takes no Service of type ExternalName as a backend

## v2.320.0 - 2026-11-26

### Changed

* The admission policy flux-child-scope also covers the Secrets that Helm and service accounts use: a child outside the class may not apply a Secret of type helm.sh/release.v1 or kubernetes.io/service-account-token (the rule secret-types); the storage that helm-controller writes for a release stays its own work (docs/operations/flux-admission.md)

## v2.319.3 - 2026-11-26

### Fixed

* Pin the operator of the main Control UI to one user named in the Secret of the pod, and write out the four default scopes of a new browser device.

## v2.319.2 - 2026-11-26

### Fixed

* security: the start hook of the Wazuh indexer waits for a yellow cluster, then retries each request and each run of securityadmin.sh after no answer, a server error or a failed run, until one deadline of 300 seconds for both of its steps; a conflict or a channel ID in use by another object still stops it. Each wait, retry and failure writes one line with the UTC time and the HTTP status or exit code to the log of the container. A transient error at start no longer fails the hook, so the kubelet no longer restarts the container for it

## v2.319.1 - 2026-11-26

### Fixed

* radarr, sonarr: drop unused ingress annotations, left from a theme that was removed in 2023; nothing else of either app changes

## v2.319.0 - 2026-11-26

### Added

* Flux lockdown, step 0: the admission policy flux-child-scope refuses a Kustomization outside the class that decrypts with the Secret of the class key (sops-age-class); a throwaway API server runs the kustomize-controller of git to show which account applies, that the controller reads the decryption Secret as itself, and that a missing account fails and prunes nothing, with and without --default-service-account; CI tests check that each encrypted file holds the public key of the Secret that decrypts it, and gate the class account and the flag of the later steps (docs/operations/flux-lockdown.md)

## v2.318.0 - 2026-11-26

### Changed

* agents: the code host server of main reads the installation token of the App of main, which the token job writes each 30 minutes, and waits for that job; the stopgap token of the owner is gone from the repository. The proxy of the server reads the token from the mounted Secret at each request, so a new token needs no restart, and with no token or the placeholder it answers 503 and sends nothing on

## v2.317.0 - 2026-11-26

### Changed

* security: the memory limit and request of the Wazuh indexer go from 4 GiB to 5 GiB, by the owner's decision of 2026-11-26, for room with the agents reporting; the heap stays at 1536 MiB. The merge replaces the indexer pod once.

## v2.316.2 - 2026-11-26

### Fixed

* homelab-wsl: NodeContainerRssMissing now fires for each node that NodeContainerRssNearLimit can not read, by node name, so a series of a name that kube-state-metrics no longer has can not hide a node; the chart fetch test fails on an error answer of the registry also off CI, and skips off CI only on a network error

## v2.316.1 - 2026-11-26

### Fixed

* agents: the straight tries of the isolation check to the gateways of the other trust domains, and of the gateway probe of finance to its MCP server, pass only on a time out, as the tries to the read servers and the vault servers do; a refusal, an answer or a name that does not resolve fails

## v2.316.0 - 2026-11-26

### Added

* homelab-wsl: NodeContainerRssNearLimit warns when the resident memory of a node container, a floor of what the kernel can not take back, stays past 85% of its limit for 15 minutes (13 GiB for a worker, 4 GiB for the control plane); NodeContainerRssMissing warns when that alert reads fewer nodes than the cluster has for an hour; site 1 now keeps the cAdvisor series of the resident memory of the root cgroup of each node

## v2.315.1 - 2026-11-25

### Fixed

* Stage Valheim world archives from the server mount onto the PVC read by Kopiur on WSL-02.

## v2.315.0 - 2026-11-25

### Added

* Back up Valheim world archives hourly to the encrypted offsite S3 repository from homelab-wsl-02.

## v2.314.0 - 2026-11-25

### Added

* Expose the main OpenClaw Control UI on the internal domain with Cognito sign-in.

## v2.313.0 - 2026-11-25

### Changed

* Point internal app names and UniFi AP inform at their routed service VIPs.

## v2.312.2 - 2026-11-25

### Fixed

* Prepare portable ingress VIPs, restore internal media and Hajimari routes, and add a routed UniFi AP inform address.

## v2.312.1 - 2026-11-25

### Fixed

* Resolve valheim.internal.tnwks.us to the private Valheim service on homelab-wsl-02.

## v2.312.0 - 2026-11-25

### Added

* Host a private Valheim dedicated server on homelab-wsl-02 for the internal client network.

## v2.311.0 - 2026-11-24

### Added

* Enable Wazuh findings notifications through site 2 Alertmanager.

## v2.310.0 - 2026-11-24

### Added

* Enroll the site 2 Windows and WSL Wazuh agents through the Ansible Hosts workflow.

## v2.309.0 - 2026-11-24

### Added

* Enroll an approved Windows Wazuh agent through the Ansible Hosts workflow.

## v2.308.2 - 2026-11-24

### Fixed

* Seed the manager endpoint in the pinned Wazuh agent templates before token enrollment.

## v2.308.1 - 2026-11-24

### Fixed

* Connect Wazuh dashboard logout to Cognito and probe its ingress on the hosting site.

## v2.308.0 - 2026-11-23

### Changed

* Grant the Wazuh administrator group access through Cognito.

## v2.307.2 - 2026-11-23

### Fixed

* Load Wazuh reader views for file integrity, endpoint inventory, threat intelligence, and response history.

## v2.307.1 - 2026-11-23

### Fixed

* Keep the Wazuh applications available in the read-only dashboard tenant.

## v2.307.0 - 2026-11-23

### Added

* Add Cognito sign-in to the internal Wazuh dashboard for its read-only group.

## v2.306.0 - 2026-11-23

### Added

* Send Wazuh findings alerts through the site Alertmanager and verify passive notifications.

## v2.305.0 - 2026-11-23

### Added

* Stage the Wazuh endpoint roles, enrollment helper, and group settings for an approved rollout.

## v2.304.0 - 2026-11-23

### Added

* Show consolidated AWS spend in Grafana and automate a provisioning restriction at the $50 monthly AWS budget.

## v2.303.1 - 2026-11-23

### Fixed

* Document the MQTT and Wazuh agent service addresses in the shared VIP table.

## v2.303.0 - 2026-11-23

### Added

* Test that generated and site-specific MikroTik DNS records have unique names.

### Fixed

* Retry Wazuh settings startup and distinguish recoverable ISM steps from stopped policies.

## v2.302.3 - 2026-11-23

### Fixed

* Document the MikroTik Terraform CI plan and apply workflow.

## v2.302.2 - 2026-11-23

### Fixed

* Describe the Wazuh AI assistant role’s own-session permissions.

## v2.302.1 - 2026-11-23

### Fixed

* agents: the token job of the code host App sends the headers of the code host only to the code host. The write of the token Secret sends Accept and Content-Type application/json, as the API server serves them; before, it sent the media type of the code host and the API server answered 406, so no run stored its token. The fake API server of the tests now refuses an Accept that it can not serve and any header of the code host.

## v2.302.0 - 2026-11-23

### Added

* mikrotik: the router answers wazuh-agents.internal.tnwks.us with the shared VIP of the Wazuh manager for the agents (10.10.95.201, homelab-wsl-02 only, TTL 5m), above the internal.tnwks.us wildcard. The name and the address are WAZUH_AGENTS_HOST and WAZUH_AGENTS_LB_ADDR of the cluster-settings of homelab-wsl-02, and a test checks that they match.

## v2.301.1 - 2026-11-22

### Fixed

* mikrotik: the REST accept of the CI runner tunnel (rule 590) writes its source as the prefix 10.10.32.10/31, the same two addresses as the range before. RouterOS stores an IPv4 range that is exactly one prefix as that prefix, and the provider compares src_address as written, so the plan of the root is empty when nothing changes.

## v2.301.0 - 2026-11-22

### Added

* agents: the alerts MainGithubTokenStale and MainGithubAppDrift for the token job of the App of main, its Job dropped from KubeJobFailed, and the order of the admission lists and the new child after its listing

### Changed

* agents: the token job of the App of the main agent is listed, with its key: each 30 minutes a token with read rights for the ops repository; two alerts for a stale token and for a drift of the installation

## v2.300.0 - 2026-11-22

### Added

* security: homelab-wsl-02 lists the settings of the Wazuh indexer, with their SOPS Secrets. Step 1 makes the users of accounts.json, and step 2 writes the retention policies of tnwks (a rollover at 30 days, a delete at 120 days, 60 days for metrics), turns raw events off, and moves the first index of each stream onto its policy. ISM runs the steps of those policies with the role tnwks-settings, so the role holds the index stats and the rollover on the stream names and the index stats and the delete on their backing indices. Step 2 counts the indices at a failed step of ISM and fails when there is one, and step 1 waits for the indexer. The Secret of the converter's reader is in git and not listed yet.

## v2.299.1 - 2026-11-22

### Fixed

* agents: a session of the main agent now gets the six read tools of the host server: the sandbox allow list names them, as it names the tools of each other server

## v2.299.0 - 2026-11-22

### Changed

* security: the memory limit and request of the Wazuh indexer go from 3 GiB to 4 GiB, by the owner's decision for the budget of step 2; the heap stays at 1536 MiB. The merge replaces the indexer pod once.

## v2.298.1 - 2026-11-22

### Fixed

* agents: the tests of the token job of the main agent build the markers of a fake key at run time, so the secret scan of main passes

## v2.298.0 - 2026-11-22

### Added

* agents: the token job of the App of the main agent, not listed yet: each 30 minutes an installation token for the ops repository, with read rights only for the read step, into one Secret; bin/main-app-key puts the private key of the App into its encrypted Secret at the terminal of the owner, and shows flags only

## v2.297.0 - 2026-11-22

### Added

* agents: the host server of main goes live behind the route main-host, with the nine read lines of the design for the user in the distro of site 1; each other call waits for the yes of the owner, and each gateway probe tries the server straight

## v2.296.1 - 2026-11-22

### Fixed

* ansible: invoke-elevated.sh finds Windows PowerShell at its standard place when the WSL shell leaves the Windows folders out of PATH, and stops with one line and exit 125 when it finds none, so `task wsl-host:sshd` and `sshd-check` run from such a shell

## v2.296.0 - 2026-11-22

### Added

* security: homelab-wsl-02 lists the Wazuh server, with its four SOPS Secrets. The Service of the agents is a shared VIP of the half of 10.10.95.0/24 that the router prefers on site 2, announced over BGP, and the agents dial wazuh-agents.internal.tnwks.us once its site record exists. The daily settings CronJob moves to 08:22 UTC, after the daily jobs of the node end. The settings of the indexer stay unlisted.

## v2.295.0 - 2026-11-22

### Changed

* ansible: the user of the host server of main is on for the two hosts of site 1 (host_mcp_agent_enabled in group_vars/site_wsl.yml); the owner applies it from the branch before the merge, and site 2 stays off

## v2.294.0 - 2026-11-22

### Changed

* renovate: an update of the image of the host server of main waits 7 days after its release and is reviewed (impact/high, no automerge), as for the other MCP servers

## v2.293.0 - 2026-11-22

### Changed

* talos: worker 1 of homelab-wsl-02 has a memory limit of 22 GiB in place of 18 GiB, for the budget of step 2 of the security platform; NodeContainerMemoryNearLimit fires at 90% of the new limit

## v2.292.2 - 2026-11-22

### Security

* Flux: the admission policy flux-child-scope denies and audits. After a read of its audit counts on both sites, a request of a Flux child outside the "ask first" class that a rule refuses now fails the apply of that child, and its audit annotation keeps the name of the object

## v2.292.1 - 2026-11-22

### Fixed

* ansible: invoke-elevated.sh fails, with one line that says why, when the elevated process does not start or gives no exit code, so `task wsl-host:sshd` and `sshd-check` fail and do not end green on a script that did not run

## v2.292.0 - 2026-11-22

### Changed

* security: the Wazuh server builds a byte-for-byte copy of the manifests of wazuh-kubernetes v5.0.0-rc2 in this repository (kubernetes/apps/security/wazuh/server), checked against its sha256 sums, in place of a GitRepository of the vendor. No cluster lists it yet.

## v2.291.1 - 2026-11-22

### Fixed

* flux: the walk of the admission lists stops at a Flux Kustomization whose source is not this repository, or whose path is not in it, so the lists can not miss the objects of another source

## v2.291.0 - 2026-11-22

### Changed

* agents: the host server of main, not applied yet, moves to the image 0.2.0, the upstream ssh-mcp v2.27.1, with the same tools and settings; upstream changed its command classifier only

## v2.290.1 - 2026-11-22

### Security

* Flux: the children outside the "ask first" class substitute from the reduced Secret cluster-secrets-apps, and only the direct children of the class get the full cluster-secrets; the parent of the apps no longer substitutes from it, and the admission policy flux-child-scope allows only the reduced Secret outside the class. A names-only check for the owner lists the variables of the encrypted files outside the class that the reduced Secret would not fill, with no value

## v2.290.0 - 2026-11-22

### Added

* agents: the main agent gets its browser tools: the server entry of the browser route and its 21 tools, each by name in the sandbox allow list

## v2.289.0 - 2026-11-22

### Added

* security: the Wazuh server for step 2 of the security platform (task 8.3, 8.4 and 8.5), written and not listed by any cluster, so Flux applies none of it. An overlay on the vendor manifests of wazuh-kubernetes at v5.0.0-rc2 (images by digest): one manager, one indexer with single-node discovery and no privileged init container, and the dashboard, each with a node selector and the memory line of the security README. The overlay adds certificates from a CA of the server in cert-manager, the manager configuration (HTTPS on 1517 only, no legacy listener or legacy enrollment, no remote upgrade), the egress of the indexer to its content feed, the LoadBalancer of the agents, and the settings of the indexer from git in two steps: a Job that applies the accounts that carry its mark, with each hash from a SOPS Secret, only when its files change, and a Job at each change of its files plus a daily CronJob that apply the ISM retention of tnwks, move each index to it, start no move in the hour before a certificate renewal, and write the count of indices not on a policy of tnwks for the converter. A CI test pins each age, so a merge that lowers one needs an edit of the pin. To prove at the first run on site 2: the indexer reaches its feed through its egress rule only, step 2 needs no ISM action beyond the five of its role, a backing index made by a rollover takes the policy of tnwks, and which audit and alert files the image writes.

## v2.288.0 - 2026-11-22

### Added

* Agent platform: the platform Vector also counts one fixed log line of the approval plugin, when it refuses each tool call (pattern plugin_refuse of homelab_agent_channel_error_lines_total; only the count leaves the node), and AgentPluginRefusingTools warns for an hour after such a line

## v2.287.1 - 2026-11-22

### Fixed

* agents: the straight tries of the gateway probes to the two vault servers pass only on a time out, as the tries to the read servers do; a refusal, an answer or a name that does not resolve fails

## v2.287.0 - 2026-11-22

### Changed

* ansible: the roles of the user of the host server change a host only with -e host_mcp_agent_apply=true; without it, as in each CI run, they check only and a difference fails the run with a drift message, and each role comes after the roles that apply on its host; the comment of the distro account has no colon, which useradd refused

## v2.286.0 - 2026-11-22

### Changed

* windows: site 2 checks its .wslconfig and no longer writes it, the convention of a host with a cluster, as site 1 does

## v2.285.0 - 2026-11-22

### Added

* agents: the encrypted Secret of the host server of main, the values of its user in the host secrets of site 1 with the switch off, and the address of the SSH server of the distro in the settings of site 1; not applied until the owner applies the user and passes his gates

## v2.284.0 - 2026-11-22

### Added

* agents: the manifests of the host server of the main agent at site 1 (ssh-mcp from the image of ours, a proxy in its pod that sets its token, the network rule) and its gateway route with a key of its own and the six read tools; the audit log of the server has a volume of its own, its config a folder of mode 0700, and its lab a fake host that proves a read returns output; not applied until the values of its Secret exist

## v2.283.0 - 2026-11-22

### Added

* Observability: FluxResourceNotReady warns when a Flux object of a site has had Ready False for one hour, on the rules that both sites run, from the evidence collector of each site; site 2 had no alert for a Flux object that is not Ready

## v2.282.0 - 2026-11-22

### Added

* Ansible: the roles windows_host_mcp_user and wsl_host_mcp_user make the local user of the host server of the main agent on the Windows host and in the distro of a site, with no admin group, a key that holds only for the address from which the cluster connects (on Windows, the address of the distro), and a key file and shell startup files that only an admin changes (docs/wsl/host-mcp-user.md names the limits on Windows); windows_sshd gives it a Match block of its own. Off on each site until the owner turns it on, so this change makes no change on a host

## v2.281.1 - 2026-11-22

### Fixed

* security: the runbook of the security platform names the cluster of each kubectl read and the Loki of Trivy Operator on homelab-wsl, makes each read on a Windows host wait for the owner, and says that the compaction of the WSL disk stops the cluster of site 2 for its run

## v2.281.0 - 2026-11-22

### Added

* security: a runbook for the alerts of the security platform (docs/apps/security-platform-runbook.md), one section for each of its 15 alerts, and each of those alerts links to its section (runbook_url)

## v2.280.3 - 2026-11-22

### Fixed

* Flux: the reduced substitution Secret cluster-secrets-apps builds on the cluster of kubernetes/clusters/wsl-02. Flux substitutes in strict mode, and that cluster has a template of its own with only the keys of its cluster-secrets. A test checks each variable of the template of each site against the key names of the cluster-secrets of that site, read with no value

## v2.280.2 - 2026-11-22

### Security

* Flux: the database folders of the apps join the "ask first" class, and databases is a namespace of the class (D149). The rule operator-pods of the admission policy flux-child-scope now covers each object of the database operator and of its backup plugin, so a child outside the class can not apply a database cluster, a pooler, a backup or an object store. The binding stays at Audit and Warn; a replay of the render of git of both sites finds no refusal

## v2.280.1 - 2026-11-22

### Fixed

* playwright-mcp: the browser of main takes the Host that the central MCP gateway sends (the name of its Service with no port), so the route main-browser answers; the route is not live for use yet

## v2.280.0 - 2026-11-22

### Added

* mcp-gateway: the browser route of the main agent (stateful, the core tools of the pinned browser image but those that run code or send a file of the pod), the browser pinned by digest with the flags of the design and its pages through the fetch proxy, the network rules, and a prompt to the approver before each browser tool that can send a form; deployed, not live for use: the agent gets no browser tool until a later switch

## v2.279.2 - 2026-11-22

### Fixed

* ci: the observability checks no longer take 15 minutes. The tests of observability/tests ran one after the other in the contracts job and were 13 of them: they are their own job on two runners, one worker for each CPU and a file on one worker, and the lab of the scheduled jobs runs a sync pass each second, not each 5. Three runners share the PowerShell tests (`--shard I/N` of security/tests), and each test step prints its slowest tests

## v2.279.1 - 2026-11-22

### Security

* Owner label: a pull request of the App of the main agent outside the "ask first" class also waits for owner/approved when its content reaches past the class: a link or a submodule, a file under kubernetes/ that holds a Flux object or an admission object, or a path with ".." that leaves the folder of its file. A file it can not read holds the pull request too
* Owner label: until the Flux children outside the "ask first" class decrypt with a key of their own, a pull request of the App of the main agent that adds, changes or removes an encrypted file (".sops." in its name) waits for owner/approved
* Owner label: the content rule of a pull request of the App of the main agent parses each file under kubernetes/ as YAML, so anchors, tags and folded scalars read as Flux reads them; it also holds encrypted content whatever the name of its file, a remote source of a kustomization, a file that does not parse, and a repeated key. The parser is PyYAML, pinned by hash; with no parser each such file holds the pull request

## v2.279.0 - 2026-11-22

### Added

* agents: the main agent runs the agent image 0.5.0 and loads the host approval plugin, with the approval form of the design (plugin cards to the approver only, the command rule and the deny list), and its values check stops the start on a fault of that form; no host tool yet

## v2.278.1 - 2026-11-22

### Security

* CI: the gates that run code of a branch ask pr-trust.yaml first, which runs owner-label-check.py --trust of main. For anyone but the owner or Renovate alone, the job Changes runs bin/ci-changes and .github/ci of main from the merge base and fails a PR whose base is not main, the rendered diff runs the scripts of main, the Terraform plan waits for the owner, the EdgeOS plan does not run, and the host check waits for the approval of the owner. The job Changes chooses the jobs before any code of the branch runs in it. A PR of Renovate runs nothing in the host workflow, as before. The host workflow and the link check run a hand start on main only, and an apply of the host workflow waits in the environment prod. The privacy check and the secret scan run on each push to a branch under agent/, with no path filter. A new workflow, merge-notice.yaml, posts each merge of the App of the main agent to the owner, and opens an issue for the owner when the notice fails. Test: .github/scripts/test_ci_gates.py.

## v2.278.0 - 2026-11-22

### Added

* homelab-wsl: alerts on the memory of the node containers, which the kubelet does not see (it reports the whole WSL VM): WorkerContainerMemoryNearLimit (a warning at 90% of 13 GiB for 5 minutes, critical at 95% for 2 minutes) and ControlPlaneContainerMemoryNearLimit (98% of 4 GiB for 15 minutes, warning); site 1 now scrapes the working set of its nodes

## v2.277.0 - 2026-11-22

### Changed

* Security: the firmware test of the API checks job counts an age that it does not know as old. A router that runs a version older than each release that the job has seen fails at once, and a release that the job sees first is dated by its last read of the feed, or by the date of the feed if that is earlier, so a stop of the job never moves a fail late. The list of releases keeps the time of the last read (version 2).
* Security: the log of each run of the API checks job says when the version lines of the router and Prometheus agree, so it names the source of the version in each case. The tests of the version line add a tag that only contains the prefix, a version that is not one, and a line that is not the JSON of an event.

## v2.276.0 - 2026-11-22

### Changed

* windows: site 1 deletes the tasks of the present account after the move of the distro, the point of no return of the move for the host

## v2.275.0 - 2026-11-22

### Added

* The Telegram channel of main and finance has an alert, AgentChannelFailing: the platform Vector counts the error lines of the channel on the node, as fixed patterns (a failed or hung send of a reply, a poll that stops, a restart of the channel), and only the count leaves the node; the log of the agent container still does not ship

## v2.274.0 - 2026-11-22

### Added

* agents: the code host server of main (task 6.19, the read step of M7b, one pull request after the other three servers; the config of the main agent lists its 17 reads). Deployed, not live for use until its live rows pass. Its read credential is a stopgap of the owner: a read-only token for this repository only, until the token job of the App of the main agent writes the Secret. The GitHub MCP server v2.2.0 (pinned by digest) in agents-main, read only, in lockdown mode, with its 17 reads by name, behind a proxy container that sets the token of the Secret github-mcp-token on each request and drops each mode header. The route main-github on the central MCP gateway takes the key of the main agent only, names the 17 reads from the dump tools/github.json, and a guardrail refuses a call for any repository but the ops repository. The pod reaches the API of the code host and its raw content host only. The gateway probes of main and finance also try it straight each day.

## v2.273.0 - 2026-11-22

### Changed

* windows: site 1 checks its .wslconfig again and no longer writes it, the convention of a host with a cluster, after the first apply of the phase done of the move

## v2.272.0 - 2026-11-22

### Changed

* site 1 Windows host: the allow list of sshd names only the account that Ansible logs in as (step 6 of the account change, before the removal of the tasks of the present account)

## v2.271.0 - 2026-11-22

### Changed

* windows: the done switch of the move of the distro on site 1: the account that owns the distro is the new account, the copies of the start tasks stay enabled, the play no longer registers the tasks of the present account, and the host check reads the moved disk file and its rules

## v2.270.0 - 2026-11-22

### Added

* tools: a device-access pod on homelab-wsl, with its own peer on the router's CI tunnel (wg03), reaches the EP-R6 and the two radios behind it over SSH and the radios' web UI, for an operator who execs into it; the router lets every wg03 peer reach the radios' SSH, only that pod their web UI, and only the runners its REST API

## v2.269.0 - 2026-11-22

### Added

* agents: the gateway probes of main and finance try the cluster, Flux and Terraform servers of main straight each day: only the gateway may reach them. A time out passes (a policy drop is silent); a refusal (no ready backend or a closed port), an answer and a name that does not resolve each fail. The probes use no key on a read route.

## v2.268.0 - 2026-11-22

### Added

* mikrotik: the router lets the desktop read the LiteAP radio (10.60.10.45) and the LiteBeam radio (10.60.10.43) over SNMP: UDP 161 from the monitoring list to those two addresses only, for snmp-exporter; SNMP is not on in the radios yet

## v2.267.0 - 2026-11-22

### Removed

* monitoring: the legacy UNMS Overview board is removed, because its data source (the UISP instance) is gone and its saved panel settings held identifying values.

## v2.266.0 - 2026-11-22

### Added

* monitoring: smokeping pings the LiteAP radio (liteap-gps) and the LiteBeam radio (litebeam-5ac) behind the EP-R6 (role radio), and the radio link has one alert per hop: RadioAPUnreachable when the LiteAP stops answering while the EP-R6 answers, RadioStationUnreachable when the LiteBeam stops answering while the LiteAP answers (RadioLinkProbeMissing when nothing probes them). The Network & Routing tab Radio gateway becomes Radio link: a state per hop (Unknown behind a hop that is down), loss and latency per hop. The airCube rejects pings and is not watched

## v2.265.1 - 2026-11-22

### Fixed

* wsl: the USB attach unit of the distro attaches with the usbip client of usbipd-win against the usbipd service of the host, as usbipd attach reads the list of services at the Windows service control manager, which grants it to interactive and service logons, SYSTEM and the Administrators only; with no elevation the Windows backup task hands the attach to the distro and the watchdog skips its USB attach; on WSL zwave-js-ui mounts the folder /hostdev, so a pod that starts before the device leaves no directory at the name of the node, and the unit removes such an empty directory before it attaches

## v2.265.0 - 2026-11-22

### Added

* agents: AgentPlatformCheckStale also covers the daily key check of the model gateway (ai/litellm-key-check): it fires when the check has not passed in 26 hours, or never passed once a run was due. Before, a key check that stopped (its CronJob suspended, or its failed Job gone with no newer run) raised no alert.

## v2.264.1 - 2026-11-22

### Security

* monitoring: a network rule for Alloy. Its OTLP receiver (4318) takes the agent pods of main, finance and pilot, the sandbox supervisors of agents-workflows and the daily test span only, so no other pod can write false series of the agents into Prometheus or a false span into Tempo. The Faro port takes the public ingress, and the HTTP server Prometheus of the site and the kubelet probes.

## v2.264.0 - 2026-11-22

### Added

* mikrotik: the router lets the desktop ping the LiteAP radio (10.60.10.45), the LiteBeam radio (10.60.10.43) and the airCube (10.60.10.46) behind the EP-R6: ICMP from the monitoring list to those three addresses only; their SSH and web UIs stay VPN-only

## v2.263.0 - 2026-11-22

### Added

* agents: the alert AgentTurnNotEnded fires when a personal agent took a message and has not ended its turn for 30 minutes (its count of messages in is higher than its count of messages that ended, from the metrics of the product). It catches a turn that never ends (a model call, a tool or a streamed part that hangs), not a final reply that hangs after the turn ended; a quiet evening has no message and does not fire. The AI board has the row Messages with no end on its Messages tab, and the runbook has a section.

## v2.262.0 - 2026-11-22

### Changed

* agents: each CronJob of a trust domain and of ai deletes a finished Job after 26 hours, a failed one too (ttlSecondsAfterFinished). AgentPlatformCronJobFailed and the AI board still see a failure until the next daily run ends, and KubeJobFailed clears by itself instead of firing until three newer runs fail. The one-off Jobs that Flux applies keep no time to live, so Flux never runs them again.

## v2.261.0 - 2026-11-22

### Added

* agents: the cluster server of main (task 6.19, the read step of M7b). The Kubernetes MCP server v0.1.3 (pinned by digest) in agents-main, read only, as its own service account with the role view in each namespace of this cluster but agents-finance and ai and the list of the namespaces, with Secrets and exposed-secret reports refused. The route main-cluster on the central MCP gateway takes the key of the main agent only and names eight reads, from the dump tools/cluster.json. Only the gateway and the kubelet reach the pod; it reaches the API server and DNS for its name only. Renovate waits 7 days and a person reviews each update. A test, observability/tests/test_main_read_servers.py, checks the files and runs the pinned gateway and server in containers.
* agents: the Flux server of main (task 6.19, the read step of M7b). The Flux MCP server of the Flux Operator v0.63.0 (pinned by digest, unmodified) in agents-main, in its read-only mode, as its own service account with the read bindings of the cluster server, and with no DNS. The route main-flux on the central MCP gateway takes the key of the main agent only and names eight reads, from the dump tools/flux.json; the diff and get_flux_instance stay out. The reconcile is a later step.
* agents: the Terraform server of main (task 6.19, the read step of M7b). The Terraform MCP server 1.4.1 of HashiCorp (pinned by digest) in agents-main with the registry toolset and no token, no account at the API server, and egress to the public registry only. The route main-terraform on the central MCP gateway takes the key of the main agent only and names the nine registry tools, from the dump tools/terraform.json.
* agents: the read step of M7b goes live for the main agent (task 6.19): the cluster, Flux and Terraform servers. The config of the agent has one server entry for each read route, with the kept tools in its filter and each tool by its exact name in the sandbox allow list. The agent pod reaches the MCP gateway on its MCP port, and the gateway admits it. The hash of the key of the main agent (MCP_GATEWAY_KEY of agent-secret, the key of its vault route) on each read route comes from bin/main-mcp-key, which the lead runs before the push: it keeps the key, sets the hash, and prints names and ok only. A test fails while a read route has another hash than main-vault. The code host server follows in one more pull request.

## v2.260.3 - 2026-11-22

### Fixed

* Flux admission: classlist.py and the render of the test harness take the API group of a document exactly (the part of apiVersion before the "/"), through one helper, in place of a prefix or substring match. The class lists, the policy and the cluster lists stay the same; a test checks the helper with groups that a prefix or substring match would take

## v2.260.2 - 2026-11-21

### Fixed

* windows: site 1 states its UDP relays and its bound USB device, so the play of the move window renders the same configs of the procedure as the play of the host, with the copies of both relays among the start tasks of the new account

## v2.260.1 - 2026-11-21

### Fixed

* ci: the observability contracts job has 25 minutes again instead of 15. Its runs of 2026-11-21 took 690 to 885 s, and two stopped at the limit; the split of the long tests had brought it down to 15.

## v2.260.0 - 2026-11-21

### Added

* monitoring: the EP-R6 (sce-ep01), the gateway of the radio network, is watched. smokeping pings it once a second (role edge), and RadioGatewayUnreachable fires when it loses over half its pings for 4 minutes while the router and SW03 answer (RadioGatewayProbeMissing when nothing probes it). The Network & Routing board has a Radio gateway tab: its reachability as a state, loss and latency beside the router hop, the router's VLAN 140 traffic and its Internet traffic from flow export. The Internet board's probe panels show only the Internet targets and the router hop

## v2.259.0 - 2026-11-21

### Added

* agents: the main agent gets its vault (task 3.37, step D): the claim vault-ro of the main share at /vault in the gateway, its repair step and its index step, read only on the claim and each mount with no subPath; the index reads /vault (Markdown) and polls; the six read tools of the vault through the route main-vault of the MCP gateway with MCP_GATEWAY_KEY (the three write tools come with the seed of the share, which stops at a share that is not empty), and the values check stops the start when its hash is not the one of the client main; the egress of the agent to the gateway and the ingress of the gateway from it. A merge starts one new agent pod.

## v2.258.0 - 2026-11-21

### Added

* mikrotik: the router lets the desktop ping the EP-R6 (sce-ep01), the gateway of the radio network: ICMP from the monitoring list to 10.10.140.140 only, so smokeping can watch it. Its SSH and web UI stay VPN-only

## v2.257.0 - 2026-11-21

### Changed

* site 1 Windows host: Ansible logs in as the administrator account (step 4 of the account change). The desktop user, the tasks and the disk path stay with the present account by their own values

## v2.256.5 - 2026-11-21

### Security

* Flux: the class Kustomization flux-substitution makes the reduced Secret cluster-secrets-apps on both sites, with only the keys of cluster-secrets that the children outside the "ask first" class use; no child reads it yet. CI checks that each variable of a child outside the class is a key of it or a setting of the site

## v2.256.4 - 2026-11-21

### Security

* Flux admission: the read of the audit result before Deny has a positive control. The API server counts a check of a policy only when it refuses, so the live check bin/flux-admission-check (now as both Flux controllers) adds a known count on each site; a harness test shows that an allowed check adds nothing. The runbook reads the highest count in the window, so a restart of the API server does not hide one, and adds a replay of the rendered chart output of both sites

## v2.256.3 - 2026-11-21

### Security

* Flux admission: the daily CronJob flux-admission-objects on both sites lists each admission object (webhook configurations, admission policies and bindings) and fails when a Flux child outside the "ask first" class owns one, which the admission policy can not refuse. It reads the class from the live policy, with a read-only account; a failure raises KubeJobFailed, and the AI board shows it on its Checks tab

## v2.256.2 - 2026-11-21

### Security

* Flux admission: the rule operator-pods refuses, for a Flux child outside the "ask first" class, the objects from which an operator makes a pod of its own template (runner sets, sandboxes, a database pooler, and a database cluster with a privileged container or an added capability). The test harness takes its Kubernetes version from the upgrade file of the clusters, and the test that the class lists equal git also runs on a change of the Owner label script

## v2.256.1 - 2026-11-21

### Security

* Flux: kustomize-controller runs with --no-remote-bases=true on both sites, so a kustomization can not bring in a remote base or resource; no build of the clusters uses one, and a CI test keeps it so

## v2.256.0 - 2026-11-21

### Changed

* windows: site 1 turns on step 3 of the account change (wsl_move, phase move) with the session check, the start of WSL with no elevation and the keepalive, with the folder of the move on E:, the volume of its disk file

## v2.255.0 - 2026-11-21

### Changed

* site 1 Windows host: the encrypted host variables hold the values of the move of the distro (the present account, the new account, the present folder, the WSL release of the rehearsal), and the allow list of sshd names both accounts (step 2 of the account change). sshd changes only with its explicit apply

## v2.254.2 - 2026-11-21

### Security

* Owner label and the Flux admission policy: the folders of hajimari, frigate, zwave-js-ui and qbittorrent join the "ask first" class, because each needs a right of the class (cluster RBAC, or a privileged pod with a host path or an added capability). With them in the class the policy refuses no live object

## v2.254.1 - 2026-11-21

### Security

* Flux: the admission policy flux-child-scope (kubernetes/apps/flux-system/admission, docs/operations/flux-admission.md) limits what a Flux child outside the "ask first" class may apply: no cluster object, no object in a namespace of the class, no RBAC, no Flux Kustomization, no privileged pod spec, and no change of an object of the class; Kustomizations and HelmReleases of the class must come from their parents in git. Its lists come from git (classlist.py, checked in CI), its rules run on a throwaway API server in CI, each rule switched off once to show its test fails, and both sites keep its audit and deny counts. The binding starts with Audit and Warn

## v2.254.0 - 2026-11-21

### Changed

* windows: site 1 takes the phase file of the move of the monitoring data: the timer of the distro mounts the file of 19 GiB at the point each minute, and the mount task of the VHDX is disabled and stays as the way back

## v2.253.0 - 2026-11-21

### Changed

* windows: site 1 takes the phase ready of the move of the monitoring data (observability_storage_mount): the distro makes the file of 19 GiB once, its timer stays off, and the VHDX keeps the data

## v2.252.0 - 2026-11-21

### Changed

* ai: the browser tool (playwright-mcp) runs at homelab-wsl only, with one replica, beside the central MCP gateway and the fetch proxy of the main agent. homelab-wsl-02 no longer deploys it, its Service is local to the cluster (not global in the mesh), and its network policy names this cluster only. The AI board has it at homelab-wsl, and Not applicable at homelab-wsl-02. It still loads no page: no route of the gateway names it, and the fetch proxy lets in the agent pod of main only.

## v2.251.0 - 2026-11-21

### Added

* site 1 Windows host: the encrypted host variables hold the password of the administrator account, for step 1 of the account change (the same key as site 2). No role reads it

## v2.250.1 - 2026-11-21

### Security

* Owner label: a pull request whose author is not the owner, Renovate or the App of the main agent, one with a push of anyone else into the branch of another author (since the branch was last created) or a commit of a bot other than Renovate, and one of the App that touches a path of the "ask first" class all wait for owner/approved from the owner. Such a pull request fails when its base is not main or when its title, body or a commit message holds a skip instruction of GitHub Actions, and a label counts only when it is newer than the last change of the base; the check runs again on each edit. The class also holds the workstation entry files and the other controls of the cluster. The App is not set yet, so each of its pull requests waits. A new mode, owner-label-check.py --trust, answers the gates of the CI; it needs the base main and the newest push of the branch at the head. AGENTS.md keeps a pull request that waits for the owner as a draft. docs/operations/ci.md, "Agent pull requests".

## v2.250.0 - 2026-11-21

### Added

* site 1 monitoring: the data of Prometheus can move from the VHDX that a Windows task attaches into a file of 19 GiB on the disk of the distro, ext4, mounted by a loop device at the same point (role wsl_observability_file, phases vhdx, ready and file of observability_storage_mount). With the file, the mount task is disabled and stays with the VHDX as the way back, and a compaction leaves a disabled task disabled

## v2.249.1 - 2026-11-21

### Security

* ai: the browser tool (playwright-mcp) gets a network policy. In: the MCP port from the central MCP gateway and the kubelet. Out: the fetch proxy of the main agent and DNS for its name only. Each peer is named at both WSL sites, because the app moves between them. Its internal ingress goes, with its name on the router and its entry in the ingress probe of the evidence collector. A new doc, docs/apps/playwright-mcp.md, and a test, observability/tests/test_browser_pod.py.

## v2.249.0 - 2026-11-21

### Added

* windows: the USB attach runs with no elevation with wsl_start_unelevated (-NoElevation): the play binds each device as admin, and the task attaches with no bind and logs to a folder that its account may write. In the move of the distro it has a copy for the account that owns the distro, registered disabled while the move runs, as the UDP relays have, and the way back enables the task of the present account again. The play no longer refuses the switch on a host with a USB device

## v2.248.0 - 2026-11-21

### Added

* windows: the window procedure of the move of the distro has the check of a session of the owner (wsl_move_session_check). With it on, window step 1 stops with nothing changed while the present account has a session at the console or over Remote Desktop, and the way back, in the procedure and in the boot task, does not restart while one is on, also after a failed check. A read that fails counts as a session. With it off the procedure reads no session, as before. The guards of the window play make the same read, from the copy of the procedure on the host

## v2.247.3 - 2026-11-21

### Fixed

* windows: the boot task of the way back of the move (and of its rehearsal) names its boot trigger with no default child, so a check run no longer reads it as a change: the Task Scheduler leaves an Enabled of true out of the export that the task module compares

## v2.247.2 - 2026-11-21

### Fixed

* observability: the schedule state of the AI board matches each namespace of a declared schedule, so litellm-key-check (namespace ai) reads its last good run and no longer no evidence. AgentDailyArchiveFailed reads the exit code of the backup container (1 to 127), so a stop of the node (exit 143 from SIGTERM, or 255) no longer fires it.

## v2.247.1 - 2026-11-21

### Fixed

* observability: the token counter of the model bridge (homelab_model_bridge_tokens_total) lives as long as the platform log agent. The exporter of Vector dropped it 1 to 2 minutes after the last call line, and its sample kept the time of the line, so the token panels of the AI board counted the first call as 0 and later calls only in part. A static_metrics source now adds 0 to each declared series at the start and every 30 seconds, and each sample has the time it was counted.

## v2.247.0 - 2026-11-21

### Changed

* agents: the main agent sends the metrics of the product to Alloy, after the finance agent (step 3 of task 5.23). Its pod restarts once for the change of its config.

## v2.246.0 - 2026-11-21

### Added

* observability: the AI board shows the use of the Claude plan first on its tab Limits and security: the share used of the five hour window and of the week, the time to each reset, the state of each window, the use over time, the age of the last reading, and the tokens of each trust domain by kind. The platform log agent of Vector turns the plan_limit and call lines of the model bridge into series (the window only on the plan series, so the newest line of any trust domain wins; at most 60 series), the records homelab:ai_plan_* keep the newest reading until its window resets, and the warning ModelPlanNearLimit goes to the chat (it never pages) when a window is near or at its limit.

### Changed

* ai: the model bridge 0.3.0 logs a plan_limit line for each limit window of the Claude plan and the token counts of each answer on its call line. The AI board and the alert ModelPlanNearLimit read them.

## v2.245.0 - 2026-11-21

### Changed

* agents: the finance agent sends the metrics of the product to Alloy, after the pilot agent (step 3 of task 5.23). Its pod restarts once for the change of its config.

## v2.244.0 - 2026-11-21

### Added

* observability: the AI board shows the metrics of the personal agents (step 3 of task 5.23): messages in, turns by outcome and trigger, replies sent and failed, the time to send a reply, stuck sessions and failovers. The pilot agent sends its metrics first (finance and main follow, each in its own change), and Alloy keeps 8 instruments, the listed labels of each and their declared values (other for each other value), cuts the resource to the service name (undeclared for each other name), and writes to the OTLP path of Prometheus. The network rule of Prometheus lets Alloy of the same site write there and no reader, and the daily CronJob prometheus-rule-check proves that a reader can not write.

## v2.243.0 - 2026-11-21

### Added

* observability: the network rule of Prometheus names its readers (step 3 of task 5.23). On the query port, Grafana of each site, the Pyrra UI, the internal ingress and Prometheus itself may send GET on each path and POST on the query paths; the evidence of the other site and the LAN bridge get the two paths that they call; Thanos Query of each site gets the sidecar port. Nobody may write or call the admin and lifecycle paths. A test fails when git names a new reader of Prometheus that the rule does not know.

## v2.242.0 - 2026-11-20

### Added

* windows: once the move of the distro is done, the compaction runs as SYSTEM, reads the owner and the rules of the disk file before the pause and before diskpart, and stops WSL with a stop task of the account that owns the distro

## v2.241.0 - 2026-11-20

### Added

* observability: the network rule of Prometheus, first form (step 3 of task 5.23). The CiliumNetworkPolicy prometheus sends each request to the query port through the proxy of Cilium and lets each one pass, with default deny off, so Hubble shows the method, the path and the source of each request before the next form names the readers.

## v2.240.1 - 2026-11-20

### Fixed

* windows: the configs of the move take the values of the registration of today as a mapping, not as the text that win_powershell gives for an object below its output depth, and an apply after a done window writes those values into the registration of the new account and removes the value Length that an import with that text writes; after the deletion of the tasks of the present account, the copies of the scripts and the configs of the procedure follow the role again

## v2.240.0 - 2026-11-20

### Changed

* windows: site 2 deletes the tasks of the present account after the move of the distro: each WSL task and window task of that account and the boot task of the way back, only in the phase done, after a window that ended done, and while the allow list of sshd no longer names that account

## v2.239.0 - 2026-11-20

### Added

* litellm, observability: the series of the model gateway (step 2 of task 5.23). The Prometheus callback with a keep list (5 metrics; the key name, the name asked for, the provider and the status) and a cap of 100 label sets for each metric; a scrape with a key of its own (metrics-scrape: no model, the route /metrics only, pinned in ensure_keys.py), which writes undeclared for a key name that is not declared; the daily CronJob litellm-key-check, which fails when that key can call a model name; the Model calls tab of the AI board (calls, the share that failed, the time of a call, tokens by key, name and day); and the alert ModelGatewayCallsFailing with its runbook section and promtool cases.

## v2.238.0 - 2026-11-20

### Added

* observability: the AI board in Grafana (tnwks-ai, step 1 of task 5.23), from the data of today. A declared list of the AI parts, scheduled checks, result lines and snapshot policies, with a state for each (a part that is gone stays a row, as Unknown; site 2 declares each part it does not run as Not applicable); the AI tile on the Homelab wall and its row in Needs attention; tool calls of the MCP gateway without the GET with 405 of a client start; the plan limit, instruction file changes and mover denials; the time of the newest restore test result. Each of the 18 AI alerts opens the AI board, and the certificate alert of the model gateway has its runbook section and promtool cases.

## v2.237.0 - 2026-11-20

### Changed

* Site 2, Windows host: the allow list of sshd names only the account that Ansible logs in as (Design Doc 0004, section 9, step 6). The encrypted `windows_sshd_allow_users` of the host loses the present account of the move; the apply on the host stays the explicit one of the role windows_sshd.

## v2.236.0 - 2026-11-20

### Changed

* windows: site 2 turns on the done switch of the move of the distro: the account that owns the distro, the disk file of the compaction and the host check, and the read of its rules follow the phase, and the play stops when they do not

## v2.235.0 - 2026-11-20

### Added

* agents: the gateway probe of main has its key (PROBE_KEY, client main-probe of the route main-vault), and the gateway config has its hash in place of the placeholder. The key checks of the probe run from the next scheduled run.

## v2.234.0 - 2026-11-20

### Added

* agents: the nightly snapshot of the main share (task 3.37, step C): the SnapshotPolicy and SnapshotSchedule vault in agents-main, the form of finance, from the read-only claim vault-ro to the repository agents-main, with the retention of the state volume.

## v2.233.0 - 2026-11-20

### Added

* agents: the gateway probe covers the vault route of main (task 3.37, step B): platform-check-mcp-gateway-probe in agents-main (05:47) checks the route main-vault with its key main-probe (a placeholder until the values step, read from an optional Secret), and the probes of finance and main each check that their key gets a 401 on the vault route of the other trust domain and that the other vault server is out of reach. The probe script runs for a vault route only when a domain has no other route.

## v2.232.0 - 2026-11-20

### Changed

* agents: the restore test of the finance share passed on 2026-11-20 and is out of the list again; Flux deletes its Restore, its Job and its scratch claim. The files stay, with the snapshot name as a placeholder.

## v2.231.0 - 2026-11-20

### Added

* agents: the vault server of main (task 3.37, step A): the pod of finance in agents-main on the claim vault-rw of the main share, the route main-vault on the central MCP gateway with the key of the main agent (a placeholder hash until the values step) and the nine tools, the egress of the gateway to it, and main's DNS rule without the vault server. No pod of main calls the route yet.

## v2.230.1 - 2026-11-20

### Fixed

* windows: in the move of the distro, the copy of the watchdog for the standard account skips the check of the WSL service, which that account may not query and the SYSTEM task does; both accounts may write the inbox of the host check while the move runs; and the check play reads the default user by the rule of WSL, wsl.conf first, with the read in the distro

## v2.230.0 - 2026-11-20

### Added

* agents: the restore test of the finance share (finance/vault-backup/restore-test/), listed for one run: the Restore of the newest Succeeded snapshot of the policy vault to a scratch claim, then a check Job that compares it with the live share, read only, by path and SHA-256 of each file, with counts of files, notes and bytes, and logs flags and counts only. The next change takes it out of the list.

## v2.229.0 - 2026-11-20

### Changed

* agents: the main agent thinks at level high by default (thinkingDefault), by the owner's word. The copy of the host setting was off, which the model of the platform does not take: the product used low and wrote a warning in each run.

## v2.228.0 - 2026-11-20

### Changed

* agents: the daily heartbeat check (06:33 UTC) checks the main agent too, after its first completed heartbeat in Tempo (2026-11-19 15:05 UTC): SERVICES is openclaw-agents-pilot,openclaw-agents-finance,openclaw-agents-main, and a test holds the list to the running agents with a heartbeat. The runbook shows vault-notes=none for a restore with no vault archive.

## v2.227.0 - 2026-11-19

### Changed

* Site 2, Windows host: Ansible logs in as the administrator account (Design Doc 0004, section 9, step 4). The encrypted `ansible_user` of the host changes; the jump, the distro and the paths keep the present account by its own variable, so no role changes a thing on the host.

## v2.226.0 - 2026-11-19

### Added

* windows: the window play of the move of the distro, with its precheck, its start of a window or a way back, its status, and the check play of step 6

### Fixed

* agents: the daily backup of the main agent runs on a copy of its config with regular files, since the backup command of the product refuses an include file that is a link, as each file of the projected config volume is

## v2.225.1 - 2026-11-19

### Fixed

* agents: the first start of the main agent stopped at the official plugins step, because the step of the image copies only openclaw.json and the config of main includes the group file. The pod now gives the step one file with the include filled in.

## v2.225.0 - 2026-11-19

### Changed

* windows: on site 2, Ansible logs in as the administrator account, the account that owns the distro comes from the values of the move, and the jump logs in to the distro as its user (step 4 of the account change)

## v2.224.0 - 2026-11-19

### Added

* agents: step 5 of the main agent: the agent pod starts for its test run beside the host, on the test bot that moved from the pilot, and the restore Job is out again (docs/apps/agent-platform-runbook.md, "The test run beside the host").

## v2.223.0 - 2026-11-19

### Changed

* agents: the test bot of the pilot moves to the main agent, for its test run beside the host: its token in the Secret of main, and the Telegram channel of the pilot off (one bot has one poller); the pilot runs on for the platform checks with no chat channel

## v2.222.0 - 2026-11-19

### Added

* agents: the finance agent runs the plugin active-memory, with the settings of the host (direct and group chats, query mode recent, prompt style recall-heavy, a limit of 25 s), on the model of its session through LiteLLM until the model gateway has a recall model for finance. The finance agent pod restarts once. The config of the main agent gets the same settings for its first run; it has no pod yet.

## v2.221.0 - 2026-11-19

### Added

* agents: web fetch for the main agent through a fetch proxy in agents-main (Envoy, no secret): CONNECT to a host name on port 443 only, no address inside after its own lookup, a log line with the host for each request, kept on the pod and out of Loki; the agent pod reaches the proxy and no web site directly

## v2.220.0 - 2026-11-19

### Added

* windows: site 2 turns on the move of the distro (step 3 of the account change), with the start tasks of the account that owns the distro, and the play stops before any change while a value of the move is missing

## v2.219.0 - 2026-11-19

### Added

* agents: the finance agent reads its share: the claim vault-ro at /vault, read only on the claim and on each mount, in its memory index with polling, and the nine vault tools through the route finance-vault with its key. The finance agent pod restarts once (docs/apps/agent-platform.md, "The vault shares").

## v2.218.0 - 2026-11-19

### Added

* agents: the seed of the finance share, a one-time Job: the secret scanner of CI on the copy of the vault on the state volume (read only), one line for each finding with an id for the owner, and a copy into the empty share only when the owner decided each finding (no link, no config folder of the notes app, no trash, no .git; files 0600); one result line with counts

## v2.217.0 - 2026-11-19

### Added

* agents: a nightly snapshot of the finance share to the Kopia repository of the finance trust domain, read through the claim vault-ro, with the retention of the state volume (docs/operations/backups.md).

## v2.216.0 - 2026-11-19

### Added

* agents: the daily gateway probe of finance also checks the vault route: no key and a random key get a 401, the probe key lists the nine tools and reads the facts of the root of the share only, a write and a move are refused, and a pod that is not the gateway can not reach the vault server (docs/apps/mcp-gateway.md, "The probe").

## v2.215.0 - 2026-11-19

### Added

* agents: the vault server of finance, the one writer of the finance share, on the claim vault-rw in agents-finance, and its route finance-vault on the central MCP gateway with the key of the finance agent and nine file tools. Only the gateway reaches the server, and the server reaches nothing. The gateway now waits 60 s, not 10 s, for the finance app too. The finance agent does not use it yet (docs/apps/agent-platform.md, "The vault server").

## v2.214.0 - 2026-11-19

### Added

* agents: step 4 of the cutover of the main agent: the three Secrets of the owner and the restore Job of the copy of the state, with no vault. The inbox is out again, and no pod starts.
* agents: the main agent gets the progress card tool, and its sessions see each other as on the host. It first runs beside the host agent as a test, with a second bot: the bot token is a placeholder until the owner puts that token in, so no pod starts before it (docs/apps/agent-platform-runbook.md, "The test run beside the host").

## v2.213.0 - 2026-11-19

### Added

* windows: the role windows_wsl_move, step 3 of the account change: the account that owns the distro, its folder, and the tasks of the move window, off on every host

## v2.212.0 - 2026-11-19

### Changed

* Windows hosts, sshd: AllowUsers names each account of windows_sshd_allow_users (default: the account that Ansible logs in as), so a host can allow both accounts while it moves its distro to another account (Design Doc 0004, section 9, step 2). The bootstrap script takes one account or more in -AdminUser, in order, each once, and refuses a name that sshd reads as a pattern or a host. The role and task wsl-host:sshd pass the list, and each refuses a list that does not hold the account that Ansible logs in as. With no list, the config is the same as before.

## v2.211.0 - 2026-11-19

### Changed

* Site 2, Windows host: the encrypted host variables get the values of the account change (Design Doc 0004, section 9): the list of accounts for AllowUsers, the present account, the new account, the folder of the disk file of today, the WSL version of the rehearsal and the password of the administrator account. No role reads a new value yet.

## v2.210.0 - 2026-11-19

### Added

* agents: the agent pod of the main agent at zero replicas, in the form of the finance agent: one Telegram account with the direct chat of the owner and one group (its chat id from a Secret of the owner), web search, the message tool and the built-in tools of the product. No MCP tool, no vault and no scheduled job yet. No pod starts until the steps of the cutover (docs/apps/agent-platform-runbook.md, "The cutover of the main agent").
* agents: the three Secret files of the main agent, not listed until step 4 of its cutover, and the key agents-main at the model gateway (models agents-main and agents-main-embeddings). The search key is a placeholder until the owner makes it at the vendor.

## v2.209.0 - 2026-11-19

### Added

* litellm: the entry agents-main-embeddings, the embeddings of the memory search of the main agent on the model of the host, so no vendor gets that text. No key lists it until the owner adds the key agents-main.

## v2.208.1 - 2026-11-18

### Fixed

* agents: the read-only volumes of the vault shares (vault-ro, in agents-main and agents-finance) mount read only for each pod, with the option ro. The kubelet takes the read-only flag of a PersistentVolume from the pod, not from nfs.readOnly. No pod mounts them yet, and no pod restarts (docs/apps/agent-platform.md, "The vault shares").

## v2.208.0 - 2026-11-18

### Added

* windows: each UDP relay gets a copy for the account that owns the distro, and both accounts may write the logs of the relays while the move runs (off on every host)

## v2.207.0 - 2026-11-18

### Added

* windows: the address task of the LAN bridge gets a copy for the account that owns the distro, and both accounts may write the address file while the move runs (off on every host)

## v2.206.0 - 2026-11-18

### Added

* agents: the volumes and claims of the vault shares, step d of the vault shares. Two static PersistentVolumes for each share (read and write with a hard mount, read only with a soft mount) and their two claims, vault-rw and vault-ro, in agents-main and agents-finance. Each claim binds to its volume at once; no pod mounts them yet, and no pod restarts (docs/apps/agent-platform.md, "The vault shares").

## v2.205.0 - 2026-11-18

### Added

* windows: the watchdog and the keepalive get copies for the account that owns the distro, under their own names, with the phase of the move per host (off on every host); the folder module takes a list of writers, and a task whose state is its own is not started while it is disabled

## v2.204.0 - 2026-11-18

### Added

* nfs-server: the vault share of each trust domain with a vault, step b of the vault shares. Two claims (nfs-vault-main, nfs-vault-finance) and two exports (/vault-main, /vault-finance): read and write for the three nodes of homelab-wsl only, each client squashed to uid 1000. The exports of today keep their ids and settings. The server restarts once (docs/apps/agent-platform.md, "The vault shares").

## v2.203.0 - 2026-11-18

### Changed

* kube-prometheus-stack (homelab-wsl): the scrape of the API server keeps the checks of the two admission policies of NFS volumes (nfs-pod-volumes, nfs-persistent-volumes) with enforcement_action "audit" or "deny", beside the denials of the mover policy. So the count of the volumes they would refuse is in Prometheus while they audit.

## v2.202.0 - 2026-11-18

### Added

* nfs-server: two admission rules list which pods and PersistentVolumes may mount the NFS server of homelab-wsl (nfs-pod-volumes: a namespace, server and exact path for each user of today; nfs-persistent-volumes: the read and write and the read-only volume of each vault share, each with its one claim). They audit and warn only for now; a later change turns them to Deny. A throwaway API server tests the rules (admission/tests/run.sh), and a test checks that each NFS volume in git is on the list (docs/apps/agent-platform.md, "NFS volumes and admission").

## v2.201.0 - 2026-11-18

### Added

* Security, the Windows host check: the check wsl-disk-rules (Design Doc 0004, section 7, row 27), with the severity high, in line 3.3 of the registry for the Windows host type. Each 6 hours as SYSTEM, with no privilege, it opens the disk file of the WSL distro through the open of the move procedure and reads its owner and DACL on that handle. It passes only when the owner is the account that owns the distro, the DACL is protected, and each entry is an allow entry with full control and no flag: one each for SYSTEM, the Administrators and that account, any number for a VM, and at most one for the capability SID of WSL. A missing file and a file that can not be read are each a fail. The check is on for a host from its done switch (wsl_start_unelevated_done), and gives no result before it. The series homelab_security_host_wsl_disk_rules_reason names each rule that the file breaks, from a fixed list. A fail starts SecurityFindingNew.

## v2.200.1 - 2026-11-18

### Fixed

* Windows hosts, the window procedure of the move: each read of the rules, the read of the group and the set of the owner of a file by SYSTEM open the file through one open (TnwksSecurity.Open). It opens the entry at the path itself (FILE_FLAG_OPEN_REPARSE_POINT), with identification only for a server behind the path, and takes it only when it is a file or a directory of a disk, not a reparse point, with one name, and with a final path that is the path itself. Each refusal closes the handle before any rule is read or written. Tests check the flags of the open and each refusal with stand-ins for the calls of Windows.

## v2.200.0 - 2026-11-18

### Added

* Windows hosts, the window procedure of the move: reads of the icon of the distro (shortcut.ico) before each import, for the account of that import, with no delete. Window step 1 reads both folders and stops with nothing changed; after window step 5 no icon may be left in the old folder; before window step 6 the folder of the new account is read again; before way back step 5 the old folder is read, and a fail stops the way back before the import. The read of its attributes takes the entry itself and follows no link: a directory or a link is refused, and its rules are not read. A read passes with no entry, or a plain file with none of the attributes read-only, hidden, system, directory, reparse point and encrypted, no deny, object or conditional entry, and a rule that gives the account of the import the right to write it (and to delete it where its unregister does). Tests use test icons for each read. Window step 7: a process of the present account with no path that SYSTEM can read counts by the names of the WSL commands of Windows too.

## v2.199.1 - 2026-11-18

### Fixed

* CI: the PowerShell tests of security/ (the pwsh mark, run alone as the powershell job runs them) take one pytest-xdist worker for each CPU, so the job stays within its time limit. A run of the other tests, or of both marks, stays in one process, and -n on the command line still decides.

## v2.199.0 - 2026-11-18

### Added

* Windows hosts, the window procedure of the move: before the present account leaves Administrators at window step 7, and again after it, a read as SYSTEM through the API of the Host Compute Service (computecore.dll, HcsEnumerateComputeSystems) that no compute system runs, of any owner or type, read again for a VM that a stop ended (at most 10 reads, 2 seconds apart); then the check that no process of the WSL package of the present account runs, by its image path in the install folder of the package or a WSL command of Windows in System32. A fail before the leave sends the window back while the account is still a member; a fail after it sends the window back, and way back step 1 puts the account back. The check is on with no key; only a config of the rehearsal may turn it off (vm_check: false), as the host's own distro runs during a rehearsal. A test shows that each mode of the procedure, the boot run and a forward run that goes back among them, runs the group step of the way back with a config that is not the rehearsal's.

## v2.198.1 - 2026-11-18

### Fixed

* Windows hosts, the window procedure of the move: the fail line of each step that runs a task of an account (the stop, the unregister and the import of the window, the unregister and the import back of the way back) holds the exit code of the task and the error text of its command from the result of this run, or says that there is no result of this run. A step takes the result of a task of an account only from a run that ended in this run, with a time from the start of the run to the moment of the read. Each fail line is one line and bounded, as is the line of a task with its result. The checks of the rehearsal read each line of the procedure log by its start. Tests show that a result of an earlier run, a task that starts and never runs, and a start that Task Scheduler refuses each fail their step with that text.

## v2.198.0 - 2026-11-18

### Added

* agents: step 2 of the move of the main agent: the snapshot policy and schedule of its state volume, to the backup repository agents-main. The first snapshot runs at once, of the empty volume.

## v2.197.0 - 2026-11-18

### Changed

* Windows hosts, the rehearsal of the move: the rehearsal ended, and its switch (wsl_move_rehearsal) is off on the site 2 host until the next rehearsal. A run of the playbook no longer includes the role there. The check play of the rehearsal now says of each host with the switch off that it checked nothing there, and fails when no host of the run has the switch on; after a rehearsal, -e wsl_move_rehearsal=true gives the switch for one run.

## v2.196.0 - 2026-11-18

### Added

* Backups: the ClusterRepository agents-main, with the grant of agents-main only. Kopia creates the repository at its first bootstrap, with the password of kopiur-repository-agents-main.

## v2.195.0 - 2026-11-18

### Added

* Backups: the session refresher of the main repository runs (its role and profile in the wsl cluster settings, and its directory listed for Flux). The ClusterRepository comes in the next step.

## v2.194.1 - 2026-11-18

### Fixed

* Windows hosts, the rehearsal of the move: the stops of the procedure at setup give their test config a boot request path of its own, in the test folder. Before, that path was the one in the state folder of the rehearsal, so with a boot request there the boot cases of the stops would read it, could take an account out of Administrators, and would remove it at their end. No path of the test config is now in the state folder.

## v2.194.0 - 2026-11-18

### Added

* Backups: the directory of the backup repository of the main trust domain (kopiur-system/agents-main-repository: its refresher, its RBAC, its session Secret with placeholders, and its ClusterRepository agents-main with the grant of agents-main), in git and not listed for Flux, and the two settings keys RA_AGENTS_MAIN_BACKUPS_* as marked placeholders. The two SOPS files, the session, the repository and the backup policy of the main agent come in later steps, in the order of docs/operations/backups.md. A test holds each repository of a trust domain to its Terraform entry and to that order.

## v2.193.0 - 2026-11-18

### Added

* Backups: the role and the prefix of the backup repository of the main trust domain (entry agents-main of rolesanywhere_backups_prefixed, prefix kopiur-main/, exclusive to its role in the bucket policy), step 1 of its repository. The certificate, the password, the session and the repository come in later steps, in the order of docs/operations/backups.md, "The main repository".

## v2.192.0 - 2026-11-18

### Added

* Windows hosts, the rehearsal of the move: a boot run of the group test. The phase interrupt with -e wsl_move_rehearsal_boot_group_steps=true writes a boot request after its window, and the boot run then takes the group steps and the group test from it, for that one run: A joins Administrators at way back step 1, after the restart, and the end of the run takes it out whatever the result, after A's stop task ended a VM that the import back started. A boot run after a power loss takes A out first. The procedure refuses the group test with the restart on, with a config of the rehearsal, group steps and a group test that are not equal (in each mode, from a request or from the config), and a boot request that is not two equal booleans; only the boot mode reads the boot request. The phase after-boot checks this case with the same switch, removes an icon of the shortcut that A does not own, compares the count of the VM processes with the baseline, starts A's start task and reads A's tokens. The check play accepts the group moments of such a boot run.

## v2.191.0 - 2026-11-18

### Added

* agents: step 1 of the move of the main agent: the state volume of agents-main and its inbox pod, on the node of the agent pods, with no product code, no secret and no network. The backup policy of the volume is in git and not applied until the backup repository agents-main exists and is Ready; the network policy of the backup movers of agents-main selects no pod until then. The runbook has a draft of the cutover of the main agent: Telegram first, Signal later with its own go, and the steps that wait for the owner

## v2.190.1 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the phase wayback takes a switch for its group steps (wsl_move_rehearsal_wayback_group_steps, on by default). With it off, the way back runs as a standard A, as the boot run does, and the phase also ends a started window that did not end. Before any change, the phase reads that no run of the window task or of the boot task goes on, and stops with nothing changed when one does. Before A imports back as a standard account, the play removes an icon of the shortcut in A's folder that A does not own, because WSL writes that icon as the importing account and a standard account can not replace an icon that the Administrators own. The phase interrupt reads that icon first and stops when A does not own it.

## v2.190.0 - 2026-11-17

### Changed

* agents: the daily heartbeat check (agent-heartbeat-check, 06:33 UTC) checks the finance agent too: SERVICES is openclaw-agents-pilot,openclaw-agents-finance. Each service gets its own tries and its own log line; one missing service fails the run and fires AgentHeartbeatMissing, and the line names the service. The docs say how to read that line and that a new agent joins the list after its first heartbeat is in Tempo

## v2.189.10 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the phase after-boot reads the accounts of the rehearsal before its read of A's disk file, which needs their SIDs. It also checks the run of the boot task right after its read of the log, so a boot run that did not end the way back stops the phase before any task of A or B starts. A new static test walks each phase, and the check play, in a run and in a check run, and fails when a task reads a fact or a result of the role that no earlier task of that phase sets for sure.

## v2.189.9 - 2026-11-17

### Fixed

* model-bridge: image 0.2.7, a call after a model call of the engine that no caller waits for is rebuilt at once and no longer waits for the call timeout (it also brings the releases 0.2.4 to 0.2.6)

## v2.189.8 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: window step 1 also stops, with nothing changed, on a disk file with a rule that the check of the way back refuses (a deny rule, explicit or inherited; more than one rule of the capability of the VM; an explicit rule of a VM SID or a capability SID that is not in WSL's form); what a folder gives a file names the file's own group for CREATOR GROUP; the read of the live parts is one of the role's scripts with its SHA-256, and each read copies it first; a failed write of the older form of A's disk file puts its owner back; the message of a copy that differs in the middle of a window says to end it with the release that started it. The account task strip-rules writes the rules of its disk file with .NET and an object that has the rules section only, so a standard account with no privilege can write them (Set-Acl tried to write the audit section too); an error that a step of the account task does not handle ends it with exit 1 and a result that holds the text of the error. The stops of the procedure keep a line on stderr of their powershell.exe as text and make their test folder inside the try; each read of a log or state line takes a line with no time or no text as empty, so a text over two lines breaks no read and no check; and the model of the output of win_powershell in the tests gives an enum, a date and an enumerable that is not a list as the module does, and a script that writes an error record fails its test.

## v2.189.7 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the phase wayback can leave out its stated case (B removes SYSTEM and the Administrators from the rules of its disk file) for one run, with -e wsl_move_rehearsal_wayback_strip_case=false; by default the case runs. The tests of the check that a task can not start also hold a run that exits 1 and writes a result, and the docs row of the phase says that the inherited rules come from the folder.

## v2.189.6 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the check that a task can not start also passes when the task shows no new run and no result of this run, as for a task that ran well in an earlier window and keeps the last result 0 of that run. Before, it held only for a task that never ran or one that Windows refused at the start.

## v2.189.5 - 2026-11-17

### Fixed

* agents: one merge gives one rollout of an agent pod (pilot and finance): the config and the scripts are ConfigMaps with a hash in their names, in the Flux Kustomization of the pod, and Reloader watches the Secrets only; the official plugins step prints the reason of a failure (OPENCLAW_DEBUG=1); the docs say what a rollout costs, and how to turn the scheduled jobs off before a revert

## v2.189.4 - 2026-11-17

### Fixed

* Rehearsal of the move: each phase takes the scripts, configs and tasks of the role from one task file, refreshed only with no started window and compared by SHA-256 before each run of the procedure; the compare against the saved set takes the owner, the protection and the explicit rules, and the play reads apart whether the inherited rules of a disk file are those that its folder gives (Windows' own inheritance function); the checks allow the capability SID of the VM and the four-part VM SID only as allow rules with full control, and refuse deny rules; window step 1 stops on a disk file without the inherited rules of its folder; A reads the folder of its disk file

## v2.189.3 - 2026-11-17

### Fixed

* Rehearsal of the move: the new account owns its moved disk file, from two role values; the procedure reads and writes file rules with the privileges of SYSTEM and restores the saved rules after the move back; the checks allow the rules of a VM only; the window phase runs again after a way back; new stated cases for an older disk file, at setup and at the start of each window, and a file that grants SYSTEM nothing

## v2.189.2 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the script in the distro goes to a new private file from mktemp, a command line too long for Windows does not run, a key that the check reads twice reads as no value (a count and one text in the result), the result of import-rootfs says whether it imported, and a test finds each -c flag of the Windows roles in any form. The stops of the procedure read an empty state file, take their config from the play, and remove their test folder also when a case fails; the way back reads the VM processes of the baseline in the form that the play keeps; the read of the boot runs keeps each run as a list; a check of after-boot is a text again; no path to a script has a doubled backslash; and new tests run the scripts of the role and feed the play's checks with what they give. The docs state what is left of the limits of this way for the real window.

## v2.189.1 - 2026-11-17

### Fixed

* Windows hosts, the rehearsal of the move: the account script passes each shell script to wsl.exe as base64 in one fixed command, so no quote or backslash of the text is lost to the argument rules of Windows PowerShell 5.1; it writes each file in the distro with a newline at its end, reads each value back by its key, and the setup asserts the SHA-256 of each written file. A second setup over the distro of A writes its files again. Each stop step of the window procedure passes only with a shutdown result of its own run, the way back compares the VM processes with the baseline by process ID and start time, the setup stops first when the controller cache has no root file system, the phase command of the docs runs the controller play too (--limit 'localhost,WSL-02'), and the comments on the worst case, the file read and the debug privilege are correct.

## v2.189.0 - 2026-11-17

### Added

* Windows hosts: the rehearsal of the move of a distro to another account (role windows_wsl_move_rehearsal, site 2 only, Design Doc 0004, section 9, step 0). Two temporary standard accounts and a small distro of their own run the scripts of the move window: the procedure as SYSTEM, with its forward steps, its way back and its boot task, and the stop, unregister and import tasks of each account. Each phase runs only when given by hand, and a restart needs the owner's go. The scripts refuse any name or path outside the rehearsal, and the live distro by name. A check play reads the groups, each moment in Administrators and the live parts, and the exit check after the removal. The task module takes keep_task_enabled_state, off by default, so a start task keeps the state that the window gives it (docs/wsl/windows-ansible.md, "The rehearsal of the move").

## v2.188.0 - 2026-11-17

### Added

* Agent platform: the MCP gateway (agentgateway 1.7.0, standalone, one config file in git, no database, no UI), shared by all trust domains in `ai`, with one route for each domain that has a tool. Each MCP call of an agent goes through it: it checks the key of the agent (a hash in the config, the value in the Secret of the agent), lets the agent see and call only the tools that its rule names, and sends the call on to the MCP server of the domain. Deny by default: no key or an unknown key gets a 401, and a tool off the rule is refused before it reaches the server. The rule of finance names the 73 kept tools of the MCP server of the finance app, from a dump of its pinned image, and a test fails when the image, the dump, the rule and the agent's filter differ. The MCP server of the finance app now takes the gateway only. One log line for each request with the client, the tool and the status, never the arguments; metrics to Prometheus; a daily probe with two keys of its own; 7 days of release age and a review for each update. The keys are placeholders until the owner's values step (docs/apps/mcp-gateway.md).

## v2.187.0 - 2026-11-17

### Added

* Agent platform: the finance app as a tool of the finance agent, read and write and never delete. A proxy in agents-finance holds the token of the agent at the app and lets through only an allow list of calls (GET, POST and PUT on the paths of the kept tools; each delete, trigger, rule write, export, attachment and setting refused). The MCP server of the app (fireflyiii-mcp 1.0.1, pinned by digest, 7 days of release age and a review for each update) calls the app through it with no token, and the sandboxes of the agent read through its read port, which lets through no write and is the only port of it that their network policy lets them reach, with no credential. The proxy drops or refuses a method override and lets through a write only with a JSON body, and the two pods resolve one name each. The agent filters and denies the same tools. A daily probe tests both clients of the proxy and the proxy itself, and a daily check tests the DNS rule. The token is a placeholder until the owner puts it in (docs/apps/agent-platform.md, "The finance app").

## v2.186.0 - 2026-11-17

### Added

* Backups: the ClusterRepository agents-finance (prefix kopiur-finance/), which grants the finance trust domain. No policy uses it yet.

### Fixed

* Windows: the write check of windows-rehearsal-check.yml reads the one answer line of the write test, so a warning that wsl.exe writes to stderr before or after it no longer fails a refusal. Two answers still fail.

## v2.185.2 - 2026-11-17

### Fixed

* CI: the summary of the hosts workflow shows a host with no recap line as "did not run" instead of a count of ok 0 and failed 1. ansible-playbook stops before wsl-distro.yml when the play of windows-host.yml ends with a failure, so the distro of a failed Windows host did not run. The drift metrics still count it as failed, and the run still fails.

## v2.185.1 - 2026-11-17

### Fixed

* Windows: a later run of the rehearsal removal runs no task of the temporary account when nothing of it is left to stop (no start task running, no process of the account, no distro in the list in its hive), so it does not load the profile again. When the profile stays loaded, the removal stops with a message that says what stays and to run it again once the profile unloads, at the latest after the next restart of the host.

## v2.185.0 - 2026-11-17

### Added

* Agent platform: web search (with a key of its own) and the notes vault (seeded into its state volume, read through its memory search, counted by the restore test) for the finance agent, in git and not applied yet. The steps of the owner are in docs/apps/agent-platform.md, "The finance agent".

## v2.184.0 - 2026-11-17

### Added

* Backups: the session refresher of the finance repository runs (its role and profile in the wsl cluster settings, and its directory listed for Flux). The ClusterRepository comes in the next step.

## v2.183.0 - 2026-11-16

### Removed

* Windows: the rehearsal of the account change on WSL-02 is removed (windows_wsl_rehearsal, state absent). A task of the temporary account, registered like the others (s4u_user, as SYSTEM), stops and unregisters its distro and shuts down its own VM; the play then removes its tasks, its profile, its batch right and its deny rights, the value that hides its tile, the account and its folder. windows-rehearsal-check.yml reads the exit check.

## v2.182.0 - 2026-11-16

### Added

* Agent platform: a scaffold of the finance agent in `agents-finance` (its config, the scripts of the pilot and its network policy; the Deployment at zero replicas and the state volume are in git and not applied), an embedding entry `agents-finance-embeddings` on the model gateway, and a template of its restore test.
* Backups: a Kopia repository of its own for the finance trust domain (prefix `kopiur-finance/`, its own role, certificate, password and refresher), the deny of the bucket policy for that prefix, and the mover policy and backup policy of the finance agent. The refresher, the repository and the policy are applied in later steps, in the order of docs/operations/backups.md.

### Changed

* Agent platform: the sandbox-start step of each agent pod reads the address of its own sandbox gateway from its scripts ConfigMap, not from the script, and logs one line when the gateway stops or starts to answer.

## v2.181.0 - 2026-11-16

### Changed

* Agent platform alerts: `AgentInstructionCheckStale` and `AgentMemoryIndexFailed` count each trust domain with an agent pod, not the pilot only. A trust domain with no agent pod, or one at zero replicas, never fires them.

## v2.180.1 - 2026-11-16

### Fixed

* Windows: the tasks of the rehearsal account register. Microsoft asks an administrator, SYSTEM included, for the password of a different account to register an S4U task for it. With s4u_user, tnwks_win_scheduled_task now makes a new random password on the host, sets it on the account, registers the task with it and drops it; it does so only when the task must be registered, never in check mode, and the password is in no argument, result, diff or failure text. Only for an account whose password nobody needs: the temporary account of the rehearsal. The module refuses, and changes nothing, for a member of Administrators, an account whose Description is not the required s4u_description, the account of its own process, and an account with an interactive, network or remote logon session open. No cmdlet takes the plain password. The probe and the import name a task that fails to log on at its start.

## v2.180.0 - 2026-11-16

### Changed

* Renovate review: the repository variable `RENOVATE_REVIEW_ROUTE` is `platform`, so each review goes to the run receiver of the workflow agents and its answer is one comment on the pull request. The hook of the host gets no review while the variable is `platform`; setting it to `host` again is the way back.

## v2.179.1 - 2026-11-16

### Fixed

* Windows: the tasks of the rehearsal account register. The module tnwks_win_scheduled_task takes s4u_user, which registers an S4U task for another account through the Schedule.Service object with that user, no password and the S4U logon type. Each task of the role windows_wsl_rehearsal and of the rehearsal check that registers, starts or stops a task of the account runs as SYSTEM (become, runas), since the Task Scheduler refuses that registration to the network logon of the SSH session; every other Windows task keeps become off. A failed registration names each exception of the chain with its HResult, in both paths.

## v2.179.0 - 2026-11-16

### Added

* renovate-review.yaml: a second review job that asks the run receiver of the workflow agents for the review (`POST /runs`), with the retry rule of a caller: the key `renovate-review-<pr>-<sha7>-<n>`, a new attempt only after a failed or timed out answer, and 3 attempts at the most for one head over all the runs. It runs only when the repository variable `RENOVATE_REVIEW_ROUTE` is `platform`; until then each review goes to the hook of the host, as before.

## v2.178.0 - 2026-11-16

### Added

* GitHub settings: the environment `run-receiver` (deployments from `main` only) for the token of the run receiver, and the repository variable `RENOVATE_REVIEW_ROUTE` at `host`, which keeps each Renovate review on the hook of the host until the owner changes it to `platform`. The docs of the review describe the two routes, the move and its way back.

## v2.177.1 - 2026-11-16

### Fixed

* Windows: the role windows_wsl_rehearsal makes its temporary account with a description of 48 characters at most, the limit of New-LocalUser in Windows PowerShell 5.1, from the new default wsl_rehearsal_account_description. A warning that wsl.exe or diskpart writes to stderr stays text in the result of the step and no longer stops it.

## v2.177.0 - 2026-11-16

### Added

* Windows: the role windows_wsl_rehearsal, on WSL-02 only (wsl_rehearsal): a temporary standard account with a distro of its own, imported from a pinned Alpine root file system and started from its own S4U tasks with no elevation, and the play windows-rehearsal-check.yml that reads its checks.

## v2.176.0 - 2026-11-16

### Changed

* Windows hosts: each folder of a role under C:\ProgramData lets only SYSTEM and the Administrators make or change files, and Users read (tnwks_win_dir_acl). At each run, each item below takes the owner Administrators and the rules of the folder; the log and address folders keep their own rules. A folder that no role owns, listed in windows_locked_dirs, is for SYSTEM and the Administrators only (readers: none).

## v2.175.1 - 2026-11-16

### Fixed

* Security: the filter of the aggregators and the reader of the API checks now read the router's version line in the form that the syslog source gives (the prefix as the tag, appname, and the identity and version in message). The filter keeps that line out of the security stream routeros, and the job finds it in the Loki of homelab-wsl-02 (its line filter has no space after the prefix). With no line in 3 hours, the job says so in its log.

## v2.175.0 - 2026-11-16

### Changed

* The AWS runs of Prowler have the memory limit of their measured peak and 25 %, and a request of 704 MiB, the highest working set rounded up. The two AWS systems list prowler as a source, so SecurityResultLate fires when a run has no result for 36 hours.

## v2.174.0 - 2026-11-16

### Changed

* The two AWS runs of Prowler run at 03:17 and 05:17 UTC again, after their run of one day.

## v2.173.0 - 2026-11-16

### Added

* github: a main ruleset on the agent image repository

## v2.172.0 - 2026-11-16

### Added

* Security: the router logs its RouterOS version each hour to the host of homelab-wsl-02 too (a scheduler and a logging rule in Terraform, the syslog relay on WSL-02 and its distro), and the API checks read the version lines of the last 3 hours from that site's Loki. The lines must agree, and agree with the Prometheus of homelab-wsl when it answers; with no line, that Prometheus decides as before. The aggregators keep the line out of the security stream routeros.

## v2.171.3 - 2026-11-16

### Fixed

* logs: the platform log agent keeps its read positions on the node (/var/lib/vector-agent-platform), as the audit reader does, so a restart no longer sends each line of the pods it selects to Loki again with a new time

## v2.171.2 - 2026-11-16

### Fixed

* alerts: Alertmanager drops KubeJobFailed for the run jobs and the four CronJobs of the agent platform, which have alerts of their own that resolve with their cause, so an old failed Job no longer keeps a group open in the alert channel; any other failed Job still reaches it, and a test checks each route

## v2.171.1 - 2026-11-16

### Fixed

* Windows hosts: the scheduled task module reads a task with the run level LeastPrivilege as unchanged. Export-ScheduledTask leaves out the RunLevel element for that default, so each check and the nightly drift run reported such a task as changed, and each apply registered it again.

## v2.171.0 - 2026-11-16

### Changed

* The two AWS runs of Prowler run once today at 08:47 and 09:47 UTC, ahead of the night. A second change sets them back to 03:17 and 05:17 UTC.

## v2.170.1 - 2026-11-16

### Fixed

* ci: a manifest change no longer waits 10 minutes for the observability checks. promtool on the generated rule tests and the PowerShell tests are their own jobs, which run only when observability/, security/ or the host check roles changed, and the rule tests run in shards, one promtool per core

## v2.170.0 - 2026-11-16

### Changed

* agents-workflows: the CronJob workflow-providers runs the providers command of the image of the workflow agents, which its CI tests, in place of the providers script and the GitHub App token script of this repo. The steps, the log lines and the exit codes stay the same.

## v2.169.4 - 2026-11-16

### Fixed

* Alerting: Telegram answered ENTITIES_TOO_LONG for the messages of SecurityResultLate, two alerts each with a graph link of about 5100 characters (its whole expression). The Telegram message now has one graph link, on the first alert, up to 1500 characters in a message of one alert and 1000 in a message of more; the text and the other links of the first three alerts of a group only, and the labels of the next five; at most 1700 characters of link text. The bounds are chosen from a measured delivered message (a graph link of 1444 characters, 1643 of link text) and the measured refused one (10460), not from a documented limit. A test renders each alert of the repository through the template with amtool and checks the tags, the number of entities, the text length, the size and the links.

## v2.169.3 - 2026-11-16

### Fixed

* Each Prowler run of AWS runs one process of Prowler for each service of the scan list, and joins their records into one OCSF file. A process holds one service at a time, and a run in which a part fails leaves no file.

## v2.169.2 - 2026-11-16

### Security

* agents-workflows: the admission policy of the run jobs pins the run job container to the entrypoint of the image with the one argument run-job (no command, lifecycle hook or probe), and a new policy, workflow-run-job-updates, lets an update of a run Job by the run receiver change only its two annotations (the kept answer and the check of the Sandbox record). Both bind the account of the receiver only. A test harness (admission/tests/run.sh) runs them on a throwaway API server in containers.

## v2.169.1 - 2026-11-16

### Fixed

* terraform: the bucket policy of an exclusive backup prefix did not apply, because S3 refuses the s3:prefix condition on s3:ListBucketMultipartUploads. The list deny now names ListBucket and ListBucketVersions only.

## v2.169.0 - 2026-11-16

### Changed

* Windows hosts: a per-host switch, wsl_start_unelevated (on for WSL-02 first), runs each task that starts a process in the WSL distro with no elevation, and moves the steps that need admin rights to tasks that start none: tnwks-wsl-service (SYSTEM) for the WSL service, and tnwks-lan-bridge-sync as SYSTEM with the VM address from the new task tnwks-lan-bridge-ip. The compaction no longer starts the distro itself under the switch. No elevated client creates the WSL VM or starts a process in a distro, and each directory that a task with no elevation writes is made by a new module, tnwks_win_dir_acl, which lets the account make and change files there but not change the directory itself. The services of a distro take the change at its next start, a step by hand with a runbook that stops WSL with wsl --shutdown (docs/wsl/windows-ansible.md). A second switch, wsl_start_unelevated_done, goes on after that step and its read, and only then can the write test of the distro fail its play.

## v2.168.2 - 2026-11-16

### Security

* terraform: a backup prefix of rolesanywhere_backups_prefixed can be exclusive: a bucket policy denies its objects, and a list under it, to every principal but its own role and the break-glass roles. kopiur-agents/ is exclusive, with the AdministratorAccess role of IAM Identity Center as break-glass.

## v2.168.1 - 2026-11-16

### Fixed

* Security: the relay of the WSL distro host check also refuses a document that has more than one name (a hard link). The task that resets the files of C:\ProgramData\tnwks-host-check accepts SYSTEM as their owner, so the relay log that SYSTEM makes there is no change for a check run. The security README describes the inbox rules, the relay log and the checks of the relay as they are.

## v2.168.0 - 2026-11-16

### Added

* Security: the host check of each WSL distro gives the errno of each try of the write test as a series, and the host check of each Windows host counts the files of the write test in its textfile directory.

### Changed

* Security: the host check of each WSL distro writes a JSON document into an inbox, C:\ProgramData\tnwks-host-check-distro, where the account of the distro may make and change files but not change the folder itself. A relay on its Windows host, a SYSTEM task each hour, checks the document and writes the .prom file of the distro; a document that does not fit, a repeated series, or a link on the way gives no result. The relay logs each run to C:\ProgramData\tnwks-host-check\relay.log. The distro account loses its right on the textfile directory, and its directory wsl-distro goes.

## v2.167.0 - 2026-11-15

### Added

* Security: the host checks of each Windows host and each WSL distro add the check updates-held, for a held package or a hidden update that is not optional, older than 14 days (severity high). In a distro, each package has one clock whether it waits, is held or is phased; an upgrade that a run sees first is dated by the Date of its package list (by its Label), read before the simulations of the last run with a result, or counts as old with no such Date; and only a run with a result writes the state file.

### Fixed

* Security: the host check of each WSL distro reads the answer of the write test of root only from a regular file, and opens it without waiting, so a FIFO in its place is "not done" at once and does not hold the run.

## v2.166.1 - 2026-11-15

### Fixed

* security: a Trivy scan reads the layers of an image one at a time (scan.parallel 1), not 5, so a scan container of a large image no longer reaches its limit of 512 MiB and is killed with no report; the limit stays

## v2.166.0 - 2026-11-15

### Changed

* Security: the check of the Defender signatures of each Windows host and the MFA check of Terraform Cloud have the severity high, so a new fail of either starts SecurityFindingNew, as Design Doc 0004, section 5.8, selects.

## v2.165.0 - 2026-11-15

### Added

* Security: the host check of each WSL distro first tries to make a file in the textfile directory of its host, as root (a step of the service before the check) and as the distro user. Only a refusal by Windows for root is the pass; a write, a missing directory or no answer of root is the failed query textfile-write. The role runs the same tries and prints each answer with its uid.

## v2.164.0 - 2026-11-15

### Added

* Security: homelab-wsl-02 scrapes the security series of both Windows hosts itself (job windows-exporter-security), in place of the federation of the host check through homelab-wsl. homelab-wsl keeps them with the label standby, and SecurityFindingNew fires there for them only while homelab-wsl-02 does not scrape their host. SecurityHostUnreachable fires when homelab-wsl-02 can not scrape the host of site 1 for 5 minutes, and two inhibit rules hold the late results behind that site (behind_site in systems.yaml) and PeerSiteUnreachable of that site while it fires.

## v2.163.0 - 2026-11-15

### Added

* DESKTOP-HKE05KI's windows_exporter and smartctl_exporter also admit WSL-02's address, so homelab-wsl-02's Prometheus can scrape the security series of the site 1 host over the LAN (`windows_monitoring_remote_extra`, as WSL-02 has for the other way).

## v2.162.1 - 2026-11-15

### Security

* kopiur: the shared repository no longer allows agents-pilot, now that the old pilot policy agent-state is gone; its snapshots stay there under their kopia identity.

## v2.162.0 - 2026-11-15

### Changed

* security: the memory limit of the Trivy Operator raises from 512 to 640 MiB on both sites, with GOMEMLIMIT at 576 MiB (90%): on homelab-wsl the first cycle peaked at 473 MiB, under 8% below the old limit

## v2.161.3 - 2026-11-15

### Fixed

* kopiur: the shared repository allows agents-pilot again until the old pilot policy agent-state finishes its delete, which the admission webhook refuses without the grant. The docs give the two-step order for moving a trust domain to another repository.

## v2.161.2 - 2026-11-15

### Fixed

* security: a Trivy report of an image holds its critical vulnerabilities only, by an ignore policy in the scan containers, so the report of an image with many fixed vulnerabilities fits in one object of the API server ("etcdserver: request is too large"); trivy.severity keeps every severity, which the compliance report reads

## v2.161.1 - 2026-11-15

### Fixed

* security: Trivy Operator keeps the scan cache of each scan in memory, so the containers of one scan job no longer stop on the lock of the file cache ("cache may be in use by another process: timeout") and leave their images with no report; the vulnerability databases stay on the volume. The containers of a job now scan at the same time: the memory of a job is an estimate until the first cycle measures it

## v2.161.0 - 2026-11-15

### Changed

* security: homelab-wsl lists `trivy` in its sources, after its first result, so SecurityResultLate watches Trivy Operator there. A pending source in the test of the sources of a cluster now has a last day and must be reached, and the federation test covers the series of `trivy` from homelab-wsl and the accepted findings of `trivy` on homelab-wsl

## v2.160.0 - 2026-11-15

### Added

* security: Trivy Operator on homelab-wsl, with the values of homelab-wsl-02. `peer-federate` of homelab-wsl-02 brings the two series of the registry of `trivy` from homelab-wsl, and `peer-federate` of homelab-wsl brings the accepted findings of `trivy` from homelab-wsl-02. The limits are those of homelab-wsl-02, where a full cycle peaked at 316 MiB of 512 MiB for the operator and 97 MiB for the containers of one scan job. homelab-wsl lists `trivy` in its sources in a later pull request, after its first result, so the late alert does not fire before the first scans; a test names the pending pair until then

## v2.159.2 - 2026-11-15

### Fixed

* agents-workflows: a Sandbox record that the sandbox gateway left after a delete is now seen and removed. The run receiver can list Sandbox records, to check the record of each run after its end; the sweep runs as its own service account workflow-sweep with list and delete on Sandbox records, an admission policy (workflow-sweep-deletes) holds its deletes to run records, and its own network policy adds the API server. The run jobs keep no token and the gateway as their only egress.

## v2.159.1 - 2026-11-15

### Security

* kopiur: the agent trust domains back up to a Kopia repository of their own (ClusterRepository agents, prefix kopiur-agents/, its own password and role). The pilot agent policy is now agent-state-v2; the snapshots of agent-state stay in the shared repository, which no longer allows agents-pilot. New alert AgentBackupRepositoryNotReady for a repository of the trust domains that never gets Ready.

## v2.159.0 - 2026-11-15

### Added

* kopiur: the credentials of a Kopia repository for the agent trust domains (homelab-wsl): its own password, and a refresher that turns its own certificate into an S3 session for the role kept to kopiur-agents/

## v2.158.1 - 2026-11-15

### Fixed

* ci: the observability contracts job has 25 minutes instead of 15, since its rule tests alone take 6 to 9 minutes on a hosted runner and the job reached 11.5 minutes on main

## v2.158.0 - 2026-11-15

### Added

* terraform: a Roles Anywhere backup role and profile kept to one prefix of the backup bucket (list, read, write and delete under it, nothing else), with its own certificate CN, for the Kopia repository of the agent trust domains

## v2.157.0 - 2026-11-15

### Added

* security: the alert SecurityImagesScannedByTag (warning) fires when containers on a cluster with Trivy Operator have matched their vulnerability report by reference only, not by digest, for 7 days: the tag moved after the node pulled it, so the report is of another image; restart the workload or pin a digest. An entry of the accepted list with the check images-scanned-by-tag mutes it for the cluster

### Fixed

* security: a vulnerability report of Trivy Operator counts for a running container by its digest, or, when no report has that digest, by the same namespace, container and image reference, so an image whose pod and report show different digests of the same reference (a tag that moved, or an image index and a platform image) is not counted as not scanned, and its critical vulnerabilities count once in image-vulnerabilities (when two reports have the reference and neither has the running digest, the one with the most critical vulnerabilities); the security board shows the number of containers matched by reference only

## v2.156.3 - 2026-11-15

### Fixed

* agents: the pilot config names no Brave plugin path any more (the plugin is a verified official install from the agent image since 0.4.0), so the gateway logs no load path warning at each start

## v2.156.2 - 2026-11-15

### Security

* agents: the pilot agent loads only the plugins that it names in plugins.allow (brave, diagnostics-otel, memory-core, openshell, telegram), not each plugin that the product finds in its state directory or bundles

## v2.156.1 - 2026-11-15

### Fixed

* agents: web search works in the sandboxed sessions of the pilot agent: the Brave plugin is a verified official install from the agent image 0.4.0 (the official-plugins init container, which installs it again at each start and stops the start on a plugin in the state that the image did not put there), not a plugin from plugins.load.paths, which a sandboxed session refuses

## v2.156.0 - 2026-11-15

### Added

* security: the router lists `api-check` in its sources, now that the API checks have its first result on homelab-wsl-02, so `SecurityResultLate` watches it

## v2.155.0 - 2026-11-15

### Added

* github: the client ID of the release App on the agent image repository, for its releases

## v2.154.2 - 2026-11-15

### Fixed

* security: each Prowler run of an AWS account has a memory limit of 1536 MiB and a request of 1024 MiB (was 768 and 512): the first runs ended OOMKilled, as Prowler takes about 725 MiB before it keeps any resource; the README of prowler has the measure and the ways to bring the peak down, and the budget of homelab-wsl-02 counts the new limit

## v2.154.1 - 2026-11-15

### Fixed

* agents: the sandbox probe removes a Sandbox record of its own name that an earlier run left before it creates its sandbox, and fails a run whose own record is still there at its end, so a delete that the sandbox gateway answered and did not do no longer blocks the next runs

## v2.154.0 - 2026-11-15

### Added

* agents: alerts when the memory index step of the pilot fails at a start, and when the admission rule refuses a ConfigMap write of a backup mover in a trust domain (homelab-wsl keeps that one API server counter)

## v2.153.0 - 2026-11-15

### Added

* agents: web search for the pilot agent through the Brave Search API, with its key for the agent container only

## v2.152.0 - 2026-11-15

### Changed

* github: secret scanning and push protection on the agent image repository

## v2.151.0 - 2026-11-15

### Changed

* github: the agent image repository is public

## v2.150.2 - 2026-11-15

### Fixed

* agents: the pilot pod rebuilds a stale memory index at each start (an init container after doctor), so a new embedding model needs no step by hand

## v2.150.1 - 2026-11-14

### Security

* privacy: bin/privacy-check reads the denylist in two forms, the plain list and one opaque line that `bin/privacy-check --encode` makes from it; a value that reads as neither stops the check. Hits print as "hit: <where>" with every term in it replaced by "[term]", case is ignored outside ASCII too whatever the locale, paths print as they are rather than as escapes, and a failed search stops the check. task privacy:sync gives a repository the opaque line once its bin/privacy-check reads it and its comment check pins the fixed shared workflow, and the plain list until then, and says which. Tests in .github/scripts/test_privacy_terms.py.

## v2.150.0 - 2026-11-14

### Removed

* tools: the runner scale set of the agent image repo, which goes public; its jobs run on GitHub-hosted runners

## v2.149.0 - 2026-11-14

### Added

* ai: memory search for the pilot agent. Its embeddings come from a new entry of the model gateway, agents-pilot-embeddings, on the Ollama of the host (docs/apps/agent-platform.md).

## v2.148.1 - 2026-11-14

### Security

* agents: an admission rule refuses each ConfigMap write of a backup mover in the namespaces of the agent trust domains

## v2.148.0 - 2026-11-14

### Changed

* github: Owner label is a required check of the main ruleset, from GitHub Actions. An impact/high or impact/critical PR merges only with the label of the owner (docs/operations/renovate.md).

## v2.147.0 - 2026-11-14

### Added

* ci: the Owner label check (.github/scripts/owner-label-check.py, with its tests). It passes an impact/high PR only when the owner added owner/review, and an impact/critical PR only when the owner added owner/approved, after the push of the head commit. A label from a bot, a GitHub App or a workflow token fails it. Every other PR passes, so the automerge tiers keep merging. The workflow that runs it and the ruleset entry come from the owner (docs/operations/renovate.md).

## v2.146.0 - 2026-11-14

### Added

* ai: a runbook of the agent platform (docs/apps/agent-platform-runbook.md), with a section for each of its alerts, the restore of the state of an agent, the fast stop of the workflow agent, the move to Bedrock by hand and the steps at a limit of the Claude plan. Each rule of the platform links to its own section, and a test checks that each runbook link into this repository has its section

## v2.145.0 - 2026-11-14

### Added

* security: both Windows hosts and both WSL distros list `host-check` in their sources, now that each has its first result on homelab-wsl-02, so `SecurityResultLate` watches them

## v2.144.0 - 2026-11-14

### Added

* security: the host check in each WSL distro (Ansible role `wsl_host_check`, source `host-check`). A systemd timer simulates an upgrade with apt-get every 6 hours and writes the result into a directory of the Windows host for its windows_exporter. An upgrade fails the check after it has waited 14 days. The result carries the severity high. The age of the lists is the oldest list of the updates and the security fixes of the distribution, and over 72 hours, a query that fails or a state file that can not be read gives no result. A follow-up adds `host-check` to the sources of the distros after their first result

## v2.143.0 - 2026-11-14

### Changed

* ai: the model gateway sends each request to the model bridge one time (`num_retries: 0` on the three bridge entries). At the usage limit of the plan a call no longer reaches the bridge 3 times from the gateway alone. The Bedrock entry and every other entry keep the router default of 2 retries

## v2.142.0 - 2026-11-14

### Added

* security: the host check on each Windows host (Ansible role `windows_host_check`, source `host-check`). A SYSTEM scheduled task reads Defender, the updates and the firewall every 6 hours and writes the result for the textfile collector of windows_exporter. Each result carries a severity, so a failed check of Defender, the firewall or the updates alerts. Only SYSTEM and the Administrators may change the directory of the script. A query that fails gives no result. A follow-up adds `host-check` to the sources of the hosts after their first result

## v2.141.0 - 2026-11-14

### Added

* tools: runner scale sets for the checks of two private app repos, with no Docker; their image jobs stay on GitHub-hosted runners

## v2.140.0 - 2026-11-14

### Added

* security: the API checks on homelab-wsl-02 (`kubernetes/apps/security/api-checks`, source `api-check`). A CronJob tests each day whether the router runs the newest stable release of RouterOS, from the series of mktxp and the release feed of the vendor (safeguard 12.1), and, once the owner adds its token, whether the Terraform Cloud organization requires two factors (safeguards 6.3 and 6.5). It keeps each newest release it sees, so a router two releases behind fails too. It writes the result file that the converter reads. A test that does not run has no entry. A follow-up adds `api-check` to the sources of the router after its first result

## v2.139.0 - 2026-11-14

### Added

* security: `peer-federate` of homelab-wsl-02 brings the two series of the registry of the host check (`host-check`) from homelab-wsl, which scrapes the textfile collector of both Windows hosts. Nothing writes the series yet: the Ansible roles of the host check start it

## v2.138.1 - 2026-11-14

### Fixed

* monitoring: the platform log agent (vector-agent-platform) sends to the aggregator over plain HTTP. Its sink address had no scheme, which Vector 0.61 reads as https, so no line of the agent platform reached Loki. A container test now sends one event through each vector sink to the aggregator.

## v2.138.0 - 2026-11-14

### Added

* ai: a daily check that Tempo has a completed heartbeat run of each personal agent in the last 26 hours (CronJob agent-heartbeat-check, which asks up to 3 times and retries a failed pod once), with the alerts AgentHeartbeatMissing and AgentHeartbeatCheckStale.

## v2.137.0 - 2026-11-14

### Added

* monitoring: the logs of some long-running pods of the agent platform go to Loki, on an allowlist (the pod label logs.home.arpa/ship=true): the run receiver and the sandbox gateway of the workflows trust domain, its sandbox supervisors, the backup, sandbox-start and init containers of the pilot agent pod, and the model bridge. A new Vector DaemonSet on homelab-wsl only (vector-agent-platform) reads them, drops command text and query strings from the gateway lines, keeps only known line types of the supervisors, and serves the gauges of the new alerts AgentInstructionFileChanged and ModelBridgeRateLimited. The new alert AgentInstructionCheckStale reads the result gauge of the aggregator. The shared Vector agent and the aggregator do not change.

## v2.136.0 - 2026-11-14

### Added

* ai: alerts of the agent platform: a workload that is not ready, a failed last run and a stale run of its CronJobs (the providers job after 35 minutes, the daily checks after 26 hours), a drift of the GitHub App of the reviewer, an old run sandbox, a failed run, and a failed daily archive. The Vector aggregator serves the time of the newest result line of the platform, for the drift alert.

## v2.135.0 - 2026-11-14

### Added

* security: the Prowler run for Cloudflare (`kubernetes/apps/security/prowler`), each day with the scan list of the registry, and a network policy for `api.cloudflare.com`. It does not run until the owner adds its read-only token as a SOPS Secret and names it in the app; the README has the steps and the least scope of the token. The new alert `SecurityTokenExpiring` fires 30 days before the end date that the owner writes to the Lease of a token. GitHub has no Prowler run, as it would fail each day on a personal account: the API checks take its lines of the registry

## v2.134.0 - 2026-11-14

### Added

* security: the Prowler runs of the AWS accounts start on homelab-wsl-02: `prowler-aws-prod` each day at 03:17 UTC and `prowler-aws-management` at 05:17 UTC, now that the AWS session Secret exists

## v2.133.0 - 2026-11-14

### Added

* security: the result series of Trivy Operator (`observability/rules.py`): `homelab_security_check_result` for each control of `k8s-cis-1.23` that has an input on these clusters and for `image-vulnerabilities` (a fail stays, and a pass is no evidence, while a running image has had no report for an hour; the new alert `SecurityImagesNotScanned` fires after 36 hours of that), and the time of the last result from the compliance report through kube-state-metrics. An accepted finding of `trivy` gives 0 until its end, also while its series is gone for less than a day. The new alert `SecurityFindingNew` fires when a result of high or critical severity is above 0 and above each value of the day before, or was 0 one hour before, or had no value in the day before, with one value for each check from a recording rule. homelab-wsl-02 lists `stream` and `trivy` in its sources, and a test fails if a cluster runs an app of a source that its line does not list, so the late alert watches it

## v2.132.0 - 2026-11-14

### Added

* security: the converter mounts the volume `security-results` read-only at `/results`, so it reads the OCSF files of the Prowler runs and the result file of the API checks

## v2.131.0 - 2026-11-14

### Added

* security: Prowler 5.49.0 for the AWS accounts (`kubernetes/apps/security/prowler`): a CronJob each day for `aws-prod` and one for `aws-management`, with the scan list of the registry, an OCSF file for the converter on the new claim `security-results`, the accepted findings (now the JSON key `accepted.json` of the Secret) as its only mutelist, nothing sent to the vendor, and a network policy that names the AWS API domains. No run starts until the owner names the CronJobs in the app, after the AWS sessions exist. `security/generate.py` writes the scan list of each provider for the app

## v2.130.0 - 2026-11-14

### Added

* security: the converter sends each finding that fails in the newest file of a system as one line of the security stream `findings` in the Loki of homelab-wsl-02 (labels `security_stream`, `source`, `system`; kept 90 days by the rule of the security streams). A line is a part of the OCSF record: what failed, where and why, with no data, tag or label of a resource. The lines of a file go one time, wait for the next cycle when Loki does not answer, and `homelab_security_converter_findings_pending` shows them. A batch is 1 MiB at most in bytes on the wire, a 413 waits too, and one stream does not stop the others

## v2.129.1 - 2026-11-14

### Fixed

* security: Trivy Operator gets 512 MiB on each cluster (it was 256 MiB, too low for a burst of scans), a request of 256 MiB, and `GOMEMLIMIT` at 460 MiB. On homelab-wsl-02 the operator pod restarts once

## v2.129.0 - 2026-11-14

### Added

* security: the converter reads the files of results: the newest OCSF file of each system that Prowler writes, and the result file of the API checks. It serves `homelab_security_check_result` (the number of resources that fail, with a lowercase `severity` label; a finding that the accepted list muted does not fail) and the time of the newest whole file of each system. A file that does not fit gives no result and no time for its system, so the late alert fires, and `homelab_security_converter_files_skipped` counts it. It reads an OCSF file one record at a time, opens only a regular file, and takes only a check ID as a check. The ServiceMonitor drops the labels of the pod, so a restart makes no new series. Nothing is read before the converter mounts the volume `security-results`

## v2.128.0 - 2026-11-14

### Added

* security: the list of accepted findings is one JSON array (the key `accepted.json` of the Secret `security-accepted-findings`), with five string fields for each entry. The converter reads it with `json.loads` (the Secret mounted read-only and optional) and serves `homelab_security_accepted_until_timestamp_seconds` with `source`, `check` and `system` for each entry, so the board counts the accepted findings and `SecurityAcceptedFindingExpired` can fire. No reason leaves the Secret. A list that is not one JSON array, or has a key two times in an object, gives no entry, and `homelab_security_converter_accepted_list_read` says so; so does a list left in the old key `accepted.yaml`, and a fault of the reader itself. An entry with a missing or extra key, a value that is not a string, no reason, or an end date not of the form `YYYY-MM-DD` is skipped. The alerts `SecurityAcceptedListUnread` (no entry for 30 minutes) and `SecurityAcceptedEntriesSkipped` (skipped entries for one hour) make both loud. Its parts now run in one loop, and a fault of one part does not stop the others. `security/generate.py` writes the names of the registry for the converter (`registry.json`)

## v2.127.0 - 2026-11-14

### Added

* security: Trivy Operator 0.36.1 on homelab-wsl-02 (`kubernetes/apps/security/trivy-operator`), the source `trivy` of the security registry. It checks the workloads, the roles, the control plane pods, the controls of the CIS Kubernetes Benchmark that read the API server, and the images for vulnerabilities with a fix, one scan job at a time. The node collector is off, the images are pinned by digest, the version check and the usage data of Trivy are off, and a network policy names each registry host that a scan job can reach. The operator creates its scan jobs and reads their logs in `security` only, and a scan job runs as `nobody`

## v2.126.0 - 2026-11-14

### Added

* security: the copy of the AWS trail on homelab-wsl-02 (`kubernetes/apps/security/trail-copy`). A CronJob copies the new files of the trail bucket to a volume every 15 minutes, keeps them 7 days, and sends each event to the Loki of the site as the stream `security_stream="cloudtrail"`, one stream for each account and Region. A file with a line that Loki refuses fails the run and is not sent again. A quiet Region is listed each 4 hours. The AWS systems of the registry have `stream` as a source, so the rule for a late result watches the trail

## v2.125.0 - 2026-11-14

### Changed

* privacy: task privacy:edit copies the denylist to the PRIVACY_TERMS secret when the editor closes, if the list changed and still decrypts; an aborted or failed edit copies nothing. The copy goes to every repository of the account that already has the secret, found through the API (bin/privacy-terms), and names only public ones. task privacy:sync stays as the retry

## v2.124.0 - 2026-11-14

### Added

* security: homelab-wsl-02 starts the AWS credential refresher (`kubernetes/apps/security/aws-credentials`). The cluster settings get the two Roles Anywhere profiles, the two client certificates come as SOPS Secrets that end on 2027-11-14, and the cluster lists its Flux Kustomization. Every 30 minutes it writes a 4-hour read-only session to `aws-security-audit-sts` and `aws-security-trail-sts`, and the end of each certificate to its Lease for `SecurityCertificateExpiring`

## v2.123.0 - 2026-11-14

### Added

* ci: a nightly drift check for the Terraform roots with drift = true in domains.toml, on for the github root. terraform-drift.yaml plans main in the root's lock group on homelab-wsl's ops runner and never applies; the result goes to a new Pushgateway on homelab-wsl, and TerraformDrift (changes, or a failed check) and TerraformDriftCheckStale (no result for 30h) alert on it. The conformance check now covers every workflow that runs actions/terraform: the mask first, the root's lock, plan mode for a drift job

## v2.122.0 - 2026-11-14

### Added

* aws: the AWS parts of the security platform in `modules/aws/security`, called by the prod root. An organization trail in the management account (management events, every Region, log file validation) writes to a private bucket in the prod account that deletes each object after 90 days. Two read-only IAM Roles Anywhere roles, each for one certificate CN: an audit role for Prowler and a reader of the trail bucket. An audit role in the management account that the audit role of the prod account can assume. Each plan warns while an account lists another trail

## v2.121.0 - 2026-11-14

### Changed

* talos: the patch lists of homelab-wsl name a multi-document set (patches/cluster.yaml, patches/controlplane.yaml, patches/audit-policy-multidoc.yaml), so a rebuild with the pinned Talos gets the settings of the live node's patch files, the audit policy among them. The live node keeps its v1alpha1 files for its patch commands until its conversion, and a test holds the two forms equal, field by field. The defaults that Talos 1.14 generates and an older release did not are not compared. CI now has the pinned talosctl build and validate each Docker cluster's machine configs from its lists, with throwaway secrets. A merge applies nothing to a running node

## v2.120.0 - 2026-11-14

### Removed

* terraform: the GitHub root's import blocks for the Flux webhook and the openclaw-hooks variables (imports.tf), now that an apply has imported them; docs/operations/github.md keeps how to adopt something that already exists on GitHub

### Security

* ci: sops-mask.py refuses a value shorter than 6 characters, naming its file and key path. The runner masks a value of any length, also inside longer words, so a short value showed as *** in ordinary text and could be read off. The GitHub root keeps such a value in unmasked.sops.yaml, which CI decrypts but does not mask, and the docs state what the mask guarantees

## v2.119.0 - 2026-11-14

### Added

* monitoring: homelab-wsl lists the audit reader, so the audit log of its API server is the security stream `k8s-audit` of that cluster in the Loki of homelab-wsl-02. The registry of the security platform lists the stream as a source of homelab-wsl

### Changed

* monitoring: the memory limit of the audit reader is 192 MiB on each cluster that lists it, up from 128 MiB. On homelab-wsl-02 the reader used 115.6 MiB at its peak while it sent its first backlog of about 880,000 lines

## v2.118.0 - 2026-11-14

### Added

* terraform/github: the root adopts the Flux webhook of tnwks-ops and the three variables of its openclaw-hooks environment. The webhook URL and the variable values are in the new tnwks-ops.sops.yaml, which CI masks. Terraform never updates a webhook, so it cannot remove the secret of the Flux receiver. The secrets that only the owner holds stay by hand

## v2.117.0 - 2026-11-14

### Added

* terraform: every repository of the GitHub root has archive_on_destroy, so a destroy that ever gets past prevent_destroy archives instead of deleting; the apply is one in-place update per repository that resends its current settings

## v2.116.0 - 2026-11-14

### Removed

* terraform: the GitHub root's import blocks (imports.tf), now that the first apply has imported all 36 objects; docs/operations/github.md keeps how to adopt something that already exists on GitHub

## v2.115.2 - 2026-11-14

### Security

* agents: the pilot denies the tool github_publish, so its outward paths rest on a written rule

## v2.115.1 - 2026-11-13

### Fixed

* talos: the control plane patch list of each WSL cluster (controlplane_patches in talos_clusters) names its audit policy. A rebuild of homelab-wsl-02 gets the policy from the list. The patches of homelab-wsl are in the v1alpha1 form, which the pinned Talos refuses at create, so its rebuild needs them in the multi-document form first. A change under talos/ now runs CI: each file parses, and each YAML file of a cluster is in its lists or is no patch. A merge applies nothing to a running node; talos/README.md says how the policy reaches one

## v2.115.0 - 2026-11-13

### Added

* monitoring: the audit reader, a small Vector DaemonSet on the control plane node that reads the audit log of the API server and sends it to the audit source of the aggregator, with acknowledgements. It runs as user 65534 with no capability and no ServiceAccount token, and it keeps its positions on the node. homelab-wsl-02 lists it, and the registry of the security platform lists the stream as a source of that cluster. `kubernetes/apps/monitoring/vector/README.md` has its properties

## v2.114.1 - 2026-11-13

### Fixed

* terraform: the GitHub root's CI switch is TERRAFORM_GITHUB_ENABLED (GitHub refuses to set a variable named GITHUB_*, so the root could not be turned on), and task github:enable reads it through the API instead of gh variable get, which older gh releases lack

## v2.114.0 - 2026-11-13

### Added

* terraform: the GitHub root's token (secrets.sops.yaml, encrypted for the CI age key) and the import blocks that adopt its tnwks-github-prod workspace in aws-init, both from task github:bootstrap

## v2.113.0 - 2026-11-13

### Added

* terraform: the GitHub account as a root, environments/prod/github with modules/github, importing every repository of the account (private ones whose names are not public under neutral keys, with the names in SOPS) and the main ruleset, environments, Actions settings and variables of tnwks-ops as they are; its Terraform Cloud workspace, a CI entry off until GITHUB_TERRAFORM_ENABLED is true that masks the values of the root's SOPS files in its public log (mask_sops in .github/ci/domains.toml), task github:bootstrap and task github:enable to bring it up, break-glass tasks and docs/operations/github.md

## v2.112.0 - 2026-11-13

### Added

* talos: the audit policy of the API server of homelab-wsl (`talos/wsl/patches/audit-policy.yaml`), with the rules of homelab-wsl-02 in the v1alpha1 form of that cluster (`cluster.apiServer.auditPolicy`). The file has the command that applies it to the running cluster and the way back; a merge applies nothing

## v2.111.0 - 2026-11-13

### Added

* talos: the audit policy of the API server of homelab-wsl-02 (`talos/wsl-02/patches/audit-policy.yaml`, a `KubeAuditPolicyConfig`). It keeps each request on a Secret by each user, each command in a pod, each write, and each read of a person, and it does not keep the heartbeat writes and the reads of the components. The file has the command that applies it to the running cluster and the way back; a merge applies nothing. `security/tests/test_audit_policy.py` gives sample requests to the rules

## v2.110.0 - 2026-11-13

### Added

* monitoring: the alert `SecurityAuditLinesRefused` (group `homelab.security`), with promtool fixtures: the sink of a Vector aggregator that writes the audit log to the Loki of the security streams dropped a request that Loki refused. It reads `vector_component_errors_total` of that sink only, and it fires at the first refused request, though the counter starts at 1

## v2.109.0 - 2026-11-13

### Added

* monitoring: the Vector aggregator of each cluster writes two security streams to the Loki of homelab-wsl-02: the audit log of the API server, from a source of its own on port 6010 (the ClusterIP Service `vector-aggregator-audit`), at the time of each event and with acknowledgements, and a second copy of the router log. The stream labels are `security_stream` and `k8s_cluster`. homelab-wsl writes through the TLS path (`SECURITY_LOKI_ENDPOINT`). `kubernetes/apps/monitoring/vector/README.md` has the contract. The registry of the security platform lists the stream as a source of `sce-rtr01`, so the rule for a late result watches the router log

## v2.108.0 - 2026-11-13

### Added

* monitoring: a path on which homelab-wsl writes to the Loki of homelab-wsl-02, which keeps the security streams: the global Service `security-loki`, a TLS proxy on homelab-wsl-02 that asks for a client certificate of the shared CA and passes only the push of log lines, the two certificates, and a network policy for the proxy. `kubernetes/apps/monitoring/security-loki-proxy/README.md` has the address for a sender on each site

## v2.107.0 - 2026-11-13

### Added

* monitoring: the Vector aggregator of each cluster serves its own metrics (an `internal_metrics` source and a `prometheus_exporter` sink on port 9598 of the pod), and a PodMonitor scrapes them. The port is not on the LoadBalancer Service. `kubernetes/apps/monitoring/vector/README.md` lists the ports and the series

## v2.106.0 - 2026-11-13

### Added

* security: the AWS sessions of the security platform in `kubernetes/apps/security/aws-credentials`. A CronJob in the form of the backups turns each of two IAM Roles Anywhere certificates into a 4-hour session, in `aws-security-audit-sts` for Prowler and `aws-security-trail-sts` for the trail copy job, with a network policy for what it reaches. `SecurityCertificateExpiring` fires 30 days before a certificate ends, from the end time that the refresher writes to a Lease, with promtool fixtures. homelab-wsl-02 lists the app once the owner has made the two certificates

## v2.105.0 - 2026-11-13

### Added

* security: the converter runs on homelab-wsl-02, in the namespace `security` on the security node: the HelmRelease `security-converter` with a memory limit of 128 MiB and no service account token, a ServiceMonitor that the Prometheus of the site scrapes each minute, and a network policy that lets it reach the Loki gateway of the site and DNS, and lets Prometheus reach its metrics port

## v2.104.0 - 2026-11-13

### Added

* security: the converter of the security platform (`security/converter`), with its stream source. Each 5 minutes it asks Loki for the time of the newest line of each security stream, for each system, and serves it as the time of the last result. With no line, an error or no answer it serves no time, so the rule for a late result reads the stream as late. The generator writes the stream map from the registry (`system_label` in `sources.yaml`), and `security/converter/README.md` has the contract of the files of results

## v2.103.0 - 2026-11-13

### Added

* security: the board Security in Grafana, from the board input of the control registry (the state of each safeguard, by system and by source, and the count of accepted findings). The generated rules of the registry run on homelab-wsl-02. `kubernetes/apps/security/accepted-findings` is the place of the encrypted list of accepted findings, with an alert for an end date that has passed, and `security/README.md` has its form

## v2.102.0 - 2026-11-13

### Added

* security: `security/generate.py` makes the rules, the Prowler scan lists, the Wazuh map, the board input and the list of gaps from the control registry, and checks the registry against its schema. The `contracts` job of the observability workflow runs it with `--check`, with the tests of the generator and of the rules. A system with no fresh result gets "no evidence", a safeguard is a pass only when each system with a check for it passes, and one alert rule watches the time of the last result of each source

## v2.101.0 - 2026-11-13

### Added

* security: the control registry of the security platform in `security/registry` (the systems in scope, the sources with their cycles, and the 48 safeguards of CIS Controls v8.1 IG1 with their checks for each type of system), its schema, and the contract of the result series and the control series in `security/README.md`

## v2.100.1 - 2026-11-13

### Fixed

* agents: the providers job of the workflow agents runs again after its first run. It ran `openshell profile lint`, which refuses a profile that is already in the gateway, so no later run updated the GitHub token and the reviewer got 401 after one hour. It now imports a new profile, updates a changed one (by the sha256 of its file), checks the gateway and the profiles before it asks for a token, and logs one line for each failed step

## v2.100.0 - 2026-11-13

### Added

* monitoring: three alerts for the room on homelab-wsl-02, each with a promtool fixture (NodeContainerMemoryNearLimit: worker 1 past 90% of the 18 GiB limit of its node container, from the kubelet resource endpoint scraped there; LokiSecurityIngestAbovePlan: the 90-day streams of its Loki above twice their plan of 1.2 GB of lines a day; WslDriveSpaceLow: under 100 GB free on the drive of its WSL disk)

## v2.99.0 - 2026-11-13

### Changed

* monitoring: the Loki of homelab-wsl-02 keeps a stream with the label security_stream for 90 days (the other streams stay at 14 days), and its ServiceMonitor is on with an interval of 1 minute; the rates of loki.rules read 5 minutes, and LokiRequestLatency leaves out the querier loop, as the Loki mixin does

## v2.98.0 - 2026-11-13

### Changed

* wsl-02: worker 1 of homelab-wsl-02 has a memory limit of 18 GiB (talos_clusters memory_nodes; task talos:memory:wsl-02 sets it on the running node container, with no restart), and the WSL VM of WSL-02 has 45 GB (wsl_memory in the role windows_host_settings, read at the next WSL restart)

## v2.97.0 - 2026-11-13

### Added

* security: the namespace security on homelab-wsl and homelab-wsl-02 (baseline Pod Security, a network policy that denies by default), SECURITY_NODE in each cluster-settings for the node selector of its pods, and the contract for its apps in kubernetes/apps/security/README.md

## v2.96.1 - 2026-11-13

### Fixed

* agents: the run receiver keeps the answer of a run in an annotation of its Job, so a second call with the same key gets it after the pod GC deleted the run pod (workflow agents 0.1.2, and jobs list and patch in its Role)

## v2.96.0 - 2026-11-13

### Added

* agents: the providers of the Renovate reviewer in agents-workflows (the model gateway on its Messages API, and GitHub on iT3E/tnwks-ops only through an installation token of its own GitHub App, scoped to that repository and to the permissions listed in git, with a drift check of the App), the job that writes them into the sandbox gateway every 15 minutes, and the reviewer 0.1.1 on the Messages API with the effort high

## v2.95.0 - 2026-11-13

### Removed

* agents: the message hold plugin of the pilot, as a sandboxed session has no message tool for it to hold

## v2.94.1 - 2026-11-13

### Fixed

* agents: the message hold of the pilot loads from a copy in a read-only plugins volume, as the product refuses a plugin in a directory that others can write

## v2.94.0 - 2026-11-13

### Added

* agents: the pilot agent asks the owner before it sends a message to an address that it names

## v2.93.1 - 2026-11-13

### Fixed

* agents: the memory request of the pilot agent is 2 GiB and that of the model bridge is 512 MiB, as the pilot measured

## v2.93.0 - 2026-11-13

### Added

* agents: the run receiver of the workflow agents in agents-workflows, with its role for Jobs only, an admission policy that admits only a Job from the template of an agent, its network policy and the sweep of old run sandboxes

## v2.92.2 - 2026-11-13

### Fixed

* agents: the model entry of the pilot names its Claude model, so the product keeps the context of each turn in the history, the model bridge matches the conversation at the next turn, and the prompt cache works

## v2.92.1 - 2026-11-13

### Fixed

* agents: the pilot reads its model gateway key by an explicit env SecretRef, so the doctor no longer reports it as plaintext, and the pilot's tool to read and change its own config is denied

## v2.92.0 - 2026-11-13

### Added

* WSL-02 can't sleep any more: a new windows_power role disallows standby on its power scheme and turns hibernation off, after three sleeps in two weeks took homelab-wsl-02 down (95 minutes on 2026-11-12)

## v2.91.4 - 2026-11-13

### Fixed

* alerts: a UniFi controller restart no longer reads as every AP rebooting, and the desktop's nightly drift check accepts its Wi-Fi card disabled in Device Manager and the syslog relay rule's stored address

## v2.91.3 - 2026-11-12

### Fixed

* model-bridge: a stop of the pod lets the calls in work end. A preStop sleep of 5 s, BRIDGE_DRAIN_SECONDS 75 and a grace period of 90 s, and a rollout that starts the new pod first

## v2.91.2 - 2026-11-12

### Fixed

* agents: the pilot agent starts each of its sandboxes that the sandbox gateway left stopped, when the pod starts and then each minute

## v2.91.1 - 2026-11-12

### Fixed

* agents: the daily backup of the pilot agent runs in the PID namespace of its gateway, after the gateway is ready; the agent fetches no hosted model catalog and no helper binaries

## v2.91.0 - 2026-11-12

### Added

* tools: a runner scale set for the checks of a private docs repo, with no Docker

## v2.90.1 - 2026-11-12

### Fixed

* agents: the backup movers of agents-pilot reach the dual-stack S3 endpoint that Kopia uses
* agents: the pilot agent and its Signal daemon mount each state volume at its root, with no subPath; the product finds its state and config through OPENCLAW_STATE_DIR and OPENCLAW_CONFIG_PATH, and treats the config as read-only

## v2.90.0 - 2026-11-12

### Added

* agents: the pilot agent in agents-pilot (OpenClaw in the agent image, with the OpenShell sandbox backend and one model at the model gateway) on Telegram, its Signal daemon (off until the test number exists), the archive step and daily backup of each volume, the check of the instruction files, and a kopiur policy for each volume

## v2.89.0 - 2026-11-12

### Changed

* LiteLLM: the names of the agent platform (agents-main, agents-finance, agents-workflows, agents-pilot), each pointing at one entry by one line of model_group_alias; Claude Opus through the model bridge with the bridge key of each trust domain, and Claude Opus on Bedrock through the Invoke API; no fallback. The claude-opus-plan entry and its credential are gone

## v2.88.2 - 2026-11-12

### Fixed

* Agent platform: the sandbox workload gets no DNS egress (allow-dns selects no sandbox pod), and the sandbox probe checks that the cluster DNS Service gives it no answer over UDP or TCP

## v2.88.1 - 2026-11-12

### Fixed

* Agent platform probe: find the two pods of the probe sandbox through its Sandbox record while it runs, require both running, and log each pod with its node

## v2.88.0 - 2026-11-12

### Added

* The model bridge of the agent platform in the ai namespace on homelab-wsl: one replica with the restricted settings and a read-only root file system, the Service model-bridge on port 8080, and a network policy that lets in the model gateway pods only and lets out the API of the vendor only

## v2.87.0 - 2026-11-12

### Changed

* Frigate: the east camera is now the EmpireTech frigate_empiretech_east (was frigate_sv3c_east, dead since 2026-09), enabled with audio; MikroTik: its temporary factory-default access is removed

## v2.86.0 - 2026-11-12

### Changed

* MikroTik: the 10.10.60.35 reservation moves from the dead SV3C (sv3c02) to the replacement EmpireTech camera (empiretech01)

## v2.85.0 - 2026-11-12

### Added

* MikroTik: VLANs take extra_addresses; temporary 192.168.1.1/24 on seccam-610 and HTTP from the desktop to 192.168.1.108, to set up the replacement east camera at its factory default

## v2.84.0 - 2026-11-11

### Added

* LiteLLM: Claude Opus on the Anthropic API as the model claude-opus-plan, with its credential from litellm-secret

## v2.83.0 - 2026-11-11

### Added

* Add daily checks to each agent trust domain on homelab-wsl: one tests that only its own sandbox gateway answers it, and one probes the network of a new sandbox.

## v2.82.0 - 2026-11-11

### Added

* Alloy: an OTLP/HTTP receiver for the agent platform's traces, with a filter that removes the text attributes of a conversation before Tempo, and a daily test span (trace-filter-check)

## v2.81.0 - 2026-11-11

### Added

* Run one OpenShell sandbox gateway in each agent trust domain on homelab-wsl, with certificates from cert-manager and a network policy that lets in its own namespace only.

## v2.80.0 - 2026-11-11

### Added

* LiteLLM: a key in keys.json can set a spend limit (max_budget, budget_duration), and the agent platform has one key alias for each trust domain

## v2.79.0 - 2026-11-11

### Added

* CI: a disposable Alloy rehearsal runs the pinned Alloy with the monitoring HelmRelease's config and checks that every component is healthy

## v2.78.0 - 2026-11-11

### Added

* Add the agent platform's trust-domain namespaces on homelab-wsl (agents-main, agents-finance, agents-workflows and agents-pilot), each with the restricted Pod Security level and a network policy that denies by default.

## v2.77.1 - 2026-11-11

### Fixed

* Agent Sandbox controller: remove the chart's helm.sh/chart and app.kubernetes.io/version labels after render, so its objects install with the chart built per tag and the image pinned by digest

## v2.77.0 - 2026-11-11

### Added

* Run the Agent Sandbox controller on homelab-wsl, in its own namespace with the restricted Pod Security level, as the first part of the agent platform.

## v2.76.1 - 2026-11-11

### Fixed

* Renovate bumps Grafana's image digest, the image renderer and the observability version pins together, so a Grafana update no longer keeps the old digest or fails the observability contract

## v2.76.0 - 2026-11-11

### Changed

* changedetection alerts post straight to the War Room as the Alertmanager bot, with no LLM summarizer in the path

## v2.75.4 - 2026-11-10

### Fixed

* Household cameras state counts distinct cameras, so a Frigate pod with a new IP no longer shows Degraded for a day

## v2.75.3 - 2026-11-10

### Fixed

* MikroTik DNS: allowlist click.redditmail.com and its CNAME target thirdparty.bnc.lt so links in Reddit emails resolve

## v2.75.2 - 2026-11-10

### Fixed

* The Windows host apply stops the Coral detectors before it replaces a DLL they have loaded, so a new libusb shim (or Edge TPU runtime) no longer fails with "being used by another process".

## v2.75.1 - 2026-11-10

### Fixed

* Home Assistant: the camera card no longer breaks after a version bump. Its resource URL gets a ?v= cache-buster, and Renovate moves ?v= with the version for every installed card (camera, kiosk mode, vacuum map).

## v2.75.0 - 2026-11-10

### Changed

* The Coral detector's libusb shim builds on Ubuntu 26.04 with its mingw-w64 packages (binutils 2.45.90, mingw-w64 13.0.0); the shim's pinned hash moves with it.

## v2.74.0 - 2026-11-10

### Changed

* Kubernetes CI renders each live cluster from its own entrypoint and no longer renders the whole tree, which flate 0.7 refuses for this layout; flate moves to 0.7.3.

## v2.73.1 - 2026-11-10

### Fixed

* Pod logs in Loki carry the app label again (vector-aggregator read pod labels from the wrong path, so every stream was app="unknown"), and the repeated label maps are dropped from each line.

## v2.73.0 - 2026-11-10

### Added

* Job pods' logs go to Loki on both WSL clusters (vector-agent with a Job-only pod selector), so a failed CronJob's output outlives its pod; homelab-wsl-02 gets its own Loki and vector-aggregator.

## v2.72.2 - 2026-11-10

### Fixed

* KopiurBackupStale no longer fires on a Kopiur policy that no schedule uses on any site (unifi-mongo, which only moves a PVC in a site failover): the observability collector reports it as unscheduled.

## v2.72.1 - 2026-11-09

### Fixed

* Migrate the healthcheck CEL imports to cel.dev/cel-go for the upstream module rename.

## v2.72.0 - 2026-11-09

### Changed

* Groceries on the wall display is a Local To-do list, so its items take notes and expiry dates, and every list that can store dates offers a date in the item editor. The old Shopping List integration list stays in HA but leaves the Lists tab.

## v2.71.1 - 2026-11-09

### Fixed

* The wall display's Lists and Notes buttons no longer balloon when touched (rows stretched while scrolling, Add grew huge), and tapping the open list's tab opens its settings.

## v2.71.0 - 2026-11-09

### Added

* Edit, reorder and delete items on the wall display's Lists tab, give a list expiry dates, and make, rename and delete lists from the display (kitchen_lists integration).

## v2.70.0 - 2026-11-09

### Added

* Show statement-backed solar credits and checked billing-period grid energy on the Home energy tab.

## v2.69.1 - 2026-11-09

### Fixed

* mealie: escape the nginx variable in mealie-embed's snippet so Flux's substitution doesn't reject the Ingress

## v2.69.0 - 2026-11-09

### Changed

* mealie: mealie-embed host for the wall display's frame, signed in as the kiosk identity (an OIDC-created Mealie user) with its API token; HA's Mealie frame uses it instead of the local kitchen user

## v2.68.1 - 2026-11-08

### Fixed

* Terraform deploys: the Cloudflare, UniFi, MikroTik and Healthchecks applies no longer fail at job setup on the self-hosted runners. The Terraform Cloud apply steps moved into a local action, so the job no longer pulls their Docker image on runners without Docker.

## v2.68.0 - 2026-11-08

### Changed

* CI: setup-flate (with flate-guard), the Terraform plan/apply action, the sticky PR comment, zizmor and the workflow conventions check come from iT3E/github-workflows; the local copies are gone. Every github-workflows pin moves to the same release.

## v2.67.0 - 2026-11-08

### Changed

* CI: CodeQL moves to an advanced-setup workflow that scans Python and the workflows on changes that touch them, and weekly on main, instead of seven languages on every PR and push.

## v2.66.1 - 2026-11-08

### Fixed

* CI: the Home Assistant check caches the installed custom integrations by pinned version, so GitHub archive and release outages no longer fail it unless a version changed.

## v2.66.0 - 2026-11-08

### Changed

* CI: jobs that only call the GitHub API or run a few seconds of jq or Python (Changes, Build Success, conformance, Renovate review Select, compatibility notify) run on ubuntu-slim.

## v2.65.1 - 2026-11-08

### Fixed

* CI: Deploy starts on a push to main (its Terraform caller now grants what terraform.yaml's plan jobs declare), and CI no longer plans Terraform on pushes to main, where every root waited on the approval environment.

## v2.65.0 - 2026-11-08

### Changed

* CI: Terraform plans for every root run from ci.yaml as one matrix and gate Build Success; applies run from the new deploy.yaml. Adding a root is one entry in .github/ci/domains.toml

## v2.64.0 - 2026-11-08

### Added

* CI: a nightly bootstrap smoke boots a throwaway Talos-in-Docker cluster, installs Flux from main and waits for every Flux source to be Ready

### Changed

* Renovate: third-party container digest updates open on Mondays only, instead of one PR and CI run per re-pushed tag

## v2.63.0 - 2026-11-08

### Added

* CI: a nightly CI stats report (runs a day, CI time to result and flake rate, cache usage, stuck runs) that fails when the flake rate passes 2%, the cache passes 9 GB, or a run waits over an hour

### Fixed

* CI stats: 20-minute timeout (a week of runs takes about 5 minutes to page) and lighter run pages

## v2.62.1 - 2026-11-08

### Fixed

* Runners: homelab-wsl's ops runner registers as tnwks-ops-runner-homelab-wsl with both of its labels, so jobs that need the homelab-wsl site (UniFi plans and applies) get a runner again; the labels added in place never reached GitHub.

## v2.62.0 - 2026-11-08

### Changed

* CI: one Terraform action (.github/actions/terraform) replaces the runner, MikroTik and UniFi copies; endpoint overrides come in as tf-vars, and every root's plan summary lists moves.

## v2.61.0 - 2026-11-08

### Changed

* changedetection: UI behind tnwks-auth through oauth2-proxy (admins only), /api/v1 on its own Ingress for API-key clients, docs/apps/changedetection.md (watches and the alert path).

## v2.60.1 - 2026-11-08

### Fixed

* Use the maintained Pacific Power integration for usage and grid exports; keep banked-kWh credits as a PDF import and remove the unverified billing client.

## v2.60.0 - 2026-11-08

### Added

* Grafana grades each site's WSL VM next to its Windows host (WSL CPU, memory, disk space and I/O stall on the Hosts tile and Host state rows), adds a WSL VM tab to Host (CPU, memory, swap and disk against the .wslconfig limits, and pressure stall) and WSL VM CPU and memory graphs to Hosts & Capacity

## v2.59.0 - 2026-11-08

### Changed

* CI: one entrypoint, ci.yaml. bin/ci-changes picks the domains a change touches (.github/ci/domains.toml), each domain's workflow runs through workflow_call, and Build Success needs all of them, so Observability, Home Assistant, Ansible lint, security regressions and the workflow linters now gate merges too. A conformance check enforces timeouts, runner labels, SHA pins and ci.yaml coverage.

## v2.58.1 - 2026-11-08

### Fixed

* Read Pacific Power statement dates from the billing account-info endpoint and report the failed setup stage without exposing account data.

## v2.58.0 - 2026-11-08

### Added

* CI: Kubernetes PRs get one sticky comment with the rendered manifest diff (flate diff against the base branch) for each live cluster; flate is installed through a shared setup-flate action.

## v2.57.0 - 2026-11-08

### Changed

* Ansible: the Coral libusb shim builds in a pinned toolchain image (digest-pinned Ubuntu 24.04, mingw-w64 from a fixed snapshot), so the controller needs Docker instead of mingw-w64, and the Ansible Hosts plan job runs on ubuntu-26.04.
* CI: Observability runs its Garage/Thanos and Grafana browser rehearsals in a separate job, only when observability/, kubernetes/apps/monitoring/ or the workflow changed; other Kubernetes PRs get the fast contract checks only.

## v2.56.0 - 2026-11-08

### Changed

* CI: same-repo Renovate PRs get Terraform plans instead of waiting for approval; Terraform providers, modules and the CLI wait 3 days after release before Renovate opens a PR.

## v2.55.0 - 2026-11-08

### Changed

* CI: zizmor audits the workflows and local actions on PRs and main; the edgeos-sync action passes its mode through env instead of template expansion.

## v2.54.0 - 2026-11-08

### Added

* Add a Home Assistant integration for Pacific Power banked solar kWh, with statement dates, expiry billing months, PDF import and automatic statement checks.

## v2.53.0 - 2026-11-08

### Changed

* CI: hosted jobs run on ubuntu-26.04, every job has a timeout, superseded PR runs cancel in nine more workflows, uv caches save from main only, and the labeler tags terraform, talos and observability changes.

## v2.52.1 - 2026-11-08

### Fixed

* KopiurBackupStale no longer fires on an app's standby site, where its backup schedule is suspended on purpose and the last success (from before a switchover) ages past 48h

## v2.52.0 - 2026-11-08

### Changed

* CI: release commits no longer re-run Kubernetes, secret-scan, privacy and the release workflow, and Renovate review only wakes for Kubernetes runs on Renovate branches. About 3,700 of last month's 12,800 runs had nothing new to check.

## v2.51.3 - 2026-11-08

### Fixed

* CI: a hung flate render no longer fails the required Build Success check. Each render attempt is capped at 2 minutes and retried once, with the process state and flate's debug tail printed first; the flate download retries transient errors.

## v2.51.2 - 2026-11-08

### Fixed

* Grafana's Hosts tile grades memory on RAM in use instead of commit charge, which sat near its limit because the WSL VM commits its whole memory and the page file grows on demand; the 95% WindowsHostCommitHigh warning is removed, the 98% critical stays

## v2.51.1 - 2026-11-08

### Fixed

* Grafana host states are reduced across observing Prometheuses like the other states, so a second observer can't duplicate Host rows; docs corrected on which site scrapes the Windows hosts

## v2.51.0 - 2026-11-08

### Changed

* Grafana navigation: a click on data goes one level down in one click and names where (Open Internet, Open Host); runbooks moved to each panel's header; every board's top bar links up to Homelab and its domain board and down to its diagnose boards; Needs attention rows open their own area's board; Homelab gains a Hosts tile from a new per-host state (CPU, memory commit, disk latency, disk space)

## v2.50.0 - 2026-11-08

### Added

* Grafana diagnose boards: Host (CPU, memory, disk latency and network per Windows host, with the WSL VM's pressure), Wi-Fi clients (weak signal, retries and satisfaction per device) and WAN clients (who is filling the Internet line, beside latency), linked from the domain boards

## v2.49.0 - 2026-11-08

### Added

* home-assistant: House systems gains Devices, Backups, Storage and Away access, each recorded per site from its own share and combined in Home Assistant like the other six

## v2.48.0 - 2026-11-08

### Changed

* grafana: state tiles are solid colour instead of a gradient; every board passes an axe colour-contrast check in both themes

### Fixed

* Run changedetection backups and switchover movers as the app user so private watch and history files remain readable.

## v2.47.0 - 2026-11-08

### Added

* observability: screenshot.py renders every board from a checkout against live data in a throwaway Grafana (read-only, output kept out of the repo); CI keeps the browser rehearsal's fixture screenshots as an artifact; a test shows a third site is one CLUSTERS entry and one colour

## v2.46.0 - 2026-11-08

### Changed

* grafana: failure counters that should be zero (WAL, mesh sync, Wi-Fi collector, reconcile, rule evaluation, notifications) are per-site counts over the selected range at the top of their tab, quiet at zero and red at the first failure, instead of empty graphs

## v2.45.1 - 2026-11-08

### Fixed

* grafana: a table row without one of the columns shows a dash there, not the panel's empty-state words (a Flux row under Needs attention read "Nothing needs attention" as its app)

## v2.45.0 - 2026-11-08

### Changed

* grafana: Apps, Hosts and Observability use fleet tables (probe and name state, recovery readiness, required replicas, collectors, the SLO tables); fleet rows are sorted by name so tables of the same things line up

## v2.44.1 - 2026-11-08

### Fixed

* Restore the built-in Energy dashboard and distribution card, removing the custom flow view while retaining the measured Home circle and kWh total.

## v2.44.0 - 2026-11-08

### Changed

* grafana: Network and Data use fleet tables (path by hop, shared VIPs, CNPG role, backups, recovery point and restore time, one row each with a column per site); graph legends name the database; a cell with nothing at that site is a plain dash

## v2.43.0 - 2026-11-08

### Changed

* grafana: Sites & Failover shows each app once with a column per site (workload state, readiness, leases, fencing, restores); status and detail tables sit two across so no column is cut off

## v2.42.0 - 2026-11-08

### Changed

* grafana: the House kiosk is a three-across wall of state words with household wording in each tooltip, no time picker, and the About text folded away

## v2.41.0 - 2026-11-08

### Changed

* Add an Energy distribution view with readable house-to-appliance branches, live power, daily recorded energy and separate solar production.

## v2.40.0 - 2026-11-08

### Changed

* grafana: the Homelab board leads with a domain wall (one rolled-up state per area, each opening its board), a Needs attention list of everything not healthy by area, and folds the coverage evidence into a collapsed row

## v2.39.0 - 2026-11-08

### Changed

* grafana: operator tabs are laid out answer first (headline, status, trends, detail) with About folded away; site colours on per-site graphs, neutral KPI numbers, zero-based axes

## v2.38.6 - 2026-11-08

### Fixed

* Update Home Assistant to 2026.11.0 for measured whole-house consumption on the Energy dashboard and document the Sense, solar and EV meter setup.
* grafana: a state tile with no answer is grey, not green; tables show words and named columns, with units and links on the value column only; graphs show their legends

## v2.38.5 - 2026-11-07

### Fixed

* observability: recovery readiness and restore time show Not applicable, not Unknown, on the site that runs the app

## v2.38.4 - 2026-11-07

### Fixed

* homelab-wsl-02 gets AlertmanagerCrashlooping too. Its addon alerts are listed one by one, so it had lost the chart's rule without gaining the replacement.

## v2.38.3 - 2026-11-07

### Fixed

* The Alertmanager crashloop alert counts restarts from kube-state-metrics instead of process start-time changes. WSL-02's drifting clock made every process there look like it restarted once a minute, so the chart's rule fired a false critical on homelab-wsl-02.

## v2.38.2 - 2026-11-07

### Fixed

* The Network board's mesh hop also needs the site's own probe of its peer to pass. In the partition drill, site 2's clustermesh control plane reached site 1 around the downed tunnel and read ready while pod traffic between the sites failed.

## v2.38.1 - 2026-11-07

### Security

* Fix onboarding callback XSS, restrict collector listeners and workflow permissions, require modern TLS, and prevent sensitive configuration logging and incomplete URL matching.

## v2.38.0 - 2026-11-07

### Added

* CNPG clusters can be rolled from git. Bumping CNPG_ROLLOUT in cluster-settings sets each Cluster's restartedAt annotation, as kubectl cnpg restart does. Its first value rolls every instance once, which gives the running barman-cloud sidecars their 512Mi limit.

## v2.37.3 - 2026-11-07

### Fixed

* StandbyRestoreDrillStale also fires when the drill has never succeeded 8 days after its CronJob was created. Before, it had no series to fire on until a first success.

## v2.37.2 - 2026-11-07

### Fixed

* CNPG's barman-cloud sidecar gets a 512Mi memory limit (was 256Mi). Base backups on homelab-wsl-02 OOMKilled it mid-upload, and the Backup failed with an rpc EOF.

## v2.37.1 - 2026-11-07

### Fixed

* Queue incompatible Coral and UniFi dependency upgrades for review, preserve security alerts, and watch for future compatibility changes.

## v2.37.0 - 2026-11-07

### Added

* The weekly standby restore covers Home Assistant too. It reads StatefulSets as well as Deployments, and creates a StatefulSet's PVC on the standby when it isn't there yet, as site-failover does. All four warm apps with PVCs now get restore evidence and an RTO.

## v2.36.2 - 2026-11-07

### Fixed

* Firefly's failover and the weekly standby restore no longer copy finance-sync-state. Its state has been in Postgres since 2026-11-02, and the PVC is a rollback copy that exists only on homelab-wsl, so site 2's restore failed and a Firefly switchover to it would have been refused.

## v2.36.1 - 2026-11-07

### Fixed

* The weekly standby restore can read site-overrides again. The kustomization's namespace had moved its flux-system Role into kopiur-system, so every run failed with a 403 before restoring anything.

## v2.36.0 - 2026-11-07

### Added

* Pyrra's burn-rate alerts are on for the four SLOs (Internet, Home Assistant's path, shared-VIP names, MQTT). Their longest window is 2 days, so they don't wait for a full 14-day window.

## v2.35.3 - 2026-11-07

### Fixed

* Update observability code and generated collector configuration for Ruff 0.17 lint rules.

## v2.35.2 - 2026-11-07

### Fixed

* Shared VIP routes put a VIP on a site only while that site sends the router prefixes, not just while its BGP session is up (the site-loss drill left 10.10.95.200 on a down site). Both drills are recorded.

## v2.35.1 - 2026-11-07

### Fixed

* The household view reads Unknown, not Failed, for Wi-Fi or cameras when their exporter stops reporting (UniFi Poller on a lost site), as the site-loss drill showed.

## v2.35.0 - 2026-11-07

### Added

* A House systems section on Home Assistant's Home dashboard shows the household six plain states (Internet, Wi-Fi, Automation, Cameras, Apps, Monitoring) from new per-site homelab:house_state rules, and the Monitoring tab (the operator Grafana) is now admin-only.

## v2.34.0 - 2026-11-07

### Added

* Six Grafana preview features on trial (state kept across drilldowns, fitted table columns, auto-height panels, tabular digits, colorblind-safe palettes, recently viewed boards), with the browser rehearsal running the same set.

## v2.33.0 - 2026-11-07

### Changed

* Per-app recovery objectives are final, no longer provisional (RPO 30 h, RTO 1 h for every app, overridable in inventory.py).

## v2.32.1 - 2026-11-07

### Fixed

* `site-failover` no longer lets its SSH calls drain stdin, which made the switchover prompt read EOF when the answer was piped in, and an unreachable site now fails loudly instead of reading as an app that isn't deployed.

## v2.32.0 - 2026-11-07

### Changed

* Grafana reference boards are kept only under a license their publisher states. NGINX uses ingress-nginx's own board, and generated Router and Analytics tabs replace the MikroTik and Plausible boards. Timeseries legends now name each series by the labels its query keeps.

## v2.31.0 - 2026-11-07

### Added

* 28-day availability for each SLO over the metrics archive, with the share of the window each datasource covers, on the Observability board's Objectives tab.

## v2.30.0 - 2026-11-07

### Added

* The Wi-Fi & LAN board measures site 2's Wi-Fi dependency, with each site host's uplink rate and traffic and the site 2 host's signal, access point and association uptime.

## v2.29.0 - 2026-11-07

### Added

* Databases outside CloudNativePG (MongoDB, Immich's Postgres, ClickHouse, Valkey) on the Databases & Backups board, from their workloads' readiness and restarts, and Plausible's probe now requires ClickHouse to answer.

## v2.28.0 - 2026-11-07

### Changed

* State values on the observability boards use colored cells and backgrounds for readable contrast, Unready workloads sums per app instead of one line per collector restart, and the first review of performance, accessibility and privacy is recorded.

## v2.27.0 - 2026-11-07

### Added

* Per-app recovery point and restore time objectives on the Databases & Backups board, from each app's scheduled PVC backups, primary databases and standby restore drills.

## v2.26.0 - 2026-11-07

### Added

* Keep failover, Flux, upgrade and network events as Prometheus series on each site, listed on History tabs of the Kubernetes & GitOps, Sites & Failover and Network & Routing boards.

## v2.25.0 - 2026-11-07

### Changed

* Record the licenses of the pinned reference boards where their publishers state one (UniFi Poller boards are MIT), and mark the rest as pending.

## v2.24.0 - 2026-11-07

### Added

* Document how to reach, recover, review and drill the observability stack on each site.

### Removed

* Retire the Homelab (classic) board, the last one pinned to a single Windows host; its panels are on the generated boards and the Windows Exporter board.

## v2.23.0 - 2026-11-07

### Added

* Rule fixtures for an idle database, an app with no traffic, an expiring certificate and a failed restore drill.

## v2.22.0 - 2026-11-07

### Changed

* The kept hand-made Grafana boards are mounted by their own providers instead of the sidecar, so each UID has one owner and removing a board's file retires it.

## v2.21.0 - 2026-11-07

### Changed

* Telegram alerts from the charts' own rules link to the Alerts board for the alerting site at the incident time, and Alertmanager now knows its external URL.

## v2.20.0 - 2026-11-07

### Changed

* Every alert links to its domain board scoped to the alerting site, so Telegram messages open the right board at the incident time; a test keeps new alerts from skipping it.

## v2.19.0 - 2026-11-07

### Changed

* Replace the empty UI-made Alertmanager / Overview board with the pinned kube-prometheus mixin board under the same UID.

## v2.18.0 - 2026-11-07

### Added

* Operator boards link from a domain panel to its entity board (ingress, router, node, Windows host, access point) on the clicked series or row, keeping the incident time range.

## v2.17.0 - 2026-11-07

### Added

* Deploy Pyrra on both sites with probe-based SLOs (Internet, Home Assistant's name, shared-VIP names, MQTT) over 14-day windows that fit local retention, and show their availability, error budget and window coverage on the Observability board.

### Changed

* Telegram alerts link to their dashboard scoped to the incident, from an hour before the alert started to now while it fires, or to 15 minutes after it resolved.

## v2.16.0 - 2026-11-07

### Added

* Report the metrics archive's lag, history depth, size and free space per site from the Compactor's block index, and alert when it falls over 4 hours behind or runs low on space.
* Probe every shared-VIP name from both sites the way a client does (router DNS, verified TLS, ingress routing), record the certificate expiry and the serving site from a new X-Homelab-Site header, and show which site the router sends each shared VIP to.
* Scrape the Cilium mesh API and KVStoreMesh on both sites, add a mesh hop to the network path state, and report OCIRepository and HelmRepository readiness alongside the other Flux resources.
* The site-lease fence attests each warm app it checked (lease, result, time), and a standby's fence prerequisite is met only by a fresh attestation from the other site, read over the mesh.
* Give Grafana's Alertmanager datasource a fixed UID, add an Alertmanager tab to the Alerts board (alerts held, silences, configuration reload, notifications), and remove the Angular panel plugins Grafana 13 can't load from each site's volume.

## v2.15.0 - 2026-11-07

### Added

* Map every generated dashboard panel to evidence sources, freshness and runbooks, add read-only source auditing, and preserve incident time and multiple sites in diagnosis links.

## v2.14.1 - 2026-11-07

### Fixed

* Keep recovery unknown without per-app fencing and restore proof, reject future evidence, and count selected sites and workload observations once.

## v2.14.0 - 2026-11-07

### Added

* MQTT evidence: each site logs in to mosquitto as a new observability user and reads the connected-client count, for the Home Automation board.

## v2.13.1 - 2026-11-07

### Fixed

* Run Reloader on homelab-wsl-02 too: workloads there kept running old config after a ConfigMap or Secret change (the evidence collector ran 2-hour-old code).

## v2.13.0 - 2026-11-07

### Added

* Recovery evidence per warm app and site (database, backup, restore drill, site lease), so recovery readiness is no longer always Unknown.

## v2.12.0 - 2026-11-07

### Added

* Service state from content probes: each app's health URL, checked for an expected answer from the site that runs it; Standby on the other site.

## v2.11.0 - 2026-11-07

### Added

* Network board: per-site path state by hop (WireGuard tunnel, router BGP, Cilium node BGP) and routes received per site, with router BGP sessions from mktxp.

## v2.10.0 - 2026-11-07

### Changed

* Grafana is a warm app like Firefly: one name (grafana) on the homelab-wsl-first VIP, a standby on homelab-wsl-02 with a replica of its database, moved with task failover. Replaces the separate grafana-02 instance.

## v2.9.1 - 2026-11-07

### Fixed

* Point grafana-02 at site 2 directly, since requests to the shared VIP reached site 1 and got a 404.

## v2.9.0 - 2026-11-07

### Added

* Run a second Grafana on site 2 at grafana-02, with its own database and login, so the dashboards survive losing site 1.

## v2.8.0 - 2026-11-07

### Changed

* Keep 15 days of site 1 metrics on the new C volume instead of 2 days on an emptyDir.

## v2.7.1 - 2026-11-07

### Fixed

* Make the site 1 monitoring volume initialize on Windows PowerShell 5.1, fail the task on errors, and refuse claims before the disk is mounted.

## v2.7.0 - 2026-11-07

### Added

* Add a 20Gi ext4 monitoring volume on C for site 1, mounted into the running worker with no node restart.

## v2.6.0 - 2026-11-07

### Added

* Collect Cilium metrics on site 1, and point the Windows commit alerts at desktop apps rather than restarting WSL.

## v2.5.1 - 2026-11-07

### Fixed

* Probe the archive and Internet paths and report workload state, so the overview shows real status instead of permanent Unknown.

## v2.5.0 - 2026-11-07

### Added

* Scrape the Flux controllers on both sites and turn on Cilium and Hubble metrics on homelab-wsl-02.

## v2.4.0 - 2026-11-07

### Added

* Serve the generated dashboards in Grafana and make Homelab the home page, keeping the previous board as Homelab (classic).

## v2.3.0 - 2026-11-07

### Added

* Label every series with its site and add a partial-tolerant Thanos global view, with block upload to the WSL-02 archive and live evidence rules on both sites.

## v2.2.1 - 2026-11-07

### Fixed

* Correct the Grafana backup health expression and compile all Flux health gates with lifecycle fixtures before deployment.

## v2.2.0 - 2026-11-07

### Changed

* Upgrade Grafana to 13.3 with an authenticated bounded renderer, preserve existing dashboard and datasource identities, and provision pinned reference exports from git.

## v2.1.2 - 2026-11-07

### Fixed

* Run the single-node archive with a Recreate Deployment and retained claims so failed revisions can recover declaratively.

## v2.1.1 - 2026-11-07

### Fixed

* Copy Garage credentials into an owner-only runtime volume so its strict permission check works with Kubernetes fsGroup.

## v2.1.0 - 2026-11-07

### Added

* Deploy a private Garage object store on WSL-02 and read-only evidence collectors on both sites, prepare the Grafana database upgrade backup, and add generated dashboards and bounded Thanos components with offline failure tests.

## v2.0.4 - 2026-11-07

### Fixed

* wsl_time creates /etc/systemd/timesyncd.conf.d first: Ubuntu ships none, so the apply after #1874 failed on both distros.

## v2.0.3 - 2026-11-07

### Fixed

* Both WSL sites keep time the same way: Windows Time (windows_time) and the distro's timesyncd (wsl_time) sync from the router. WSL-02 goes back to the TSC page clocksource: the MSR one ran just as slow (its slow VM clock is a host problem, the BIOS first).

## v2.0.2 - 2026-11-07

### Fixed

* WSL-02's VM clock ran ~13% slow on the Hyper-V TSC page clocksource (every timer in homelab-wsl-02 slow, AlertmanagerClusterCrashlooping firing); its .wslconfig now pins hyperv_clocksource_msr, a per-host wsl_clocksource in windows_host_settings.

## v2.0.1 - 2026-11-07

### Fixed

* The site distro masquerades node egress by any interface but the site tunnel (as Docker did), so the desktop cluster reaches SW03 and the APs through wg01-home again (SNMP, smokeping); PGReplication skips replica clusters, whose idle-time lag isn't lag (StandbyReplicaBehind covers them).

## v2.0.0 - 2026-11-07

### Breaking

* Two WSL sites, one platform. homelab-wsl and homelab-wsl-02 both run Cilium (homelab-wsl moved in place from Flannel) with no kube-proxy and no MetalLB: LB IPAM with L2 announcements, BGP to the router over per-site WireGuard, and Cluster Mesh with global Services. Shared VIPs (internal ingress, MQTT) fail over between sites. Every app has its own CNPG cluster and the shared databases/postgres cluster is retired; movable apps keep a warm standby on the other site, and bin/site-failover moves them (UniFi, Ombi, Wizarr, Jellyfin, Plausible and the transcriber now run on homelab-wsl-02).

## v1.226.0 - 2026-11-07

### Changed

* Plausible runs on homelab-wsl-02 with its Postgres primary there; homelab-wsl keeps a standby (database replica, app at 0), and analytics.tnwks.us reaches it through cloudflared over Cluster Mesh.

## v1.225.0 - 2026-11-07

### Removed

* The shared databases/postgres CNPG cluster is retired on homelab-wsl: every app runs on its own cluster. Its last backup stays in S3; the CNPG alerts now wait for the operator instead, and the apps' finished import patches are gone.

## v1.224.0 - 2026-11-07

### Added

* Plausible can move between the WSL sites: its Postgres runs as a CNPG replica cluster on homelab-wsl-02 (cnpg-standby), its Service is global with service-upstream Ingresses, and bin/site-failover moves its ClickHouse volume with a transfer-only kopiur policy.

## v1.223.0 - 2026-11-07

### Changed

* Plausible gets its own CNPG cluster (databases/plausible-pg), imported from the shared cluster, the last app to leave it; its owner-role Secret moves next to it.

## v1.222.0 - 2026-11-07

### Changed

* Jellyfin runs on homelab-wsl-02 (with an empty library; the media on the desktop's E: stays put): homelab-wsl keeps it at 0, jellyfin.tnwks.us reaches it through cloudflared over Cluster Mesh, and jellyfin.internal.tnwks.us is on the homelab-wsl-02-first shared VIP.

## v1.221.0 - 2026-11-07

### Added

* Jellyfin can move between the WSL sites: replica toggle, global Service and Service-upstream Ingresses, a transfer-only kopiur policy for its config, a site-failover entry (prebind with its library volume, root restore), and homelab-wsl-02 deploying it at 0. Its media library stays on the desktop.

## v1.220.1 - 2026-11-07

### Fixed

* site-failover clear and status only touch an app's own override keys when prefixes nest: clearing ombi no longer clears ombi-f's OMBI_F_REPLICAS.

## v1.220.0 - 2026-11-07

### Changed

* Ombi, Ombi-f and Wizarr run on homelab-wsl-02; homelab-wsl keeps them at 0, and their public names reach them through cloudflared over Cluster Mesh. site-failover's app check passes on exit 0 even when the command prints nothing.

## v1.219.1 - 2026-11-07

### Fixed

* Ombi and Ombi-f can move: homelab-wsl-02 has the SECRET_PREFIX cluster secret Ombi-f's HelmRelease needs, and their restores run as root so they can write into the chart-created PVC. site-failover gains --no-rollback (fix forward: a failed copy leaves the app stopped instead of moving it back) and refuses before stopping anything when a target PVC is missing.

## v1.219.0 - 2026-11-06

### Added

* Ombi, Ombi-f and Wizarr can move between the WSL sites: replica toggles, global Services and Service-upstream public Ingresses (cloudflared reaches them over Cluster Mesh), transfer-only kopiur policies, site-failover entries, and homelab-wsl-02 deploying them at 0. The production namespace allows root kopiur movers (Wizarr's root-owned database).

## v1.218.0 - 2026-11-06

### Added

* MQTT on a shared VIP: mqtt.internal.tnwks.us (10.10.95.11, homelab-wsl first) reaches the broker on whichever site runs it. homelab-wsl-02 deploys mosquitto at 0 as a standby, and the broker's Services are global; the per-site address behind the desktop's LAN bridge stays.

## v1.217.0 - 2026-11-06

### Added

* Public names follow their apps between the WSL sites: Mealie's Service is global, and Home Assistant's and Mealie's public Ingresses go through the Service, so cloudflared and the public ingress on homelab-wsl reach the app over Cluster Mesh when it runs on homelab-wsl-02.

## v1.216.1 - 2026-11-06

### Fixed

* Internal names resolve for musl (Alpine) clients too: a public wildcard TXT for *.internal.tnwks.us turns the AAAA answer the router forwards from NXDOMAIN into NODATA, so the router's A record is used.

## v1.216.0 - 2026-11-06

### Changed

* Internal names on the shared VIPs: the apps deployed on both WSL sites resolve to 10.10.95.200 (homelab-wsl-02 first) or 10.10.95.10 (homelab-wsl first: Home Assistant, Firefly), so a site failure or a switchover moves their traffic with no DNS change. The mobile VPN may reach the shared VIPs.

## v1.215.0 - 2026-11-06

### Changed

* Two shared VIPs instead of one, each preferring the site that runs its apps: the router's VIP pool is split in halves (10.10.95.0/25 homelab-wsl first, 10.10.95.128/25 homelab-wsl-02 first), and the internal ingress is on 10.10.95.10 and 10.10.95.200, so an app's traffic doesn't cross the tunnels twice.

## v1.214.1 - 2026-11-06

### Fixed

* Firefly's internal login check uses the site's oauth2-proxy URL, so homelab-wsl-02's ingress (the shared VIP, or a switchover) serves it instead of failing with 500.

## v1.214.0 - 2026-11-06

### Added

* Home Assistant and Firefly have global Services too, and their and UniFi's internal Ingresses go through the Service, so either site's ingress serves every app that is deployed on both sites, wherever it runs.

## v1.213.0 - 2026-11-06

### Added

* The apps that run on homelab-wsl-02 (transcriber, changedetection, Immich, immichframe, the kitchen screensaver, qBittorrent, playwright-mcp) have global Services, and their internal Ingresses go through the Service, so either site's ingress, and so the shared VIP, serves them over Cluster Mesh.

## v1.212.0 - 2026-11-06

### Added

* The first shared VIP: both WSL clusters' internal ingress on 10.10.95.200, announced over BGP, with the router preferring homelab-wsl and failing over to homelab-wsl-02. DNS doesn't use it yet.

## v1.211.1 - 2026-11-06

### Fixed

* nfs-server reconciles again: the gdrive-sync PVC stays on local-path (ext4 on worker-1), as it was created, instead of a class patch Flux can't apply to a bound claim.

## v1.211.0 - 2026-11-06

### Added

* A least-privilege path into Google Drive: nfs-server exports /gdrive-sync (cluster nodes write, squashed to one uid; the desktop only reads), UniFi's .unf lands there from whichever site runs the controller, and the desktop's tnwks-gdrive-sync copies new files into G:\My Drive\Backup\nfs-gdrive-sync, mounting only that folder and only inside its own unit. It replaces tnwks-unifi-backup.

## v1.210.1 - 2026-11-06

### Fixed

* Ansible Hosts: the controller cache (Coral shim and Windows downloads) is kept in the Actions cache, so most runs skip installing mingw-w64 from GitHub's Ubuntu mirror, whose stalled downloads failed plan jobs; a cache miss retries against archive.ubuntu.com.
* UniFi on homelab-wsl-02: the UI's login check uses the site's oauth2-proxy URL instead of an in-cluster address that only exists on homelab-wsl, and the inform Service is global, so APs still informing the desktop (a cached `unifi` address) reach the controller over Cluster Mesh.

## v1.210.0 - 2026-11-06

### Changed

* The UniFi controller runs on homelab-wsl-02: the router's `unifi` record (the APs' inform host) and `unifi.internal.tnwks.us` point at WSL-02, and homelab-wsl keeps the controller and unpoller at 0. Home Assistant reaches it over Cluster Mesh.

## v1.209.1 - 2026-11-06

### Fixed

* UniFi's MongoDB volume can be copied between sites: the probes' mongosh logs no longer land in the database volume (HOME=/tmp), and the transfer snapshot skips the old ones, which the mover couldn't read.

## v1.209.0 - 2026-11-06

### Added

* The UniFi controller's Service is global across the WSL sites (Cilium Cluster Mesh), so Home Assistant, unpoller and CI reach it on either site; the desktop's .unf copy to Google Drive skips cleanly while the controller runs on the other site.

## v1.208.1 - 2026-11-06

### Fixed

* homelab-wsl-02's internal sites answer again: Cilium's L2 announcements ignore externalTrafficPolicy, and after the agents restarted, the ingress VIP's lease went to a node without an ingress pod, which dropped the traffic. Ingress and k8s-gateway use externalTrafficPolicy Cluster on both WSL clusters.

## v1.208.0 - 2026-11-06

### Added

* Cilium Cluster Mesh between homelab-wsl and homelab-wsl-02: a shared Cilium CA, a clustermesh-apiserver (KVStoreMesh) on a LoadBalancer VIP at each site (10.5.0.210, 10.6.0.210), and native routing for both sites' pods over the routed network, so Services can be global across the sites.

## v1.207.0 - 2026-11-06

### Removed

* MetalLB is gone from homelab-wsl: Cilium LB IPAM and L2 announcements hand out and answer for its LoadBalancer IPs (the same 10.5.0.200-220 range and addresses), as on homelab-wsl-02. Shared VIPs no longer need a loadBalancerClass there.

## v1.206.3 - 2026-11-06

### Fixed

* homelab-wsl's API server is quiet again: Cilium's LB IPAM, woken by the shared VIP pool, kept clearing the status of MetalLB's LoadBalancer Services while MetalLB rewrote it (about 480 API requests a second). On homelab-wsl Cilium now takes only Services that ask for its class.

## v1.206.2 - 2026-11-06

### Fixed

* The sites pages and the sites-builder runner mount their NFS share again on homelab-wsl without kube-proxy: nfs-server runs on its node's host network and the mounts use that node's address, because the kernel NFS client can't reach a ClusterIP through Cilium's kube-proxy replacement. The export now admits only the node subnet.

## v1.206.1 - 2026-11-06

### Fixed

* homelab-wsl runs without kube-proxy, now that Cilium's kube-proxy replacement handles Services there.

## v1.206.0 - 2026-11-06

### Added

* Cilium BGP on homelab-wsl too: its nodes peer with the distro's FRR and announce their pod CIDRs, and the router and homelab-wsl-02's distro accept homelab-wsl's new pod range (10.46.0.0/16) instead of Flannel's 10.42.

## v1.205.1 - 2026-11-06

### Fixed

* The Weave GitOps dashboard is reachable again on homelab-wsl: Flux's NetworkPolicies, now enforced by Cilium, only admit traffic from inside flux-system, so a policy lets the ingress controllers (and Prometheus, for metrics) in.

## v1.205.0 - 2026-11-06

### Changed

* homelab-wsl runs on Cilium: Flannel is removed, its pod network is 10.46.0.0/16 (cluster-pool IPAM, kept for rebuilds through CILIUM_IPAM_MODE), and it uses the shared Cilium Kustomization like homelab-wsl-02. NetworkPolicies are enforced on every cluster now.

## v1.204.0 - 2026-11-06

### Changed

* homelab-wsl runs entirely on Cilium's datapath: kube-proxy replacement, BPF masquerade and host routing, and NetworkPolicy enforcement, now that every pod has a Cilium address. The migration node config is removed.

## v1.203.0 - 2026-11-06

### Changed

* homelab-wsl's Cilium move: a CiliumNodeConfig lists the nodes Cilium takes over, each from its agent's next restart.

## v1.202.0 - 2026-11-06

### Changed

* homelab-wsl starts its move from Flannel to Cilium: Cilium runs next to Flannel in migration mode with its own pod range (10.46.0.0/16), and ingress-nginx trusts both pod ranges meanwhile. No pod moves until a node is enrolled.

## v1.201.0 - 2026-11-06

### Changed

* Home Assistant's trusted proxies are in git: the init container adds every WSL site's pod CIDR (10.42, 10.44, 10.46) to HA's HTTP settings store before it starts, so a switchover to homelab-wsl-02, or homelab-wsl's move to Cilium, keeps the ingress trusted with no UI step.

## v1.200.2 - 2026-11-06

### Fixed

* immich-sync runs again on homelab-wsl-02: it failed every hour with "Name does not resolve" for Home Assistant's LAN name, because the Alpine image's musl resolver gives up on the router's NXDOMAIN answer for AAAA. It now uses the glibc (slim) Python image.

## v1.200.1 - 2026-11-06

### Security

* privacy-check fails on AI attribution (a tool's "generated with" line, its link, or a co-author trailer naming the vendor) in commit messages, PR titles and bodies, and comments, so the hooks and the required privacy check stop it before it is published.

## v1.200.0 - 2026-11-06

### Added

* Stage B of the routed multi-site network, ready to run: `talos_clusters` carries each WSL cluster's Docker network options (nat-unprotected, no masquerading, bridge `br-site1`/`br-site2`), `01-talos-bootstrap.yml` creates the network with them when it's missing and only warns when an existing one differs, and `talos/wsl/recreate-network.sh` (`task talos:network:wsl`, `talos:network:wsl-02`) moves a running cluster onto it in place, about 90 s down, with `--dry-run` and `--rollback`. Both distros turn on `wsl_site_routing_masquerade` now (no change next to Docker's own masquerade). The swap itself is the owner's step.

## v1.199.2 - 2026-11-06

### Fixed

* Kitchen display: the to-do lists (routines, rewards, lists, notes) subscribe again by themselves after an HA restart, so the wall display no longer keeps the day before's checks when the first try after the restart is rejected; the AM/PM week grid shows the whole week (the history request had no end_time, so HA returned only Sunday).

## v1.199.1 - 2026-11-06

### Fixed

* homelab-wsl-02 runs without kube-proxy: Talos kept deploying it next to Cilium's kube-proxy replacement, because deleting the KubeProxyConfig document doesn't disable it; the patch now also sets cluster.proxy.disabled.

## v1.199.0 - 2026-11-06

### Added

* Cilium BGP on homelab-wsl-02: every node peers with its distro's FRR and announces its pod CIDR (and, later, shared VIPs from a new `shared-vip` pool), so the router learns the site's pods. The control plane is off by default (`CILIUM_BGP_ENABLED`); homelab-ms-01 is unchanged.

## v1.198.0 - 2026-11-06

### Added

* Site routing, Stage A: each WSL distro gets its WireGuard site tunnel to the router (wg-quick), FRR 10.5 in a pinned container peering BGP over it (with a Cilium peer group ready for Stage C), and persistent forwarding, MSS clamping and connmark return routing (role wsl_site_routing, tag site-routing).

## v1.197.1 - 2026-11-06

### Fixed

* Ansible Hosts: the controller-tools apt step is time-boxed and retried, so a stalled download on GitHub's Ubuntu mirror no longer runs the plan job into its 20-minute limit.

## v1.197.0 - 2026-11-06

### Added

* The UniFi controller can move between the WSL sites: homelab-wsl-02 deploys it (and unpoller) at 0 with its own inform VIP and LAN bridge, the router admits the APs to either host, `bin/site-failover` copies both of its volumes, and UniFi metrics are federated to the other site.

## v1.196.1 - 2026-11-06

### Fixed

* Pod networks of every WSL site: qBittorrent's auth whitelist covers homelab-wsl-02's pods (and homelab-wsl's coming Cilium range), the Cilium IPAM mode is a cluster setting so a cluster moved from Flannel rebuilds the way it runs, and the Home Assistant docs list every site's pod CIDR for its trusted proxies.

## v1.196.0 - 2026-11-06

### Added

* Each WSL site watches the other: Prometheus federates from the other site over the LAN bridge (port 9090, peer only) and alerts when that site is unreachable or a standby replica falls behind its primary.

## v1.195.0 - 2026-11-06

### Changed

* The media stack runs on homelab-wsl-02 (moved with task failover) until a target-state decision; qbittorrent's internal name resolves to WSL-02.

## v1.194.3 - 2026-11-06

### Fixed

* The media stack's switchover restores with kopiur's privileged mode (a plain uid-0 mover has no capabilities and can't read other users' private files).

## v1.194.2 - 2026-11-06

### Fixed

* Home Assistant's standby builds on homelab-wsl-02 (its Prometheus token secret is encrypted for that site), and the media stack's switchover restores as root so owners survive.

## v1.194.1 - 2026-11-06

### Fixed

* The router's BGP connections to the WSL sites are created with the restapi provider, since the routeros provider can't write them on RouterOS 7.22+ (it always sends the removed add-path-out).

## v1.194.0 - 2026-11-06

### Added

* Home Assistant has a warm standby on homelab-wsl-02 (its recorder database a replica, the app at 0, backups suspended there), fenced by the home-assistant site lease.

## v1.193.0 - 2026-11-06

### Added

* mikrotik: WireGuard site tunnels (wg-site1, wg-site2), their firewall zones and eBGP with the WSL sites' distro FRR, for the multi-site routed network (docs/wsl/multi-site.md)
* A site lease for Home Assistant on the router, ahead of its standby on homelab-wsl-02.

## v1.192.1 - 2026-11-06

### Fixed

* task failover can prebind an app's PVCs on the new site (start it once, then stop) so apps whose pods share a local-path PVC don't end up split across nodes; the media stack uses it.

## v1.192.0 - 2026-11-06

### Added

* The media stack (sonarr, radarr, prowlarr, qbittorrent, recyclarr) is deployed on homelab-wsl-02 at 0, ready to move there with task failover (configs copied by kopiur, transfer only).

## v1.191.1 - 2026-11-06

### Fixed

* UniFi's Terraform workflows run only on homelab-wsl's ops runner (tnwks-ops-homelab-wsl), where the controller API is; each site's runner carries a site label.

## v1.191.0 - 2026-11-06

### Added

* A second network-device Terraform runner on homelab-wsl-02 (tnwks-ops-runner-wsl-02, label tnwks-ops-runner) with its own pod-contained wg03 WireGuard peer, so router and EdgeOS workflows run while homelab-wsl is down.

## v1.190.1 - 2026-11-06

### Fixed

* task failover:clear applies each site's cluster-settings from git before it drops an app's overrides, so the app can't fall back to defaults on the old site.

## v1.190.0 - 2026-11-06

### Changed

* Immich, immichframe and kitchen-screensaver run on homelab-wsl-02 (moved with task failover); their names resolve to WSL-02.

## v1.189.2 - 2026-11-06

### Fixed

* task failover's final check works for apps checked with a command (Immich), not only a URL.

## v1.189.1 - 2026-11-06

### Fixed

* homelab-wsl-02's cluster-secrets has OAUTH2_PROXY_CLIENT_ID, which Firefly's logout link needs, so Firefly's standby builds there.

## v1.189.0 - 2026-11-06

### Added

* Firefly and finance-sync have a warm standby on homelab-wsl-02 (both databases replicas, the app at 0, jobs and backups suspended there), fenced by the firefly site lease; task failover moves both databases together.

## v1.188.0 - 2026-11-06

### Added

* A site lease for Firefly (and finance-sync) on the router, ahead of its standby on homelab-wsl-02.

## v1.187.1 - 2026-11-06

### Fixed

* task failover rolls an app back onto the old site when the PVC copy fails, and fails fast on a refused kopiur mover; Immich's movers run unprivileged.

## v1.187.0 - 2026-11-06

### Added

* Immich, immichframe and kitchen-screensaver are deployed on homelab-wsl-02 at 0, ready to move there with task failover (library and Postgres copied by kopiur, transfer only).

## v1.186.0 - 2026-11-06

### Changed

* changedetection runs on homelab-wsl-02 (moved with task failover); its name resolves to WSL-02.

## v1.185.0 - 2026-11-06

### Added

* task failover moves apps without a standby database too (StatefulSets, PVCs the restore creates); changedetection is deployed on homelab-wsl-02 at 0, ready to move there.

## v1.184.0 - 2026-11-06

### Changed

* Grafana, LiteLLM, Vaultwarden, packing-api and the things API have their own Postgres clusters, imported from the shared one, which keeps its copies as the rollback.

## v1.183.0 - 2026-11-06

### Changed

* Grafana, LiteLLM, Vaultwarden, packing-api and the things API are stopped while their databases move to their own CNPG clusters.

## v1.182.0 - 2026-11-06

### Added

* Fencing for the warm apps: an app gate (waits while its site lease fences this site), a per-site database fence CronJob, and task failover --promote for an unplanned failover (refuses until the lease fences the dead site).

## v1.181.0 - 2026-11-06

### Added

* Site leases on the router for the warm apps (<app>.lease.tnwks.local): the site fenced from writing an app after an unplanned failover, or none.

## v1.180.0 - 2026-11-06

### Changed

* docs: the fencing design for an unplanned failover between the WSL sites (site leases on the router, an app gate, a database fence).

## v1.179.0 - 2026-11-06

### Added

* The transcriber's clip audio is backed up nightly by kopiur on the site that runs it, and restored weekly onto the standby.

## v1.178.1 - 2026-11-06

### Fixed

* homelab-wsl-02's Talos node containers come back after a reboot: Ansible sets restart policy unless-stopped on every Talos node container (talosctl 1.14 creates them with no).

## v1.178.0 - 2026-11-06

### Changed

* Home Assistant's recorder has its own Postgres cluster (home-assistant-pg), imported from the shared one, which keeps its copy as the rollback.

## v1.177.0 - 2026-11-06

### Changed

* Home Assistant is stopped while its database moves to its own CNPG cluster.

## v1.176.0 - 2026-11-06

### Changed

* litellm: prompt caching is on for every Claude model (`enable_anthropic_prompt_caching`), so requests without their own `cache_control` marks are cached too

## v1.175.0 - 2026-11-06

### Changed

* Firefly and finance-sync have their own Postgres clusters (firefly-pg, finance-sync-pg), imported from the shared one, which keeps its copies as the rollback.

## v1.174.0 - 2026-11-06

### Changed

* Firefly is stopped while its and finance-sync's databases move to their own CNPG clusters.

## v1.173.0 - 2026-11-06

### Changed

* The disaster-recovery doc covers moving an app between the two WSL sites, with the first drills' RTO and RPO.

## v1.172.1 - 2026-11-06

### Fixed

* task failover waits for the app to answer on the new site before it reports done (a Deployment can be Ready before the app listens).

## v1.172.0 - 2026-11-06

### Added

* A weekly standby restore on both WSL sites: the other site's newest kopiur snapshot of each warm app's PVC into this site's copy, alerting when it fails or goes stale.

## v1.171.2 - 2026-11-06

### Fixed

* task failover's preflight checks the replica's WAL replay against the old site's archive (it printed None on a replica).

## v1.171.1 - 2026-11-06

### Fixed

* ingress-nginx-internal resolves names over IPv4 only, so homelab-wsl-02's auth subrequest to homelab-wsl's oauth2-proxy works (the router answers AAAA with NXDOMAIN).

## v1.171.0 - 2026-11-06

### Changed

* The transcriber runs on homelab-wsl-02 (moved with task failover); homelab-wsl keeps its standby.

## v1.170.0 - 2026-11-06

### Changed

* transcriber.internal.tnwks.us resolves to WSL-02: the transcriber runs on homelab-wsl-02.

## v1.169.0 - 2026-11-06

### Added

* task failover (bin/site-failover): planned switchover of an app between homelab-wsl and homelab-wsl-02, with site-overrides, kopiur PVC copy and CNPG demote/promote with the token.

## v1.168.0 - 2026-11-06

### Added

* kopiur works in both directions between the WSL sites: each has the other's repository read-only, and homelab-wsl-02 carries the policies of its standby apps (schedules suspended), plus a transfer-only policy for the transcriber's audio.

## v1.167.0 - 2026-11-06

### Added

* The transcriber has a standby on homelab-wsl-02 (CNPG replica cluster from S3, the app at 0, its upstreams on homelab-wsl over the LAN bridge); homelab-wsl-02 creates apps' ServiceMonitors now that it runs Prometheus.

## v1.166.0 - 2026-11-06

### Changed

* The transcriber has its own Postgres cluster (transcriber-pg), imported from the shared one, which keeps its copy as the rollback.

## v1.165.0 - 2026-11-06

### Changed

* The transcriber is stopped while its database moves to its own CNPG cluster.

## v1.164.0 - 2026-11-06

### Changed

* The transcriber's replicas, upstream endpoints (Frigate RTSP, MQTT, LiteLLM, oauth2-proxy) and Helm wait come from cluster-settings, so another site can run it; TranscriberDown only fires where it's meant to run.

## v1.163.0 - 2026-11-06

### Added

* homelab-wsl exposes Frigate's go2rtc RTSP restream and LiteLLM to WSL-02 only (LAN bridge ports 8554 and 4000), for apps that move to homelab-wsl-02.

## v1.162.0 - 2026-11-06

### Added

* Mealie has a warm standby on homelab-wsl-02: its Postgres is a replica cluster of homelab-wsl's (WAL from S3, kubernetes/components/cnpg-standby), and Mealie is deployed there at 0 replicas.

## v1.161.0 - 2026-11-06

### Changed

* playwright-mcp runs on homelab-wsl-02 only; homelab-wsl's copy is scaled to 0.

## v1.160.3 - 2026-11-06

### Fixed

* Site DNS records under *.internal.tnwks.us (playwright-mcp on WSL-02) now answer instead of the wildcard.

## v1.160.2 - 2026-11-06

### Fixed

* Exact router DNS names (like a site record under *.internal.tnwks.us) now answer ahead of the wildcards that cover them.

## v1.160.1 - 2026-11-06

### Fixed

* Mealie now waits for its Postgres cluster to report Ready before it starts.

## v1.160.0 - 2026-11-06

### Changed

* Mealie has its own Postgres cluster (mealie-pg), imported from the shared one, which keeps its copy as the rollback.

## v1.159.0 - 2026-11-06

### Added

* The MikroTik answers `playwright-mcp.internal.tnwks.us` with WSL-02 (10.10.91.112, TTL 5m), more specific than the `*.internal.tnwks.us` wildcard: step 2 of moving playwright-mcp to homelab-wsl-02. Names served by homelab-wsl-02 live in `environments/prod/mikrotik/dns-sites.tf`.

## v1.158.0 - 2026-11-06

### Changed

* Mealie is stopped on homelab-wsl while its database moves to its own CNPG cluster (step 1 of 2). Its replica count is a per-app site switch now (`MEALIE_REPLICAS`, default 1).

## v1.157.0 - 2026-11-06

### Added

* playwright-mcp also runs on homelab-wsl-02, the pilot of moving an app there. Its replica count is the first per-app site switch (`PLAYWRIGHT_MCP_REPLICAS`, default 1; set per cluster in cluster-settings, at runtime in site-overrides).

## v1.156.0 - 2026-11-06

### Changed

* Home Assistant person alerts are set per adult: each adult has their own box on the Security dashboard's Alerts view (night window with ring-through-DND, away mode, day/time schedule) with a plain-words "Right now" line, decided by one shared template; the push text names the rule that sent it.

## v1.155.0 - 2026-11-06

### Changed

* homelab-wsl-02: the Alertmanager Watchdog alone keeps healthchecks.io `homelab-wsl-02` alive (the interim CronJob is gone), node-exporter runs there, and kopiur's PrometheusRule and ServiceMonitor are back on (after kube-prometheus-stack).

## v1.154.0 - 2026-11-06

### Added

* homelab-wsl-02 monitors itself: kube-prometheus-stack (the chart's Kubernetes rules plus the heartbeat, OOM, resource-pressure and site-override alerts) and its own Alertmanager to the same War Room. Alerts carry `cluster=<CLUSTER_NAME>` (was a fixed `homelab-wsl`). Its Watchdog pings healthchecks.io `homelab-wsl-02`, its delivery heartbeat the new `alert-delivery-wsl-02`. Windows host and app alerts stay on homelab-wsl, which scrapes both hosts.

## v1.153.0 - 2026-11-05

### Added

* homelab-wsl-02 runs kopiur: its own kopia repository at `kopiur-homelab-wsl-02/` (the shared ClusterRepository takes `KOPIUR_PREFIX`, default `kopiur/`, so homelab-wsl is unchanged) and homelab-wsl's repository read-only (`homelab-wsl`: no maintenance, adoption Ignore) for restores of its snapshots. Snapshot policies come with the apps.

## v1.152.0 - 2026-11-05

### Added

* homelab-wsl-02 has an off-site dead-man switch: a CronJob pings the new healthchecks.io check `homelab-wsl-02` every 2 minutes, and healthchecks.io messages Telegram when it goes quiet.

## v1.151.0 - 2026-11-05

### Added

* homelab-wsl-02 gets its backup credentials: a Roles Anywhere certificate (CN `homelab-wsl-02-backups`, issued 2026-11-05, valid a year) and the shared refresher CronJob, which turns it into 4-hour STS sessions (`aws-backup-sts` in `databases` and `kopiur-system`) for role `tnwks-rolesanywhere-backups-wsl-02`: reads the backup bucket, writes only homelab-wsl-02's prefixes.

## v1.150.1 - 2026-11-05

### Fixed

* cert-manager checks DNS-01 propagation over DNS-over-HTTPS: plain DNS is redirected to the MikroTik, whose `*.internal.tnwks.us` record answers the challenge name with NXDOMAIN, so the internal wildcard certificate could not be issued (homelab-wsl-02) or renewed (homelab-wsl, due 2026-11-22).

## v1.150.0 - 2026-11-05

### Added

* WSL-02 exposes homelab-wsl-02's internal ingress on the LAN (`10.10.91.112:80/443`), the same portproxy -> socat chain as DESKTOP-HKE05KI. `tnwks-lan-bridge` takes its target addresses per host (`wsl_lan_bridge_targets`, a systemd drop-in); without them the units are unchanged.

## v1.149.0 - 2026-11-05

### Added

* homelab-wsl-02 runs cert-manager (Let's Encrypt DNS-01 issuers, the internal and public wildcard certificates), ingress-nginx-internal on its LoadBalancer IP 10.6.0.200, and the CNPG operator with the barman-cloud plugin. Its Flux key joins the shared `kubernetes/` SOPS rule (every movable app runs on both clusters); the two secrets it needs now are re-keyed.

## v1.148.1 - 2026-11-05

### Fixed

* Docs: a Windows feature update removes the OpenSSH Server capability (seen on WSL-02, 23H2 to 25H2), so the sshd bootstrap has to run again after one; `windows-patching.md` and `windows-ansible.md` say so, and record WSL-02 on 25H2.

## v1.148.0 - 2026-11-05

### Changed

* The public tunnel DNS records live in `modules/cloudflare/tunnel-dns.tf` (inputs `tunnel_id`, `tunnel_public_hosts`, `tunnel_host_names`); the Cloudflare root only passes them, with `moved` blocks for the 16 records. No DNS changes.

## v1.147.0 - 2026-11-05

### Added

* homelab-wsl's Prometheus scrapes the other site's Windows host (WSL-02) over the LAN, next to its own (`PEER_WINDOWS_HOST_ADDR`/`_NAME`, `WINDOWS_HOST_NAME` in cluster-settings), and the Windows alerts (CPU, memory, commit, paging, disk, host down, Ansible drift) apply to every scraped host per `instance` instead of only DESKTOP-HKE05KI.

## v1.146.0 - 2026-11-05

### Removed

* external-dns is gone: the public Cloudflare records are in Terraform (`environments/prod/cloudflare/public-dns.tf`, #1736), so the controller, its HelmRepository, the `external-dns.alpha.kubernetes.io/target` and `hostname` annotations, the tunnel's `DNSEndpoint` and `cloudflared`'s dependency on it are removed. A new public app is a line in `local.cf1_public_hosts`.

## v1.145.0 - 2026-11-05

### Changed

* The public Cloudflare records (the app names behind the tunnel and `ingress` itself) are managed by Terraform (`environments/prod/cloudflare/public-dns.tf`), adopted with `import` blocks from what external-dns created. Adding a public app is a line in `local.cf1_public_hosts`. external-dns stays in `upsert-only` until it is removed in the next step.

## v1.144.0 - 2026-11-05

### Changed

* external-dns runs with `policy: upsert-only` instead of `sync`: it no longer deletes Cloudflare records. First step of moving the public records to Terraform; until then a second external-dns (homelab-wsl-02) can't delete homelab-wsl's records.

## v1.143.0 - 2026-11-05

### Changed

* Per-app CNPG clusters (`kubernetes/components/cnpg-cluster`) store their data on the cluster's default class (`local-path`, ext4 on every worker) instead of `STORAGE_CLASS_DATABASE` (worker-1-only `local-path-ext4` on homelab-wsl, which has no room), so each lands on whichever worker has room; `CNPG_STORAGE_CLASS` overrides it. The README explains two instances for an app whose database should move between workers.

### Removed

* Drop the shared Postgres cluster's `app` database: Mealie's database until 2026-11, kept since as its rollback copy, unused (no connections, same data as `mealie` from 2026-11-01). A CNPG `Database` with `ensure: absent` drops it on the running cluster.

## v1.142.1 - 2026-11-05

### Fixed

* The `tnwks-wsl-keepalive` task template carries the `IdleSettings` block Windows adds to every task, so the nightly check no longer reports WSL-02 as drifted (`changed=1` on that task every run).

## v1.142.0 - 2026-11-05

### Added

* WSL-02's windows_exporter and smartctl_exporter also admit DESKTOP-HKE05KI's address, so homelab-wsl's Prometheus can scrape the other site's Windows host over the LAN (`windows_monitoring_remote_extra`, per host).

## v1.141.0 - 2026-11-05

### Added

* Runtime switchover hook (`docs/wsl/multi-site.md`, "Switching an app"): every app Kustomization on both WSL clusters reads an optional ConfigMap `flux-system/site-overrides` after `cluster-settings` and `cluster-secrets`, so a value there wins. Nothing in git creates it; `SiteOverrideLingering` fires when one exists for more than a day. No effect until one is created.

## v1.140.0 - 2026-11-05

### Added

* AWS: a Roles Anywhere backup role per extra site (`rolesanywhere_backups_sites`), first `wsl-02`: certificate CN `homelab-wsl-02-backups`, profile `tnwks-ops-backups-wsl-02`. It reads the whole backup bucket (to replay and restore homelab-wsl's backups) and writes only its own prefixes (`cnpg/*/homelab-wsl-02*/*`, `kopiur-homelab-wsl-02/*`). homelab-wsl's role is unchanged.

## v1.139.1 - 2026-11-05

### Fixed

* Postgres backup alerts work per CNPG cluster: `PostgresBackupStale` groups by cluster instead of namespace (a fresh backup of one cluster hid a stale one in the same namespace), and `PostgresWALArchivingStalled` fires when archiving keeps failing, not when an idle database has written no WAL for an hour. Ready for one cluster per app (`kubernetes/components/cnpg-cluster`).

## v1.139.0 - 2026-11-05

### Added

* `05-talos-upgrade.yml` rolls any Talos-in-Docker cluster in `talos_clusters` (`-e talos_target=wsl-02`, `task talos:upgrade:wsl-02`); node names and health-check IPs come from the cluster entry. `01-talos-bootstrap.yml` writes the talosconfig to `~/.talos/config-<cluster>`, where the upgrade playbook and `mint-talosconfig.sh` look for it.

## v1.138.0 - 2026-11-05

### Added

* Reusable Kustomize component `kubernetes/components/cnpg-cluster`: an app's own CloudNativePG cluster in `databases` with small-cluster defaults (`shared_buffers` 32MB, `max_connections` 20), barman-cloud WAL archiving and daily base backups to `cnpg/<app>/<site>/` in the backup bucket. Set per app through `postBuild.substitute`; no app uses it yet.

## v1.137.0 - 2026-11-05

### Added

* Cluster definition for `homelab-wsl-02` (Talos in Docker on WSL-02): `talos/wsl-02` (multi-document patches for talosctl >= 1.14), `kubernetes/clusters/wsl-02` with Cilium as CNI and LoadBalancer (LB IPAM + L2 announcements, no MetalLB), local-path on the distro's ext4 vhdx, its own SOPS age recipient, and Flux applied from committed manifests over HTTPS (no `flux bootstrap`, nothing pushed to main). The bootstrap playbooks take any Docker-provisioned cluster from `talos_clusters`, and `02-cni-bootstrap.yml` installs Cilium with the HelmRelease's own values. The shared Cilium HelmRelease drops `CAP_SYS_MODULE` (Talos' Cilium values), which is what kept Cilium off WSL; the docs that said it can't run there are corrected. `task bootstrap:wsl-02`.

## v1.136.0 - 2026-11-05

### Added

* Distro role `wsl_cluster_tools` installs the CLIs the Talos bootstrap runs (talosctl, kubectl, helm, flux, sops, age, uv), pinned by version and SHA-256, on a distro without Homebrew. On for WSL-02, where homelab-wsl-02 will be bootstrapped.

## v1.135.0 - 2026-11-05

### Changed

* Renovate review: Ori only reviews an impact/high PR after the owner adds the new owner/review label; a Renovate push clears it again.

## v1.134.1 - 2026-11-05

### Fixed

* WSL-02's distro stays up: WSL stops a distro seconds after its last `wsl.exe` client exits, and nothing on WSL-02 held one open, so the watchdog's restart only lasted until its next run. New per-host task `tnwks-wsl-keepalive` (one `wsl.exe` client from boot) and watchdog switch `-KeepAliveTask`, which starts it again after a WSL restart. On for WSL-02 only.

## v1.134.0 - 2026-11-05

### Changed

* ARC runners: Ansible Hosts runs its sites side by side (tnwks-ansible scale set to 2 runners) and caches the Galaxy collections; per-task timings in the job summary; controller and listener metrics scraped, with a Grafana dashboard; sites-builder drops the unused dind sidecar, pins its runner image and scales from zero.

## v1.133.1 - 2026-11-05

### Fixed

* The Ansible downloads of pinned artifacts (Coral detector, monitoring agents, usbipd-win, Docker's apt key) wait up to 120s and retry 3 times instead of failing at the 10s default, which made the Ansible Hosts plan job fail twice in a row on slow GitHub downloads.

## v1.133.0 - 2026-11-05

### Added

* The WSL watchdog and the vhdx compaction task run on WSL-02: `Watch-TnwksWsl.ps1` takes `-SkipGateway` / `-SkipUsb` (per host, `wsl_watchdog_args`) so it only keeps WSL and the distro up where there is no OpenClaw gateway or Z-Stick, and `Compact-WslVhdx.ps1` gets the distro's vhdx per host (`vhdx_compact_vhdx`) and logs the free space of that drive. DESKTOP-HKE05KI's tasks are unchanged.

## v1.132.1 - 2026-11-05

### Fixed

* `windows_monitoring` creates the windows_exporter and smartctl_exporter directories before writing into them, so the first apply on a fresh Windows host (WSL-02) no longer fails at `config.yaml`.

## v1.132.0 - 2026-11-05

### Added

* Ansible site `site_wsl02` for WSL-02, the second WSL host, checked and applied by CI from homelab-wsl's runner, which reaches it over the LAN (2222, from DESKTOP-HKE05KI only) and jumps through the distro to Windows sshd (`wsl_ci_access` `permit_open`). New distro role `wsl_docker` installs Docker Engine from Docker's apt repository (pinned to 28.3.1, a no-op on DESKTOP-HKE05KI). Roles for hardware a host doesn't have (Coral, Z-Stick, UDP relays, backups, the watchdog) are skipped when their per-host list is empty, and `windows_host_settings` skips the Ethernet checks on a Wi-Fi host. WSL-02's unused hand-made llama.cpp portproxy and firewall rule are removed.

## v1.131.0 - 2026-11-05

### Added

* DHCP reservation for WSL-02 (10.10.91.112), the Windows host for the second WSL cluster `homelab-wsl-02`. It is on the wifi NIC for now; swap the MAC when the box is wired.

## v1.130.0 - 2026-11-05

### Changed

* CI: the secret scan, privacy, label, changelog and release workflows now call the reusable workflows in iT3E/github-workflows (v1.4.1) instead of keeping their own copies, and PRs that touch workflows get an actionlint check. The required checks are now named betterleaks / betterleaks and privacy / privacy.

## v1.129.1 - 2026-11-05

### Fixed

* Ansible Hosts: the summary and the drift metrics counted a host twice when one run covered both host playbooks (each playbook prints a cumulative recap); `drift` can be dispatched by hand.

## v1.129.0 - 2026-11-05

### Added

* Ansible host config is GitOps: `.github/workflows/ansible-hosts.yaml` runs `windows-host.yml` and `wsl-distro.yml` per site from a new self-hosted `tnwks-ansible-<cluster>` runner, posting a `--check --diff` summary on PRs, applying on merge, and replacing the WSL systemd timer as the nightly drift check (now covering the WSL distro too). Logs and PR comments carry only recap counts and task names; the diffs are an age-encrypted artifact. The runner has its own SSH and age keys (docs/operations/ansible.md).

## v1.128.0 - 2026-11-05

### Changed

* mikrotik: allow ICMP from the desktop to the 3 UniFi APs and SW03, so smokeping's AP and switch pings (and `WifiAPUnreachable`) no longer depend on the desktop's wg01-home VPN tunnel

## v1.127.0 - 2026-11-05

### Changed

* mikrotik: allow SNMP (udp/161) from the desktop to SW03 only, so the snmp-exporter scrape of the AP ports no longer depends on the desktop's wg01-home VPN tunnel (new zone pair `190-unifi-frontend-910-switch-mgmt`, also in the generator's `MONITORING_ZONE_RULES`)

## v1.126.0 - 2026-11-05

### Added

* Home Wi-Fi monitoring: a git-managed "Home Wi-Fi" Grafana dashboard, Wi-Fi alerts in `wifi.yaml` (unpoller blind, AP uplink below 1G, AP unreachable, AP switch port flapping, channel busy, retries, satisfaction, AP reboot outside the upgrade window), smokeping pings of the three APs and SW03, and an snmp-exporter scrape of the AP ports on SW03.

## v1.125.0 - 2026-11-05

### Added

* Ansible now owns the last hand-managed Windows host pieces: usbipd-win is pinned (MSI checked by SHA-256) and the Z-Stick's forced bind is enforced (role `windows_usb_attach`), and the tcp/2222 (WSL sshd) and tcp/18789 (OpenClaw gateway) forwards are LAN bridge ports, so their portproxy entries follow the WSL address; `tnwks-lan-bridge-2222`/`-18789` replace the hand-made rules, with the same any-address scope.

## v1.124.0 - 2026-11-05

### Added

* CI for Ansible (`.github/workflows/ansible.yaml`): every PR touching `infrastructure/ansible/` syntax-checks each playbook and runs ansible-lint (production profile, `.ansible-lint`) on the pinned controller; `task ansible:lint` runs the same locally.

## v1.123.0 - 2026-11-05

### Changed

* unifi: 5 GHz Roaming Assistant at -73 dBm, Kitchen 5 GHz power to medium and Master 2.4 GHz power to high, from the 2026-11-04 Wi-Fi analysis; the module now takes optional per-radio `tx_power_mode`/`tx_power` and `wlan.roaming_assistant_5g_rssi`

## v1.122.0 - 2026-11-05

### Added

* Ansible role `windows_sshd`: the nightly check now covers the Windows OpenSSH server Ansible connects through, by running `Install-TnwksWindowsSshd.ps1 -Check` (check only by default, since rewriting sshd_config restarts sshd).

### Changed

* Ansible: every Windows host and WSL distro script now ships with the role that deploys it (`roles/<role>/files/`), and `infrastructure/wsl-host/` is gone. The UniFi and Aruba backup timers (role `wsl_backups`) and the nightly Windows drift check (role `wsl_drift_check`) are Ansible roles on the WSL distro instead of `sudo install` tasks.

## v1.121.0 - 2026-11-05

### Changed

* Ansible: one inventory (`inventory/hosts.yml`) with `windows_hosts`, `wsl_distros`, `mikrotik` and per-site groups; one pinned ansible-core for every playbook (uv: `pyproject.toml` and `uv.lock`); `ansible.cfg` paths that resolve; pinned SSH host keys; the Windows host account in SOPS; `playbooks/wsl-distro.yml` replaces the per-role WSL playbooks (docs/operations/ansible.md).

### Removed

* Ansible: the k3s, kube-vip, Kasm and Proxmox playbooks, roles and inventory, and the unused Galaxy roles and collections.

## v1.120.0 - 2026-11-05

### Changed

* terraform: rename the Cloudflare TFC workspace to `tnwks-cloudflare-prod` (same workspace and state, now in the AWS project and declared in `modules/tfc`, adopted by `aws-init` imports), and drop the healthchecks `moved` block now that the runner has applied it

## v1.119.0 - 2026-11-05

### Changed

* terraform: move the healthchecks.io checks into `modules/healthchecks` with `environments/prod/healthchecks` as a thin root (`moved` blocks, no checks recreated), and plan/apply both the healthchecks.io and Cloudflare roots in CI on the self-hosted runner (`healthchecks-{plan,apply}.yaml`, `cloudflare-{plan,apply}.yaml`, shared `.github/actions/runner-terraform`) instead of from the desktop

## v1.118.1 - 2026-11-04

### Fixed

* Frigate sv3c_west: a motion mask over the eave and the clock overlay (which counted as motion all night and kept the playhouse in front of the detector) and a person mask on the playhouse's front wall, which the Coral model scored as a person at night and set off two false night alerts.

## v1.118.0 - 2026-11-04

### Added

* Check-only Ansible role windows_host_settings (.wslconfig byte for byte, Ethernet power settings, Wi-Fi off, High performance plan; drift fails the run, nothing is ever set on the NIC) and a nightly drift check: the WSL timer tnwks-windows-drift-check runs the Windows --check against main and reports through windows_exporter's new textfile collector, with alerts WindowsHostConfigDrift and WindowsHostDriftCheckStale.

## v1.117.0 - 2026-11-04

### Changed

* The Windows host's USB attach task (Z-Stick only now, Coral handling off by default), the WSL watchdog and the vhdx compaction task are Ansible-managed (roles windows_usb_attach, windows_wsl_maintenance) with their scripts in the repo; the watchdog stops trying to attach the Coral, and the WSL role wsl_usb_attach keeps the Coral's unit disabled.

## v1.116.0 - 2026-11-04

### Changed

* The Windows UDP relays (role windows_udp_relay) and the Windows half of the TCP LAN bridge (windows_lan_bridge: sync script, ports.json, firewall rules, the tnwks-lan-bridge-sync task) are now managed by Ansible; the Register-*.ps1 scripts are removed. Sync-TnwksLanBridge.ps1 reads its ports from ports.json, leaves entries that already point at WSL alone, and no longer touches firewall rules.

## v1.115.0 - 2026-11-04

### Changed

* The Windows host's monitoring agents (windows_exporter, smartmontools, smartctl_exporter, their task and firewall rules) are now the Ansible role windows_monitoring, run by task wsl-host:monitoring and wsl-host:monitoring-check; Install-TnwksWindowsMonitoring.ps1 is removed. Scheduled tasks on the host are declared as whole task XML through the new tnwks_win_scheduled_task module.

## v1.114.0 - 2026-11-04

### Changed

* Frigate detects objects on the USB Coral again, now served natively by the Windows host's tnwks-coral-detector-0 service through Frigate's zmq detector instead of usbip, which takes OpenVINO off the WSL CPU.

## v1.113.1 - 2026-11-04

### Fixed

* FinanceSyncNeverSucceeded waits until a finance CronJob's first run was actually due, so a new weekly job no longer alerts days before its first Monday run.

## v1.113.0 - 2026-11-04

### Added

* Prometheus scrapes the Windows Coral detector services (job coral-detector), with alerts CoralDetectorDown, CoralDetectorNotReady and CoralDetectorNoInferences; the last only applies to a Coral that a Frigate detector named coral<id> uses.

## v1.112.0 - 2026-11-04

### Added

* The Windows host is managed with Ansible over a WSL-only, key-only OpenSSH server (task wsl-host:sshd, wsl-host:windows-check/-apply), and its first role runs each USB Coral as a Windows service (tnwks-coral-detector-<id>) that serves Frigate's zmq detector with Prometheus metrics.

## v1.111.4 - 2026-11-04

### Fixed

* Frigate's OpenVINO detector actually runs: the model is set explicitly so the camera processes no longer crash at start.

## v1.111.3 - 2026-11-04

### Fixed

* Frigate detects objects with OpenVINO on the CPU instead of the USB Coral, so the WSL vhci_hcd seqnum overflow can no longer hang detection every few days.

## v1.111.2 - 2026-11-04

### Fixed

* Kitchen display holiday effects (falling emoji, crossing characters) stay on the Kitchen dashboard instead of following you to other Home Assistant pages; cards 1.12.1.

## v1.111.1 - 2026-11-04

### Fixed

* Alertmanager's scraped series now carry container="alertmanager" (static relabel in its ServiceMonitor), which the stock Alertmanager* rules also select. The operator derives that label only from a declared container port, and the app-template pod declares none, so after #1673 the rules still matched nothing.

## v1.111.0 - 2026-11-04

### Added

* Off-site check alert-delivery on healthchecks.io: AlertDeliveryHeartbeat fires while Alertmanager can deliver to Telegram and pings it every 2 minutes, so a revoked or hijacked War Room bot, or the Telegram API being down, reaches a DM through healthchecks.io's own bot.

### Fixed

* Prometheus now scrapes Alertmanager (ServiceMonitor, job relabeled to the one the stock rules select, container renamed to alertmanager). The nine stock Alertmanager* rules, AlertmanagerFailedToSendAlerts included, matched no series before and could never fire.

## v1.110.0 - 2026-11-03

### Added

* Off-site heartbeats on healthchecks.io: Alertmanager pings the homelab-wsl check with its Watchdog alert, the RB5009 pings sce-rtr01, and healthchecks.io messages Telegram when either goes quiet, so a power cut, WAN outage or a cluster that does not come back gets reported (docs/operations/external-monitoring.md).

## v1.109.1 - 2026-11-03

### Fixed

* Frigate: the front door camera hears speech now. Its own audio noise reduction was sending constant silence (switched off on the camera), and speech detection there now runs from RMS 50 instead of 500 (ambient about 27).

## v1.109.0 - 2026-11-03

### Removed

* alertmanager: FinanceReconciliationDrift goes to the null receiver instead of Telegram. It mostly fired on timing (a balance moving before its transactions arrive) after the sync had already corrected it, so it gave nothing to act on.

## v1.108.1 - 2026-11-03

### Fixed

* Frigate: speech detection on the south camera runs from RMS 300 instead of the default 500. Ambient there is about 230, so most speech never reached the detector or the transcriber.

## v1.108.0 - 2026-11-03

### Added

* Home Assistant: schedule card on the Security Alerts view (on/off, day-of-week buttons, time pickers); the weekday person alerts take their days from it

## v1.107.2 - 2026-11-03

### Fixed

* Home Assistant: night person alerts go only to the two adult phones, no longer to every Companion app device (the kitchen wall tablet rang on the alarm stream)

## v1.107.1 - 2026-11-03

### Fixed

* Home Assistant: Security alerts view, the away/weekday automation tile name no longer gets cut off

## v1.107.0 - 2026-11-03

### Added

* transcriber: daily summaries. The UI's Summarize button sends the day's transcript to claude-sonnet on Bedrock through LiteLLM, with the transcriber's own key (claude-sonnet only); the ingress waits up to 180 s for it.

## v1.106.1 - 2026-11-03

### Fixed

* Home Assistant: away and weekday person alerts no longer stay silent in the night window while the night alerts are switched off

## v1.106.0 - 2026-11-03

### Added

* LiteLLM: claude-sonnet on Bedrock, with credentials from the existing Roles Anywhere certificate through an aws_signing_helper sidecar (no new AWS resources), virtual keys kept in step with a SOPS list by an ensure-keys sidecar (the transcriber's, limited to claude-sonnet), and an alert 30 days before the certificate expires.

## v1.105.0 - 2026-11-03

### Added

* Home Assistant: away and weekday person alerts (normal push to named phones), and the Security dashboard alert settings now survive restarts and deploys

## v1.104.0 - 2026-11-03

### Changed

* transcriber: the web UI. The transcriber 0.2.0 API runs as a second container in its pod, the tnwks-transcriber-web 0.1.0 frontend as its own Deployment, on transcriber.internal behind oauth2-proxy for the Cognito group transcriber only.

## v1.103.0 - 2026-11-03

### Added

* Cognito: a transcriber group with only the admin in it, for the transcripts' ingress (oauth2-proxy allowed_groups).

## v1.102.1 - 2026-11-03

### Fixed

* CI: "Image exists" now also checks images added in plain manifests (Deployments such as packing-api and the storefront API), not only those flate reports from HelmReleases. Before, those PRs skipped the check, so an automerged image bump there was gated by the render alone.

## v1.102.0 - 2026-11-03

### Changed

* Renovate: our own images (ghcr.io/it3e/*) automerge behind Build Success at every update type, any time of day, and never get an impact label. packing-api and the storefront API are pinned to their releases (<version>@sha256) instead of the floating :main tag, so Renovate can follow them.

## v1.101.0 - 2026-11-03

### Added

* transcriber: speech on the front door and south cameras, transcribed (Whisper, local on CPU) and diarized, with consistent per-person labels from enrolled voiceprints, into a new cnpg transcriber database (pgvector). Clip audio kept 90 days on local-path-bulk. Its own MQTT login and database role.

## v1.100.1 - 2026-11-03

### Fixed

* Frigate: no audio detection on the west camera. Its stream advertises PCMA but sends no audio packets, so the audio process only idled.

## v1.100.0 - 2026-11-03

### Added

* Frigate audio detection (speech) on the front door, south and west cameras, whose streams carry audio. Its speech ON/OFF topic is the trigger for the coming transcription service. Kitchen, balcony and pool have no microphone.

## v1.99.0 - 2026-11-03

### Changed

* finance-sync 0.2.0: state moved from the PVC into its own Postgres database (transactional writes, point-in-time restore); the PVC is kept unmounted as the rollback copy.

## v1.98.0 - 2026-11-03

### Changed

* kitchen display: each holiday theme is now an illustrated scene behind the page (a sky behind the clock and a lit, layered landscape along the bottom: a harvest moon over autumn hills and a barn, an aurora over snowy pines and a cabin, a haunted house under a full moon, heart trees and balloons, a rainbow over a cottage and sheep, a skyline under fireworks or bokeh), with the cards floating over it lit and shadowed instead of patterned, a lit tab pill, and a countdown to the holiday in the greeting.

## v1.97.1 - 2026-11-03

### Fixed

* kitchen display: any theme can be picked any time of year. A holiday theme only switches itself back to Everyday in the week after its holiday when it was left on through it; one picked after the holiday stays, on the wall display, phones and the screensaver.

## v1.97.0 - 2026-11-03

### Added

* kitchen display: holiday themes dress the cards themselves (patterns, snow, drips, lace, cobwebs, holly and other ornaments, frames, candy-striped bars), with string lights or bunting for garlands, taps and confetti in the holiday's emoji and colors, and characters that cross the screen now and then. Theme and mode are now per HA user: the wall display keeps its own (and its screensaver's), and nobody else's screen follows it unless they pick.

## v1.96.0 - 2026-11-03

### Added

* finance-sync 0.1.3: FinanceBankConnectionBroken (one per broken bank connection, reminded daily) and FinanceRefreshTimeout alerts, pushed by the sync to Alertmanager in place of the weekly log grep.

## v1.95.0 - 2026-11-03

### Added

* cloudnative-pg: finance_sync role and database for the finance-sync jobs' state, with its login in finance-sync-secret.

## v1.94.1 - 2026-11-03

### Fixed

* firefly: the daily cron runs at 03:00 Pacific (Firefly's own time zone) instead of 03:00 UTC, the evening before.

## v1.94.0 - 2026-11-03

### Changed

* finance-sync: enabled (cutover from the host crontab), image 0.1.2 which pushes reconciliation drift to Alertmanager.

## v1.93.0 - 2026-11-03

### Added

* finance-sync: the daily Simplifi sync and weekly Amazon enrichment as CronJobs (suspended until the cutover from the host crontab), with a backed-up state PVC, staleness alerts and docs/apps/finance-sync.md.

## v1.92.0 - 2026-11-03

### Changed

* mealie: use its own `mealie` database instead of `app`, the cluster's first-boot database (kept as the rollback copy).

## v1.91.0 - 2026-11-03

### Added

* cloudnative-pg: an empty `mealie` database owned by the mealie role, for Mealie to move into from `app`.

## v1.90.0 - 2026-11-03

### Changed

* cloudnative-pg: stop managing the app database with a Database CR (kept as Mealie's rollback copy), freeing the mealie name for its own database.

## v1.89.1 - 2026-11-03

### Security

* cloudnative-pg: the shared app role owns nothing and can no longer log in; postgres-app is no longer reflected into app namespaces and the cluster-wide POSTGRES_* variables are gone. The one-time ownership Jobs are removed.

## v1.89.0 - 2026-11-03

### Changed

* home-assistant, litellm, the storefront API, packing-api, vaultwarden and mealie connect to Postgres as their own roles instead of the shared app role; vaultwarden no longer uses the cluster-wide POSTGRES_* variables.

## v1.88.0 - 2026-11-03

### Changed

* cloudnative-pg: own managed roles for Home Assistant, LiteLLM, the storefront API, the packing API, Vaultwarden and Mealie; each owns its database and a one-time Job moves its objects off the shared app role.

## v1.87.1 - 2026-11-03

### Security

* cloudnative-pg: the shared app role loses access to the plausible database now that Plausible uses its own role.

## v1.87.0 - 2026-11-03

### Changed

* plausible: connect to Postgres as its own plausible role instead of the shared app role.

## v1.86.0 - 2026-11-03

### Changed

* cloudnative-pg: plausible gets its own managed role and owns its database; a one-time Job moves its objects off the shared app role.

## v1.85.0 - 2026-11-03

### Changed

* docs: Firefly III login (tnwks-auth through oauth2-proxy) in docs/apps/firefly.md.

## v1.84.0 - 2026-11-03

### Added

* firefly: sign in with tnwks-auth (Cognito) through oauth2-proxy, admins group only; the API keeps token auth on its own ingress.

## v1.83.0 - 2026-11-03

### Changed

* oauth2-proxy: read groups from `cognito:groups`, so ingresses can require a Cognito group with `allowed_groups`.

## v1.82.1 - 2026-11-03

### Fixed

* firefly: set a numeric runAsUser so runAsNonRoot can verify the image user; the pod was stuck in CreateContainerConfigError.

## v1.82.0 - 2026-11-03

### Changed

* firefly: run both containers non-root with no privilege escalation, all capabilities dropped and the RuntimeDefault seccomp profile.

## v1.81.0 - 2026-11-03

### Added

* firefly: Firefly III on the WSL cluster (internal ingress only, pinned 6.5.9, Postgres over TLS on its own role), Passport keypair and app secrets in SOPS, daily cron as a CronJob, attachments in kopiur, docs/apps/firefly.md.

## v1.80.0 - 2026-11-03

### Added

* cloudnative-pg: `firefly` database owned by its own managed `firefly` role (password in SOPS), for Firefly III moving onto the cluster.

## v1.79.0 - 2026-11-02

### Added

* monitoring: RouterDNSCacheNearFull warns when the router DNS cache, which holds the adlists, stays above 80% for an hour, before list imports start failing.

## v1.78.0 - 2026-11-02

### Added

* mikrotik: HaGeZi Threat Intelligence Feeds adlist in subdomain format (~1.94M malware and phishing names), with the DNS cache raised to 320 MiB to hold it.

## v1.77.2 - 2026-11-02

### Fixed

* mikrotik: drop the RPiList Malware and Phishing adlists; they are in adblock syntax, which RouterOS imports (915k names of DNS cache) but never matches.

## v1.77.1 - 2026-11-02

### Fixed

* mikrotik: adlists stopped importing at the 10 MiB DNS cache, so about 4% of blocked names loaded; cache_size is now 192 MiB, three dead lists are dropped, and t.co is allowlisted with a FWD record.

## v1.77.0 - 2026-11-02

### Added

* mikrotik: static DHCP leases on 910 for the devices Home Assistant reaches by address (LIFX, Sonos, Denon, Tesla Wall Connector, Cast, LG TV) and the desktop that hosts homelab-wsl, each at its current address.

## v1.76.0 - 2026-11-02

### Added

* home-assistant: entity states exported to Prometheus (/api/prometheus, ServiceMonitor with a read-only HA user token); docs for presence (GPS + UniFi Wi-Fi trackers) and the metrics.

## v1.75.0 - 2026-11-02

### Added

* unifi: read-only controller account homeassistant for the Home Assistant UniFi integration (Wi-Fi presence); task unifi:bootstrap creates it.

## v1.74.1 - 2026-11-02

### Fixed

* cnpg: PostgresBackupStale fired right after setup because it read cnpg_collector_last_available_backup_timestamp, which stays 0 with the barman-cloud plugin; it now uses barman_cloud_cloudnative_pg_io_last_available_backup_timestamp.

## v1.74.0 - 2026-11-02

### Changed

* docs: first backup restore drill (Postgres recovery, kopiur PVC restore) logged; restore notes for the worker-1-only storage class and first-install placeholder credentials.

## v1.73.3 - 2026-11-02

### Fixed

* kopiur: back up Home Assistant as its own user (568); its .storage has 0600 files.

## v1.73.2 - 2026-11-02

### Fixed

* kopiur: enable credential projection in the chart and allow kopiur-system (Maintenance) on the ClusterRepository; the first snapshots were blocked on both.

## v1.73.1 - 2026-11-02

### Fixed

* backups: the STS refresher could not read its certificate (root-owned 0400 Secret mount); fsGroup + 0440.

## v1.73.0 - 2026-11-02

### Added

* backups: CloudNativePG barman-cloud plugin (continuous WAL + daily base backup to S3, 30-day PITR), kopiur nightly snapshots of the Home Assistant, Mealie, UniFi and changedetection PVCs to S3, and a Roles Anywhere to STS credentials CronJob for both. Daily Aruba SW03 config backup to Google Drive.

### Changed

* docs: backup architecture and decisions (operations/backups.md); disaster-recovery.md rewritten as a BCP with priorities, keys, off-site kit, scenarios and drills.

### Removed

* databases: the MS-01-only Rook RGW cluster-backup path; both clusters use the shared barman-cloud config.

## v1.72.0 - 2026-11-02

### Added

* aws: S3 bucket for homelab backups (versioned, 30-day undo window) and a Roles Anywhere role and profile scoped to it (CN homelab-wsl-backups), for CloudNativePG (barman-cloud) and kopiur. No IAM user.

## v1.71.0 - 2026-11-02

### Added

* wsl-host: tnwks-unifi-backup timer copies the UniFi controller auto-backup to the Google Drive sync folder daily at 02:30 (task wsl-host:unifi-backup).

## v1.70.0 - 2026-11-02

### Changed

* unifi: daily controller auto-backup (02:00, 14 kept) in task unifi:bootstrap; docs on recovering APs without a reset.

## v1.69.0 - 2026-11-02

### Changed

* unifi: AP firmware auto-upgrade on at 03:00 (6.8.2 is available; 6.6.77 was not the last release), and 802.11v BSS transition on for the WLAN.

## v1.68.2 - 2026-11-02

### Fixed

* unifi: adopt the Living Room UAP-HD now that it is reset (managed = true).

## v1.68.1 - 2026-11-02

### Fixed

* unifi: Living Room and Master APs were swapped (the UAP-HD is in the living room); names and MACs follow the rooms, and the not-yet-adopted Living Room AP is held out of Terraform (managed = false) so plans stay clean.

## v1.68.0 - 2026-11-02

### Changed

* unifi: the controller UI at unifi.internal.tnwks.us sits behind the Cognito login (oauth2-proxy); local Terraform reaches the API on the unifi-inform VIP instead. New task unifi:bootstrap does the controller first-run setup over the API, a targeted apply of one AP no longer fails on the module output, and docs/network/unifi.md records the rollout as done.

## v1.67.0 - 2026-11-02

### Added

* unifi: UniFi Network controller on homelab-wsl (networking/unifi, with MongoDB), the LAN path for AP informs (tcp/8080 via the Windows host), a Terraform root for the site, WLAN and the three APs (environments/prod/unifi, modules/unifi), and docs/network/unifi.md with the inferred AP inventory and the adoption runbook.

## v1.66.2 - 2026-11-02

### Fixed

* home-assistant: the wall display tab bar fits on one row again with the Rewards tab (the Home Assistant button is its logo), the Rewards stars fit on phones, and the parent controls stay hidden on the tablet by user agent too.

## v1.66.1 - 2026-11-02

### Fixed

* home-assistant: the rewards scripts return their refusals as a response, so the wall display shows "Not enough stars yet" or "Only a parent can ..." instead of nothing.

## v1.66.0 - 2026-11-02

### Added

* home-assistant: Rewards tab on the wall display. Kids spend stars on rewards; parents define rewards, add or take away stars and undo from their phones only (scripts check the caller). Replaces the reward goal helpers.

## v1.65.0 - 2026-11-02

### Added

* monitoring: Windows host alerts for commit charge near the commit limit (WindowsHostCommitHigh, warning 95% / critical 98%) and sustained paging with low available memory (WindowsHostPaging).

## v1.64.2 - 2026-11-01

### Fixed

* grafana: Windows Exporter NTP offset panel (no data, W32Time counters absent on the desktop) becomes clock skew between Windows and Prometheus.

## v1.64.1 - 2026-11-01

### Fixed

* grafana: Windows Exporter dashboard vendored with queries for windows_exporter 0.31 (memory, processors, RAM and other panels no longer N/A); home memory panel fixed; windows_exporter time collector enabled for the NTP panel.

## v1.64.0 - 2026-11-01

### Changed

* grafana: database moves from SQLite to Postgres (CNPG grafana database); the SQLite file stays on the PVC as a rollback.

## v1.63.0 - 2026-11-01

### Added

* cloudnative-pg: grafana database and its own managed role, for moving Grafana off SQLite.

## v1.62.0 - 2026-11-01

### Added

* grafana: grafana-embed host for frames, signed in only by the kiosk JWT (Viewer); internal ingress allows snippet annotations; cookie_samesite fixed to lax.

## v1.61.0 - 2026-11-01

### Changed

* grafana: new sign-ins get Viewer instead of Admin; home-assistant: the Monitoring dashboard is visible to everyone, not only admins.

## v1.60.0 - 2026-11-01

### Added

* aws: Cognito kiosk user (shared identity for the kitchen wall display) in the viewers group, created without an invitation email.

## v1.59.2 - 2026-11-01

### Fixed

* home-assistant: an overdue robovac part shows as a red "due" tile (a gauge from 0 drew it empty); shorter reset names.

## v1.59.1 - 2026-11-01

### Fixed

* home-assistant: robovac consumable gauges fill with their status color and read "68h 2m" (not "68h 2m h"); reset buttons are compact tiles.

## v1.59.0 - 2026-11-01

### Added

* home-assistant: LIFX theme picker for the pool lights (themes read live from lifx.paint_theme), robovac consumable gauges with reset buttons. Cards 1.9.0.

## v1.58.0 - 2026-11-01

### Changed

* home-assistant: Home dashboard reordered by use (robovac room buttons first), with Robovac and Energy views; pool lights group.

## v1.57.0 - 2026-11-01

### Changed

* mealie: sessions last 30 days (TOKEN_TIME 720) so the wall display's Mealie sign-in survives quiet weeks.

## v1.56.1 - 2026-11-01

### Fixed

* home-assistant: robovac_clean_rooms failed validation (a field example must be a string), which disabled it and the room buttons.

## v1.56.0 - 2026-11-01

### Added

* home-assistant: robovac room scripts (playroom, kitchen, living room by the app's segment ids) with Clean buttons on Home, Sonos on Home; the wall display opens Mealie full screen inside the kiosk. Cards 1.8.0.

## v1.55.0 - 2026-11-01

### Added

* home-assistant: Home gets lights, media, the EV charger and the robovac (map with tap-to-clean rooms); Sonos speakers configured by host.

## v1.54.0 - 2026-11-01

### Changed

* kitchen: the wall display's Home Assistant button goes to the new Home dashboard.

## v1.53.0 - 2026-11-01

### Added

* home-assistant: Home dashboard (/house, the new default), Monitoring dashboard (Grafana in a frame), and the Xiaomi Cloud Map Extractor + vacuum map card installed for the robot vacuum.

## v1.52.0 - 2026-11-01

### Added

* kitchen: the dashboard is now "Wall display", kiosk only on the tablet (by user agent, no ?kiosk needed), a Home Assistant button in the tab bar, Home cards tap through to their pages, event details on tap, and Open in Mealie for meals and the Meals tab. Cards 1.7.0.

## v1.51.0 - 2026-11-01

### Added

* kitchen: tap the weather on the header for details (now, next 12 hours, next days, sunrise/sunset); the shown temperature follows the hourly forecast instead of waiting for the hourly met.no refresh. Cards 1.6.0.

## v1.50.0 - 2026-11-01

### Changed

* kitchen-screensaver: the shuffled pass is remembered between screensaver runs, so every photo shows before any repeats; album changes show up within about 15 minutes (server re-reads every 5, page every 10).

## v1.49.0 - 2026-11-01

### Changed

* kitchen: theme and dark/light mode are per device. The wall display sets the house choice (and its screensaver); phones and browsers keep their own pick, with "Same as kitchen display" to go back. Cards 1.5.0.

## v1.48.4 - 2026-11-01

### Fixed

* kitchen: "Home Assistant menu" and "Back to kitchen" on the wall display reload inside the HA app (homeassistant://navigate) instead of opening Chrome.

## v1.48.3 - 2026-11-01

### Fixed

* kitchen-screensaver: the page's test knobs (interval, reload) only apply together with test=1, so a test URL left in the display's app can't keep it reloading.

## v1.48.2 - 2026-11-01

### Fixed

* kitchen-screensaver: the safety reload works through the ingress: the page has the ImmichFrame app reload it with an image that fails to connect (/api/drop came back as a 502 through nginx, which the app ignores).

## v1.48.1 - 2026-11-01

### Fixed

* kitchen-screensaver: the 6-hourly safety reload no longer uses location.reload(), which the ImmichFrame app treats as a navigation and crashes its screensaver on; the page now has the app reload it (a deliberately failed request to /api/drop). /favicon.ico answers 204.

## v1.48.0 - 2026-11-01

### Added

* Kitchen display: dark, light or auto (by the sun) mode from the 🎨 sheet (input_select.kitchen_mode), with a light palette for every theme and the Android status and navigation bars following it on the wall display; a "Home Assistant menu" button there that opens HA's menu with ?disable_km, and a "Back to kitchen" pill (or 5 idle minutes) to return to the kiosk.

## v1.47.0 - 2026-11-01

### Added

* kitchen-screensaver: our own page for the kitchen display's screensaver, with face-aware photo crops, stacked landscape pairs, and Home Assistant weather, events (all-day handled), dinner, stars and the house theme; Immich previews raised to 2160 px for the 4K panel. ImmichFrame stays as the fallback.

## v1.46.0 - 2026-11-01

### Added

* ImmichFrame on homelab-wsl, the kitchen display's Android screensaver - Immich's "Kitchen screensaver" album with a 12-hour clock and today's family events, behind an auth secret (docs/apps/immichframe.md).

## v1.45.0 - 2026-11-01

### Added

* Hourly Immich sync for the kitchen screensaver, mirroring the Google Photos shared albums on Home Assistant's "Screensaver albums" list (originals, photos only) into per-album and combined Immich albums.

## v1.44.0 - 2026-11-01

### Added

* Immich photo library on homelab-wsl (`immich.internal.tnwks.us`, tnwks-auth login), the photo store for the kitchen screensaver.

## v1.43.0 - 2026-11-01

### Added

* Cognito app client `immich` so Immich can log people in with tnwks-auth through its built-in OAuth.

## v1.42.1 - 2026-10-31

### Fixed

* Kitchen display: holiday offer answers no longer keep the "unknown" placeholder, and routine rows are a little shorter so a long Saturday fits

## v1.42.0 - 2026-10-31

### Changed

* Kitchen display: tabs switch instantly (one HA view with every tab kept mounted), taps and check-offs animate, routines can be added, edited and deleted on the display (they moved from input_booleans into the todo.kitchen_routines list), and holiday themes with an offer on Home and a 🎨 picker

## v1.41.0 - 2026-10-31

### Added

* Kitchen display: the family calendar (Remote Calendar on the Google calendar's secret iCal feed) refreshes every 15 minutes instead of Remote Calendar's daily poll

## v1.40.2 - 2026-10-31

### Fixed

* Mealie: OIDC login asks Cognito only for openid email profile (it rejected cognito:groups as a scope) and takes the display name from the email claim

## v1.40.1 - 2026-10-31

### Fixed

* Home Assistant: the home location moved about 190 m to where the phones actually sit at night, so people at home read as home instead of away

## v1.40.0 - 2026-10-31

### Added

* Mealie: log in with tnwks-auth (Cognito) through Mealie's built-in OIDC; admins become Mealie admins, viewers users, anyone else is refused. Password login stays for the break-glass admin

## v1.39.0 - 2026-10-31

### Added

* Cognito: a mealie app client (confidential, authorization code) for Mealie's built-in OIDC login, with its client ID and secret as outputs

## v1.38.0 - 2026-10-31

### Added

* Kitchen display: closer to the Apolosign app. Calendar tab with Family, Week, Month and List views, day/week/month paging and a person filter; a Meals tab (week grid from the Mealie calendars); a Lists tab with several lists, an add box, tap to check off and a Completed section; sticky notes (todo.notes) on Home and Lists; a greeting line with chores left, events and groceries; labelled routine periods and stars earned today

### Fixed

* Kitchen display: the cards reload the page when HA serves a new version of them, so a wall display or phone that kept the old code after a restart no longer crashes on a new dashboard config. A card that hits an error shows it in place instead of blanking

## v1.37.0 - 2026-10-31

### Added

* Privacy check covers commit messages (commit-msg hook) and your git identity at commit time, re-checks PR titles and bodies on edit, and deletes GitHub comments or replaces review bodies that contain a denylisted term (privacy-text.yaml)

## v1.36.0 - 2026-10-31

### Changed

* Privacy check now blocks: required in the main ruleset and run by a pre-commit hook. Exceptions live in .github/privacy-allow (name-free globs) or a privacy:allow line comment; the storefront app is the first

## v1.35.0 - 2026-10-31

### Changed

* Kitchen display: members use neutral keys (adult1, adult2, kid1, kid2) in entity IDs, and display names come from the home-assistant Secret, so no family names are in the repo. Stars carry over through the counters' initial values

## v1.34.0 - 2026-10-31

### Changed

* Renovate approval label is now owner/approved (was named after a person); docs and the review workflow say "the owner". Drops a commented-out Frigate camera

## v1.33.0 - 2026-10-31

### Added

* Privacy check: bin/privacy-check flags family names and personal emails from a SOPS-encrypted denylist on every PR (CI reads it from the PRIVACY_TERMS secret); report-only until the existing hits are cleaned up

## v1.32.0 - 2026-10-31

### Changed

* litellm: v1.86.2 -> v1.106.6. Runs new Prisma migrations on start; the master key already meets v1.104's refuse-to-start check

## v1.31.1 - 2026-10-31

### Fixed

* litellm: pin the image to v1.86.2 with its digest instead of the rolling main-stable tag, so Renovate can track it; Renovate follows only plain vX.Y.Z releases and LiteLLM minors are reviewed, not automerged

## v1.31.0 - 2026-10-31

### Added

* home-assistant: Kitchen dashboard for the Apolosign wall display, with chores and stars (routines package), our own frontend cards served from a ConfigMap, and kiosk-mode

## v1.30.3 - 2026-10-31

### Fixed

* Flux manages its own install on WSL: kubernetes/clusters/wsl includes ./flux-system, so a merged Flux upgrade (gotk-components.yaml) rolls out on reconcile instead of needing a manual apply

## v1.30.2 - 2026-10-31

### Fixed

* k8s-gateway moves to the k8s-gateway project chart 4.0.1 on Codeberg (image codeberg.org/k8s-gateway/k8s_gateway 1.9.2). The old quay.io/oriedge/k8s_gateway image is gone, so the pod only ran from worker-1's image cache

## v1.30.1 - 2026-10-31

### Fixed

* WSL kubelets delete images no container has used for a week (imageMaximumGCAge 168h). Disk-based image GC never ran because the node filesystem is the 1 TB WSL disk, so old images piled up (124G across the workers) and filled E:

## v1.30.0 - 2026-10-31

### Changed

* Flux Alert and Provider for the War Room move from notification.toolkit.fluxcd.io/v1beta3 to v1 (deprecated in Flux 2.10)

## v1.29.0 - 2026-10-31

### Changed

* WSL cluster on Talos 1.13.12 (from 1.13.2), rolled node by node with `task talos:upgrade:wsl`

## v1.28.0 - 2026-10-31

### Changed

* WSL cluster on Kubernetes 1.35.10 (from 1.34.0), rolled out by tuppr; Flux 2.10 needs 1.35.2 or newer

## v1.27.0 - 2026-10-31

### Added

* Cluster upgrades through Renovate: tuppr (system-upgrade) rolls out Kubernetes versions from a KubernetesUpgrade on merge, MS-01 also gets a TalosUpgrade, and the WSL Talos version is pinned in talos/wsl/versions.yaml and rolled with `task talos:upgrade:wsl`, which swaps each node container onto the new image with its volumes. Renovate groups each version across files with one PR per minor (docs/operations/cluster-upgrades.md)

### Fixed

* The worker-2 augmentation recreate in 01-talos-bootstrap.yml keeps the container's memory and CPU limits instead of resetting memory to 8G

## v1.26.0 - 2026-10-31

### Changed

* playwright-mcp runs Microsoft's official image (mcr.microsoft.com/playwright/mcp v0.0.83) instead of the Acuvity rebuild, which lagged upstream by ~27 releases and published its Helm chart as image tag 1.0.0

## v1.25.1 - 2026-10-31

### Fixed

* CI: the image diff renders each cluster from its own entrypoint, so PRs that touch frigate no longer fail on an unsubstituted ${SERVICE_MONITOR_ENABLED}; the live WSL cluster also gets its own render test. Image exists rejects tags that are not container images (Helm charts pushed into an image repo), and a registry rate limit on a Renovate PR warns instead of failing

## v1.25.0 - 2026-10-29

### Changed

* Renovate: updates that only touch MS-01 manifests or Talos config (Cilium, Rook Ceph, Thanos, Vector agent, UISP, node-feature-discovery, CNPG backups) automerge behind Build Success while MS-01 is not live, instead of going to review

## v1.24.0 - 2026-10-29

### Changed

* Renovate review: Ori now migrates and lands impact/high PRs instead of leaving majors open, and a new impact/critical tier (Flux, cluster version, CNI, data store majors) merges only after the owner adds owner/approved; ARC controller and scale sets are grouped, and image-only bumps of the generated Flux manifest are off

## v1.23.0 - 2026-10-28

### Added

* Renovate review workflow: impact/high Renovate PRs go straight to Ori's reviewer agent through an OpenClaw hook on a new openclaw-hooks runner, with ori/blocked tracking what was left open

## v1.22.1 - 2026-10-28

### Fixed

* Flux failure alerts cover HelmReleases in every app namespace (an Alert event source only matches one namespace); CI fails if a namespace with a HelmRelease is left out

## v1.22.0 - 2026-10-28

### Added

* Renovate tiers: app patches (and non-0.x minors, weekly) automerge once the new Kubernetes CI passes (flate render + image exists); platform, Terraform, majors, 0.x minors and stateful-app minors get impact/high and are never automerged. Flux error events now page the War Room through Alertmanager

## v1.21.0 - 2026-10-28

### Changed

* Cloudflare Terraform moved to provider v5 (cloudflare_dns_record, per-setting cloudflare_zone_setting, list-style ruleset rules); state migrated with moved/import blocks, Cloudflare itself unchanged

## v1.20.0 - 2026-10-27

### Added

* "WAN Traffic" Grafana dashboard: live and historical WAN usage per device, by app, category and destination network, from the router's NetFlow; flow-collector now labels each flow with service, app and category from its port and remote network

### Fixed

* Per-client WAN rates (the "Top users" line in WAN alerts) are no longer inflated ~80000x; since the mktxp switch they were multiplied by each DHCP lease's seconds-to-expiry

## v1.19.1 - 2026-10-27

### Fixed

* WAN download usage per client is counted again; since the RB5009 cutover every download flow carried the router's public address and was dropped, so the "Top users" download line in WAN alerts was empty

## v1.19.0 - 2026-10-27

### Added

* Prometheus scrapes Frigate, and the War Room gets an alert when Frigate's object detection stalls, every camera feed is down, or Frigate stops answering; a hung Coral detector left person alerts off for 16 minutes on 2026-10-26 with every pod Running

## v1.18.4 - 2026-10-27

### Fixed

* The LAN bridge's Scheduled Task re-syncs the portproxy rules after a WSL vNIC reset; its VmSwitch trigger listened on a log that never gets EventID 232, and it ran as SYSTEM, which can't see the WSL distro

## v1.18.3 - 2026-10-26

### Security

* cloudflared runs 2026.10.4; versions before 2026.10.2 still trust the eight eMudhra (emSign) intermediates with weak private keys, so anyone holding those keys could impersonate the Cloudflare edge to the tunnel

## v1.18.2 - 2026-10-26

### Security

* Frigate's LAN UI requires an SSO login (oauth2-proxy) and redirects plain http to https; it used to serve its unauthenticated API to the whole LAN, camera credentials included

## v1.18.1 - 2026-10-26

### Fixed

* Home Assistant's login works over a port-forward (it no longer forces https, which sent http://localhost:8123 to https), and its welcome screen offers both SSO and the local login

## v1.18.0 - 2026-10-26

### Added

* Windows host monitoring agents as code: task wsl-host:monitoring installs windows_exporter, smartmontools and smartctl_exporter at pinned, checksummed versions and limits both exporters to the WSL subnet

## v1.17.2 - 2026-10-26

### Fixed

* Public apps see real visitor IPs; the public ingress-nginx trusts cloudflared's X-Forwarded-For from the pod network instead of reporting every visitor as the cloudflared pod

## v1.17.1 - 2026-10-26

### Fixed

* Frigate runs object detection on the Coral again; detect.enabled defaults to false, so no camera was sending it frames and no person alerts or alert recordings were being produced

## v1.17.0 - 2026-10-26

### Added

* Home Assistant runs on homelab-wsl (2026.10, was pinned at 2025.3) at hass.tnwks.us and hass.internal.tnwks.us with Cognito SSO, the Frigate integration, a Security camera dashboard and night-time person alerts as Companion app pushes that break through Do Not Disturb; its config lives in the repo and CI runs check_config on it

## v1.16.0 - 2026-10-26

### Added

* SMART disk-health alerts for the Windows host (smartctl_exporter + Win32_DiskDrive), and the Windows memory alerts work again

## v1.15.0 - 2026-10-26

### Added

* Cognito app client for Home Assistant SSO (public, PKCE) with managed login branding

## v1.14.1 - 2026-10-26

### Fixed

* Mosquitto persists its database again; the PVC was mounted at /data while the broker saved to the read-only /mosquitto/data, so retained messages were lost on restart

## v1.14.0 - 2026-10-26

### Added

* WSL Talos break-glass: a script that mints an admin talosconfig from the cluster's CA, and a SOPS-encrypted copy in the repo

## v1.13.3 - 2026-10-26

### Fixed

* WSL Talos: finished pods are garbage-collected (terminated-pod-gc-threshold 1), so leftovers from node restarts can no longer stall Recreate rollouts

## v1.13.2 - 2026-10-26

### Fixed

* Grafana restarts once per config change (Reloader no longer races the chart's own restart), which had left it with no pod

## v1.13.1 - 2026-10-26

### Fixed

* Grafana shows one Home dashboard (a stale provisioned duplicate is gone)

## v1.13.0 - 2026-10-26

### Removed

* Grafana: retired dashboards (Ceph, node-exporter, speedtest); the MikroTik dashboard moves to a Network folder

## v1.12.1 - 2026-10-26

### Security

* Router no longer routes the retired EdgeRouter transit VLAN 10 (172.16.1.0/24), so no VLAN can reach a device left there; the ERL fallback route is gone

## v1.12.0 - 2026-10-26

### Added

* EdgeOS devices plan on PRs and apply on merge from the self-hosted runner, like the MikroTik root

## v1.11.0 - 2026-10-26

### Changed

* The CI runner's tunnel also forwards the EP-R6's SSH, and the runner carries an SSH key for EdgeOS devices

## v1.10.0 - 2026-10-26

### Added

* The CI runner's wg03 tunnel can reach the EP-R6's SSH (and nothing else on VLAN 140)

## v1.9.0 - 2026-10-26

### Changed

* EP-R6: hostname sce-ep01, its drop-invalid firewall rules drop, NTP from the router, the airCube gets public DNS for the clients behind it, and the CI runner's SSH key

## v1.8.2 - 2026-10-26

### Fixed

* edgeos-sync applies over SSH: commit-confirm without EdgeOS's interactive prompt, and the confirm step checks the rollback job is really cancelled

## v1.8.1 - 2026-10-26

### Fixed

* EP-R6 DHCP clients, DNS forwarder and resolver use the router (10.10.140.1) instead of the retired VyOS DNS container

## v1.8.0 - 2026-10-26

### Added

* EP-R6 configuration as code: EdgeOS set commands in infrastructure/edgeos with a plan/apply tool (device-validated plans, commit-confirm applies)

## v1.7.0 - 2026-10-26

### Added

* MikroTik changes plan on PRs and apply on merge from a self-hosted runner (tnwks-ops-runner) that reaches only the router's REST API over wg03

## v1.6.0 - 2026-10-26

### Added

* Router wg03 listener for the CI runner: its own zone, REST API only, joined from the LAN; the MikroTik secrets gain a CI-only age recipient

## v1.5.3 - 2026-10-26

### Security

* The four age-only SOPS files (MikroTik secrets, the Roles Anywhere CA key, the mktxp and storefront API Secrets) gain the KMS recipient, so they no longer depend on the age keys alone

## v1.5.2 - 2026-10-26

### Fixed

* Roles Anywhere SOPS sessions can pass their session tags to iam-role-sops (sts:TagSession)

## v1.5.1 - 2026-10-26

### Fixed

* Roles Anywhere SOPS sessions can assume iam-role-sops (sts:SetSourceIdentity), and tasks find the SOPS age key

## v1.5.0 - 2026-10-26

### Added

* IAM Roles Anywhere for workstation SOPS KMS access: a self-managed CA, a prod-account role that can only assume iam-role-sops, and aws:ra-* tasks

## v1.4.1 - 2026-10-26

### Fixed

* Router syslog reaches Loki: sent over UDP, since RouterOS TCP syslog has no message framing; the Windows and WSL relay setup is now task wsl-host:lan-bridge and task wsl-host:udp-relays

## v1.4.0 - 2026-10-26

### Added

* Router syslog to Loki: vector-aggregator on the WSL cluster, a tcp/6001 LAN bridge, and RouterOS BSD-syslog output

## v1.3.0 - 2026-10-26

### Added

* Router monitoring via mktxp: RouterOS metrics, router alerts, a MikroTik dashboard, and WAN throughput and client names from the router

### Removed

* VyOS and EdgeRouter scrape jobs, alerts and dashboards, and the EdgeRouter smokeping target

## v1.2.7 - 2026-10-26

### Fixed

* Router DNS drops records for retired hosts and the absent UISP server, and adds sce-rtr01

## v1.2.6 - 2026-10-26

### Fixed

* Router DDNS updates the Cloudflare record the WireGuard clients use as their endpoint; Terraform reaches the router over wg01

## v1.2.5 - 2026-10-26

### Fixed

* Flow export uses NetFlow v9: the routeros provider only accepts IPFIX in a spelling RouterOS 7.25 rejects

## v1.2.4 - 2026-10-26

### Fixed

* Flow export target uses RouterOS's lowercase ipfix version value

## v1.2.3 - 2026-10-26

### Fixed

* MikroTik config matches how RouterOS stores values (durations, single-host addresses, booleans, DHCP lease identifiers), so plans after an apply are empty

## v1.2.2 - 2026-10-26

### Fixed

* MikroTik module applies cleanly on RouterOS 7.25: NAT and flow export wait for VLAN interfaces, log prefixes fit 31 characters, the logging action name is alphanumeric, and the removed SSH password option is no longer set

## v1.2.1 - 2026-10-26

### Fixed

* RouterOS bootstrap waits for the API certificate key instead of a fixed 5 s pause

## v1.2.0 - 2026-10-26

### Changed

* Terraform CI: least-privilege tokens, applies gated on the prod environment, PR gating on author and source repo

### Fixed

* Release workflow no longer fails when another merge lands on main while it runs

## v1.1.0 - 2026-10-26

### Added

* Terraform port of the VyOS router and the EdgeRouter onto a MikroTik RB5009: zone firewall, admin-VPN-only management, staged cutover checklist and break-glass docs

## v1.0.0 - 2026-10-26

### Added

* Changie-driven changelog and releases: each PR adds a fragment, and merging to main cuts the version, tag and GitHub Release
