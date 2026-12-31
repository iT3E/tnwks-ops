# The merge check

The merge check is a workflow agent (design 0011 of tnwks-coe, phase 1): for
each open pull request of the infra agent App in this repository it posts two
check runs with the reviewer App, `Merge check` (the answer of the model) and
`Merge gate` (the result: `success`, `failure` or `action_required`). The code,
its rules and its environment are in the README of iT3E/tnwks-workflow-agents
(release 0.6.0, "The merge check"). In phase 1 the merge rules stay as they
are: the write guard and the owner label check decide as before.

## The parts

| Part | Where | What it does |
| --- | --- | --- |
| Agent entry and Job template | `kubernetes/apps/ai/agents/workflows/run-receiver/app/agents.yaml`, `merge-check` | The run job of one run, from the image of the workflow agents (0.6.0, pinned by digest) |
| Schedule | `merge-check-schedule.yaml` and `scripts/merge_check_schedule.py` there | Each 5 minutes one `POST /runs` to the run receiver, with the input `{"repos": ["iT3E/tnwks-ops"]}` |
| Providers | `providers.yaml` there, and the profile `providers/workflow-merge-check.yaml` | The provider `github-merge-check`: a token of the reviewer App with the list of the merge check |
| Seal records | `providers/workflow-seal-records.yaml` there, and the Secret `workflow-seal-read-token` | The provider `seal-records`: `GET /seals` of the write guard, and nothing else ([write-guard.md](write-guard.md#the-read-of-the-records)) |
| Sandbox policy | `policies/merge-check.yaml` there (ConfigMap `merge-check-policy`) | The trace collector, and `codeload.github.com` with no credential |
| Admission | `kubernetes/apps/ai/agents/workflows/run-receiver/admission/admissionpolicy.yaml` | The providers of the agent, and the one variable from a Secret |
| Tier file | `.github/merge-tiers.toml` | Which changed paths go to the owner (the hard tier) |
| Model route | `kubernetes/apps/ai/litellm/app/configmap.yaml`, the two `merge-check` blocks | The entry and the name `agents-workflows`, in the hard tier |
| Alerts | `kubernetes/apps/ai/agents/monitoring/app/prometheusrule.yaml` | `MergeCheckStale`, `WorkflowModelUseHigh`, and the shared `AgentPlatformCronJobFailed` and `AgentWorkflowRunFailed` |

## The environment of the agent

The Job template sets each value as `AGENT_ENV_<NAME>`, and the run job puts
it in the sandbox as `<NAME>`.

| Variable | Value |
| --- | --- |
| `MODEL_GATEWAY_URL` | `http://litellm-app.ai.svc.cluster.local:4000` |
| `MODEL_ID` | `agents-workflows`: the Claude plan through the model bridge. The code refuses any other name; a move to Bedrock is a change of that name in LiteLLM, by a person |
| `MERGE_CHECK_EFFORT` | `high` |
| `MERGE_CHECK_REPOSITORIES` | `iT3E/tnwks-ops,iT3E/tnwks-agent-image,iT3E/github-workflows,iT3E/app-repo-template,iT3E/tnwks-model-bridge,iT3E/tnwks-workflow-agents,iT3E/tnwks-host-mcp,iT3E/tnwks-vault-mcp,iT3E/tnwks-diagram-mcp,iT3E/tnwks-calendar-mcp,iT3E/tnwks-sandbox-image,iT3E/tnwks-git-gate,iT3E/tnwks-mealie-mcp,iT3E/tnwks-ski-planner` |
| `MERGE_CHECK_AGENT_APPS` | `tnwks-infra-agent[bot]` |
| `MERGE_CHECK_OWNER_ID` | `26583558`, the user account whose `/approve-merge <full head SHA>` comment is an owner command |
| `MERGE_CHECK_APP_ID` | `5740538`, the reviewer App |
| `MERGE_CHECK_REVIEW_REPOSITORIES` | `iT3E/tnwks-agent-image,iT3E/github-workflows,iT3E/app-repo-template,iT3E/tnwks-model-bridge,iT3E/tnwks-workflow-agents,iT3E/tnwks-host-mcp,iT3E/tnwks-vault-mcp,iT3E/tnwks-diagram-mcp,iT3E/tnwks-calendar-mcp,iT3E/tnwks-sandbox-image,iT3E/tnwks-git-gate,iT3E/tnwks-mealie-mcp`: there the reviewer App also reviews each agent head (design 0011 v1.3), an approval on a model yes and a comment with the reason when the head goes to the owner |
| `MERGE_CHECK_REVIEWER_LOGIN` | `tnwks-renovate-reviewer[bot]`, to find its own reviews |
| `MERGE_CHECK_SEAL_URL` | `http://write-guard.agents-infra.svc.cluster.local:8082/seals`: read only when the tier file of main has the table `[sealed]` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://alloy.monitoring.svc.cluster.local:4318` |

The privacy terms are no variable of the sandbox: the run job sends them in
the body of the request ([below](#the-privacy-terms)).

The model gateway key, the GitHub App credential and the bearer of the seal
records reach the sandbox only through its providers, as placeholders that the proxy of the sandbox fills.

## The provider of GitHub

The merge check uses the reviewer App (App ID 5740538, installed on this
repository only) with the same private key file as the Renovate reviewer,
mounted in the providers job only. The providers job gets a second token of
that App with its own list:

| Variable of the providers job | Value |
| --- | --- |
| `MERGE_CHECK_GITHUB_APP_ID` | `5740538` |
| `MERGE_CHECK_GITHUB_APP_KEY_FILE` | `/github-app/private-key.pem` |
| `MERGE_CHECK_GITHUB_REPOSITORY` | `iT3E/tnwks-ops` |
| `MERGE_CHECK_GITHUB_APP_PERMISSIONS` | `checks:write,actions:read,contents:read,pull_requests:write,metadata:read` |
| `GITHUB_APP_HELD_PERMISSIONS` | `contents:write`, held by the App and asked for by no token |

The App holds Contents write (design 0011 v1.3) because GitHub counts an
approving review only from an account with write access. Without it, the
approval of the reviewer App did not unblock the review ruleset of
tnwks-agent-image. No token asks for it, and the drift check of both
providers takes it as no drift.

The image refuses a longer list. The App now has Checks write and Actions
read, more than the list of the Renovate reviewer (contents read, pull
requests write, checks read), which stays as it was. Both providers name the
same App, written the same way (`5740538`), so the drift check of each
compares the App with the union of the two lists, and its line names the
other provider (`shared=`): the list of the other is no drift, and a
permission outside both lists still is. The profile allows the calls of the merge check on
its repositories only, and one write on each, `POST /repos/<repository>/check-runs`.
On each repository of `MERGE_CHECK_REVIEW_REPOSITORIES` (each but tnwks-ops), it also
allows the reviews: `GET` and `POST` on `pulls/*/reviews` and `PUT` on
`pulls/*/reviews/*/dismissals`. Pull requests write in the list is for these.

## The privacy terms

The scan of the merge check needs the privacy terms in their opaque one-line
form (the form of the Secret of the write guard). The Job template takes
them from the key `PRIVACY_TERMS` of the Secret `write-guard-terms` in
`agents-workflows`, by a `secretKeyRef`: no value in git in plain text, and
no argument of the Job. The admission policy allows that one key of that one
Secret, for this agent only. The Secret of the write guard is in
`agents-infra`, and a pod can not read a Secret of another namespace, so the
terms need a Secret here.

That Secret comes from
`kubernetes/apps/ai/agents/workflows/run-receiver/app/secret-merge-check.sops.yaml`,
a byte copy of the SOPS file of the write guard,
`kubernetes/apps/ai/agents/infra/write-guard/app/secret.sops.yaml`. Only the
owner's machine decrypts the terms, and a copy needs no key. It keeps every
byte, and so the name `write-guard-terms`: the MAC of sops covers the plain
`metadata.name` too, so a renamed copy would not decrypt. The run receiver
Kustomization puts it in `agents-workflows` (its `targetNamespace`, with no
name prefix). The creation rule of `.sops.yaml` for both paths has the same
keys (the KMS key and the four age recipients of each other
`secret*.sops.yaml` of the run receiver), so the Flux key of the site
decrypts the copy as it does the original.

`bin/privacy-terms` keeps the copy: after it writes the Secret of the write
guard (`task privacy:edit`, `task privacy:sync`, or `bin/privacy-terms guard`),
or finds it current, it copies that file byte for byte to the path of the
merge check when the bytes differ, and `--dry-run` says what it would do. A
failure of the write stops before the copy. A test of
`observability/tests/test_merge_check.py` fails when the two files differ, so
a change of the terms that misses the copy does not pass CI. Without the
Secret a run pod waits in `CreateContainerConfigError` until its time limit,
and `MergeCheckStale` fires.

The variable is `PRIVACY_TERMS` of the run job itself, not a variable of the
sandbox (`AGENT_ENV_PRIVACY_TERMS`, which the image and the admission policy
refuse). Since release 0.5.0 the run job reads it once, takes it out of its
environment before it starts any child process, and sends it in the JSON
body of `POST /invocations` as `privacy_terms`, beside `input`, through the
port forward of the sandbox gateway that already carries the input. So the
terms are on no command line, in no Sandbox record and in no log; the agent
keeps them only as compiled patterns. A run with no terms, or terms that do
not read, fails. The first environment of the run job process (its
`/proc/<pid>/environ`) still holds them while it runs, as for any variable
from a Secret: only the same user in that container, or an exec into the
pod, can read it.

The opaque form is base64 of a gzip, not a cipher.

## The schedule

`merge-check-schedule` runs each 5 minutes (`concurrencyPolicy: Forbid`, so
a slot whose run still goes on is skipped). The key of a run names its slot
(`merge-check-<UTC time floored to 5 minutes>`), so a second start in the same
slot gets the same run. It waits for the answer and logs one line,
`merge-check-schedule result=ok key=<key> heads=<n>` and one line for each head
(`<repo>#<n> <sha7>: <result>`, never the reason), or
`merge-check-schedule result=failed key=<key> status=<status>`, and then exits
1. Its pod holds the token of the run receiver and nothing else: its service
account `workflow-schedule` has no role and no token, and its network policy
allows the run receiver only.

A run Job of the merge check stays 2 hours (`ttlSecondsAfterFinished: 7200`),
not 7 days as for the Renovate reviewer: one run each 5 minutes would keep
about 2,000 Jobs.

## The tier file

`.github/merge-tiers.toml` has the schema of the README of the workflow agents. On
2026-12-30 the owner narrowed the hard tier to the controls themselves:

- what decides a merge: the workflows with their actions and scripts, the choice
  of the checks (`.github/ci/domains.toml`), what Renovate merges by itself, the
  secret and privacy scans, the workflow agents with the merge check and their
  sandbox gateway, and the tier file;
- what an agent may do: its config files, the write guards, the GitHub MCP
  servers, the MCP gateway, and the admission policies of the agent namespaces;
- who gets into GitHub and AWS: the GitHub Terraform root, the identity module
  and the bootstrap roots;
- a SOPS file that the seal proof does not cover;
- the image of the live agents, and with it their OpenClaw version: the marked
  line in `deployment.yaml` of the infra and the household gateway.

Each other change goes to the model. Among them are the agent instruction files,
the Flux admission policy (but not the part for the Flux MCP server of infra),
the map of the observability tests, the config of the workflow linters, and the
step file of the state move, whose writes wait for the approval of a GitHub
environment. The content rule `path_out_of_folder` is off: a path that leaves the folder
of its app is for the model too. When the first review sets a flag, the model reviews
the head a second time, and the owner sees it only when the second review says
that he must decide or that data is deleted.

A pattern that matches no file of main is an error, which sends each head to the
owner. Two exceptions take a hard file to the model:

- `setting_keys` (release 0.14.0 of the workflow agents): the agent config changes
  only in single settings that are no permission (a voice, a schedule, the name of
  a model) and in its number limits. The list is `SETTING_KEYS` of the image.
- `state_move`: `.github/ci/domains.toml` changes only the backend of one
  Terraform group between `local`, `move` and `state-admin`.

An unknown proof is an error too, so the tier file and the pin of an image that
has the proof move in one pull request.

## Sealed files

The table `[sealed]` of the tier file names the target list of the seal
([seal.md](seal.md#the-targets)). With it, a pull request leaves the content rule
`sops` of the hard tier when all of this holds:

- it changes all copies of one target, and nothing else;
- the sha256 of each file at the head is in the records of the write guard, under
  one request ID, and no newer seal of the target is there;
- the record has the card of the owner when the target is of another domain than
  infra, has `card: true`, or gets its first files.

The proof decides, and no model reads a sealed file. When the write guard does
not answer, the proof fails and the next run tries again. Each other SOPS change
stays with the owner. To turn this off, take the table out of the tier file.

## The record of a gate

Each `Merge gate` run holds the inputs of main it was decided on, as one JSON
line in its `output.text` (format `merge-check/main-inputs/v1`): the branch, the
commit of main, the blob of each input file of main (the tier file, the
betterleaks config, the seal target list, the `script` of each exception and the
`build_success_workflow` file), a hash of the code and of the prompt, and the
times. A gate whose files differ from the blobs on main now is stale.

## Alerts

| Alert | When |
| --- | --- |
| `MergeCheckStale` | No good run of the schedule in 15 minutes (a head can have no gate), the schedule never passed, or it is gone |
| `AgentPlatformCronJobFailed` | The last run of the schedule failed (an error of the run, a head with an error, no answer) |
| `AgentWorkflowRunFailed` | A run Job of the merge check failed |
| `WorkflowModelUseHigh` | The key `agents-workflows` used more than 5 million tokens in 24 hours |

The runbook is [agent-platform-runbook.md](agent-platform-runbook.md#mergecheckstale).
