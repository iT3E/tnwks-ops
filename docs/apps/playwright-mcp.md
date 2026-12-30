# The browser tool

The Playwright MCP server of the vendor of the browser engine: an MCP
server over Streamable HTTP that drives a headless Chromium. It is the
browser of the finance and health agents of the household, through the route
`household-browser` of the central MCP gateway
([mcp-gateway.md](mcp-gateway.md)). The coordinator and infra have the native
browser of OpenClaw instead ([browserless.md](browserless.md)).

**Why it stays beside the native browser.** OpenClaw can not tie a browser
profile to one agent, so an agent with the native tool can use each profile
of its Gateway. This server gives each session a browser of its own, which
keeps the sign-ins of finance and health apart. It can go when OpenClaw binds
a profile to an agent by config
([openclaw#195274](https://github.com/openclaw/openclaw/issues/195274)).

It was built for the main agent (effort 0003, section 4.2.6), which was
removed on 2026-12-09. Its pages still go through the fetch proxy of the main
trust domain, so that proxy stays.

Manifests: `kubernetes/apps/ai/playwright-mcp/`, image
`mcr.microsoft.com/playwright/mcp` `v0.0.85`, pinned by digest, in
`app/helmrelease.yaml`. It runs at
homelab-wsl only, with one replica, beside the central MCP gateway and the
fetch proxy of the main agent. It does not move between the sites
([multi-site.md](../wsl/multi-site.md#apps)): at homelab-wsl-02 it would
need a global Service of the fetch proxy, so the egress of the main trust
domain would be reachable from the other cluster.
Upstream: [GitHub](https://github.com/microsoft/playwright-mcp)
(Apache-2.0).

## Pieces

| Piece | Where |
| --- | --- |
| App | Deployment `playwright-mcp`, port 8000 (`/mcp`, and the legacy `/sse`) |
| Service | `playwright-mcp`, local to homelab-wsl (not a global Service of the mesh) |
| Ingress | None: an agent reaches it through the gateway only |
| Gateway route | `household-browser`, the keys of finance and health, and the probe key for a list only (`kubernetes/apps/ai/mcp-gateway/app/config/config.yaml`) |
| Tool dump | `kubernetes/apps/ai/mcp-gateway/tools/browser.json`, the tools of the release of the pinned image (its npm package and README); the daily probe checks the 21 names against the image |
| Network policy | CiliumNetworkPolicy `playwright-mcp` (`app/networkpolicy.yaml`) |
| Data | None: `--isolated` gives each session a fresh browser profile in memory, and `/tmp` and the home directory are `emptyDir` |

## Network policy

- **In:** port 8000 from the central MCP gateway, and from the host (the
  kubelet's TCP probes). No other pod, and no ingress.
- **Out:** the fetch proxy of the main agent on port 8080, and DNS for the
  name of the fetch proxy only. No other pod, no service of the cluster,
  no address of the house and no web site directly.
- **The fetch proxy** lets the browser in beside the agent pod of main
  (`agents/main/fetch-proxy/app/networkpolicy.yaml`). It takes a CONNECT to
  port 443 of a public address only, so the browser loads HTTPS pages of
  public sites only, and the log of the proxy has the host of each page.

The flags of origins of the server are not a security boundary (its own
docs say so), so the network policy is the wall.

The app, the gateway and the fetch proxy run at homelab-wsl only. Both
WSL clusters are one Cilium Cluster Mesh, so each peer names this cluster
(`${CLUSTER_NAME}`), as in
[agent-platform.md](agent-platform.md#network-policy-and-the-cluster-mesh).

## The flags

Each flag is in the README of the pinned release.

| Flag | Why |
| --- | --- |
| `--isolated` | A browser context of its own, in memory, for each MCP session: two sessions do not see the cookies or the pages of each other |
| `--headless` | No display |
| `--no-webmcp` | A page can not add a tool |
| `--block-service-workers` | A page leaves no worker behind |
| `--redact-url-params=...` | The values of the common names of a token, a code, a key or a password in a URL show as `<redacted>` in a tool answer |
| `--proxy-server=http://fetch-proxy.agents-main.svc.cluster.local:8080` | Each page through the fetch proxy |
| `--allowed-hosts=playwright-mcp.ai.svc.cluster.local` | The server answers one Host only, the name of its Service with no port (a `403` for any other Host). The server matches the whole Host exactly, and the gateway, the one caller, sends the host name of the target without its port |

No `--caps`, so no capability adds a tool. No storage state, no secrets
file, no profile folder and no saved session: the browser holds no
credential (R2).

## The route

`household-browser` on the central MCP gateway takes the keys of finance and
health, and the probe key of the household for a list only. It sends the
server no credential. Its rule
names, by exact name, the core tools of the dump of the pinned release, with
five left out:

- `browser_run_code_unsafe` and `browser_evaluate` run code in the server
  or the page.
- `browser_file_upload` and `browser_drop` send a file of the server pod to
  a page.
- `browser_install` installs a browser; this release has no such tool, and
  the rule does not name it.

So 21 of the 25 tools of the release pass. A tool of a later release, or of
a capability flag, is refused until a pull request names it.

**Stateful.** The other routes are stateless: the gateway opens a new
server session for each call. The browser keeps a page for each session,
so this route is `statefulMode: stateful`: the gateway gives the client a
session ID that holds the ID of the server session, and each call of that
session reaches the same server session. The session key of the gateway is
off (`config.session.key: disabled`), so its session ID is that ID in
base64, with no secret in it; only those keys reach the route, and
the server makes a random ID for each session.

## The prompt before a form

The host approval plugin of the household asks an adult before each browser
tool that can send a form: `browser_click`, `browser_drag`,
`browser_fill_form`, `browser_handle_dialog`, `browser_press_key`,
`browser_select_option` and `browser_type` (`alwaysAskTools` in
`agents/household/agent/config/openclaw.json`, as `*__<tool>`). The tools that
read a page or move in it do not ask. A page can still send data on a load or
a hover, as any public page can; the egress goes to public sites through the
fetch proxy only.

## Updates

Renovate updates the tag and the digest. The test
`test_the_dump_is_of_the_pinned_image` then fails until the pull request
also has a new dump of the new image (`mcp_tools.py dump`) and, for a new
tool, a choice in the rule; a tool of a new release is refused at the
gateway until then.

## Monitoring

The AI board shows it as the row "Browser tool server" of the shared parts
(`AI_PARTS` in `observability/inventory.py`): Healthy at homelab-wsl when
its replica is ready, and Not applicable at homelab-wsl-02, which does not
run it by design. The alert `AgentPlatformWorkloadNotReady` does not name
it. The alerts of kube-prometheus-stack for a Deployment cover it, for
example `KubeDeploymentReplicasMismatch` after 15 minutes.

## What is left

- **No signed-in site.** A signed-in session is a credential in this pod
  (R2); each site would get an account of its own, a Secret and a route of
  its own, on the owner's word.
- **One replica.** A restart closes each open page.
- **The Chromium sandbox.** The entrypoint of the image turns the sandbox of
  Chromium off. Code that leaves a renderer reaches a pod that holds no
  credential, behind its network policy, and that risk stays for the owner.
