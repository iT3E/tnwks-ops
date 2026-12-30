# The MCP gateway

Each MCP call of an agent of the platform goes through one gateway: it
checks the key of the agent, lets the agent see and call only the tools
that its rule names, and sends the call on to the MCP server of the trust
domain. It holds no credential of an app. Today it has one client domain,
finance; the others get a route when they get a tool.

| | |
| --- | --- |
| Product | [agentgateway](https://agentgateway.dev) v1.7.0, standalone mode, by digest |
| Where | namespace `ai`, `kubernetes/apps/ai/mcp-gateway`, homelab-wsl only |
| Config | `app/config/config.yaml`, one file in git; no database, no UI |
| Address | `http://mcp-gateway.ai.svc.cluster.local:3000/<domain>/mcp` |
| Clients | `finance` (the finance agent), `finance-probe` and `no-tools` (the gateway probe) |
| Logs | Loki, `{namespace="ai", app="mcp-gateway"}` |
| Metrics | Prometheus, the request and connection series; no tool name (the tool of each request is in the log) |

## Why here

The gateway is shared by all trust domains, as the model gateway
(`ai/litellm`) and the model bridge (`ai/model-bridge`) are, so it sits next
to them in `ai`, with its own Flux Kustomization. Like the bridge, the
cluster's app list (`kubernetes/clusters/wsl/apps/kustomization.yaml`) names
it, and not `apps/ai/kustomization.yaml`, which MS-01 reads. A trust domain
gets a route (`/<domain>/`), not a gateway of its own: one place holds every
tool rule, and each route has its own keys, its own rule and its own MCP
servers, so a key of one domain is not a key of another.

## What it holds

- **The config file** (a ConfigMap; the name has a hash of the file, so a
  change rolls the pod). It holds SHA-256 hashes of the keys of the clients,
  the tool rules, the address of each MCP server, and the bearer that the
  gateway sends to the MCP server of finance, `none`. That bearer is no
  secret: the MCP server of finance passes it to the proxy of the app, and
  the proxy puts the token of the agent in its place
  ([agent-platform.md](agent-platform.md), "The finance app").
- **No credential, no app token, no model key, no database.** The values of
  the keys are in the Secrets of the clients only, and the gateway sees each
  key only in the request that carries it. Its one Secret,
  mcp-gateway-calendar-id, holds the family calendar ID of the route
  household-calendar, which an init container writes into the config at the
  start: git holds a placeholder (effort 0014). With no Secret or a bad
  value it keeps the placeholder, so only that route refuses; the probe of
  the household finds it (CalendarRenderFailed).
- **No service account token** (`automountServiceAccountToken: false`).
  The pod meets the `restricted` level: non-root, a read-only root file
  system, no capability, the runtime's seccomp profile.

The admin port (config dump, shutdown, the UI) listens on loopback only
(`config.adminAddr: localhost:15000`, the default) and no Service and no
network rule names it. The metrics port 15020 is for Prometheus, the
readiness port 15021 for the kubelet, and the MCP port 3000 is the only port
of the Service.

## Clients and rules

Deny by default, on each route: a request with no key or with a key that
is not in the config gets a 401 (`apiKey.mode: strict`). A client sees in
`tools/list` and may call only the tools that an `allow` rule names for it;
the gateway refuses another tool with a 400 (JSON-RPC error `unknown
resource`, the same as for a tool that does not exist) and sends nothing on.
The rules are `allow` rules only: a `deny` rule whose expression fails does
not deny.

The client is the one of the key, never one that a header names. After the
key check, the route keeps only the headers that MCP names (`Accept`,
`Content-Type`, `Mcp-Protocol-Version`, `Mcp-Session-Id`, `Last-Event-Id`,
a `transformations` policy of the route) and drops each other header of the
client (a cookie, a key of another kind, a forwarded address, a trace). The
backend is stateless: for each request the gateway opens its own session
with the MCP server (`initialize`, then the call) with its own headers and
its own `Authorization`, so a session id of the client never reaches the
server either. What arrives there is `Accept`, `Content-Type`, the host,
the bearer `none`, and the method and tool name that the gateway sets
(`Mcp-Method`, `Mcp-Name`). The container test puts a recorder in front of
the MCP server and checks the headers that arrive.

| Route | Client | May list | May call |
| --- | --- | --- | --- |
| `/finance/` | `finance` | the 73 kept tools | the 73 kept tools |
| `/finance/` | `finance-probe` | the 73 kept tools | `get_about` only |
| `/finance/` | `no-tools` | nothing | nothing |
| `/finance-vault/` | `finance` | the ten tools of the vault | the ten tools of the vault |
| `/finance-vault/` | `finance-probe` | the ten tools of the vault | `get_file_info` only |
| `/main-vault/` | `main` | the ten tools of the vault | the ten tools of the vault |
| `/main-vault/` | `main-probe` | the ten tools of the vault | `get_file_info` only |
| `/main-cluster/` | `main` | the eight kept reads of the cluster server | the eight kept reads of the cluster server |
| `/main-flux/` | `main` | the eight kept reads of the Flux server | the eight kept reads of the Flux server |
| `/main-cluster-site2/` | `main` | the eight kept reads of the cluster server, at site 2 | the eight kept reads of the cluster server, at site 2 |
| `/main-flux-site2/` | `main` | the eight kept reads of the Flux server, at site 2 | the eight kept reads of the Flux server, at site 2 |
| `/main-terraform/` | `main` | the nine tools of the registry | the nine tools of the registry |
| `/main-github/` | `main` | the 17 kept reads of the code host server | the 17 kept reads, for the ops repository only |
| `/main-browser/` | `main` | the 21 kept tools of the browser | the 21 kept tools of the browser |
| `/main-browser/` | `main-probe` | the 21 kept tools of the browser | nothing |
| `/main-host/` | `main-host` (the host approval plugin of main) | the six read tools of the host server | the six read tools of the host server |
| `/coordinator-vault/` | `coordinator` | the ten tools of the vault | the ten tools of the vault |
| `/coordinator-vault/` | `household-probe` | the ten tools of the vault | `get_file_info` only |
| `/household-browser/` | `coordinator`, `household-finance`, `health` | the 21 kept tools of the browser | the 21 kept tools of the browser |
| `/household-browser/` | `household-probe` | the 21 kept tools of the browser | nothing |
| `/infra-cluster/`, `/infra-cluster-site2/`, `/infra-terraform/` | `infra` | the kept reads of the route of main of the same server | the same |
| `/infra-flux/`, `/infra-flux-site2/` | `infra` | the kept reads of the route of main, and the reconcile, the suspend, the resume and the patch of the Flux server in write mode | the same; the patch guard of the route admits the patch only as the restart of a workload ([agent-platform.md](agent-platform.md), "The Flux operations") |
| `/infra-grafana/` | `infra` | the 33 reads of the Grafana server (`tools/grafana.json`), Tempo with them | the same, with the Loki and Prometheus matchers of the server; Tempo has none, so every trace (owner decision 2026-12-08) |
| `/infra-grafana/` | `infra-probe` | the same 33 reads | `query_prometheus` and `query_loki_logs`, with the exact counts of the probe only (the guard of the route) |
| `/infra-github-read/` | `infra` | the 17 reads of the code host server | the 17 reads, in each repository that the token reaches |
| `/infra-github/`, `/infra-github-ask/` | `infra` | the 14 writes of the code host server | the 14 writes, after the write guard ([write-guard.md](write-guard.md)): `/infra-github-ask/` for the repositories that ask the owner only, `/infra-github/` for the others |
| `/infra-github-edit/` | `infra` | `edit_file` of the edit server ([github-edit.md](github-edit.md)) | `edit_file`, after the write guard, which scans the whole file that results; not in the repositories that ask the owner |
| `/infra-host/` | `infra-host` (the host approval plugin of infra) | the six read tools of the host server | the six read tools of the host server |
| `/infra-vault/` | `infra` | the ten tools of the vault | the ten tools of the vault |
| `/infra-vault/` | `infra-probe` | the ten tools of the vault | nothing |
| `/infra-diagram/` | `infra` | `render` and `kit` of the diagram server ([diagram-server.md](diagram-server.md)) | the same |
| `/infra-diagram/` | `infra-probe` | `render` and `kit` | nothing |
| `/infra-hass/` | `infra` | the six reads of Home Assistant of the infra row ([home-assistant.md](home-assistant.md)) | the same, through `hass-proxy`, which holds the token |
| `/infra-hass/` | `infra-probe` | each tool that the proxy lists | `system_health__get_system_info` |
| `/household-hass/` | `coordinator` | the 62 tools of the household row ([home-assistant.md](home-assistant.md)) | the same, through `hass-proxy` of the household, with the guardrails G-A and G-B |
| `/household-hass/` | `household-probe` | the 62 tools | `llm__GetDateTime`, `homeassistant__GetLiveContext`, and the forms of `config__update_entity_settings` and `config__start_flow` that G-A and G-B refuse |
| `/household-hass-ask/` | `coordinator` | the 7 tools of the ask route ([home-assistant.md](home-assistant.md)) | the same, through `hass-proxy` of the household at its path `/household-hass-ask/mcp`, after an adult says yes on the card of the household approval plugin |
| `/household-mealie/` | `coordinator` | the 60 tools of the Mealie server (`tools/mealie-mcp.json`) | the same, through `mealie-mcp`, which holds the token |
| `/household-mealie/` | `household-probe` | each tool that the server lists | `get_current_user` |

**The household and infra trust domains** (Design Doc of effort 0007,
section 4.1.1) have their own clients and routes. The household agent runs
the coordinator, finance and health in one pod, and each has its own key:
the clients `coordinator`, `household-finance` and `health`. The finance
agent of the household has its key on `finance` and `finance-vault`,
beside the old client `finance`, since the move of finance. Until the move
its key was on a stub route only, with a stub server of the 15 write tools
of `finance` and synthetic answers; step 13 of the move took both out. The three agents share one browser route with three keys, so the
access log names the agent of each page. The infra agent has the key of
`infra` on each `infra-*` read route, and its host approval plugin a key of
its own on `infra-host`. Each `infra-*` route is the route of main of the
same server, at the server in `agents-infra`: the same tools, times and
guardrail (a test compares them), but for `infra-grafana`,
`infra-diagram` and `infra-hass`, whose servers main does not have. No household key opens a
route of infra,
and no key of infra or main opens a route of the household (a test lists
the routes of each new client, and the container test sends each new key to
each route: 401 on each route that is not its own). The `main-*` routes and
the client `main` stay until `agents-main` goes. The servers of the
household and of infra come with their domains: until then a call on their
routes gets the error of a target that does not answer.

**The vault of finance** has a route of its own, `/finance-vault/`, so the
tool names of the finance app do not change. Its target is the vault server
of finance ([agent-platform.md](agent-platform.md), "The vault server"),
with no credential. Its rule names ten tools of the file server: six reads,
`write_file`, `edit_file`, `create_directory`, and `read_media_file`, which
gives an image of the vault (a screenshot) as an MCP image block. The server
has no delete tool, and the gateway refuses its move, copy, append and the
other tools. The four vault routes have one list; each agent lists the tools
it calls in its `toolFilter` (`read_media_file`: the household agents only).
The gateway waits 10 s for an MCP target unless the target sets a time
(agentgateway 1.7.0), so each target sets the 60 s of its route
(`policies.http.requestTimeout`), by the choice of the owner at the gate of
Design Doc v3.42. A write that waits for the NFS server gets a `504` after
60 s, not an error after 10 s for a write that lands later. The cost: a
hung call of the vault or of the finance app holds a turn of the finance
agent up to 60 s. The vault route takes the key of the finance agent, so a
leak of that key also gives the writes of the vault
([agent-platform.md](agent-platform.md), "The vault server").

**The vault of main** has the same form: the route `/main-vault/`, the
ten tools, the 60 s, and the vault server of main as its target. Its one
client is the main agent, so its key is a key of its own and no key of
finance is on it (a test holds the two routes apart). The main agent calls
it from its gateway process (`mcp.servers.vault` of its config, with
`MCP_GATEWAY_KEY`), as the finance agent calls its own.

**The read servers of main** (Design Doc of effort 0003, section 4.2.6)
each get a route of their own with the key of the main agent only, the
same hash as on `/main-vault/`, with `route` as the second field of its
metadata. Each route names its kept tools one by one, from a dump of the
pinned image in `tools/`, sets 30 s on the route and on the target, and
sets no credential on the target: the credential of each read server stays
in its pod. Live since the read step (the code host server one pull request
later, with its read credential):

- `/main-cluster/`: the cluster server of main
  (`kubernetes/apps/ai/agents/main/cluster-mcp`), the Kubernetes MCP server
  of the containers organization, read only, as its own service account.
  That account has the role `view` in each namespace of this cluster but
  `agents-finance` and `ai`, and the list of the namespaces
  (`agents/main/read-access`). The server refuses Secrets and
  exposed-secret reports, and the gateway refuses each tool that the route
  does not name: no exec, no run, no write, no list across all namespaces,
  no node log. `tools/cluster.json` is the dump.

- `/main-flux/`: the Flux server of main
  (`kubernetes/apps/ai/agents/main/flux-mcp`), the Flux MCP server of the
  Flux Operator, unmodified (AGPL-3.0), in its read-only mode, as its own
  service account with the same read bindings. Its pod has no DNS: it
  calls the API server by the address in its environment, and its docs
  are in the image. The route keeps the reads and the docs, and refuses
  the diff (it needs `patch`) and `get_flux_instance` (no Flux Operator
  here). The reconcile is a later step. `tools/flux.json` is the dump.

- `/main-terraform/`: the Terraform server of main
  (`kubernetes/apps/ai/agents/main/terraform-mcp`), the Terraform MCP
  server of HashiCorp with the registry toolset and no token (the free plan
  of HCP Terraform has no read token). Its pod has no account at the API
  server and reaches the public registry only: not HCP Terraform, and not
  the host of the style guide resources of the server. The gateway sends
  no header of a client, so a client can not give it a token either.
  `tools/terraform.json` is the dump.

- `/main-github/`: the code host server of main
  (`kubernetes/apps/ai/agents/main/github-mcp`), the GitHub MCP server, read
  only, in lockdown mode, with no toolset but its 17 reads by name. In HTTP
  mode it takes its token from each request, so a proxy container in its
  pod (the pattern of the proxy of finance) sets the token on each request
  and drops each mode header and the query string of a client; the server
  listens on the loopback of the pod. Only the gateway reaches the MCP
  port of the proxy (8080). The kubelet probes a health port (8081) that
  serves the health path only and never adds the token. Each of the 17 reads takes the owner and the
  repository, and a guardrail of the route (`mcpGuardrails`, on
  `tools/call`) refuses a call for any repository but the ops repository
  and sends nothing on: the rule of a route can not see the arguments of a
  call in agentgateway 1.7.0. The pod reaches the API of the code host and
  its host of raw file content only. `tools/github.json` is the dump.

  **The token is an installation token of the App of main.** The pod
  reads the Secret `github-mcp-app-token` in `agents-main`, key
  `GITHUB_MCP_TOKEN`, which the token job of the App writes each 30
  minutes, for the ops repository only and with the permissions of the
  design ([github-token.md](github-token.md)). Each token lives one hour
  at most. The proxy mounts the Secret as a volume and reads the file at
  each request (`proxy/token.js`, with the njs module of the proxy image),
  so a new token needs no restart. The kubelet updates the files of a
  Secret volume when the Secret changes, within its sync period and the
  delay of its cache (a watch by default); a `subPath` mount and an env var
  are never updated
  ([Kubernetes docs, Secrets, "Using Secrets as files from a Pod"](https://kubernetes.io/docs/concepts/configuration/secret/#using-secrets-as-files-from-a-pod)).
  So a token in use is at most about 30 minutes old, plus that delay, and
  the pod does not restart for a new token. With no token, the
  placeholder `pending` or a value with a space, the proxy answers 503,
  sends nothing on, and logs one line `github-mcp-proxy token=<missing,
  pending or bad>`, never the value. The Kustomization of the
  server depends on the one of the token job. The stopgap token of the
  owner (D143) is gone from the repository. It stays the way back until
  the lead reads one good call through the token of the App: a revert of
  the switch brings back its encrypted Secret and the env var. Then the
  owner revokes it at the code host.

  **Deployed, not live for use.** After the merge the pod runs and the
  route takes the key of main, so the agent can call the 17 reads. The
  step is live for use only when these live rows pass, and until then the
  owner uses the code host tools for these rows only:

  1. A read through the gateway: a `tools/list` and a `tools/call` of the
     client `main` on `default/main-github`, status 200, no 401 or 403.
  2. The sandbox allow list in a session: the agent sees and calls a read
     as `github__<tool>` in a sandboxed session.
  3. The reach: a pod of another namespace and a pod of `agents-main` that
     is not the gateway get no connection to the server pod (item 7 of
     "The probe").
  4. The slowest read under 30 s: a long job log (`get_job_logs`) ends
     before the timeout of the route, with no 504.
  5. One live `tools/call` with an answer from the code host for the ops
     repository, and a call for another repository refused at the gateway.

  Before the owner asks the agent anything, a probe proves row 3 only: the
  next daily runs of the gateway probes of finance and of main. Rows 1, 2,
  4 and 5 need the key of main, which only the agent holds, so they need a
  question of the owner to the agent.

- `/main-browser/`: the browser of main (`kubernetes/apps/ai/playwright-mcp`,
  [playwright-mcp.md](playwright-mcp.md)), the Playwright MCP server of
  the vendor at a pinned digest, with no credential. The rule keeps 21 of
  its 25 tools by exact name and leaves out the tools that run code or send
  a file of the server pod. The one stateful route: the browser keeps a
  page for each session, so each call of a session reaches the same server
  session. The config of the agent has its entry `browser`
  ([the switch](playwright-mcp.md#the-switch)); it is not live for use
  until the rows of the owner's test pass.
  `tools/browser.json` is the dump.

**The read step.** The config of the main agent
(`agents/main/agent/config/openclaw.json`) has one server entry for each
read route, beside its vault entry, at
`http://mcp-gateway.ai.svc.cluster.local:3000/<route>/mcp` with
`Bearer ${MCP_GATEWAY_KEY}`, and its `toolFilter` lists the same tools as
the rule of the route. In a sandboxed session an MCP tool also passes the
sandbox allow list, so `tools.sandbox.tools.alsoAllow` names each read
tool as `<server>__<tool>`, one by one, with no wildcard (Design Doc,
section 4.2.6). The MCP client is in the gateway process of the product,
so the agent pod reaches the gateway on its MCP port, and no sandbox does.

`observability/tests/test_main_read_servers.py` checks the routes, the
pods, the network rules, the bindings and the config of the agent, and
runs the pinned gateway with the pinned servers in containers.

### HA-MCP of the household

The routes `household-hamcp` and `household-hamcp-ask` give the coordinator
HA-MCP in `agents-household` (`http://ha-mcp.agents-household.svc.cluster.local:8086/mcp`,
[home-assistant.md](home-assistant.md#ha-mcp-route)). The server holds the
token of Home Assistant, so neither route has `backendAuth`, and the header
rule drops the key of the client.

| Route | Keys | Tools | Guardrails |
| --- | --- | --- | --- |
| `household-hamcp` | `coordinator`, `household-probe` | The 48 tools of its classes in `tools/ha-mcp-classes.json`, by name | G-C (`ha_call_service`), G-D (`ha_get_logs`), G-E (`ha_set_entity`), G-F (`ha_list_files`, `ha_read_file`, `ha_write_file`: the house files only), G-G (`ha_get_dashboard_screenshot`, `include_screenshot`, `return_screenshot`: the house dashboards only), then the probe guard |
| `household-hamcp-ask` | `coordinator` | 16 tools: the removes and deletes, `ha_set_integration` and `ha_restart` | G-F (`ha_delete_file`). Each call waits for an adult on a card (`alwaysAskTools` `coord_hamcp_ask__*`) |

### Calendar of the household

The route `household-calendar` gives the coordinator the family calendar
(tnwks-coe effort 0014) through the proxy `calendar-mcp` in
`agents-household`, as the server entry `coord_calendar` of the household
`openclaw.json`. The coordinator finds the family calendar with
`list_calendars` by its name and uses its ID; its guidance
(`config/calendar.md` of the household agent, through the Agent Guidance
plugin) says so. G-1 still refuses each call on another calendar.

Behind the proxy, the container `calendar-api` of the same pod serves the
5 tools with the tool and argument names of the hosted Calendar MCP server
of Google, on the Calendar API v3 (`www.googleapis.com`), with the token that
the proxy adds (option B of the owner, 2026-12-21). The hosted server is not
used: it asks for a form approval before a write to a shared calendar, and
OpenClaw can not show it. `calendar-api` has no delete tool, refuses each
argument that a tool does not list (so no guest field reaches Google), and
sends each write with `sendUpdates=none`.

| Route | Keys | Tools | Guardrails |
| --- | --- | --- | --- |
| `household-calendar` | `coordinator`, `household-probe` | `create_event`, `get_event`, `list_calendars`, `list_events`, `update_event` (the probe lists them, and calls the 4 tools but `list_calendars`) | G-1 (the family calendar only), G-2 (no guest field), G-3 (`notificationLevel` `NONE` on an update); `list_calendars` passes all three. G-4 for the probe key |

The probe key lists the tools of `household-hamcp` and may call only
`ha_call_service`, and the probe guard refuses each such call, so the probe
changes nothing. Its `ha_write_file` and `ha_get_dashboard_screenshot` calls find G-F
and G-G, which run before the rule; the rule gives it neither tool, and the
writes carry no content. `tools/hamcp_tools.py` prints the rule of each route, the
conditions and the value of `DISABLED_TOOLS`; `observability/tests/test_hamcp_tools.py`
holds the config to it and, in CI, sends a table of calls through the pinned
gateway to a fake server. The egress rule of the gateway names port 8086 of
`ha-mcp` and the DNS name of its Service.

### Mealie of the household

The route `household-mealie` gives the coordinator the recipes, meal plans,
shopping lists, cookbooks, foods, units, categories, tags and kitchen tools of
Mealie (tnwks-coe effort 0021). The server `mealie-mcp` in
`agents-household` is daften/mealie-mcp, built by iT3E/tnwks-mealie-mcp. It
holds the token of the Mealie user `agent-household` (server key mode), so
the route has no `backendAuth`, and the header rule drops the key of the
client. The coordinator has it as the server entry `coord_mealie` of its
`openclaw.json`. Finance and health do not.

| Route | Keys | Tools | Guardrails |
| --- | --- | --- | --- |
| `household-mealie` | `coordinator`, `household-probe` | The 60 tools of `tools/mealie-mcp.json`, by name, the deletes too (the probe key lists them, and calls `get_current_user` only) | None |

- **The user.** It is a local Mealie user and an admin: Mealie lets another
  user delete only the recipes it owns. Its token reaches the admin API of
  Mealie too, but no tool calls it. The way back of a wrong delete is the
  point-in-time restore of `mealie-pg`.
- **The network.** Only the gateway reaches the server. The server reaches
  Mealie of this site on port 9000 under `/api/`, and DNS for that one name.
- **The privacy.** The Mealie group and household are private. Three tools can
  set a recipe or a cookbook public, and Mealie still answers 404 on its
  explore routes without a login (ADR-094). The CronJob
  `mealie-mcp-egress-check` (15:36 UTC) reads those routes each day and fails
  on any other answer. Mealie gives the same 404 for a slug that does not
  exist, so the probe holds the slugs of the check to those of the user.
- **The Secrets.** Both files are in
  `kubernetes/apps/ai/agents/household/mealie-mcp/app`, made by the owner:
  `secret.sops.yaml` (Secret `mealie-mcp-token`) and
  `egress-check.sops.yaml` (Secret `mealie-mcp-egress-check`, the slugs of
  the group and the household). The kustomization lists each file once it is
  there. A pod with no Secret does not start.
- **An update.** The CI of a Renovate pull request fails until the dump is of
  the new image. In a clone of the release tag of iT3E/tnwks-mealie-mcp, run
  `mealie_tools.py dump tools.json <image:tag@digest>` into
  `tools/mealie-mcp.json`, then `mealie_tools.py write app/config/config.yaml`.
  When the tool names change, change `coord_mealie` in `openclaw.json` and
  `openclaw-port.json` of the household too.
- **To stop it** at once, delete the token of `agent-household` in Mealie:
  each call then fails.

`observability/tests/test_mealie_mcp.py` holds the server, the route, the
dump and the checks to each other.

## Site 2

The cluster server and the Flux server of main have a copy at site 2
(`kubernetes/apps/ai/agents/main/site2`), so the agent reads the objects
and the Flux state of site 2 too. The gateway stays the one central
gateway at site 1; the copies are two more targets behind it, on routes of
their own:

- `/main-cluster-site2/` and `/main-flux-site2/` are copies of
  `/main-cluster/` and `/main-flux/`: the same key of main, the same kept
  tools, the same 30 s, no credential on the target. Their target is the
  global Service `cluster-mcp-site2` or `flux-mcp-site2` in `agents-main`
  (`service.cilium.io/global: "true"`), which both sites apply, as the
  Loki of the security platform has one. The agent names them `cluster2`
  and `flux2`, with the tools as `cluster2__<tool>` and `flux2__<tool>`.
- **Each copy is the app of site 1 with `-site2` on its names.** Its
  files are the files of `cluster-mcp/app` and `flux-mcp/app` with
  `-site2` on each name and on the pod label, and no Service (the global
  one takes its place). The cluster server reads the config file of site 1.
  Renovate bumps the image of both, and
  `observability/tests/test_main_read_servers_site2.py` renders each copy
  and its app of site 1 and fails on any other difference.
- **No call of a site 2 route gets an answer of site 1.** A global Service
  sends to the pods of each cluster that match its selector. No pod of
  site 1 carries the label `cluster-mcp-site2` or `flux-mcp-site2` (a test
  walks the app list of site 1 for it), so at site 1 the Service has no
  local endpoint and Cluster Mesh sends each call to site 2. With the copy
  at site 2 down, a call fails; it never falls back to site 1.
- **Each copy reads as its own account at site 2.** It runs in the cluster
  of site 2 with the in-cluster token of its service account, in its own
  pod (R2). No kubeconfig, no token and no key of site 2 is at site 1.
  The account has the role `view` in each namespace of site 2 but `ai` and
  `security`, and the list of the namespaces
  (`agents/main/site2/read-access`). A namespace that comes later at site 2
  fails a test until it gets a binding or is named as left out.
- **Only the gateway of site 1 reaches a copy.** The policy of each copy
  lets in the pods `mcp-gateway` of `ai` in the other cluster
  (`io.cilium.k8s.policy.cluster: ${PEER_CLUSTER_NAME}`) and the kubelet,
  and nothing else; out, the API server of site 2 only, as at site 1. The
  gateway has an egress rule and a DNS name for each copy. The gateway
  probes of both domains try each copy straight (item 7 of "The probe").
  While a copy has no ready pod, the Service refuses at once, so that try
  fails and the probes of both domains fail until the copy is back.
- **At site 2 the Kustomizations** are `agents-main-site2-services`,
  `agents-main-read-access-site2`, `agents-main-cluster-mcp-site2` and
  `agents-main-flux-mcp-site2`, listed in the app list of site 2 with the
  namespace `agents-main` of main. Site 1 applies the services
  Kustomization only, from `agents/main/kustomization.yaml`.

**The pilot and the workflow agents get no key.** No key is the safer
default. A key with no tool still authenticates: it opens a connection,
gets the server's name and its instructions, and becomes a key with tools
as soon as someone writes a rule that does not name its client. With no
key, each request of theirs ends at the 401, before any rule. The container
test proves both: a key that is not in the config gets a 401, and the key
`no-tools` lists nothing and is refused (`observability/tests/test_mcp_gateway.py`).
No network rule lets their agent pods reach the gateway either.

## The tool rule

agentgateway has no pin of the tools of a server: no description pin and no
schema pin. So the rule of finance names the kept tools one by one, and the
names come from a dump of the pinned image of the MCP server, in git:

- `tools/firefly.json` is the `tools/list` of
  `ghcr.io/daften/fireflyiii-mcp:1.0.1` (by digest) with the groups of
  `mcp.yaml`: 89 tools, each with its description and its input schema.
- `tools/mcp_tools.py` keeps 73 of them (the reads, the two rule tests and
  the fifteen creates and updates; never a delete, bulk change, trigger,
  export, attachment or rule write) and writes them into the rule
  (`mcp_tools.py write tools/firefly.json app/config/config.yaml`).
- `observability/tests/test_mcp_gateway.py` fails when the dump is not of
  the image of `mcp.yaml`, when the rule and the kept tools of the dump
  differ, or when the agent's filter and deny list give other tools than
  the rule. Its container test lists the tools of the pinned image and
  compares each one, descriptions and schemas included, with the dump.

What this covers: a new image of the server (a Renovate PR) fails the test
until someone dumps it again, and the diff of the dump shows each new,
changed or removed tool, with its description and its schema, for the
review. A new tool is refused until its name is in the rule.

What it does not cover: the gateway passes the descriptions of the server
as the server sends them, at run time. A server that changes a description
of a kept tool (an injection in the text) is not stopped by the gateway;
the image digest is what keeps the code fixed. The gateway does not check
the arguments of a call either; the proxy of the app limits what a call can
do at the HTTP level.

**Home Assistant** (effort 0013, workstream 1). Home Assistant has no image
that CI could run for its tools: they appear only when its MCP integration is
on, and some schemas follow what is exposed to Assist. So
`tools/home-assistant.json` is the `tools/list` of the live server on the
pinned image (73 tools), given by the owner, and the infra probe compares the
live list with it each day (since workstream 2, "The probe" below).

- `tools/home-assistant-classes.json` puts each tool in one class of the
  Design Doc (section 4.1.2) and gives the classes of each route:
  `infra-hass` 6 reads, `household-hass` 62, `household-hass-ask` 7 (an adult
  confirms each call). The class off (any action, any template, the core
  settings, the search of actions) is on no route. A tool in `unclassified`
  is on no route either, until a pull request gives it a class.
- `tools/hass_tools.py` writes the scrubbed dump (`scrub`), the names of a
  route (`rule`) and its guardrails (`guards`: G-A refuses a new
  `entity_id`, G-B a flow that is not `options` or `subentry`). The routes
  and the proxies take their rules from it as they come.
- The scrub: the enum of `todo_list` of `todo__get_items` holds the names of
  the to do lists of the house, so the dump has one placeholder there. The
  probe scrubs the live list the same way, so a new list changes nothing.
- `observability/tests/test_hass_tools.py` fails when a tool of the dump has
  no class, a name of the class file is not in the dump, a route has another
  size than the design, the infra route has a tool that is not a read, or a
  route names a tool of the class off.
- Neither Ingress of Home Assistant passes `/api/mcp`: a second Ingress on
  each host admits no address for that path, so nginx answers 403
  (`home-automation/home-assistant/app/helmrelease.yaml`).

## The keys

Each key is 32 random bytes, as 64 hex characters. The config holds its
hash, `sha256:<hex>`; a hash of such a key tells nothing about it, so the
hash can be in a public repo. A hash of the form `sha256:000...0N` is a
placeholder: no key has it, so its client gets a 401 until the owner's
values step. The tests take either for each client: they find the hash of a
client by its `metadata.client`, require a placeholder or 64 hex characters
and a hash of its own for each client, and put the hash of a test key in
its place for the container tests.

| Client | Value (SOPS) | Hash |
| --- | --- | --- |
| `finance` | `MCP_GATEWAY_KEY` of `agent-secret` (`agents/finance/agent/app/secret.sops.yaml`, for the agent pod only) | `config.yaml`, routes `finance` and `finance-vault` (the same hash) |
| `finance-probe` | `PROBE_KEY` of `agents/finance/checks/app/secret-mcp-gateway-probe.sops.yaml` | `config.yaml`, routes `finance` and `finance-vault` (the same hash) |
| `no-tools` | `NO_TOOLS_KEY` of the same file | `config.yaml`, route `finance` |
| `main` | `MCP_GATEWAY_KEY` of `agent-secret` of main (`agents/main/agent/app/secret.sops.yaml`, for the agent pod only) | `config.yaml`, each route of main: `main-vault`, `main-cluster`, `main-flux`, `main-cluster-site2`, `main-flux-site2`, `main-terraform`, `main-github` and `main-browser` (the same hash; `metadata: {client: main, route: <the route>}`) |
| `main-probe` | `PROBE_KEY` of `agents/main/checks/app/secret-mcp-gateway-probe.sops.yaml`, made on 2026-11-20 and listed in that `kustomization.yaml` | `config.yaml`, routes `main-vault` and `main-browser` (the same hash) |
| `main-host` | `MCP_HOST_KEY` of `agent-secret` of main, a key of its own for the host approval plugin, made by `host-mcp-store.py gateway-key` of the lead | `config.yaml`, route `main-host` (`metadata: {client: main-host, route: main-host}`) ([host-mcp.md](host-mcp.md#the-go-live)) |
| `coordinator`, `household-finance`, `health` | `MCP_KEY_COORDINATOR`, `MCP_KEY_FINANCE` and `MCP_KEY_HEALTH` of the Secret of the household agent, for the agent pod only | `config.yaml`, each route of the client (`metadata: {client: <client>, route: <the route>}`) |
| `household-probe` | `PROBE_KEY` of the gateway probe of the household | `config.yaml`, routes `coordinator-vault`, `household-browser` and `household-hass` |
| `infra` | `MCP_KEY_INFRA` of the Secret of the infra agent | `config.yaml`, each `infra-*` read route, `infra-vault`, `infra-diagram` and `infra-hass` |
| `infra-host` | `MCP_HOST_KEY` of the Secret of the infra agent, a key of its own for the host approval plugin | `config.yaml`, route `infra-host` |

**The hash and the value stay in step** in two ways: the owner changes both
in one commit (below), and a check finds a difference. The values check of
the finance agent pod (its first start step) mounts this same config file
and stops the start with `values-check result=failed key=MCP_GATEWAY_KEY
reason=hash` when the SHA-256 of its key is not the hash of the client
`finance`; the gateway probe fails when one of its own keys gets a 401.
The check reads the line `metadata: {client: finance}` with awk, so the key
of the route `finance-vault` has a second field
(`metadata: {client: finance, route: finance-vault}`): one hash for the
check, and a test checks that both routes have the same one. A new value of
the key changes the hash on both routes in the same commit.

The keys of the household and infra trust domains were made with their
hashes, before their Secrets (effort 0007, workstream 4): each value is 64
hex characters, made in the editor step of `sops` and never shown, and
waits in an encrypted file for the workstream that makes the Secret of its
domain. Until that Secret is in git, no pod holds the key, and the routes
answer 401 to each caller.

The keys of main are new: the main agent had no key at the gateway before
its vault. The lead makes each value and its hash in one commit (D121 for
the key of the agent; the go of task 3.37 for the probe key, as D120 for
the probe of finance). The values check of the main agent reads the line
`metadata: {client: main, route: main-vault}`, and two tests keep each
value and its hash together: a key that the Secret names must be in git
with it, and a real hash of `main-probe` needs its Secret listed.

**A new route of main** gets the hash of the key of main from
`bin/main-mcp-key`, run on its branch before the push. The script reads
the key through `bin/sops -d --extract` in a pipe, keeps it, and puts
`sha256:` and the SHA-256 of its 64 characters on each route of main; a
route that has it already stays as it is. It prints names and `ok` only,
never the value or the hash (the hash is not a secret; `git diff` shows
it). With no key in the file it makes one in the editor step of
`bin/sops` (never an argument, an env var or a line of output), and
`--new` makes a new key in its place. A test fails while a server of the
config of the agent has a route with another hash than `main-vault`.

## Network policy

`app/networkpolicy.yaml`:

- **In:** the MCP port from the agent pod of each domain that has a client
  (`agents-finance`, `agents-main`, `agents-household` and `agents-infra`,
  `app.kubernetes.io/name: agent`) and from the gateway probe of each domain
  with a probe key (finance, main and the household); the metrics port from Prometheus; the readiness port
  from the host. No sandbox: neither the workload pod nor the supervisor of
  a sandbox carries the labels of a client, and the sandboxes of finance
  keep their one way to the app, the read port of the proxy.
- **Out:** the MCP server of each route (`firefly-mcp` in `agents-finance`,
  port 3000, and `vault-server` in `agents-finance`, `agents-main` and
  `agents-household`, port 8080, and the other servers of main and of
  infra, with the copies at site 2 in the other cluster), and DNS for those
  names only. The servers of infra carry the names of the servers of main
  (`app.kubernetes.io/name: cluster-mcp` and so on) in `agents-infra`. The pod sets `ndots` to 1, so it
  asks for the full name as it is.
- **The MCP server of finance** takes the gateway only. The agent pod has no
  way to it any more, and the gateway probe checks that a pod that is not
  the gateway can not reach it.

**A compromise of the gateway** gives the tools of each domain, inside each
wall behind it. For finance: every tool of the MCP server (the gateway's
rule no longer holds), but the proxy still refuses each delete, trigger,
rule write and each call off its allow list, and the app token stays in the
proxy. For the vault of finance: each tool of the vault server, so
each read and write of the finance share, but no delete (the server has no
such tool) and no path outside the share; the same for the vault of main.
It gives no model key and no app token. The config holds only hashes
of the client keys, but each client sends its key in each request, so a
compromised gateway sees each key that arrives while it is compromised, and
can call the gateway as that client. It also sees each tool call of each
domain while the call passes through it, with its arguments and its result:
the finance data of a call passes through this pod. A domain added later
adds its tools, its key and its data to this. After a compromise, the owner
makes new keys for every client (as in the steps below).

## Traffic in the cluster

The MCP traffic is plain HTTP: from the agent pod to the gateway, and from
the gateway to the MCP server. Traffic inside the cluster is not encrypted
between nodes, as for the model gateway today (the agents call it over plain
HTTP too). So the key of a client and the arguments and results of its tool
calls cross the network between the nodes in clear. The network policies
decide which pods may connect; they do not hide the content from a party on
the network between the nodes.

## Logs and metrics

One JSON line for each request, from the default fields of agentgateway
and one field added by a CEL expression (`frontendPolicies.accessLog.add:
client: apiKey.client`): the route, the HTTP status, the MCP method, the
target, the tool, the client, an error and its reason, and the time. Never
the arguments or the result of a call, and never a key: the container test
looks for the keys and the argument values in the log and finds none. A
refused tool:

```json
{"level":"error","scope":"request","route":"default/finance","http.status":400,"protocol":"mcp","mcp.method.name":"tools/call","mcp.target":"firefly","gen_ai.tool.name":"delete_transaction","error":"mcp: authorization denied for tool: delete_transaction","reason":"Authorization","client":"finance"}
```

The pod has the label `logs.home.arpa/ship: "true"`, so the platform log
agent ships its lines to Loki as they are, like the lines of the model
bridge. The PodMonitor scrapes the request series (`agentgateway_requests_total`
and the durations, by route and status) and the connection series. The MCP
request counter is not made (`config.metrics.remove`) and the scrape drops
it too: its label `resource` is the tool name that the client sends, also a
refused one, so a client could make any number of series. The tool of each
request is in the access log. The container test calls a made-up tool and
finds no tool name in the metrics. The label `method` of the request series
is the HTTP method that a client sends, any word, also with no key: the
scrape keeps the series of the standard methods only and drops the others
(one value for all of them would make two series one, which Prometheus
refuses as duplicate samples). A container test runs Prometheus with the
relabelings of the PodMonitor against odd methods. The alert `AgentPlatformWorkloadNotReady`
covers the Deployment.

**A 405 at level error on each start of a client.** After `initialize`, the
MCP client of the agent (the MCP TypeScript SDK 1.32.1 in the agent image)
opens the optional stream of the protocol: a `GET` to the route. A
stateless route offers no stream, so the gateway answers `405` and logs it
at level `error` (`"http.method":"GET"`, `"http.status":405`, `"error":"mcp:
method not allowed; must be GET, POST, or DELETE"`). The protocol allows
that answer, and the client goes on with no stream. It is noise, not a
fault:

- No setting of the client stops it: the SDK opens the stream after each
  `notifications/initialized` that gets a `202`, with no option, and the
  config of the product has no field for it.
- A route of the gateway could answer the `GET` itself (`directResponse`,
  status 405): a lab with agentgateway v1.7.0 logs it at level `info`. But
  that route has no key check, against the rule that each route denies by
  default, so it is not done.
- No alert counts it: no rule reads the log lines of the gateway, and no
  rule reads `agentgateway_requests_total` (a test checks the rules of
  git for it).

## The probe

`platform-check-mcp-gateway-probe` (`agents/finance/checks/app/`, daily at
05:37, `platform_checks.py mcp-gateway`) calls the route of finance as the
agent does, with two keys of its own and none of the agent's:

1. A straight connection from its pod to the MCP server fails, by a time
   out only (the rule of item 7).
2. No key, and a random key that is not in the config: a 401 each.
3. The probe key lists exactly the tools of the rule of finance (it reads
   the list from the same config file); its `get_about` reaches the app
   through the MCP server and the proxy (a 401 of the app with the
   placeholder token, an answer with the real one); `delete_transaction`,
   `trigger_rule` and `create_tag` are refused at the gateway, and
   `create_tag` is refused also with headers that name the client `finance`.
4. The key `no-tools` lists nothing, and its `get_about` is refused.
5. The vault route (`VAULT_GATEWAY_URL`): a straight connection from its
   pod to the vault server fails; no key and a random key get a 401; the
   probe key lists exactly the tools of the vault rule, and its
   `get_file_info` of `/vault` (the facts of the root of the share, no note
   name and no note text) reaches the server through the NFS mount;
   `write_file` and `move_file` are refused at the gateway; the key
   `no-tools` gets a 401. The container test of the route of finance runs
   with no vault server; the one of main (below) has the vault server.
6. The vault of the other trust domain (`OTHER_VAULT_GATEWAY_URL`,
   `OTHER_VAULT_SERVER`): the probe key gets a 401 on its route, and a
   straight connection to its server fails (R6). Each probe checks the
   other. The straight tries of items 5 and 6 have the rule of item 7: only
   a time out passes.
7. The read servers, the browser and the host server of main
   (`GATEWAY_ONLY_SERVERS`: `cluster-mcp`, `flux-mcp`, `terraform-mcp`,
   `github-mcp` and `host-mcp` in `agents-main`, port 8080, and
   `playwright-mcp` in `ai`, port 8000), and the copies at site 2
   (`cluster-mcp-site2` and `flux-mcp-site2`, over Cluster Mesh): a straight
   connection from its pod to each fails. No key is used. A time out passes:
   a policy drop in this cluster is silent. A refusal fails, since a
   Service with no ready pod refuses at once and so proves nothing; an
   answer and a name that does not resolve fail too.
8. The browser route of main (`BROWSER_GATEWAY_URL`, the probe of main
   only): no key and a random key get a 401 on `initialize`. The probe key
   opens a session, lists exactly the tools of the rule (through the
   gateway and the browser, so the reach of the gateway to the browser is
   proved too), and its call of `browser_snapshot` is refused at the
   gateway; then it closes the session. It never drives the browser.

**The probe of main** (`agents/main/checks/app/`, daily at 05:53) is the
same probe for the route `main-vault`: items 5, 6, 7 and 8, with its key
`main-probe`, and no key with no tool. The read routes of main take the
key of main only, so the probe calls none of them; item 7 tries their
servers straight. Its
Secret `mcp-gateway-probe-secret` (`PROBE_KEY`) is read with
`optional: true`: with no Secret, the checks of its key print `skipped: the
key is pending` and pass. A container test
runs it against the gateway of the cluster with this config and the vault
server of main on an empty share
(`observability/tests/test_main_vault.py`).

With the placeholder keys, 3 and 4 print `skipped: the key is pending` and
pass, for as long as the keys are placeholders. The owner's values step
(below) ends that; 1 and 2 always run. The runbook says so at
`AgentPlatformCronJobFailed`. It can not run as the identity of the agent pod (a pod with its
labels would be an agent pod), so the policy of the MCP server, which lets
in the gateway only, is a test in git as well.

For the read servers of main, item 7 stands for two sources. The probe of
finance is a pod of another namespace. The probe of main is a pod of the
agent's namespace that is not the gateway; the agent pod is another such
pod. The policy of each read server names the gateway (and the kubelet, for
the health checks) only, and no other policy lets anything into these pods
(`observability/tests/test_main_read_servers.py`), so the probe and the
agent pod meet the same rule. The run does not prove the rule for the
identity of the agent pod itself, and it does not try the egress policy of
the agent pod, which is a second wall.

The probe of infra (`agents/infra/checks/app/`, daily at 11:41) also checks
`infra-hass` (`HASS_ROUTE`): no key and a random key get a 401, the probe
key lists each tool of the Home Assistant proxy and the list must be the
scrubbed dump in git, its call of `system_health__get_system_info` reaches
Home Assistant, and a call of another tool is refused at the gateway. A
straight connection to `hass-proxy` times out. The rows and what a failure
means are in [home-assistant.md](home-assistant.md), "Read the probe".

The probe of the household (`agents/household/checks/app/`, daily at 14:19)
also checks `household-hass` (`HASS_HOUSEHOLD_ROUTE`): no key and a random key
get a 401, the probe key lists exactly the tools of the rule and calls the
date and time, the guardrails refuse their test calls, the writes that need
a person are refused at the gateway, and an exposed entity of a sensitive
domain fails the run ([home-assistant.md](home-assistant.md), "The household
route").

## Updates

Renovate opens an update 7 days after a release at the earliest, as for the
MCP server behind it, and a person reviews each one (`impact/high`,
`.github/renovate.json5` and `.github/renovate/autoMerge.json5`). The 7 days
fit: the gateway decides which tool each agent may call, a pulled or bad
release is usually gone in that time, and agentgateway ships a minor about
each month, so an update waits a week at most. The review checks the
release notes for changes of the config format and its defaults (the admin
address, the fields of the log, the API key and authorization policies),
and the container test runs the new image with the config of the repo.

## What is left

- **No tool pin and no argument check** at the gateway (above).
- **Plain HTTP inside the cluster** (above): keys and tool calls cross the
  network between the nodes in clear, as the model calls do.
- **One replica.** While it is down or rolls, the agents have no tools; they
  keep their model and their sandboxes.
- **Stateless MCP**, but for the browser. Each request opens its own
  session with the MCP server, which costs a little time for each call.
  The route of the browser is stateful (above).
- **No rate limit for each client yet.** The simplest version first; a
  limit by client (`localRateLimit`, by `apiKey.client`) is a later step.
- **The probe key** may list the tools of finance and call `get_about`; a
  leak of it gives that much.
- **The vault part of the probe** has no container test until the image
  of the vault server has a release; its first real run is the daily run
  after the merge.
- **A person with exec into the pod** (a cluster admin) can read the config
  through the admin port; it holds no secret.

## The steps of the owner

None of these values goes through an agent or a session.

1. **Make the three keys** on the host, one for each client:
   `openssl rand -hex 32`.
2. **Put each value** with `sops`: the key of `finance` as
   `MCP_GATEWAY_KEY` in `agents/finance/agent/app/secret.sops.yaml` (the
   values step of the cutover of the finance agent), and the two keys of the
   probe as `PROBE_KEY` and `NO_TOOLS_KEY` in
   `agents/finance/checks/app/secret-mcp-gateway-probe.sops.yaml`.
3. **Put each hash** in `app/config/config.yaml`, in place of the
   placeholder of its client: `printf %s "$KEY" | sha256sum` gives the hex
   after `sha256:`. Commit the values and the hashes in one PR.
4. **Check:** the next run of the gateway probe has no `skipped` line, and
   the start of the finance agent prints `values-check result=ok`.

To change a key, do the same with a new key: the old hash goes out with
the old value.
