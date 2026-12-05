# The native browser spike

A test of the browser plugin of OpenClaw for the infra agent: the Browser
panel of the Control UI, its live view and **Take control** (sign-ins, 2FA,
CAPTCHAs), with the browser outside the agent pod. The Playwright server
([playwright-mcp.md](playwright-mcp.md)) stays as it is beside it.

**Spike, not live for use.** The agent's own `browser` tool is denied
(`tools.deny` of `agents/infra/agent/config/openclaw.json`). Only the owner
drives this browser, from the panel. The way back is the revert of the pull
request.

The first version of the spike was on the main agent, which runs no pod
(`replicas: 0` since effort 0007), so it moved to infra, the agent whose
Control UI the owner uses. Household follows once the rows below pass: a
profile of its own, its fetch proxy, and the grant for both adults.

Manifests: `kubernetes/apps/ai/playwright-mcp/app/browserless*.yaml`, in the
Flux Kustomization of the Playwright server, so homelab-wsl only, the cluster
of the infra agent. Image `ghcr.io/browserless/chromium` `v2.65.0`
(Renovate pins the digest). Upstream:
[GitHub](https://github.com/browserless/browserless), SSPL-1.0 or a
commercial licence; this non-commercial self-hosted use is under the SSPL.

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

The device grant of the UI (`deviceAutoApprove`) stays at read, write,
approvals and questions. Admin comes from `gateway.auth.identityScopes`:
the scopes of a signed-in identity, given to each connection of that
identity only, never saved as a grant of the device, and each use written to
the security audit log. Its key is the email of the owner, and the product
substitutes an env value in a value only, not in a key, so the map is a file
of its own: `openclaw.json` includes `./identity-scopes.json`, which comes
from the Secret `agent-identity-scopes` (set by the owner with sops) in the
projected config volume.

Admin is wider than the panel: config, sessions of others, the update and
restart methods of the Gateway. The Ingress and its sign-in hold it to the
one user of the UI, as before; the grant only lifts that user's own
connection.

## Pieces

| Piece | Where |
| --- | --- |
| App | HelmRelease `browserless` in `ai`, port 3000 |
| Service | `browserless`, local to homelab-wsl |
| Ingress | None |
| Secret | `browserless-secret` (`TOKEN`), and the same value as `BROWSERLESS_TOKEN` in `agent-secret` of infra; both set by the owner with sops |
| Admin grant | Secret `agent-identity-scopes` in `agents-infra`, key `identity-scopes.json`: `{"<email of the UI user>": ["operator.admin"]}` |
| Agent config | `browser` in `plugins.allow` and in `tools.deny`; `browser.profiles.cluster` attaches to `ws://browserless.ai.svc.cluster.local:3000`; `gateway.auth.identityScopes` includes the grant |
| Test | `observability/tests/test_infra_native_browser.py` |

## The rails

- **Its own pod, the network policy as the wall.** In: the agent pod of
  infra on port 3000, and the kubelet's probes. Out: the fetch proxy of
  infra on port 8080, and DNS for its name only. So a page loads HTTPS of a
  public site only, and no other pod reaches the browser.
- **Every page through the fetch proxy.** The profile's CDP URL passes
  `--proxy-server` as a base64 `launch` argument. The wall holds without it.
- **No local browser.** `attachOnly` on the plugin and the profile.
- **No page script from the agent.** `evaluateEnabled: false`.
- **SSRF policy**: no private network for a navigation. One exact host is
  allowed, `browserless.ai.svc.cluster.local`, since the product checks the
  remote CDP host with the same policy and the Service has a private address;
  without it the panel says "Remote CDP for profile cluster is not
  reachable".
- **No session timer** (`TIMEOUT=0`): the default 30 s would cut a Take
  control session. The Gateway's tab cleanup closes the tabs it opened. Not
  `-1`: the limiter of v2.65 keeps the start value as it is, and `-1` timed out
  each connection at once with a 408 (the panel showed a websocket handshake
  timeout).
- **No debug log**: its launch line prints the env of the browser, the token
  with it, so `DEBUG` drops the debug and trace levels.
- **A 4Gi memory limit.** At 2Gi, two sessions filled the pod. Chromium was
  not OOM-killed: it sat at the limit, and the kernel re-read its evicted
  files from the shared `sdd` vhdx at about 2.5 GB/s for 15 minutes. Every
  node of `homelab-wsl` showed `NodeSystemSaturation`, and
  `ContainerHighDiskReadThrash` named the pod. With no session timer, a tab
  that the cleanup misses keeps its memory until the pod restarts. If
  `ContainerMemoryNearLimit` fires for browserless, find the open sessions
  before you raise the limit again.
- **The values check** of the agent pod wants `BROWSERLESS_TOKEN`, and an
  `identity-scopes.json` with one key, the user of the UI
  (`OPENCLAW_UI_ALLOW_USER`, any case), and `["operator.admin"]` only. Else
  the rollout stops before the Gateway starts; the log names no email.
- **Startup steps read the grant.** The repair step copies it beside its
  copy of the config, and the official plugins step reads a copy with the
  include filled in, in a directory of its own that goes away at the end.

## The owner's test

| Row | Pass |
| --- | --- |
| The panel opens | Infra Control UI, a chat, side panel **+**, Browser: the `cluster` profile, no admin error |
| Pages go through the proxy | Open a public site; the fetch proxy log of infra has its host |
| A private address is refused | Open `http://192.168.1.1`: blocked |
| Live view | The panel streams the page, not screenshots only |
| Take control | **Take control** shows; a click and typing reach the page; **Release control** hands back |
| The agent can not drive it | Ask the agent to use the browser: no `browser` tool |
| Admin is audited | The security audit log has the identity scope grant of the connection |

When the rows pass, the next steps: household, with a profile and the grant
for both adults; then an effort for the agent's `browser` tool, with the
prompt before a form (the host approval plugin matches tool names, and the
native tool has one name for every action) and the turns that may use it.
When Take control fails on a remote browser, revert this and keep the
Playwright server.
