# The native browser spike

A test of the browser plugin of OpenClaw for the infra agent: the Browser
panel of the Control UI, its live view and **Take control** (sign-ins, 2FA,
CAPTCHAs), with the browser outside the agent pod. The Playwright server
([playwright-mcp.md](playwright-mcp.md)) stays beside it for finance and
health of the household only.

**Live for the infra agent.** The agent drives this browser with its own
`browser` tool, with no prompt (owner 2026-12-06: as autonomous as the rails
allow), and the owner watches it and takes over in the Browser panel. The
rails below hold either way. The browser servers of MCP (`browser__*`) stay
denied. Each session of the agent runs sandboxed, so
`agents.defaults.sandbox.browser.allowHostControl` lets it use the browser of
the Gateway; without it the tool answers "Host browser control is disabled by
sandbox policy". The way back is `browser` in `tools.deny` again.

The first version of the spike was on the main agent, which runs no pod
(`replicas: 0` since effort 0007), so it moved to infra, the agent whose
Control UI the owner uses. Household has it too, for the coordinator only
(see Household below).

Manifests: `kubernetes/apps/ai/browserless-site2`. The browser runs on
homelab-wsl-02, the agents on homelab-wsl (Two sites, below). Image
`ghcr.io/browserless/chromium` `v2.65.0` (Renovate pins the digest). Upstream:
[GitHub](https://github.com/browserless/browserless), SSPL-1.0 or a commercial
licence; this non-commercial self-hosted use is under the SSPL.

## Why Browserless

The plugin can launch Chromium in the Gateway process, run a sandbox browser
(Docker backend only; this platform runs OpenShell), or attach to a remote
browser over CDP. Only the last keeps the browser out of the pod that holds
the keys of the agent. Plain Chromium answers its CDP HTTP endpoint only for
a Host of an address or `localhost`, so a Service name fails; Browserless
serves CDP behind a token and is the self-hosted path of the OpenClaw docs
(tools/browser/remote, "Browserless Docker on the same host").

## Admin on the Control UI

The product sets the scope of `browser.request` to `operator.admin`
(`BROWSER_REQUEST_GATEWAY_SCOPE` of the browser plugin), and the Browser
panel and Take control both use that method. A connection without admin
shows "You need admin access to use Browser". No config lowers that scope.

The device grant of the UI (`deviceAutoApprove`) stays at read, write
and questions. It leaves out approvals: since OpenClaw 2026.12.6 a device
with operator.approvals sees, and may resolve, each pending approval that
has no reviewer-device binding. A device paired before keeps its grant
until it is removed (`openclaw devices remove <deviceId>`); keep the
approver devices of the host-approval plugin (webApproverDeviceIds).
Admin comes from `gateway.auth.identityScopes`:
the scopes of a signed-in identity, given to each connection of that
identity only, never saved as a grant of the device, and each use written to
the security audit log. Its key is the email of the owner, and the product
substitutes an env value in a value only, not in a key, so the map is a file
of its own: `openclaw.json` includes `./identity-scopes.json`, which comes
from the Secret `agent-identity-scopes` (set by the owner with sops) in the
projected config volume.

Admin is wider than the panel: config, approvals, sessions of others, the update and
restart methods of the Gateway. The Ingress and its sign-in hold it to the
one user of the UI, as before; the grant only lifts that user's own
connection.

## Pieces

| Piece | Where |
| --- | --- |
| App | HelmRelease `browserless-site2` in `ai` of homelab-wsl-02, port 3000 |
| Service | `browserless-site2`, global, on both sites (Two sites, below) |
| Ingress | None |
| Secret | `browserless-secret` (`TOKEN`), and the same value as `BROWSERLESS_TOKEN` in `agent-secret` of infra; both set by the owner with sops |
| Admin grant | Secret `agent-identity-scopes` in `agents-infra`, key `identity-scopes.json`: `{"<email of the UI user>": ["operator.admin"]}` |
| Agent config | `browser` in `plugins.allow` and in `tools.deny`; `browser.profiles.cluster` attaches to `ws://browserless-site2.ai.svc.cluster.local:3000`; `gateway.auth.identityScopes` includes the grant |
| Test | `observability/tests/test_infra_native_browser.py` (the rails); the labs of phase 4 are a file each, `test_infra_native_browser_{lock,port,first_rollout,crash}.py`, with their helpers in `infra_native_browser_lab.py` |

## Two sites

homelab-wsl (site 1) is short of memory, so the browser moved to
homelab-wsl-02 (site 2) on 2026-12-30, and the one of site 1 is gone. The
gateways and the fetch proxies stay at site 1.

How the parts meet over Cluster Mesh:

| Call | Way |
| --- | --- |
| Gateway to browser | The Service `browserless-site2` exists on both sites, marked global. Only the pod of site 2 has its label, so site 1 has no local endpoint |
| Browser to fetch proxy | `fetch-proxy` in `agents-infra` and `agents-household` is global at site 1. Site 2 has the same names with no endpoint and `shared: "false"`, so it never offers one to site 1 |
| Rules | Each side names the other cluster (`io.cilium.k8s.policy.cluster`). A rule with no cluster means the local one only |

The namespace `agents-household` exists at site 2 for the name of that proxy,
with its default deny. No pod of the household runs there.

A page needs the link between the sites: when it is down, the browser tool
and the panel fail, and the agents work on without them.

**After a restart of site 2, reconnect by hand.** The gateway keeps one CDP
connection for each profile. When site 2 goes away at once, that connection
stays as if it were open: `status` and `doctor` of the browser tool say ready,
and each page load times out (2026-12-30, not healed after 12 minutes). The
`stop` action of the browser tool, then `start`, makes a new connection. The
product has no setting for this as of 2026.12.24.

**The way back.** Revert the pull request that removed the browser of site 1
and wait for its pod. Then set the host in `cdpUrl` and in
`ssrfPolicy.allowedHostnames` (`openclaw.json` and `openclaw-port.json` of infra
and household) back to `browserless.ai.svc.cluster.local`. Each gateway restarts
once. Do not revert the switch pull requests for this: they hold the image of
the gateway too.

## The rails

- **Its own pod, the network policy as the wall.** In: the agent pod of
  infra on port 3000, and the kubelet's probes. Out: the fetch proxy of
  infra on port 8080, and DNS for its name only. So a page loads HTTPS of a
  public site only, and no other pod reaches the browser.
- **Every page through the fetch proxy.** The profile's CDP URL passes
  `--proxy-server` as a base64 `launch` argument. The wall holds without it.
- **Less like a bot, as household.** The same `launch` argument starts a
  headed Chrome with no automation flag, `stealth: false`, a 1920x1080
  window, `--lang=en-US` and WebGL on SwiftShader: the launch of the
  household profile (Household, "Less like a bot") with the proxy of infra.
  With the default launch (headless, `--enable-automation`) Cloudflare's
  challenge on acehardware.com reloaded itself without end, while the
  household profile on the same pod got through (2026-12-07).
- **No local browser.** `attachOnly` on the plugin and the profile.
- **No page script from the agent.** `evaluateEnabled: false`.
- **SSRF policy**: no private network for a navigation. Two exact hosts are
  allowed. `browserless-site2.ai.svc.cluster.local`, since the product checks the
  remote CDP host with the same policy and the Service has a private address;
  without it the panel says "Remote CDP for profile cluster is not
  reachable". And `ski.internal.tnwks.us` (The one site inside, below).
- **No session timer** (`TIMEOUT=0`): the default 30 s would cut a Take
  control session. The Gateway's tab cleanup closes the tabs it opened. Not
  `-1`: the limiter of v2.65 keeps the start value as it is, and `-1` timed out
  each connection at once with a 408 (the panel showed a websocket handshake
  timeout).
- **No debug log**: its launch line prints the env of the browser, the token
  with it, so `DEBUG` drops the debug and trace levels.
- **A 6Gi memory limit.** Chromium is not OOM-killed at the limit: it sits
  there, and the kernel re-reads its evicted files from the shared `sdd`
  vhdx. Every node of `homelab-wsl` then shows `NodeSystemSaturation`, and
  `ContainerHighDiskReadThrash` names the pod. That happened at 2Gi with 2
  browsers (2026-12-05, over 1 GB/s of reads for 15 minutes) and at 4Gi
  with 4 (2026-12-06, 3.8 to 3.9 GiB for about 10 minutes, until a rollout
  replaced the pod). With no session timer, a tab that the cleanup misses
  keeps its memory until the pod restarts. If `ContainerMemoryNearLimit`
  fires for browserless, find the open sessions before you raise the limit
  again.
- **The values check** of the agent pod wants `BROWSERLESS_TOKEN`, and an
  `identity-scopes.json` with one key, the user of the UI
  (`OPENCLAW_UI_ALLOW_USER`, any case), and `["operator.admin"]` only. Else
  the rollout stops before the Gateway starts; the log names no email.
- **Startup steps read the grant.** The repair step copies it beside its
  copy of the config, and the official plugins step reads a copy with the
  include filled in, in a directory of its own that goes away at the end.

## The one site inside

The browser of infra may open one site of the home network, the ski planner, so
the agent can check a release of it: `http://ski.internal.tnwks.us`, with
`http`. Each other site inside stays closed, since a public page can carry
instructions for the agent, and some sites inside have no login. Household has
no such site.

- The policy of the product allows the exact name (SSRF policy, above).
- The fetch proxy of infra sends a plain request to that exact name to the
  Service `ski-planner`. `https` to the name is refused, as for each private
  address.
- Chromium turns an `http` address into `https` by itself, and blocks the page
  when `https` fails. Its policy `HttpAllowlist` takes this one name out of
  that. The file is `policy/http-allowlist.json` beside the release, mounted in
  the policy folder of the browser. Household shares the pod and so the file,
  but its proxy still refuses the name.
- The network policy of the proxy lets it reach the pod of the ski planner on
  port 8080, and the policy of that pod lets the proxy in. No address range of
  the home network opens.
- The pod runs at site 2 and the proxy at site 1, so the Service is global, with
  a copy at site 1 (`kubernetes/apps/ski-planner/service-site1/`).
- The request does not pass the internal ingress, so this does not test the
  ingress, its certificate or the DNS record.

A new site here must have no login, no private data and nothing that changes a
setting. It needs each of the parts above, and the owner merges it.

## The owner's test

| Row | Pass |
| --- | --- |
| The panel opens | Infra Control UI, a chat, side panel **+**, Browser: the `cluster` profile, no admin error |
| Pages go through the proxy | Open a public site; the fetch proxy log of infra has its host |
| A private address is refused | Open `http://192.168.1.1`: blocked |
| One site inside opens | Open `http://ski.internal.tnwks.us`: the page of the ski planner |
| Live view | The panel streams the page, not screenshots only |
| Take control | **Take control** shows; a click and typing reach the page; **Release control** hands back |
| The agent drives it | Ask the agent to open a public site: the panel shows its tab, and Take control works on it |
| Admin is audited | The security audit log has the identity scope grant of the connection |

On infra no action of the tool asks first: the host approval plugin matches
tool names, and the native tool has one name for every action, so a prompt
would cover each read and click. Household takes that trade the other way
(below). When Take control fails on a remote
browser, revert this and keep the Playwright server.

## Household

The household gateway has the same browser, for the coordinator only (owner
2026-12-06):

- **One profile, `household`.** It attaches to the same Service, browserless-site2,
  with the same token (BROWSERLESS_TOKEN in the household agent-secret), and
  its launch argument sends each page through the household fetch proxy
  (fetch-proxy.agents-household), so the walls of that trust domain hold.
  Browserless lets in the household agent pod and goes out to that proxy;
  the proxy lets in Browserless. Browserless holds 4 browsers now (2 before),
  for the two trust domains.
- **The coordinator only.** The product has no browser profile for one
  agent: an agent with the tool can use each profile. So finance and health
  deny `browser` in openclaw.json and in policy.jsonc, and keep their own
  Playwright servers (`fin_browser`, `health_browser`); their bank and
  health sign-ins never share a browser with another agent.
- **The one browser of the coordinator.** Its Playwright server
  (`coord_browser`) went on 2026-12-30. `browser` is in `askTools`: no card
  to start or use a browser session, and a card for each call once finance or
  health answered in that session (owner 2026-12-06; before, it was in
  `alwaysAskTools` and each call asked). The
  native tool is one name for navigate, click and type, and the approval
  plugin matches the name, so a click or a typed form does not ask either,
  unlike the form tools of the Playwright servers (`*__browser_click` and the
  rest stay in `alwaysAskTools`). The live view and Take control in the
  panel are no tool call and ask nothing.
- **Page size and time zone.** The launch sets defaultViewport to null:
  Browserless passes the launch to Puppeteer, whose default is a page of
  800x600 inside the 1920x1080 window, which no real browser has. TZ on the
  Browserless container is the zone of the home address (2026-12-23).
- **Less like a bot.** The launch of the profile: `headless: false` (a
  headed Chrome on the Xvfb screen of the pod, so the user agent is plain
  Chrome with no fake to disagree with the client hints), `stealth: false`,
  `--enable-automation` off and `--disable-blink-features=AutomationControlled`
  (no navigator.webdriver), a 1920x1080 window on a 1920x1080 screen
  (browserless.yaml starts Xvfb at that size; the image starts it at
  1024x768), `--lang=en-US`, and WebGL on SwiftShader (`--use-gl=angle
  --use-angle=swiftshader --enable-unsafe-swiftshader`: the pod has no GPU,
  and Chrome no longer falls back to SwiftShader by itself, so pages saw no
  WebGL at all). Stealth is off because the stealth plugin of Browserless
  runs with its defaults, and its user agent override claims Windows
  (maskLinux) while fonts and the rest still say Linux; Browserless has no
  option to turn that part off (2026-12-06). No persistent profile: Browserless starts a
  Chrome for each connection, and with `userDataDir: /profiles/household` a
  Chrome that outlived its session held the profile, so each later launch
  exited at once ("Opening in existing browser session") and the tool timed
  out, got 429 and 500 (2026-12-06). So each session starts clean again; the
  volume browserless-profiles stays, not mounted, until a design keeps one
  Chrome on the profile (a reconnectable session, not a launch per
  connection). The pages
  leave from the home address, so a site that flags the browser flags the
  house: few calls to one site, and stop at the first block. Sites with
  top-tier bot walls (Akamai and the like) can still refuse it.
- **Admin for both adults.** The grant (`gateway.auth.identityScopes`, the
  include of the owner's Secret agent-identity-scopes) names each adult of
  the UI that is set, with operator.admin only. The values check stops the
  start on any other form. With admin, each adult can also read the other's
  sessions and the config in the UI.
- Browserless runs on homelab-wsl only. If household moves to the second
  site, its browser is out of reach until Browserless moves too.

Tests: observability/tests/test_household_native_browser.py.
