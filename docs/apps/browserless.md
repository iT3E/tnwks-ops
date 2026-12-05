# The native browser spike

A test of the browser plugin of OpenClaw for the main agent: the Browser
panel of the Control UI, its live view and **Take control** (sign-ins, 2FA,
CAPTCHAs), with the browser outside the agent pod. The Playwright server
([playwright-mcp.md](playwright-mcp.md)) stays as it is beside it.

**Spike, not live for use.** The agent's own `browser` tool is denied
(`tools.deny` of `agents/main/agent/config/openclaw.json`). Only the owner
drives this browser, from the panel. The way back is the revert of the pull
request.

Manifests: `kubernetes/apps/ai/playwright-mcp/app/browserless*.yaml`, in the
Flux Kustomization of the Playwright server, so homelab-wsl only, beside the
fetch proxy of main. Image `ghcr.io/browserless/chromium` `v2.65.0`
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

## Pieces

| Piece | Where |
| --- | --- |
| App | HelmRelease `browserless` in `ai`, port 3000 |
| Service | `browserless`, local to homelab-wsl |
| Ingress | None |
| Secret | `browserless-secret` (`TOKEN`), and the same value as `BROWSERLESS_TOKEN` in `agent-secret` of main; both set by the owner with sops |
| Agent config | `browser` in `plugins.allow` and in `tools.deny`; `browser.profiles.cluster` attaches to `ws://browserless.ai.svc.cluster.local:3000` |
| Test | `observability/tests/test_main_native_browser.py` |

## The rails

- **Its own pod, the network policy as the wall.** In: the agent pod of
  main on port 3000, and the kubelet's probes. Out: the fetch proxy of main
  on port 8080, and DNS for its name only. So a page loads HTTPS of a public
  site only, and no other pod reaches the browser.
- **Every page through the fetch proxy.** The profile's CDP URL passes
  `--proxy-server` as a base64 `launch` argument. The wall holds without it.
- **No local browser.** `attachOnly` on the plugin and the profile.
- **No page script from the agent.** `evaluateEnabled: false`.
- **SSRF policy at its default**: no private network for a navigation.
- **No session timer** (`TIMEOUT=-1`): the default 30 s would cut a Take
  control session. The Gateway's tab cleanup closes the tabs it opened.
- The values check of the agent pod wants `BROWSERLESS_TOKEN`, so a missing
  token stops the rollout instead of starting a Gateway with a bad CDP URL.

## The owner's test

| Row | Pass |
| --- | --- |
| The panel opens | Control UI, a chat with main, side panel **+**, Browser: the `cluster` profile, no error |
| Pages go through the proxy | Open a public site; the fetch proxy log has its host |
| A private address is refused | Open `http://192.168.1.1`: blocked |
| Live view | The panel streams the page, not screenshots only |
| Take control | **Take control** shows; a click and typing reach the page; **Release control** hands back |
| The agent can not drive it | Ask main to use the browser: no `browser` tool |

When the rows pass, the next step is an effort: the agent's `browser` tool
with the prompt before a form (the host approval plugin matches tool names,
and the native tool has one name for every action), the turns that may
use it, and a profile for each household domain. When Take control fails on
a remote browser, revert this and keep the Playwright server.
