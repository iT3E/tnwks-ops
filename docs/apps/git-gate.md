# The git gate of infra

A sandbox of the infra agent holds no GitHub credential. To clone, fetch and
push, its git talks to the git gate, a small service in `agents-infra`
(`kubernetes/apps/ai/agents/infra/git-gate/`; effort 0010 in tnwks-coe).
The image is [iT3E/tnwks-git-gate](https://github.com/iT3E/tnwks-git-gate),
whose README holds the rules and the settings in full.

## What it does

- Stock `git http-backend` behind a Python server of the standard library,
  on port 8080 (Service `git-gate`). It keeps a bare mirror of each
  repository of its allow list under `/data` (an emptyDir; a restart fetches
  again), and refreshes it from GitHub before each ref advertisement.
- A pre-receive hook checks each push, and refuses the whole push when one
  ref breaks a rule:
  1. only `refs/heads/agent/*`; force-push and delete are allowed there, no
     default branch, no other branch, no tag;
  2. no change under `.github/workflows/` in a new commit;
  3. no denylist term in an added line, a changed path, or the author,
     committer or message of a new commit. A refusal never names the term.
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
| `GATE_ALLOW` | `/etc/git-gate/allow-repositories.txt` (ConfigMap from `app/allow-repositories.txt`) |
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
  `git-gate.agents-infra.svc.cluster.local:8080`, GET and POST under
  `/iT3E/`, for `/usr/bin/git` and `/usr/lib/git-core/git-remote-http`.
- The CiliumNetworkPolicy of the gate lets in the supervisors of infra
  (`openshell.ai/boundary-role: supervisor`) on 8080 and the kubelet for its
  probes, and lets out `github.com:443` and DNS for that one name.

## The allow list

`app/allow-repositories.txt`, one `owner/name` a line. It holds every
repository that the GitHub root names in plain text
(`infrastructure/terraform/environments/prod/github`), public and private;
a new entry there gets its line here too. The private repositories whose
names come from SOPS are not on it, since the file is public. The first test
of the gate (OQ-009 of effort 0010) ran on `iT3E/tnwks-git-gate` alone.

To add a repository: add its line in a pull request (an ask-first change:
the owner approves it), and check that the App of infra is installed on it.
A new list rolls the gate, since the ConfigMap is named by its hash.

In a sandbox, clone through the gate with its URL in place of github.com:

```sh
git clone http://git-gate.agents-infra.svc.cluster.local:8080/iT3E/tnwks-git-gate.git
```

## Gaps

- The gate scans with the denylist only, not with betterleaks as the write
  guard does; binary files and LFS are not scanned.
- A repository the App of infra is not installed on: GitHub refuses the
  fetch of a private one and the push to any, so the gate refuses it too.
- The private repositories whose names come from SOPS are not served: their
  names would have to come from a Secret, not from this public list.
- No authentication from sandbox to gate: the network policy and the
  sandbox policy decide who may connect.
- The image is ours (`ghcr.io/it3e/*`), so Renovate automerges its updates.
  Its source repository is on the ask list of the write guard
  ([write-guard.md](write-guard.md)).
