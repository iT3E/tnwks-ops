# CI: one entrypoint, one gate

Every PR and every push to `main` runs
[`ci.yaml`](../../.github/workflows/ci.yaml). It works out which parts of
the repo the change touches, calls the checks for those parts, and reports
one result, **Build Success**. That's the required check (with `privacy /
privacy` and `betterleaks / betterleaks`), and what Renovate's automerge waits
on.

```
changes ──┬─ kubernetes ──────────────┐
          ├─ observability ───────────┤
          ├─ home_assistant ──────────┤
          ├─ ansible ─────────────────┼─ Build Success
          ├─ security_regressions ────┤
          ├─ dependency_compatibility ┤
          ├─ outside_sources ─────────┤
          ├─ workflows ───────────────┤
          └─ terraform (per root) ────┘
```

## How a run decides what to check

[`bin/ci-changes`](../../bin/ci-changes) diffs the event's base and head:

- for a PR, the PR's base and head;
- for a push, the commit before the push;
- `workflow_dispatch` turns everything on.

It matches the changed files against
[`.github/ci/domains.toml`](../../.github/ci/domains.toml) and prints one
`true`/`false` per domain, plus a JSON list per group, such as the Terraform
roots that changed. Each domain job in `ci.yaml` runs only when its domain is
`true`. A skipped job counts as passed. Build Success fails only on a job that
failed or was cancelled.

Some changes run everything:

- a change to `.github/ci/`, `ci.yaml` or `bin/ci-changes`, so a CI change
  tests all of CI;
- a missing or unreachable base commit (a new branch, a force push), because
  running too much is the safe failure.

Check what a change would run without pushing:

```bash
bin/ci-changes --base origin/main --head HEAD
```

The tests are `.github/scripts/test_ci_changes.py`. The `changes` job runs
them before it decides anything.

## The domains

| Domain | Workflow | What it checks |
| --- | --- | --- |
| `kubernetes` | [`kubernetes.yaml`](../../.github/workflows/kubernetes.yaml) | flate renders every Kustomization and HelmRelease, per cluster entrypoint; every image a PR adds exists; the rendered diff as a PR comment (never blocks) |
| `observability` | [`observability.yaml`](../../.github/workflows/observability.yaml) | Generated resources, schemas, storage contracts, and the tests of `observability/tests` (the rules written by hand among them), on two runners. The control registry in `security/`: its schema and its generated outputs. Its jobs start together, and two tiers run only when what they read changed: promtool on the generated rule tests and the PowerShell tests (three runners share them) when `observability_long_tests` is on (they read nothing in `kubernetes/`), and the Garage/Thanos and Grafana rehearsals when `observability_rehearsals` is on |
| `home_assistant` | [`home-assistant.yaml`](../../.github/workflows/home-assistant.yaml) | `check_config` against the pinned image, integration tests |
| `ansible` | [`ansible.yaml`](../../.github/workflows/ansible.yaml) | Playbook syntax and ansible-lint on the pinned controller. The Talos files under `talos/`: each file parses, each directory is a cluster of `talos_clusters`, and each YAML file of a cluster is in its patch lists or is named as no patch or as a live node's file, and homelab-wsl's two forms hold the same settings. The pinned `talosctl` builds each Docker cluster's machine configs from its lists, with throwaway secrets, and validates them for container mode |
| `security_regressions` | [`security-regressions.yaml`](../../.github/workflows/security-regressions.yaml) | Router output, service and OAuth callback regression tests |
| `dependency_compatibility` | [`dependency-compatibility.yaml`](../../.github/workflows/dependency-compatibility.yaml) | The compatibility gates' own tests. Its weekly report runs on its own schedule |
| `outside_sources` | [`outside-sources.yaml`](../../.github/workflows/outside-sources.yaml) | Each GitHub address that a file names is in the [inventory of outside sources](../../infrastructure/outside-sources/README.md) |
| `workflows` | [`actionlint.yaml`](../../.github/workflows/actionlint.yaml) | actionlint and zizmor on the workflows and local actions, and the conventions below (github-workflows' `workflow-conformance` action, plus `workflow-conformance.py` for `ci.yaml`) |

Each domain workflow is `on: workflow_call` and has no concurrency of its
own. `ci.yaml` cancels a superseded PR run as a whole. Check names show the
caller, for example `kubernetes / Render`.

## Test selection

A pull request that turns a domain on runs only the test files of that domain
that read what it changed. The test files of `observability/tests` read the
manifests of all of `kubernetes/` (105 of 115 of them), so the domain is on
for nearly every change, and once its tests ran in full on each one: 26
minutes for a parameter of LiteLLM. With selection the same change runs the
tests that read the files of LiteLLM.

- **The map.** `.github/ci/test-deps/observability.json` gives each test file
  the globs of what it reads: itself, the helper modules it imports (at any
  depth), the files it opened, the directories it listed (`<dir>/*`, or
  `<dir>/**` for a walk), and the directories its commands ran in or named
  (`<dir>/**`, for kustomize, docker and the like). It is generated, never
  written by hand: `bin/ci-test-deps build` makes it from the reads that a run
  of main records.
- **The record.** `observability/tests/conftest.py` records when
  `TNWKS_TEST_DEPS_OUT` is set, with Python's audit hooks (`open`,
  `os.scandir`, `os.listdir`, `subprocess.Popen`). A read is the test
  file's when its test or fixture runs, and a helper module's when it happens
  at import. The cached functions of the folder are cleared at each new file,
  so one file's cache does not hide the next file's reads.
- **The choice.** `bin/ci-changes --select` (pull requests only) writes
  `observability_tests`: the JSON array of the test files whose entry matches
  a changed file, plus every test file with no entry: what that one reads is
  not known yet, so it runs on each pull request until the map has it. It is `all` with no `--select`
  (pushes to main, schedules, dispatches), with no map, or when a file of an
  `always` list changed (`.github/ci/**`, `bin/ci-changes`, the conftest,
  `observability/pyproject.toml`, `observability/uv.lock`). The conftest
  deselects the other files, and a part of the matrix with none of them passes
  with no test run.
- **The alarm.** Main runs every test of a domain that is on, records, and
  runs `bin/ci-test-deps check` against the map of main: a read that the map
  does not cover means a pull request could have skipped a test this commit
  can fail, and the check fails, naming the test and the read. A test file
  with no entry is a warning: no pull request can skip it. A test that opens
  more than 100 single files of one top folder gets `<folder>/**`, so a new
  app does not make its entry stale. The reads are
  the run's artifact. A failure of main that the pull request did not run is
  the same signal.
- **The refresh.** Nobody edits the map with a new test. The run of main
  uploads the change of the map as a patch (`test-deps-map.patch.txt`, with
  the sha256 of the new map on its first line), and a daily job of the infra
  agent opens a pull request with it when the map is stale or has no entry for
  a test file.
- **Trust.** The map is in `.github/ci`, so a pull request of anyone but the
  owner or Renovate alone is chosen by the map of main, as the domains are:
  a branch cannot edit the map to skip a test.

What stays out of it: the `contracts` job, the rule tests, the PowerShell
tests and the rehearsals keep their domains. The time of a run is now the
longest of `contracts` and the selected parts.

## Outside the gate

- **Privacy, secret scanning, changelog, labeler.** These run on every PR, and
  on events `ci.yaml` shouldn't react to: a title edit, a label change.
- **Ansible host checks** (`ansible-hosts.yaml`) and **EdgeOS**
  (`edgeos-{plan,apply}.yaml`). They run on self-hosted runners against
  live hosts, so a host being down shouldn't block a merge. Ansible applies
  per site on push, schedule and dispatch.
- **Drift checks.** Nightly, against `main`, reported to Prometheus rather
  than to a PR: the Ansible hosts'
  ([`windows-ansible.md`](../wsl/windows-ansible.md#nightly-drift-check))
  and the Terraform roots' ([below](#terraform-drift)).
- **The state move** (`state-move.yaml`, [below](#the-state-move)). It runs on
  main only, and the owner approves each write in an environment.
- **Terraform validate** (`terraform-validate.yaml`, [below](#terraform-validate)):
  fmt and validate of the changed roots, with no secret.

**Required checks.** `required-checks.yaml` runs on `workflow_run` of CI,
Secret Scan, Privacy and Owner label, from main, and calls github-workflows'
`required-checks.yaml`. For the head of a pull request it reads the jobs
of the four required checks (Build Success, betterleaks / betterleaks,
privacy / privacy, Owner label) in the newest run of each workflow on that
head, as the write guard ties them (`expected-checks.txt`), and posts one
check run through the GitHub App tnwks-required-checks, whose key only a
job of main gets (environment `required-checks`). A pull request that
changes one of those workflow files fails it unless Owner label passed. In
shadow mode it posts `Required checks (shadow)`, neutral, with the verdict
in its title, once every job is done: no ruleset requires it, so it blocks
nothing. Then the mode becomes enforce and the ruleset requires
`Required checks` from the App in place of the four checks of GitHub
Actions (issue 3116, fix 3).

## Agent pull requests

The App of the agent of the agent platform (the infra agent since effort
0007, `tnwks-infra-agent`) pushes branches under `agent/` and merges its own pull requests when every required check is
green. These rules keep the checks out of its hands and the steps of the
owner his. Each comes from `main`, so a branch can not change it.

- **"Owner label"** (`.github/scripts/owner-label-check.py`, run from
  `main`) puts a pull request in the tier of `owner/approved`, whatever its
  labels, when:
  - its author is not the owner, Renovate or the App of the agent
    (`MAIN_AGENT_APP` in the script: `tnwks-infra-agent[bot]`, the App of
    the infra agent since effort 0007; an empty value makes that App
    another author too);
  - its author is not that App, and someone other than the owner or
    Renovate pushed to its branch since the branch was last created (the
    activity API of the branch);
  - its author is not that App, and a bot other than Renovate is the
    author or the committer of one of its commits.

  Since phase 2 of design 0011 it no longer holds a pull request of that
  App for the "ask first" class (`ASK_FIRST` and `ASK_FIRST_NAMES` in the
  script, which the Flux admission still reads) or for its content (a
  link, a Flux or admission object, encrypted content, a remote source, a
  path out of its folder). On tnwks-ops the `Merge gate` check of the
  reviewer App decides such a pull request: the write guard refuses a
  merge by the agent whose head has no green gate, in each repository of
  its gate list (`gate-repositories.txt` of the write guard,
  [`write-guard.md`](../apps/write-guard.md)).
- **Two rules fail** a pull request of that App, or one that a rule above
  holds, whatever its labels:
  - its base is not `main`. Its checks ran against that base, and a green
    check stays on the head when the base changes later. "Owner label"
    runs again on each edit of a pull request, and the gate label counts
    only when it is newer than the last change of the base;
  - its title, its body or one of its commit messages holds a skip
    instruction of GitHub Actions (`[skip ci]`, `[ci skip]`, `[no ci]`,
    `[skip actions]`, `[actions skip]`, or the trailer `skip-checks: true`).
    The squash merge carries the commit messages into the commit on
    `main`, and that push would start no workflow: no push checks, no
    apply.
- **Who adds the gate label.** `owner/approved` (or `owner/review`) counts
  only when it is on the pull request now and its newest labeled event is
  newer than the push that made the head and than the last change of the
  base, so a label goes on after the final push. That event must be the
  owner's: his user account, with no GitHub App in between. This works on
  every pull request, the agent's too.

  Any other bot or App, a workflow token, and the label of the App of the
  agent fail, on any pull request. The label of that App counted on its
  own pull requests from 2026-12-02; since phase 2 of design 0011 it does
  not, as the Merge gate decides those pull requests on tnwks-ops (above).
  `--trust` (below) does not change: the agent is never trusted there.
- **A draft waits.** A pull request of the owner (or of a session with his
  login) that waits for his gate is a draft (AGENTS.md).
- **The gates that run branch code** with a secret, a write token or on a
  runner of the house ask `owner-label-check.py --trust` of `main` first
  (`.github/workflows/pr-trust.yaml`): trusted only when the author and the
  actor of the event are the owner or Renovate, the base is `main`, nobody
  else pushed to the branch, no other bot made one of its commits, and the
  newest push of the branch made the head (it reads again when the API
  lags). Otherwise:
  - the job Changes runs `bin/ci-changes` and `.github/ci/` of `main`,
    from the merge base with `main`, and fails when the base of the PR is
    not `main`. It runs before any code of the branch in that job, which
    could change the PATH or the env of the steps after it;
  - the rendered diff runs `.github/flate/` and its comment script of
    `main`;
  - no Terraform root plans. A PR of the App of the agent (same
    repository) waits in no environment: the Merge gate decides its merge
    (above). Any other PR waits
    for the owner (environment `external-contributions`), and no root
    plans after he approves;
  - the EdgeOS plan does not run;
  - the host check (`ansible-hosts.yaml`) waits in the job "approve" for the
    owner (environment `external-contributions`), for every PR but his own
    alone and Renovate's. He approves only after he reads the whole diff:
    the check runs the code of the branch on each host. A PR of Renovate
    runs nothing in that workflow, as before: no plan, no wait, no host.
- **Hand starts.** The host workflow and the link check run a hand start on
  `main` only. An apply of the host workflow also waits in the job "apply
  gate" (environment `prod`, which takes protected branches only, as for
  the Terraform and EdgeOS applies).
- **The privacy check and the secret scan** (the reusable workflows of
  github-workflows) run the checker, the allow file and the scan config of
  `main` for every other author or actor, fail a new allow marker in any
  commit of the branch, fail a PR whose base is not `main`, and check the
  PR body of every author but Renovate. Both also run on each push to a
  branch under `agent/`, with or without a PR.

## Terraform: plan in CI, apply in Deploy

Every root under `infrastructure/terraform/environments/prod/` is a
`[groups.terraform.<name>]` entry in `domains.toml`: its paths (the root and
the modules it calls), the runner, the backend and any endpoint override.
`bin/ci-changes` prints the roots a change touched as a JSON list, and
[`terraform.yaml`](../../.github/workflows/terraform.yaml) runs one matrix
job per root with `backend = "local"`. Its job Roots drops the others, so a root
whose state moves, or that state-move.yaml applies, starts no job in prod. It
also drops a root with `owner_applied` from the apply jobs:

| Field | Meaning |
| --- | --- |
| `title` | Check name, e.g. `terraform / Plan MikroTik` |
| `root` | Path under `environments/` |
| `runner` | `ubuntu-26.04` or a self-hosted label from `.github/actionlint.yaml` |
| `backend` | `local`: github-workflows' `actions/terraform` on the runner, the state in the state bucket (effort 0018) |
| `plan_role`, `apply_role` | The role in the management account that the plan and drift jobs, or the apply job, assume with GitHub OIDC. The account ID is the repository secret `AWS_MANAGEMENT_ACCOUNT_ID` |
| `owner_applied` | `true`: CI plans the root and never applies it; the owner applies it from his desktop (effort 0023). The root has a `plan_role` and no `apply_role`, here and in bootstrap/state, so no CI role can write its state. `local` only. Each root without this field needs both roles |
| `prod_role`, `plan_session_policy` | prod/aws and prod/source-copies (contract C8 of effort 0018): the role in the prod account that the job chains into, as a second session. The job keeps 2 named profiles and no AWS keys in its environment: `tnwks-root` (the root's role, for the S3 backend through `-backend-config` and for the provider blocks through `TF_VAR_aws_root_profile`, with `TF_VAR_prod_account_id` from the secret) and `tnwks-prod` (`AWS_PROFILE`, for the SOPS reads, and the provider login of prod/source-copies). The plan and drift jobs add `plan_session_policy` and the AWS `ReadOnlyAccess` policy to the second session (Q1 a). The account ID is the repository secret `AWS_PROD_ACCOUNT_ID`. GitHub-hosted runners only |
| `plan_gate` | `true`: the plan and the apply run [the plan gate](#the-plan-gate) on the saved plan |
| `lock` | Concurrency group a root's plans and applies share, for roots that must never overlap (one device, one state lock) |
| `tf_vars` | `TF_VAR_<name>=<value>` lines, endpoint overrides and profile names that only hold on the runner. Never secrets |
| `enabled_var` | A repository variable that must be `true` for the root to run |
| `mask_sops` | SOPS files, relative to the root, whose every value is masked in the job's public log from the mask step on, before Terraform runs (`.github/scripts/sops-mask.py`; fails closed). Every line of every value must be at least 6 characters: a shorter one would be masked inside other words and could be read off, so the step fails on it, and such a value goes in a SOPS file that isn't listed. `local` only. See [`github.md`](github.md#the-mask) |
| `drift` | On for cloudflare, github, healthchecks, mikrotik and unifi; off for aws, which has no `lock` and runs on a GitHub-hosted runner. `true`: a nightly plan of `main` reports drift to Prometheus ([Terraform drift](#terraform-drift)). `local` with a `lock` only, on `tnwks-ops-runner` or `tnwks-ops-homelab-wsl` |

- **Plan.** `ci.yaml`'s `terraform` job, on a PR. A root's plan posts a
  sticky comment and gates Build Success: a plan that can't run (the
  runner, the device or TFC is down) blocks the merge, because merging
  would apply it. Only the owner's and Renovate's same-repo PRs plan on
  their own. The agent's own PRs plan nothing and wait for nobody: the
  Merge gate of the reviewer App gates their merge (see "Agent pull
  requests"). Anyone else's waits in the `external-contributions` environment,
  and then no root plans: other code never runs on the self-hosted runners
  or with the AWS roles.
- **Apply.** [`deploy.yaml`](../../.github/workflows/deploy.yaml), on push
  to `main`: the roots the push changed, in the `prod` environment (main
  only), one run at a time per root in merge order, never cancelled. CI's
  own files don't trigger an apply (`--ignore-always`). To re-apply by
  hand, dispatch Deploy with `roots` (comma-separated names, empty for all).
  A root with `owner_applied` gets no apply job, in a dispatch too.

Adding a root is one `domains.toml` entry. The conformance job checks that
`ci.yaml` has a `terraform` job for the group.

An agent pull request takes its jobs from the `domains.toml` of main, so a pull
request that adds a root does not plan it. Merge the entry, the roles in
bootstrap/state and a root with no resources first. The next pull request adds
the resources, and it shows the plan.

### The plan gate

While effort 0018 moves the state of each root and rotates its values, its
`plan_gate` is on. The plan job and the apply job run
[`terraform-plan-gate.py`](../../.github/scripts/terraform-plan-gate.py) on
the saved plan, between plan and apply (the `gate-command` of
`actions/terraform`). A change that the gate refuses fails the job, and
nothing applies. `plan-gate.toml` in the root's directory sets the rule:

| `plan-gate.toml` | Rule |
| --- | --- |
| No file | No change and no import: each create, update, delete, replace and import fails |
| `mode = "move"`, no entry | The same, set on purpose by the move pull request of a root, whose plan with refresh must show no change and no import |
| `[[residual]]` entries, no mode | A rotation change: each change must match an entry by address and action, an import included. An import that is then changed needs an `import` entry and one for its action |

In each mode a no-op, a move (a `moved` block) with no action and a data
source read pass. The list of a rotation change:

```toml
replace = ["module.aws.aws_iam_access_key.smtp_user"]

[[residual]]
address = "module.aws.aws_iam_access_key.smtp_user"
action = "replace" # create, update, delete, replace or import
reason = "Row 1"

[[residual]]
address = "module.example.cloudflare_api_token.old"
action = "import"
```

An address may hold `*`: inside `[...]` it matches any instance key, elsewhere
part of one name, never a dot. `replace` (contract C4) lists exact addresses
that the plan job and the apply job pass as `-replace`, so the gate checks
the plan that replaces; each needs a `replace` entry that matches it. A step
before the plan reads it (`--replace-output`), so a rotation change carries
it in its own root's directory, and `domains.toml` holds none. The change
after the apply removes it, or each later plan of the root replaces again. The
move mode holds no entry and no `replace`.

The job summary and the plan comment count the imports. The gate prints
addresses and actions only, never a value. To run it by hand on a saved plan
(aws-identity plans on the owner's machine), then delete the JSON, which holds
the plan's values:

```sh
terraform show -json tfplan > tfplan.json
python3 -I .github/scripts/terraform-plan-gate.py --plan tfplan.json --residuals plan-gate.toml
```

### Compare two state versions

[`bin/terraform-state-compare`](../../bin/terraform-state-compare) compares 2
state files of one root, and the owner runs it on his machine: the baseline
and the latest version of a workspace in HCP Terraform (step 4 of the version
check of effort 0018), or a version and the object pushed to the root's key.

```sh
bin/terraform-state-compare baseline.tfstate latest.tfstate
bin/terraform-state-compare --all latest.tfstate pushed.tfstate
```

For each resource instance (address, and deposed key) it hashes each
attribute, the sensitive ones too, and `sensitive_attributes`, `private`,
`schema_version`, `dependencies` and each other field; for each output its
value, type and sensitive flag; and the lineage and Terraform version of the
state. It prints the addresses added or removed, and for each instance or
output that differs the names of the attributes and fields that differ, with
`differ`. `--all` prints the equal ones too. It prints no value and no hash.
The serial is shown but not counted. Exit 0: equal, 1: something differs, 2:
a file can't be read. Delete both state files after the compare: they hold
the values. Tests: `python3 -m unittest discover -s .github/scripts -p test_terraform_state_compare.py`.

## Terraform drift

Settings that can be changed outside Terraform (the GitHub web UI, a
device's own UI) drift from the code without anyone noticing until the next
plan. A root with `drift = true` in `domains.toml` gets a nightly check:

```
terraform-drift.yaml (13:15 UTC, or dispatch on main)
  Roots: bin/ci-changes --all, the roots with drift = true
  -> terraform.yaml, mode drift, one job per root ("terraform / Drift GitHub")
       runs-on: tnwks-ops-homelab-wsl, concurrency: the root's lock
       Mask SOPS values -> actions/terraform (mode plan) -> Report
         .github/scripts/terraform-drift.py   4 gauges, one line of counts
         PUT pushgateway.monitoring:9091/metrics/job/terraform_drift/root/<name>
  -> Prometheus (homelab-wsl) scrapes the Pushgateway every minute
       TerraformDrift, TerraformDriftCheckStale -> Alertmanager -> Telegram
```

- **Drift is a plan with changes**: the plan's detailed exit code, the
  action's `changes` output. Changes to outputs or imports alone count too.
  The check never applies, and plans `main` only (the jobs refuse any
  other ref).
- **Never beside a PR plan or an apply** of the same root: the drift job
  takes the root's `lock` concurrency group, which is why `drift` needs a
  `lock`. GitHub keeps one pending job per group and cancels the older one
  when another queues, as it already does between plans and applies: a
  drift check that queues while the root's apply runs and a PR plan or
  another apply waits cancels the waiting one (re-run it, or dispatch
  Deploy for an apply). The check runs at 05:15 Pacific to make that rare.
- **Respects `enabled_var`**: a root that is switched off isn't planned and
  reports nothing, so its check goes stale.
- **Public logs**: the same as a PR plan. The mask step runs first for a
  root with `mask_sops`, the action prints the counts and the changing
  addresses (with neutral keys for the GitHub root's private repositories),
  and the report prints one line of counts. No plan body, no progress
  lines. The conformance job fails a `terraform.yaml` whose drift job loses
  the mask step, the lock, plan mode or the report step.
- **A check that finds drift passes**, like the Ansible host check; the
  alert and the job summary show it. One that can't plan fails, and is
  reported as failed.

The metrics, per root. In Prometheus each carries `root`, `exported_job="terraform_drift"`
(the push's job; the target's own labels win) and the Pushgateway target's
`job`, `namespace`, `service`, `endpoint`, `container` and `k8s_cluster`:

| Metric | Value |
| --- | --- |
| `tnwks_terraform_drift_check_timestamp_seconds` | When the check finished |
| `tnwks_terraform_drift_check_drifted` | 1 if the plan has changes |
| `tnwks_terraform_drift_check_changed` | Addresses the plan would change (create, update, delete, replace, move) |
| `tnwks_terraform_drift_check_failed` | 1 if the plan didn't run (init, plan or the mask failed) |

Alerts, in `kube-prometheus-stack/addons/alerts/terraform-drift.yaml`
(homelab-wsl, like the Windows hosts' drift alerts):

- `TerraformDrift` (warning, after 5 minutes): the latest result within
  30 hours has drift or failed. Read the run's job summary (the addresses)
  or log (the error). Then put the change in code, or apply `main` over it
  (dispatch Deploy with `roots=<name>`), and dispatch Terraform drift to
  clear the alert; otherwise it clears with the next clean night.
- `TerraformDriftCheckStale` (warning, after 30 minutes): the result the
  Pushgateway holds for a root is over 30 hours old, or no root has
  reported for 30 hours while the Pushgateway is up (this also covers a
  check that never reported). The schedule, homelab-wsl's ops runner, the
  root's `enabled_var` or the Pushgateway is broken. One gap: right after
  a Pushgateway restart it holds nothing, so with several roots on, one
  that stopped reporting while the others still do goes unnoticed until
  its next result.

**Why a Pushgateway.** The repo had two ways for CI results to reach
Prometheus, and neither fits a job on the in-cluster ops runner:

- The Ansible host check writes a `.prom` file into windows_exporter's
  textfile directory on the site's Windows host, over SSH, from Ansible.
  The ops runner has no Ansible and no SSH key to the Windows hosts, and
  giving a public repo's runner admin on them for a metric would widen what
  it can reach.
- ARC's listener metrics (`gha_completed_jobs_total{job_name, job_result}`)
  count every runner job, but only as succeeded or failed (drift and a
  broken check look the same), with no time of the last run, and in
  memory: the listener restarts often, and a series born at its first
  count shows no increase, so the first run after a restart is invisible.
  Each site's listener also counts only its own jobs.

The Pushgateway
([`kubernetes/apps/monitoring/pushgateway`](../../kubernetes/apps/monitoring/pushgateway))
is the in-cluster counterpart of the textfile directory: the job writes its
last result, Prometheus scrapes it. It runs on homelab-wsl only, so the
drift job runs on that site's ops runner (`tnwks-ops-homelab-wsl`), whatever
the root's own `runner`. It keeps nothing on disk: Prometheus has what it
scraped, and the alerts read the last value within a window, so a restart
loses nothing they need.

Two limits keep it from being a way into Prometheus:

- **Who connects.** A `CiliumNetworkPolicy` lets only that site's ops
  runner pods (scale set `tnwks-ops-runner-homelab-wsl`: ARC labels each
  runner pod `app.kubernetes.io/component=runner` and
  `actions.github.com/scale-set-name=<scale set>`) and that site's
  Prometheus connect to port 9091, plus the host for the kubelet's probes.
  It works at L4: it doesn't tell a push from a scrape.
- **What a push becomes.** Anything that can push can send any series with
  any labels, so the ServiceMonitor filters at the scrape. With
  `honorLabels: false` the target's labels win: a pushed `job`, `namespace`,
  `k8s_cluster` and so on arrive as `exported_<name>`. Then only the four
  `tnwks_terraform_drift_check_*` gauges pushed under job `terraform_drift`
  with a root-shaped `root` are kept (not even the Pushgateway's own
  series), and of their labels only the target's, `root` and
  `exported_job`. A fake `kube_*` or `up` series, or a label a pusher
  invents, never reaches Prometheus. `pod` and `instance` are dropped too,
  so a root stays one series when the pod is replaced.

**Turning it off for a root** is the PR that removes `drift`. Its last
result stays in the Pushgateway until the pod is next replaced (a chart
upgrade, a node restart), so `TerraformDriftCheckStale` fires for that root
after 30 hours, and `TerraformDrift` keeps firing if that result was drift:
silence them in Alertmanager until then.

**Turning it on for another root** is `drift = true` on its entry, if the
check applies there: a `local` root with a `lock`, whose runner label
homelab-wsl's ops runner also carries. `test_ci_changes.py` checks all
three.

## The state move

Effort 0018 in tnwks-coe moves the state of each Terraform root out of HCP
Terraform into its key of the state bucket (Design Doc 4.1.13).
[`state-move.yaml`](../../.github/workflows/state-move.yaml) runs each step,
[`.github/ci/state-move.toml`](../../.github/ci/state-move.toml) holds the
roots and the steps, and
[`.github/scripts/state-move.py`](../../.github/scripts/state-move.py) selects
the step, gates step 0 and records what a step did (tested by
`test_state_move.py` in the Actionlint workflow). The HCP calls and the
checks are in github-workflows' `actions/terraform` (its README, "The state
move"), and `actions/environment-check` checks the environments.

**A step.** An agent adds one `[[step]]` to state-move.toml in the pull
request that holds the code of that step. The push to main that adds it
runs it, once: Select; Check, on main with the plan role, which first reads
the environments external-contributions and (for aws-identity,
bootstrap/state and admin-apply) state-admin through the API and stops
unless each has the owner as a required reviewer (state-admin also no admin
bypass and main only; a read that fails with the job token is tried again with
a token of the release App before it stops), then plans the step and runs its gate; Approve, in
external-contributions; Write, in prod, or Write admin, in state-admin, for
the move of aws-identity and each admin-apply; and Handoff, which pushes a
branch `agent/handoff-<root>-<run>` with the record. Check, Discard and
Handoff run in the environment state-move (`deployment: false`), which
deploys from main only and holds TF_API_TOKEN and the release App's key,
so a workflow of another branch can read neither. A rejected approval
writes nothing and fails the run. Every plan role trusts the subject
`repo:iT3E/tnwks-ops:environment:state-move` of the check job (as well as
main, and pull_request for the roots but the 2 bootstrap roots), and that
environment admits main only. A pull request runs no job of this workflow:
the plan roles of the bootstrap roots trust no pull request.

| Kind | Fields | What runs |
| --- | --- | --- |
| `move` | `root`, in `[roots]`, with `backend = "move"` in domains.toml | move-check, then move-write. The handoff sets the backend to the root's `after` and records `version_id` and `sha256` |
| `step0` | `root` (bootstrap/state), `remote_root` (aws-identity), `temporary_role`, `remote_addresses`, `policy_address`, and optionally `remote_updates` (addresses where the remote run may also plan an update; the check prints what each update changes, by name) | Check: a remote run of aws-identity (auto-apply off, Terraform 1.5 or later, the other workspaces locked) whose plan only creates `remote_addresses`. Write: its confirm; with the temporary role, bootstrap/state on local state with `bucket_policy_enabled = false` (only creates and imports), then `bin/terraform-state-copy`; up to 2 minutes for the new apply role of bootstrap/state, then with it the bucket policy (only the create of `policy_address`) and `bin/terraform-boundary-check`. The handoff sets `backend = "state-admin"` |
| `step0-cleanup` | as `step0`, without `policy_address`; it runs after step 0 has set bootstrap/state to `state-admin`, and before bootstrap/aws-identity moves | a remote run whose plan only deletes `remote_addresses`, its confirm, the lock of aws-identity, and a check with the apply role of bootstrap/state that the temporary role is gone |
| `handoff` | `root`, `[[step.set]]` (`output`, `file`, `key`), `[[step.unset]]` (`file`, `key`) | below |
| `cleanup` | none | once each root has a `version_id`: deletes the 7 HCP workspaces (aws-init stays), then the handoff deletes the repository secret TF_API_TOKEN, last; if it cannot, the run fails and names that secret as the one setting left |

Each `[roots."<root>"]` has `workspace`, `evidence` (`local-ci`, `remote-ci` or
`remote-hand`: what each state version after the baseline needs, Design
Doc 4.1.6), `after` (`local`, or `state-admin` for aws-identity) and, once moved,
`version_id` and `sha256`. `evidence_job` names the apply job when it is not
`terraform / Apply <title>`. A step that is done has `done`, the URL of its
run. No value goes in the file.

**State-admin roots.** aws-identity and bootstrap/state have
`backend = "state-admin"` once their state is in its key, so terraform.yaml
skips them. A push to main that changes one runs its admin-apply: Check
plans from the key and runs the plan gate with the root's plan-gate.toml,
and Write admin plans again and stops unless the hash of the addresses and
actions is the same. One state-admin root per push, and no new step in the
same push, or the run stops.

**The handoff.** A handoff entry moves a new output of a root into the SOPS
file of its consumer. For a root with `backend = "local"` it runs on the Deploy
run of main that passed with the entry's commit or a later one; for a
state-admin root, after Write admin. It reads the outputs into runner temp
with the plan role, and stops unless the root's apply job in that run
passed, the state in the key is newer than the start of that job, and each
output differs from the value in SOPS. It then writes each value with
`sops set` (the value on stdin, the runner's age key) and `sops unset`, and the
release App pushes the branch. A Deploy run with no apply job of the root
skips; handoffs of 2 roots due at once stop the run. The time of the key comes
from a GitHub-hosted job (Key time), whose image has the aws CLI; the runner of
the handoff has none. The release App pushes the branch first, before any read
or write, so a token that cannot push stops the job before any SOPS file
changes. A failed handoff fails the run.

Each job prints names, IDs, addresses and pass or stop, never a value. The
state file, the plan and its JSON stay in runner temp and go at the end of
the job, pass or fail.

## Terraform validate

[`terraform-validate.yaml`](../../.github/workflows/terraform-validate.yaml)
runs on each pull request that changes `infrastructure/terraform`:
`terraform fmt -check -recursive`, then `init -backend=false` and `validate` for
each root that the pull request changes, or for each root when it changes a
file outside `environments/`. It has `contents: read` and nothing else: no
secret, no cloud login and no backend, since it reads only the code. A
dispatch with a branch in `ref` validates that branch against main the same
way, for a pull request whose head must not change.

## CI stats

[`ci-stats.yaml`](../../.github/workflows/ci-stats.yaml) runs every
morning and writes a report to its job summary: runs a day by workflow and
actor, CI's time to result per event, the flake rate (CI runs that passed
only on a re-run), Actions cache usage, and runs waiting for over an hour.
The run fails, so GitHub notifies the owner, when the flake rate is over 2%
for the week, the cache is over 9 GB, or a run has waited for over an hour.
To run it locally:

```bash
GH_TOKEN=$(gh auth token) python3 .github/scripts/ci-stats.py --repo iT3E/tnwks-ops --days 7
```

## Bootstrap smoke

[`bootstrap-smoke.yaml`](../../.github/workflows/bootstrap-smoke.yaml)
runs every morning, and on a PR that changes it, to check that a fresh
cluster still bootstraps from main:

1. It boots a throwaway Talos-in-Docker cluster
   ([home-operations/talosctl-cluster-action](https://github.com/home-operations/talosctl-cluster-action))
   on the Talos and Kubernetes versions in `talos/wsl/versions.yaml`.
2. It installs Flux from the committed
   `kubernetes/clusters/wsl/flux-system/gotk-components.yaml`.
3. It points Flux at the commit over HTTPS (the repo is public), as
   `flux bootstrap` would, and applies `kubernetes/clusters/wsl/meta.yaml`.
4. It waits for `cluster-meta` and every Helm, OCI and Git source to be
   Ready.

A failure means a site rebuild would stall at the same step: the API server
rejects a Flux manifest, or a chart repository moved or died. The apps
aren't reconciled, because they need the cluster's SOPS age key.

## Adding a check

1. Add a `[domains.<name>]` entry to `.github/ci/domains.toml` with its
   paths. Add a test case to `.github/scripts/test_ci_changes.py` if the
   paths are subtle.
2. Write the workflow with `on: workflow_call`, per-job `permissions` and
   `timeout-minutes`, and no `concurrency`.
3. In `ci.yaml`:
   - add the domain to the `changes` job's `outputs`;
   - add a job named after the domain, gated on
     `needs.changes.outputs.<name> == 'true'`, that calls the workflow and
     grants every permission its jobs ask for (GitHub checks that even for
     jobs that end up skipped);
   - add that job to Build Success's `needs`.

Jobs that only call the GitHub API or run a few seconds of jq or stdlib
Python (`Changes`, `Build Success`, conformance, Renovate review's `Select`,
the compatibility `notify`) run on `ubuntu-slim`: a 1-vCPU container with
git, jq, Python 3.12, yq and gh, capped at 15 minutes. Anything that builds,
renders or installs toolchains stays on `ubuntu-26.04`.

The `workflows` domain's conformance job fails a PR that misses any of
these ([`workflow-conformance.py`](../../.github/scripts/workflow-conformance.py)),
and on any of the following (github-workflows'
[`workflow-conformance`](https://github.com/iT3E/github-workflows#actionsworkflow-conformance)
action):

- a job without `timeout-minutes`, or an `ubuntu-slim` job with more than 15;
- a runner label other than `ubuntu-26.04`, `ubuntu-slim` or a self-hosted
  label listed in `.github/actionlint.yaml`;
- a self-hosted job in a `pull_request` workflow without a same-repo check;
- an action or docker image not pinned to a SHA or digest;
- a workflow without top-level `permissions`;
- an `actions/checkout` without `persist-credentials` (`false`, or an
  explicit `true` for a job that pushes).
