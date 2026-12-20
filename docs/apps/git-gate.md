# The git gate of infra

A sandbox of the infra agent holds no GitHub credential. To clone, fetch and
push, its git talks to the git gate, a small service in `agents-infra`
(`kubernetes/apps/ai/agents/infra/git-gate/`; effort 0010 in tnwks-coe).
The image is [iT3E/tnwks-git-gate](https://github.com/iT3E/tnwks-git-gate),
whose README holds the rules and the settings in full.

## What it does

- Stock `git http-backend` behind a Python server of the standard library,
  on port 8080 (Service `git-gate`). Since v0.4.0 a clone or fetch is
  proxied straight to GitHub, streamed, with no copy on disk, so a shallow or
  partial clone costs only what GitHub sends. Only a push gets a bare mirror
  under `/data` (an emptyDir; a restart fetches again), with branches only,
  refreshed from GitHub before the push.
- A pre-receive hook checks each push, and refuses the whole push when one
  ref breaks a rule:
  1. only `refs/heads/agent/*`; force-push and delete are allowed there, no
     default branch, no other branch, no tag;
  2. no change under `.github/workflows/` in a new commit, except in a
     repository on `GATE_ALLOW_WORKFLOWS` (tnwks-ops alone; the owner merges
     those pull requests, hard tier);
  3. no denylist term in an added line, a changed path, or the author,
     committer or message of a new commit. A refusal never names the term.
     Since v0.5.0 an exact rename (the same content under a new path) adds
     no line to this check; the path check still sees both the old and the
     new path.
- When a push passes, the hook forwards it with `git push --atomic` and a
  lease on each old value, with the installation token of the App of infra.
  The mirror moves only when GitHub took the push.

## Why

The sandbox runs code the agent writes; a token there could be read and
used for anything the App may do. The gate holds the token and lets through
only pushes to `agent/*` branches of the repositories it serves. Merges
still go through a pull request and the checks of that repository.

## Settings in the cluster

| Variable | Value |
| --- | --- |
| `GATE_UPSTREAM_BASE` | `https://github.com` |
| `GATE_DATA` | `/data` (emptyDir) |
| `GATE_ALLOW` | not set: no list, GitHub decides (Which repositories, below) |
| `GATE_ALLOW_WORKFLOWS` | `/etc/git-gate/allow-workflows`: the ConfigMap `git-gate-allow-workflows` of `app/allow-workflows.txt`, which lists `iT3E/tnwks-ops` |
| `GATE_MAX_DATA` | not set: the default of the image, 1.5 GiB, under the 2Gi of `/data` |
| `GATE_DENYLIST` | `/var/run/privacy-terms/PRIVACY_TERMS`: the Secret `write-guard-terms` of the write guard, in its opaque form |
| `GATE_TOKEN_FILE` | `/var/run/github-token/GITHUB_MCP_TOKEN`: the Secret `github-mcp-app-token` of the token job |
| `GATE_PREFIX` | `agent/` |

- Both Secrets are directory mounts, so a new token or denylist reaches the
  running pod. The gate reads the token at each call to GitHub, and the
  denylist at each push.
- The gate does not start when the denylist does not read or holds no term:
  the pod is not Ready, and the Flux Kustomization `agents-infra-git-gate`
  shows it. Reloader restarts it on a new denylist, not on a new token.

## The network

- The workload pod of a sandbox has no egress; its supervisor opens each
  connection that the sandbox policy approves. The policy of infra
  (`infra/agent/config/sandbox-policy.yaml`) has one network rule: the gate,
  `git-gate.agents-infra.svc.cluster.local:8080` (the full name; the short
  `git-gate.agents-infra.svc` is refused), GET and POST under `/`, for `/usr/bin/git` and `/usr/lib/git-core/git-remote-http`.
- The CiliumNetworkPolicy of the gate lets in the supervisors of infra
  (`openshell.ai/boundary-role: supervisor`) on 8080 and the kubelet for its
  probes, and lets out `github.com:443`, `api.github.com:443` and DNS for
  those two names. From v0.4.0 the gate reads the size of a repository from
  `api.github.com` before it builds the mirror of a push; without that egress
  the size is unknown and only the disk watch bounds the mirror.

## Which repositories

As far as the GitHub MCP tools reach (design 0010 in tnwks-coe), with no list
of its own since v0.3.0:

- **Clone and fetch:** any repository on github.com. The gate asks GitHub
  with the installation token of the App of infra first, then once with no
  credential, so a public repository outside the installation clones too,
  and a private one only where the App is installed.
- **Push:** `agent/*` branches only, with the token only. GitHub refuses a
  repository the App may not push to, and the gate then refuses the push.
  A repository outside the account takes a pull request from a fork, not a
  push.
- The sandbox policy of infra lets git reach the gate on any path
  (`/**`), GET and POST only.

The first test of the gate (OQ-009 of effort 0010) ran on
`iT3E/tnwks-git-gate` alone, then a list of the repositories of the GitHub root.

In a sandbox, clone through the gate with its URL in place of github.com:

```sh
git clone http://git-gate.agents-infra.svc.cluster.local:8080/iT3E/tnwks-git-gate.git
```

## Gaps

- The gate scans with the denylist only, not with betterleaks as the write
  guard does; binary files and LFS are not scanned.
- Disk: the push mirrors share `GATE_MAX_DATA`; the least recently used go
  first. Before a mirror is built the gate reads the repository size from
  `api.github.com` and refuses a push (413) to one that does not fit; a
  thread watches `/data` during the fetch and kills git past the budget.
  A push to a repository whose branches do not fit is refused; change it
  through the GitHub MCP tools. A push body is held in memory, up to
  `GATE_MAX_BODY` (512 MiB), and git holds each fetched object whole in
  memory while it checks it.
- No authentication from sandbox to gate: the network policy and the
  sandbox policy decide who may connect.
- The image is ours (`ghcr.io/it3e/*`), so Renovate automerges its updates.
  Its source repository is on the ask list of the write guard
  ([write-guard.md](write-guard.md)).
