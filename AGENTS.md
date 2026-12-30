## Repository purpose

Home-infrastructure monorepo. Two peer Talos/Kubernetes clusters share one
Flux-driven source of truth, with Ansible/Terraform for the bits below
Kubernetes. There are no application source trees here — every directory
holds infrastructure config, manifests, or playbooks.

| Cluster         | Where                               | CNI                                         | Storage default                                                | LB                                           | Notes                                                                   |
| --------------- | ----------------------------------- | ------------------------------------------- | -------------------------------------------------------------- | -------------------------------------------- | ----------------------------------------------------------------------- |
| `homelab-wsl`   | Talos-in-Docker on the WSL2 desktop | **Cilium** (since 2026-11-06, moved in place from Flannel; pods `10.46/16`, cluster ID 1) | `local-path`                                                   | Cilium LB IPAM + L2 on the docker bridge (`10.5.0.0/24`) | USB passthrough via `usbipd-win` for Frigate/Coral + Z-Stick            |
| `homelab-wsl-02` | Talos-in-Docker on the second WSL2 host (WSL-02) | **Cilium** (kube-proxy replacement, L2) | `local-path` (ext4 vhdx on C:) | Cilium LB IPAM + L2 on the docker bridge (`10.6.0.0/24`); pods `10.44/16`, cluster ID 2 | Being brought up: platform only so far (`talos/wsl-02/README.md`) |
| `homelab-ms-01` | 3× MS-01 bare-metal Talos           | **Cilium** (kube-proxy replacement, L2/BGP) | `ceph-block` (Rook), `nfs-bulk` (democratic-csi → TerraMaster) | Cilium L2/BGP on VLAN 910 (`10.10.91.50–60`) | Public ingress via cloudflared; runs Rook Ceph, Loki/Thanos/Vector, NFD |

Both WSL clusters run Cilium. Its default `clean-cilium-state` requests
`CAP_SYS_MODULE`, which the WSL2 kernel rejects in nested containers
([cilium#13768](https://github.com/cilium/cilium/issues/13768)), but Cilium
doesn't need it: the shared HelmRelease uses Talos' own Cilium values.
`homelab-wsl` ran Flannel until 2026-11-06 and moved in place (it keeps
cluster-pool IPAM on `10.46.0.0/16`; MetalLB went the same day, so both WSL
clusters get LoadBalancer IPs from Cilium LB IPAM + L2 announcements).
NetworkPolicies in shared apps are enforced on every cluster.

## Common commands

Workstation prereqs are installed by `task init` (Homebrew formulas listed in
`Taskfile.yml`). The repo uses `direnv` (`.envrc`) to set
`KUBECONFIG=${ROOT_DIR}/kubeconfig` and `SOPS_AGE_KEY_FILE=~/.config/sops/age/keys.txt`.
Per-cluster operations override `KUBECONFIG` to `~/.kube/config-homelab-{wsl,ms-01}`.

```bash
# Bootstrap a cluster end-to-end (Talos → CNI → SOPS → Flux).
# GITHUB_TOKEN must be exported (repo scope on the PAT).
export GITHUB_TOKEN=$(op read 'op://Private/GitHub Flux Token/credential')
task bootstrap:wsl     # talosctl cluster create docker + Cilium
task bootstrap:ms-01   # talosctl apply-config to MS-01 nodes + Cilium

# Force Flux reconcile on a cluster
task cluster:reconcile:wsl
task cluster:reconcile:ms-01

# Snapshot of cluster health (nodes, kustomizations, HRs, certs, ingresses, pods)
task cluster:resources

# Restart all failed HelmReleases (suspend+resume)
task cluster:hr-restart

# WSL Talos lifecycle (Docker-mode only)
task talos:status:wsl
task talos:reset:wsl       # destroy + recreate
task talos:destroy:wsl

# Terraform — the local task targets Cloudflare *only*, break-glass: CI plans
# every root a PR touches (ci.yaml) and applies it on merge (deploy.yaml),
# both through .github/workflows/terraform.yaml. AWS runs in Terraform Cloud
# (workspace tnwks-ops-aws-prod).
task terraform:plan
task terraform:apply

# Pre-commit (betterleaks secret scan on staged changes; see .pre-commit-config.yaml)
task precommit:init   # once per clone
task precommit:run
```

Ansible runs from one pinned controller (`infrastructure/ansible/pyproject.toml`
+ `uv.lock`, set up by `task ansible:init`) against one inventory
(`infrastructure/ansible/inventory/hosts.yml`); `docs/operations/ansible.md` has the
layout. To run a single playbook directly (e.g. when re-running just the
SOPS-key step), go through the same controller:

```bash
task ansible:init   # once per clone: uv environment + collections
cd infrastructure/ansible
ANSIBLE_CONFIG=$PWD/ansible.cfg uv run --locked ansible-playbook playbooks/03-sops-keys.yml -e talos_target=wsl
```

## Change workflow

All changes go through a PR and are squash-merged to `main` — no direct
pushes. Every PR adds a Changie fragment (`changie new`, committed under
`.changes/unreleased/`) unless it is labeled `skip-changelog`; the
`changelog` check enforces it. Merging a PR with fragments cuts a release:
`.github/workflows/release.yaml` batches them into `CHANGELOG.md`, bumps
the version from the fragment kinds (Fixed/Security → patch, Added/Changed/
Deprecated/Removed → minor, Breaking → major), tags, and publishes a GitHub
Release. There is no central "deploy" step; validation happens in whatever
system actually owns the change:

> **`main` is the single source of truth for cluster state, and Flux is the
> only thing that mutates the cluster.** This is a fix-forward repo: get as
> confident as you can *before* the PR using **non-mutating** checks, then
> merge and let Flux reconcile. If it breaks, fix forward in a follow-up
> commit — never reach into the cluster to patch around it.
>
> Pre-merge confidence is built **without touching live state**:
> `kustomize build` (or `flux build`), `kubectl apply --dry-run=server`,
> `sops -d` to confirm a secret decrypts, and registry/CRD/version checks.
>
> **Do NOT** `kubectl apply`/`create`/`patch`/`delete`, `helm install`, or
> otherwise hand-apply a feature branch onto the cluster to "test" it — that
> creates drift `main` can't describe and resources Flux will later prune or
> fight. The same rule covers live workarounds: don't `kubectl patch` a
> resource, hand-create a database, or annotate a Secret to make something
> work. If a step genuinely cannot be expressed in git (e.g. CNPG
> `postInitApplicationSQL` only runs at first boot), find the declarative
> equivalent that reconciles on a running cluster (e.g. the CNPG `Database`
> CRD) rather than running the imperative command by hand.

- **Kubernetes (`kubernetes/**`)** — Flux reconciles on the next interval
  (30m) after the squash-merge lands. To validate immediately, force a
  sync and inspect the affected resources:

  ```bash
  task cluster:reconcile:<cluster>
  flux get kustomizations -A | grep <name>
  flux get hr -A | grep <name>
  task cluster:resources
  ```

  Per-resource errors surface in `kubectl describe` / `kubectl logs` on
  the affected pods. Manifests reach both clusters from the same `main`,
  so check `homelab-wsl` and `homelab-ms-01` if the change touches a
  shared app.

- **Terraform AWS (`infrastructure/terraform/environments/prod/aws/**`,
  `infrastructure/terraform/modules/aws/**`)** —
  the PR's `terraform / Plan AWS` job (`ci.yaml` → `terraform.yaml`) runs
  a speculative plan in Terraform Cloud (workspace `tnwks-ops-aws-prod`);
  the plan summary is posted as a PR comment with a run link, and Build
  Success needs it. Squash-merging triggers `deploy.yaml`, whose
  `Apply AWS` job creates and confirms a real run in the same workspace
  with no manual approval:
  the `prod` GitHub environment only allows deployments from protected
  branches, so merging to `main` is the gate. Validate via the run link or
  the TFC UI. Plans run automatically only for the owner's and Renovate's
  same-repo PRs. The infra agent's own PRs plan nothing and don't wait;
  the Merge gate of the reviewer App gates their merge. Anything else waits
  in the `external-contributions` environment, and no root plans after the
  approval.

- **Terraform MikroTik, UniFi, healthchecks.io, Cloudflare, GitHub
  (`infrastructure/terraform/environments/prod/{mikrotik,unifi,healthchecks,cloudflare,github}/**`
  and their `modules/`)** — plan on the PR (gating Build Success) and apply
  on merge on the root's self-hosted runner, through the same
  `terraform.yaml` matrix (state in TFC with local execution). Each root's
  runner, lock and endpoint overrides are its entry in
  `.github/ci/domains.toml`. See `docs/network/ci.md`. The local
  `task <svc>:apply` / `task terraform:apply` targets are break-glass only.
  GitHub runs only once the repository variable `TERRAFORM_GITHUB_ENABLED`
  is `true` (`docs/operations/github.md`).

- **Ansible (`infrastructure/ansible/**`)** — the host playbooks
  (`windows-host.yml`, `wsl-distro.yml`) are GitOps like Kubernetes:
  `.github/workflows/ansible-hosts.yaml` posts a `--check --diff` summary
  on the PR and applies on merge, from each site's self-hosted
  `tnwks-ansible-<cluster>` runner; a nightly scheduled check reports
  drift to Prometheus. The summary carries only recap counts and task
  names (the repo is public); the diffs are in the run's age-encrypted
  log artifact. Validate with that PR comment, or `task wsl-host:check`.
  The bootstrap playbooks (`01-05`, `mikrotik-bootstrap.yml`,
  `wsl-qmd.yml`) still run on demand from a workstation
  (`task bootstrap:<cluster>` and the like); `docs/operations/ansible.md`.

- **Talos (`talos/**`)** — machineconfig edits are inert until applied
  with `talosctl apply-config` (or the bootstrap playbook for a fresh
  cluster). Merging the YAML doesn't reach the node.

### Pull requests that wait for the owner

A GitHub App with Contents write can merge any pull request whose
required checks are green, and the checks can not tell a lead session from
the owner (both use his login). So a pull request of a session that waits
for a gate of the owner (his review, his label, his approval of a plan or
of a host check) stays a **draft** until he gives it: open it with
`gh pr create --draft`, and mark it ready only after his yes. The code host
refuses the merge of a draft. "Owner label" puts each pull request of
another author, or with a push or a commit of another App, in the tier of
`owner/approved`, and fails such a pull request to a base other than
`main` or with a skip instruction of GitHub Actions in its text
([`docs/operations/ci.md`](docs/operations/ci.md#agent-pull-requests)).

## Architecture

### Flux entry point per cluster

Flux is bootstrapped per cluster with `flux bootstrap github --path=kubernetes/clusters/<cluster>`.
Each cluster directory has the same shape:

```
kubernetes/clusters/<cluster>/
├── flux-system/              # Created by `flux bootstrap`; do not hand-edit
├── kustomization.yaml        # Aggregator (excludes flux-system/)
├── cluster-settings.yaml     # ConfigMap with per-cluster vars
├── cluster-secrets.sops.yaml # SOPS-encrypted Secret with per-cluster vars
├── meta.yaml                 # Flux Kustomization → kubernetes/flux/meta
├── apps.yaml                 # Flux Kustomization → ./apps with substituteFrom
└── apps/                     # Kustomize overlay listing which shared apps to deploy
```

`apps.yaml` ships a global `postBuild.substituteFrom` that pulls
`cluster-settings` (ConfigMap) and `cluster-secrets` (Secret) into envsubst
for every dependent Kustomization — so manifests reference values like
`${STORAGE_CLASS_DEFAULT}`, `${BULK_PVC_SIZE}`, `${SECRET_DOMAIN}`,
`${INGRESS_INTERNAL_ADDR}` instead of hardcoding cluster-specific values.

To opt a Kustomization _out_ of substitution (e.g. when its ConfigMap data
contains JS template-literal `${...}` that envsubst would mangle), label
the Flux Kustomization `substitution.flux.home.arpa/disabled: "true"` — see
`kubernetes/apps/auth/onboard/ks.yaml` for the canonical example.

### Shared apps + per-cluster overlays

`kubernetes/apps/<namespace>/<app>/` is the canonical place for app manifests.
Each cluster's `kubernetes/clusters/<cluster>/apps/kustomization.yaml`
selects which of those to deploy. There are two ways the per-cluster split
shows up:

1. **Whole-namespace exclusion** — e.g. WSL omits `apps/storage` and
   `apps/networking/cloudflared`-driven public bits entirely.
2. **Per-namespace overlay** — when only a few apps in a namespace differ,
   the cluster's `apps/<namespace>/kustomization.yaml` re-lists the shared
   `ks.yaml` files it wants. See `kubernetes/clusters/wsl/apps/networking/`
   and `…/home-automation/`, `…/production/`.

MS-01-only adds (rook-ceph, loki/thanos/vector, NFD, cnpg backup) are
referenced explicitly from `kubernetes/clusters/ms-01/apps/kustomization.yaml`.

### App layout pattern

```
kubernetes/apps/<namespace>/<app>/
├── ks.yaml          # Flux Kustomization (or several, with dependsOn)
└── app/             # Kustomize overlay
    ├── kustomization.yaml
    ├── helmrelease.yaml      # Most apps use bjw-s/app-template
    ├── *.sops.yaml           # SOPS-encrypted Secrets (matched by .sops.yaml)
    └── …
```

`ks.yaml` files routinely declare `dependsOn` to gate reconciliation
(e.g. `oauth2-proxy` depends on `ingress-nginx-internal`; `cnpg-cluster`
depends on `cnpg-app`; `cnpg-cluster-prometheusrules` depends on
`kube-prometheus-stack`). When adding a new Flux Kustomization, set its
`dependsOn` for any CRD it relies on.

### Home Assistant config

Home Assistant's own YAML lives in
`kubernetes/apps/home-automation/home-assistant/app/config/`, delivered as
ConfigMaps with Flux substitution off (per-cluster values come in as env vars
and are read with `!env_var`). The house content there (packages, dashboards but
Monitoring, our own cards and integrations, each `lovelace/*/house.yaml`) is only
the source of a one-time copy to the PVC: the household agent changes the live
files, and an edit in git has no effect. Integrations, registries and the HTTP server
settings are UI-only and live on the PVC — `docs/apps/home-assistant.md` has the
ownership split and the one-time setup. `.github/workflows/home-assistant.yaml`
runs `check_config` against the pinned image on every PR that touches the app.
A PR that only edits existing files under that `config/` dir needs no Changie
fragment; the `changelog` check skips it.

### Bootstrap chain (Ansible)

`task bootstrap:<cluster>` runs four idempotent playbooks against
`localhost`:

1. `01-talos-bootstrap.yml` — `talosctl cluster create docker` (WSL) or
   `talosctl apply-config` + `bootstrap` (MS-01). Writes
   `~/.kube/config-homelab-<cluster>`. On WSL, also augments worker-2 with
   USB device passthrough and a `/mnt/e/k8s-storage` bind mount via a
   Docker container recreate that preserves the original named volumes.
2. `02-cni-bootstrap.yml` — installs Cilium (from each cluster's `CNI` setting).
3. `03-sops-keys.yml`: creates the decryption Secrets of Flux in
   `flux-system` from the key files of the cluster, which come from the
   off-site kit: `sops-age-class` and `sops-age-apps`, each checked against
   `KEYS` in `kubernetes/apps/flux-system/lockdown/lockdown.py`. It never
   makes a key. MS-01 needs its Flux keys named in `KEYS` before its
   bootstrap; until then the play refuses it.
4. `04-flux-install.yml` — `flux bootstrap github` against the cluster's
   path. Requires `GITHUB_TOKEN`.

After step 4, **all changes are GitOps** — push to `main` and Flux reconciles.

### SOPS layout

`.sops.yaml` defines per-path rules with multiple recipients: legacy age
keys, an AWS KMS MRK in account `654654220436` (assumed via
`role/iam-role-sops`), and the Flux age keys of each cluster,
whose Secrets `03-sops-keys.yml` creates. When adding a new SOPS file, name it `*.sops.yaml`
under one of the matched path prefixes (`kubernetes/`, `ansible/`,
`terraform/`, `infrastructure/terraform/`, `packer/`) so the rules apply.
For Kubernetes paths only, `data` and `stringData` are encrypted (key
names stay in plaintext).

The KMS recipient needs AWS credentials that can assume `iam-role-sops`. On
the workstation those come from IAM Roles Anywhere, for the sops process only:
`bin/sops` (on PATH via `.envrc`) runs sops with `AWS_PROFILE=tnwks-sops` and
nothing else in the repo inherits that profile. Set up with `task aws:ra-cert`
and `task aws:ra-profile`; see
`infrastructure/terraform/environments/prod/aws/rolesanywhere/README.md`.

### Terraform

- `infrastructure/terraform/environments/prod/aws/` — thin root module that
  calls `modules/aws`. Cognito user pools (auth for ingresses), SES and the
  supporting IAM, driven by **Terraform Cloud** workspace
  `tnwks-ops-aws-prod` via `.github/workflows/terraform.yaml` (planned from
  `ci.yaml`, applied from `deploy.yaml`).
  PRs from anyone but the owner, Renovate and the infra agent wait for
  approval in the `external-contributions` environment and never plan; the
  agent's own PRs never plan either. Provider assumes
  `arn:aws:iam::654654262098:role/tnwks-org-init-role`; ACM for Cognito
  custom domains uses an aliased `us_east_1` provider (Cognito custom
  domains require us-east-1 ACM regardless of pool region).
- `infrastructure/terraform/environments/prod/cloudflare/` — DNS + zone/account-level
  config, planned and applied by `terraform.yaml` on the
  self-hosted runner (`task terraform:{plan,apply}` is break-glass).
- `infrastructure/terraform/environments/prod/github/` — the iT3E account's
  repositories, `tnwks-ops`' ruleset, environments and Actions settings,
  imported as they were. Private repositories whose names aren't public
  sit under neutral keys (`private1`, ...) with the names in
  `repositories.sops.yaml`. Workspace `tnwks-github-prod`, same runner and flow
  as Cloudflare (`task github:{plan,apply}` is break-glass). It manages the
  ruleset and `prod` environment that gate its own apply; see
  `docs/operations/github.md`.
- `infrastructure/terraform/environments/bootstrap/{aws-init,aws-identity}/` — org
  bootstrap and Identity Center. CLI/VCS driven, not wired into CI.
- `infrastructure/terraform/modules/` — shared child modules, namespaced by
  provider (`aws/`, `aws/oidc/`, `aws/identity/`, `tfc/`, `cloudflare/`, `github/`). One file per
  piece of infrastructure. See its README for conventions.

### Talos

`01-talos-bootstrap.yml` gives `talosctl cluster create docker` the patches
that `talos_clusters` lists, in the multi-document form. `homelab-wsl`'s live
node keeps its v1alpha1 files (`talos/wsl/cluster-config.yaml` and
`talos/wsl/patches/`) for `talosctl patch mc` until its conversion
(`talos/README.md`). `talos/ms-01/{controlplane,worker}.yaml`
plus `talos/ms-01/patches/` are applied with `talosctl apply-config`.

## Conventions

- YAML files start with `---`, two-space indent, prettier-formatted (see
  `.editorconfig`). Pre-commit runs betterleaks (secret scanning); the same
  scan runs in CI on every PR (`.github/workflows/secret-scan.yaml`). Never put
  a credential in a doc, even "for reference" — write `(redacted)` and point
  at the SOPS file.
- Manifests should reference cluster-settings vars (`${STORAGE_CLASS_DEFAULT}`,
  `${BULK_PVC_SIZE}`, etc.) instead of hardcoding cluster-specific values,
  so they remain portable between WSL and MS-01.
- Most app `HelmRelease`s use the `bjw-s` `app-template` chart from the
  HelmRepository in `kubernetes/flux/meta/helm/bjw-s.yaml`.
- The generic CI (secret scan, privacy, labels, actionlint, changelog,
  release) is thin callers
  of the reusable workflows in
  [iT3E/github-workflows](https://github.com/iT3E/github-workflows), pinned
  `@<sha> # vX.Y.Z` and moved by Renovate. Change the logic there, not
  here. A reusable workflow's check reports as `<caller job> / <job>`
  (e.g. `privacy / privacy`), and that is the name the `main` ruleset requires.
- The repo is public — no AI attribution anywhere: no `Co-Authored-By: Claude`
  trailers, and no "Generated with Claude Code" line or claude.com link in PR
  bodies, comments or reviews, whatever a tool's defaults say.
  `bin/privacy-check` fails on them (messages and GitHub text). Nor
  identifying
  commit metadata, or anything tying commits to non-public identity.

## Privacy

Nothing in this repo may identify the family: no names (first names,
nicknames, surname), personal email addresses, or the details a list can't
catch: schools, ages or birthdays, street addresses, license plates, and
camera, zone or entity names that say who is where. Chores, routines and
schedules are fine under neutral keys; tying them to a real name isn't.
That covers files, paths, resource names, commit messages, your git
identity, and everything posted to GitHub: PR and issue titles and bodies,
comments, reviews and review comments.

- Use neutral keys (`adult1`, `kid1`) in IDs. Real display names go in a
  SOPS Secret and reach the app at runtime (Home Assistant: `!env_var`).
- `bin/privacy-check` (`task privacy:check`) checks a denylist kept in
  `.github/privacy-terms.sops.yaml`. Edit it with `task privacy:edit`: when
  the list changed, it copies it to the `PRIVACY_TERMS` secret of every
  repository that has one (CI checks against those). If that copy fails,
  `task privacy:sync` retries it. A repository gets the list as one opaque
  line once its check and its comment check are ready for it, and the plain
  list until then (`bin/privacy-terms` says which). The same step writes the
  list into the SOPS Secret of the write guard of infra
  (`kubernetes/apps/ai/agents/infra/write-guard/app/secret.sops.yaml`) when
  it changed: commit that file in a PR (docs/apps/write-guard.md).
  - Commits: `task precommit:init` installs a pre-commit hook (staged files
    and git identity) and a commit-msg hook (the message).
  - PRs: `.github/workflows/privacy.yaml` (required) checks the tree, the
    PR's commits and the title and body, again whenever they're edited.
  - Before you post a PR body, comment or review, write it to a file, run
    `bin/privacy-check --text < file`, and post it with `--body-file`.
    GitHub can't refuse a comment, so `.github/workflows/privacy-text.yaml`
    deletes one with a hit after the fact, and by then notifications have
    gone out.
  - `privacycanary` is a test term on the list: use it to test the checks, <!-- privacy:allow -->
    never a real name.
- Exceptions are the owner's call: a name-free glob in
  `.github/privacy-allow`, or `privacy:allow` on a single line. Don't add
  one to get a PR through.
- The denylist only knows exact terms. The rest of this section is on you:
  read your diff for anything else that points at a person before you push.
