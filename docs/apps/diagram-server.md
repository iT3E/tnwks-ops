# The diagram server

The diagram server of the infra agent renders one Excalidraw scene (the text
of a `.excalidraw` file) to SVG and PNG with the exporter of the coe-diagram
kit of tnwks-coe: Excalidraw's own `exportToSvg` in headless Chromium. The
agent's sandbox has Python and no Node, so `draw.py build` writes the scene
there and this server draws it. Source and contract:
[iT3E/tnwks-diagram-mcp](https://github.com/iT3E/tnwks-diagram-mcp).

## What runs

| Item | Value |
| --- | --- |
| Folder | `kubernetes/apps/ai/agents/infra/diagram-server` (Flux Kustomization `agents-infra-diagram-server`) |
| Pod | one Deployment `diagram-server` in `agents-infra`, image `ghcr.io/it3e/tnwks-diagram-mcp` by digest |
| Port | 8080: MCP on `/mcp` (stateless Streamable HTTP), `/healthz` for the probes |
| Tools | `render` (scene, kit_stamp, scale, crop, want) and `kit`, both read only |
| Route | `infra-diagram` of the MCP gateway ([mcp-gateway.md](mcp-gateway.md)): the key of `infra`, and of `infra-probe` for a list only; 180 s |
| Memory | request 768Mi, limit 1Gi; the peak was 639 MiB over three renders, one render at a time |
| Writes | only `/tmp` (an emptyDir of 512Mi) and `/dev/shm` (a memory emptyDir of 256Mi, inside the memory limit) |

## Walls

- The pod meets the `restricted` Pod Security level: user 1000, a read-only
  root file system, no capability, no service account token, no Secret and
  no config.
- In: the MCP gateway on 8080, and the kubelet for the probes. Not the agent
  pod and not a sandbox. Out: nothing, DNS included
  (`agents.home.arpa/dns: none`). The scene comes in the request, and the
  fonts and the bundle are in the image.
- The gateway lets the agent call `render` and `kit` only, and drops the
  key of the client before the server. The agent calls both with no card of
  the approver: they read nothing of a caller and change nothing.
- The gateway probe of infra lists the tools of the route, and checks that a
  pod that is not the gateway can not reach the server.
- `observability/tests/test_infra_diagram_server.py` holds these walls.

## Updates

Renovate bumps the image by digest, and our own images automerge
(`.github/renovate/autoMerge.json5`), so iT3E/tnwks-diagram-mcp is a
repository where a merge of infra asks the owner
(`kubernetes/apps/ai/agents/infra/write-guard/app/ask-repositories.txt`).
A new kit of tnwks-coe needs a new release of the image: `render` refuses a
scene whose `kit_stamp` is not the stamp of the server's kit (`kit` tells it).
