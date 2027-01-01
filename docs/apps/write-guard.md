# The write guard of infra

A small service in `agents-infra` that checks each GitHub write of the infra
agent before the MCP gateway sends it on (Design Doc of effort 0007, section
4.2.8, "The write guard"). The gateway calls it through `extAuthz` (HTTP) on
each request of the routes `infra-github`, `infra-github-ask` and
`infra-github-edit`. It admits
with a 2xx answer. Any other answer, or no answer in 40 seconds, refuses the
request (`failureMode: denyWithStatus: 403`). So a guard that is down stops
the writes, and only the writes: the reads have their own route,
`infra-github-read`, with no guard.

Manifests: `kubernetes/apps/ai/agents/infra/write-guard/`. Code:
`app/guard.py`, on the Python image that tnwks-ops pins for its jobs, with
betterleaks `v1.10.1` copied in from its pinned image by an init container,
and the config of tnwks-ops beside it ([The scanner](#the-scanner)).

## The routes

| Route | Server of the agent | Tools | Guard |
| --- | --- | --- | --- |
| `infra-github-read` | `github` | the 17 reads, by exact name | none |
| `infra-github` | `github_write` | the 14 writes, by exact name | each repository; a merge on the ask list, or of a pull request that changes a workflow file in any repository, needs the owner's approving review (rule 3) |
| `infra-github-ask` | `github_ask` | the same 14 writes | refuses a repository that is not on the ask list |
| `infra-github-edit` | `github_edit` | `edit_file` | each repository, and scans the whole file that results |

The three routes reach the one code host server of infra (`github-mcp/`),
which lists the reads and the writes by exact name and runs in lockdown
mode. Its token has write on Contents, Pull requests, Issues, Actions and
Workflows ([github-token.md](github-token.md)). No route has a tool for settings,
rulesets, a repository create, fork or delete, a file delete, a gist or an
alert. The one Actions write, `actions_run_trigger`, is held by the guard
to the rerun of a pull request run (rule 7): no workflow dispatch, cancel
or log delete. The App has the Workflows permission (Read and write), and
the token of the server asks for it ([github-token.md](github-token.md)),
so infra can push a workflow file under `.github/workflows/` on a branch
and open a pull request with it; GitHub refuses a change of a workflow
file to a token without that permission. The owner granted it after the
guard of this page ran. The guard refuses the
merge of such a pull request until the owner approves its head (rule 3,
`merge-workflow-review`). That review covers the merge only: GitHub runs
a workflow file of a branch on the `pull_request` events of that branch,
with the secrets of the repository, before any review.

The route `infra-github-edit` reaches the edit server
([github-edit.md](github-edit.md)) in the same pod, on the path `/edit` of
its proxy, with the same token: one tool, `edit_file`, that changes part of
a file. It has no ask form: a repository of the ask list takes no partial
edit.

Each tool of `github_ask` is in `promptTools` of the approval plugin of the
infra agent. The plugin asks the owner before each call, and
refuses a call from any turn that is not a turn of the owner before a card.
A turn of the owner is his own Telegram turn, or a web UI turn from one of
his paired devices (`webApproverDeviceIds`). The web UI case needs a
product that gives the hook of an MCP tool the device of the turn, which
is not proven at OpenClaw 2026.12.1
([agent-platform.md](agent-platform.md#the-infra-agent)). A scheduled job
and a sub-agent are refused. The card shows only in the session that asked
(`approvals.plugin.mode` `session`, no targets): his Telegram direct
chat for a Telegram turn, the Control UI session for a web turn. The card
title of the plugin is fixed
("Browser action"); the card shows the tool and each argument.

## What the gateway sends

- The whole body, up to 1 MiB (`maxRequestBytes: 1048576`,
  `allowPartialMessage: false`). The gateway refuses a larger body with a
  413, and never sends a part of one. Infra splits a larger write.
- The content type, and no other header: never the key of the agent.
- The path `/write` for `infra-github`, `/ask` for `infra-github-ask` and
  `/edit` for `infra-github-edit`, whatever path the client used.

## The rules

The guard passes each JSON-RPC message that is not `tools/call`
(`initialize`, `tools/list`, a notification): it writes nothing. It refuses
a batch (a JSON list), a body that is not one JSON object, a partial body,
and a tool that is not one of the 15 writes. Then it refuses a write when:

| # | The guard refuses |
| --- | --- |
| 1 | A term of the privacy denylist, or a key form that betterleaks finds, in any text of the message: each argument (file content, title, body, comment, commit message, branch name, path) and each other field. The owner and the repository are left out, since rule 6 holds them to the name of GitHub |
| 2 | A file or push write (`create_or_update_file`, `push_files`) whose `branch` is the default branch of the repository, in any case and with or without `refs/heads/`, or is not given |
| 3 | A merge with no `expectedHeadSha`, or one that is not the head of the pull request. A head with no check run and no commit status. A head where the newest run of a check (app and name), as branch protection reads them, is not completed with success, skipped or neutral, or a run has no app, name or id. A commit status that is not success. On `infra-github`, a merge in a repository of the ask list whose newest review of the owner that approves, asks for changes or was dismissed (a comment decides nothing) is not an approval of that head (`merge-owner-review`): a push after the review needs a new one. On `infra-github`, in any repository, the same review for a merge whose pull request changes a file under `.github/workflows/`, by its name or its previous name (`merge-workflow-review`). The guard reads the files of the pull request with its own token, each page; a read that fails, or fewer files than the pull request counts (GitHub lists 3000 at most), refuses (`github`). A `create_pull_request` whose `base` is not the default branch of the repository, letter for letter and with or without `refs/heads/`, or is not given; an `update_pull_request` that gives a `base` that is not the default branch (an update that leaves `base` out passes); a merge of a pull request whose base (`base.ref`) is not the default branch. A default branch or a base that GitHub does not give refuses too (`pr-base`). A check run of GitHub Actions (app 15368) counts only when its id is a job, of any attempt, of an Actions run on the head of the pull request; for a name of the expected list, a run of its workflow file and of one of its events, on the head branch. A commit status of GitHub Actions (creator github-actions[bot]) counts only for a status of the expected list whose `target_url` names a run of its workflow file and event, as [The expected list](#the-expected-list) says; a success needs that run completed with success. An Actions check run or status that does not count refuses when it is not green, and is otherwise left out: only the newest of those that count, by app and name or by context, is read, so it never hides another of the same name. Each check and status of the expected list needs one that counts and is green (`merge-check-origin`), and a head where none counts refuses (`merge-no-checks`). A check that a ruleset of the default branch requires from GitHub Actions, or from any app, with no entry in the list refuses (`merge-expected`). The guard reads the runs on the head, their jobs, a run that a status names, the statuses (each, not the combined status) and the rules of the default branch with its own token, each page; a read that fails refuses (`github`). One answer of the rules read is no failure: a private repository on a plan with no rulesets (GitHub Free) answers 403 with the message `Upgrade to GitHub Pro or make this repository public to enable this feature`. The guard reads a 403 or 404 with exactly that message (in any case, with or without the period) as no rules, since such a repository has no classic branch protection either, and logs it (`result=ok step=rules repository=<id> rulesets=not-on-plan`); the expected list still holds for it. Any other answer of the rules read refuses (`github`). Check runs of other apps, and the newest status of each context of other creators, are read as before. In a repository of the gate list (`gate-repositories.txt`, phase 2 of design 0011), a head with no `Merge gate` run of the reviewer App refuses (`merge-gate-missing`), and while an entry of that list does not resolve, each merge with no gate refuses (`gate-list-unresolved`). A green `Merge gate` run of the reviewer App (app 5740538, the merge check of design 0011) counts only with its record: one JSON object in its `output.text` with the format `merge-check/main-inputs/v1`, the default branch as `branch`, and `files` with the blob of the tier file `.github/merge-tiers.toml` (null refuses: the merge check never makes a green gate on a default branch with no tier file), at most 50 relative paths, each a blob SHA or null. No text, a text that is not one JSON object, another format (a gate made before the record has none) or another branch refuses (`merge-gate-record`). The guard then reads the default branch once (`git/ref/heads/<branch>`) and the folder of each file at that commit; a file whose blob is not the blob of the record (null for no file, and a folder is no blob) refuses (`merge-gate-stale`), while a newer commit with the same blobs does not. A read that fails refuses (`github`); a folder that is not there (404) means its files are not there. GitHub lists at most 1000 entries of a folder, so a file of the record in a bigger folder can be left out of the listing: the gate then reads as stale and the merge is refused, and stays refused while the folder is that big (fail closed). The folders of the record today hold far fewer (the root about 26, `.github/workflows` about 32). A head with no such gate is not refused by this (phase 1 of design 0011), and a gate that is not green already refuses as above |
| 4 | `create_or_update_file` with `allow_symlink_write` |
| 5 | `reviewers` or `assignees` that name anyone other than the owner. An `@` mention of another login or of a team in a title, body or message |
| 6 | An owner or repository that is not, letter for letter, the name that GitHub gives the repository |
| 7 | `actions_run_trigger` with a `method` other than `rerun_failed_jobs` or `rerun_workflow_run` (`rerun-method`); with any argument but `method`, `owner`, `repo` and `run_id` (`rerun-args`: the guard reads only these four, so an argument it does not read never reaches the server; the pinned server ignores a key in another case, but the guard does not lean on that); or with a `run_id` that is not a whole number above zero, or a run that is not of a `pull_request` event off the default branch of the repository (`rerun-run`). The guard reads the run with its own token |
| 8 | `sub_issue_write` with a `method` other than add, remove or reprioritize (`sub-issue-method`); with `replace_parent` other than absent or false (`sub-issue-replace-parent`); or a remove or reprioritize whose `sub_issue_id`, or `after_id` or `before_id` when given, is not a sub-issue of the parent issue (`sub-issue-not-child`). The guard reads the sub-issues of the parent with its own read token, and refuses when that read fails. An add may link an issue of any repository the token reaches, but only one with no parent, since GitHub refuses an add of an issue that has a parent: the accepted residual is that an issue with no parent can be put under a parent in an allowed repository. |

And by route: on `infra-github-ask`, a repository that is not on the ask
list. Each repository takes the writes of `infra-github`, so infra pushes a
branch and opens a pull request on the ask list as anywhere else; the list
only adds the review of the owner to a merge there (rule 3), since a merge
there releases an image or an action that tnwks-ops takes by automerge.
A merge card on `infra-github-ask` is the approval of the owner, so that
route needs no review.

On `/edit` the only tool is `edit_file`, and `edit_file` is on no other
path. The guard holds it to rules 1, 2, 5 and 6 as above, on any repository,
and also refuses:

- a `path` that is not plain (a leading `/`, a `.`, `..` or empty part):
  `edit-path`;
- a `sha` that is not 40 lower-case hex, or that is not the blob of the
  file at the branch: `edit-sha`;
- a file that is not a regular file, not UTF-8, or over 1 MiB, before or
  after the edits: `edit-file`;
- edits that do not apply (an old text that is not there exactly once,
  edits that overlap, more than 50) or that change nothing: `edit`.

Then it applies the edits with `apply_edits`, the same function as the
edit server, and scans the whole file that results for rule 1, not only the
text of the call. The edit server writes with `sha` as the base, so GitHub
refuses the write when the file changed after the guard read it.

The guard reads GitHub with the read token of the token job (the Secret
`github-guard-token`, as a file, so a new token takes effect at once):
the repository, the pull request, its check runs, its commit status and,
on the ask list, its reviews,
the workflow run of a rerun, the sub-issues of a parent issue (rule 8), the file of an edit,
and for a green `Merge gate`, the default branch and the folders of its record.
A read that fails refuses the write.

## The scanner

Rule 1 runs betterleaks on stdin, on the texts of the message joined into
one, with the config of tnwks-ops (`--config`): `app/betterleaks.toml`, a
copy of `.betterleaks.toml` at the root, which the config map puts beside
`guard.py` in `/app` (`GUARD_BETTERLEAKS_CONFIG` names another file). So
the guard has the rules and the allowlist of the secret scan of CI and of
the pre-commit hook. What differs is what each scans: CI the lines that a
commit adds, the guard each write whole. So a whole write of
`infrastructure/terraform/modules/aws/cognito.tf` was refused for lines
that CI never scans again once they are in: the line of the invitation
template of the user pool that holds the `{####}` placeholder, which
Cognito fills in, and the three lines that set the temporary password of a
user to the result of a `random_password` resource (generic-password finds
them; they are Terraform references, not values).

- Change `.betterleaks.toml` and the copy together:
  `observability/tests/test_write_guard_config.py` fails when they differ.
  A new config map rolls the guard, since the generator names it by its
  hash.
- An allowlist regex is checked against the line of the finding
  (`regexTarget = "line"`), and its own line must not be a finding: the
  guard scans the config whole too. Write the characters of the line that
  the rules key on as escapes (`\x20`, `\x3a`) or classes (`[d]`); the
  test checks that no regex matches its own line.
- The allowlist names the placeholder line and the reference lines whole,
  not a value in their place: a key form or a literal value there is still
  found, and no other line of `cognito.tf` is allowlisted.
- A config that is missing refuses each write (`rule=betterleaks`): the
  guard never scans with the rules of the image alone.

## The ask list

`app/ask-repositories.txt`: the repositories where a merge of infra needs
the approving review of the owner at the head (rule 3), or a card on
`infra-github-ask`. Each repository whose image or action tnwks-ops takes by automerge,
and, by the design, `app-repo-template` (11 on 2026-12-01, 14 on 2026-12-07, 12 on
2026-12-20, 5 on 2026-12-21). One `owner/name` a line, as tnwks-ops knows the repository.
`tnwks-agent-image`, the image infra runs, left the list on 2026-12-20
(design 0011 v1.3 of tnwks-coe): the review ruleset of its `main` asks for
the approving review of the reviewer App on the last push, `.github/CODEOWNERS`
sends its owner-only paths to the owner, and the gate list still asks for a
green `Merge gate`. Its image reaches infra only through a pin in tnwks-ops
that the owner merges, since Renovate no longer merges it (2026-12-17).
`github-workflows` left the list on 2026-12-20 too, with the same review
ruleset. Its actions, reusable workflows and Renovate presets, which
tnwks-ops takes by automerge, are all owner-only paths of its CODEOWNERS.
`REVIEWED` in `test_write_guard_ask_list.py` names each repository that
leaves the list this way, and the test fails when the root prod/github
gives one of them no review ruleset.
On 2026-12-21 the seven other public repositories left the list the same way:
`app-repo-template`, `tnwks-diagram-mcp`, `tnwks-git-gate`,
`tnwks-model-bridge`, `tnwks-sandbox-image`, `tnwks-vault-mcp` and
`tnwks-workflow-agents`. Outside the owner-only paths of their CODEOWNERS,
the approval of the reviewer App on a model yes is the control, so a change
there can reach tnwks-ops by the automerge of its image. The owner accepted
this on 2026-12-21. Only the private repositories stay on the list.
`tnwks-ski-planner` left the list on 2026-12-31. It is public but has no
review ruleset. Its ruleset `main` asks for a pull request and the status
`privacy / pr`, not for a review. The gate list is the control of the review
there: a merge of infra needs a green `Merge gate`, and the merge check sends
the owner-only paths of its tier file to the owner. The guard binds infra
only, so this is less than a review ruleset. `GATED` in the test names it, and the
test fails when it is not on the gate list.

- `observability/tests/test_write_guard_ask_list.py` derives the list from
  `.github/renovate/autoMerge.json5`, the `ghcr.io/it3e/*` images that the
  manifests and the JSON configs under `kubernetes/` pin (the OpenShell
  sandbox image of infra is in its `openclaw.json`), and the iT3E actions
  that the workflows pin. It fails when
  an automerged image has no source repository in its map, and when the
  list differs from the derived one. A new image of ours therefore needs a
  map entry and a list line in the same pull request.
- The guard matches each entry by the ID of the repository, which it reads
  at start and each hour. So an old name of a renamed repository, or a name
  in another case, is the same entry. While an entry does not resolve, the
  guard refuses each write on both routes, and logs the position of the
  entry only.

## The expected list

`expected-checks.txt`, beside the guard in its config map, names the workflow of each check and status that a ruleset requires from GitHub Actions, by repository (rule 3). GitHub Actions is the app of the job token of each workflow of a repository, so a workflow pushed on any branch can post a check run or a commit status of any name on the head of another pull request, and a ruleset that pins the app takes it. A line is `owner/repository | check or status | name | workflow file | events`. The events on the head are pull_request, pull_request_target and push: GitHub gives their run the head SHA and the head branch of the pull request, a pull_request_target run too, and the id of the check run of a job is the id of the job. A workflow_run runs on the default branch, so its jobs never go on the head; it is for a status only, with a sixth cell, the workflow file and event of the run on the head that starts it. A status of workflow_run counts when its `target_url` names a run of its workflow on the default branch, made after a completed run of the starting workflow on the head. GitHub gives no link from that run to the head it posted on, so a green status that names a successful run made for another head after that still counts: only a required check from an app that no workflow can act as closes that.

A line that does not parse, or a name twice in a repository, stops the guard. The names are the required checks of GitHub Actions in the rulesets of `infrastructure/terraform/environments/prod/github/main.tf`, and the tests fail when they differ, so a new required check of GitHub Actions takes its line in the same pull request; without it each merge in that repository refuses (`merge-expected`).

## The denylist

The Secret `write-guard-terms` (`app/secret.sops.yaml`) holds the same terms
as `.github/privacy-terms.sops.yaml`, in the opaque form of
`bin/privacy-check --encode`. `task privacy:sync` (or
`bin/privacy-terms guard`, for this Secret and its copy only) writes it
when it is missing or the terms differ, then copies the file byte for byte
to `run-receiver/app/secret-merge-check.sops.yaml` of the merge check
([merge-check.md](merge-check.md#the-privacy-terms)) when the bytes differ:
in `agents-workflows` the Secret is named `write-guard-terms` too, as the
sops MAC covers the name. The plain document goes to `bin/sops --encrypt` on stdin, with the
keys of the creation rule of `.sops.yaml` for its path, so it never touches
the disk, and the output must be encrypted and decrypt back to the same
terms before it replaces the file. A changed file goes into a
pull request, and Flux gives it to the guard. The guard reads it at start,
and Reloader restarts the guard when the Secret changes.
The read roles of infra read no Secret.

## The seal record

`GUARD_SEAL` is `on` in `app/deployment.yaml`. With `off` there is no endpoint, and
no rule for sealed files. It is the guard side of contract C8 of effort 0012 in
tnwks-coe. [seal.md](seal.md) has the side of the agent.
The seal plugin of the agent image encrypts a value into the files of a target,
and gives the guard the digest of each file.

The guard listens on a second port, 8081, for `POST /seal` only. The
plugin calls `http://write-guard.agents-infra.svc.cluster.local:8081/seal`:

- **The bearer** is the key `SEAL_TOKEN` of the Secret
  `write-guard-seal-token`, at least 32 characters, read at each call and
  compared in constant time. With no such Secret the guard still starts: it
  refuses each seal, and each other write goes on.
- **The body** is JSON, at most 64 KiB, with a closed schema: `version` (1),
  `request_id`, `action` (`seal`, `rotate` or `create`), `target`, `card_id`
  (a UUID, or null when the call needed no card) and 1 to 20 `files`
  (`path` and `sha256`).
- **The answer** is 200 with `{"request_id": "...", "result": "accepted"}`, after
  the digests are stored. A refusal is 403, or 409 for a request ID that came
  before with another body, with
  `{"request_id": "...", "result": "refused", "reason": "<code>"}`. The same
  request ID with the same body gets the same answer. A call with a wrong
  bearer, path or method gets 401, 404 or 405.

The guard reads the target list (`seal-targets.yaml`, beside the
`openclaw.json` of infra) and the paths from tnwks-ops at one commit of the
default branch. The reasons, as the plugin knows them:

| Reason | When |
| --- | --- |
| `bad-request` | the form of the call is wrong |
| `request-id-reused` | the request ID came before with another body |
| `unknown-target` | the target is not in the list |
| `path-not-a-copy` | a path is not a copy of the target |
| `copies-incomplete` | the files are not all the copies of the target |
| `path-not-on-main` | seal or rotate, and a path is not on the default branch |
| `path-on-main` | create, and a path is on the default branch |
| `approval-missing` | no card ID, and the domain is not infra, the target has `card: true`, or the action is create |
| `unavailable` | the list is not there or not whole, a read failed, the bearer file is not there, or the check took more than 12 seconds. The log has the detail |

The image of the guard has no YAML parser. The guard reads a small part of
YAML (block maps and lists, and lists and scalars in one line) and refuses the
rest, so quote a scalar that looks like a number, a date or a yes. A test
compares the reader with PyYAML, on the real list too.

**The store** holds the last 1000 seals, for 7 days, and as many refusals. In
`app/` it is in the memory of the guard, so a restart (a new version, a new
denylist, a move of the pod) drops them all: a sealed file that is not pushed
yet then needs a new seal, and for a typed value a new entry.
[The store of the records](#the-store-of-the-records) is the form that a
restart keeps.

**Rule 9.** A write of a sealed file to tnwks-ops is refused (`seal-digest`)
unless the sha256 of its bytes is the digest of a recent seal at the same
path. All sealed files of one call need the same request ID. A sealed file is
one with `.sops.` in its path; the policy file `.sops.yaml` at the root is not.
While the ID of tnwks-ops does not resolve, a sealed file is refused
(`seal-unresolved`). Rules 1 to 8 hold as before.

| Write path of infra | Rule 9 |
| --- | --- |
| `create_or_update_file` and `push_files`, on `infra-github` and `infra-github-ask` | yes |
| `edit_file`, on `infra-github-edit` | yes, on the file that results |
| a push through the git gate ([git-gate.md](git-gate.md)) | no: the gate does not call this guard |
| a branch create, a branch update, a merge | no: they carry no file; the merge check reads the files |

The merge check then decides on the bytes of the head: a sealed file leaves the
hard tier only with the proof of a seal in the records of this guard
([merge-check.md](merge-check.md#sealed-files)). Any other SOPS file goes to the
owner.

Port 8081 is in the Service, and only the Gateway pod of the infra agent reaches
it (`app/networkpolicy.yaml`). To turn the seal record off, set `GUARD_SEAL` to
`off`: the guard then has no endpoint, so each seal of the plugin fails.

### The store of the records

The Kustomize Component `seal-records/`, beside `app/`, holds the volume, the
settings and the network rule of this section and the next one. The kustomization
of the guard lists it. It is the guard side of contract C9 of effort 0012.

`GUARD_SEAL_STORE` names one file on a volume of its own (the claim
`write-guard-seals`). The guard writes the whole file at each accepted seal,
through a second file and a rename, before it answers the plugin. The file has
the call of each accepted seal (request ID, action, target, card ID, paths and
digests), its time and a number that only goes up. It has no part of a sealed
file, and no refusal: those stay in memory.

A volume is the form with the least rights: the guard gets no Kubernetes API
token, no role and no new address to call, and no other pod mounts the claim. A
ConfigMap or a table needs each of these. The cost: the claim is local to one
node, so the guard runs on that node only, and each rollout stops the old guard
before the new one starts. The gateway refuses each write in that time.

- **The limits** are 1000 records, 1 MiB and 7 days. The oldest record goes
  first, so no record outlives a newer one.
- **A store that is not whole is closed.** When the volume is not there, the
  file does not read, a write fails, or the file is not what this guard wrote
  last, then the guard takes no seal (`unavailable`), refuses each sealed file
  (`seal-store`) and gives no record, until a restart. Each other write goes on.
  The log has `step=seal-store` with `at=` `load`, `read`, `compare` or `write`.
- **To start again** with an empty store, delete the file (or the claim) and
  restart the guard. Each sealed file that is not merged then needs a new seal.
  Never put an old copy of the file back: the claim has no backup for that
  reason.

### The read of the records

With `GUARD_SEAL_READ` `on`, the guard listens on a third port, 8082, for
`GET /seals` only. It needs the seal record and a store, or the guard does not
start. The merge check reads
`http://write-guard.agents-infra.svc.cluster.local:8082/seals`
([merge-check.md](merge-check.md)).

- **The bearer** is the key `SEAL_READ_TOKEN` of the Secret
  `write-guard-seal-read-token`, at least 32 characters. It is not the bearer of
  the plugin: the guard gives no record when the two are the same. This port
  takes no write, and port 8081 does not take this bearer.
- **The answer** is 200 with `{"version": 1, "records": [...]}`, oldest first. A
  record has `seq` (the number), `at` (seconds, UTC), `request_id`, `action`,
  `target`, `card_id` and `files` (`path` and `sha256`).
- **A refusal** is 401 (`bearer`), 404 (`route`), 405 (`method`) or 503
  (`unavailable`: no bearer file, or a store that is closed).
- **The network rule** lets in the sandbox supervisors of `agents-workflows`. A
  supervisor has no label for its agent, so the bearer is what names the merge
  check: only its sandbox gets the provider that holds it, and the sandbox
  itself has a placeholder.

#### The bearer of the read

One made value is in two SOPS files, one for each namespace, with the same data
key `SEAL_READ_TOKEN`:

| File, under `kubernetes/apps/ai/agents/` | Object |
| --- | --- |
| `infra/write-guard/seal-records/secret-seal-read-token.sops.yaml` | `write-guard-seal-read-token` in `agents-infra` |
| `workflows/run-receiver/app/secret-seal-read-token.sops.yaml` | `workflow-seal-read-token` in `agents-workflows` |

The owner makes both at the workstation, in this repository. No value shows on
the screen, and the commands change no file when a step fails. The same commands
make a new value later:

```bash
(
  set +x -euo pipefail
  cd "$(git rev-parse --show-toplevel)"
  D=kubernetes/apps/ai/agents
  A=$D/infra/write-guard/seal-records/secret-seal-read-token.sops.yaml
  B=$D/workflows/run-receiver/app/secret-seal-read-token.sops.yaml
  T=$(mktemp -d)
  trap 'rm -rf "$T"' EXIT
  V=$(openssl rand -hex 32)
  [[ $V =~ ^[0-9a-f]{64}$ ]]
  seal() {
    printf 'apiVersion: v1\nkind: Secret\nmetadata:\n  name: %s\n  namespace: %s\ntype: Opaque\nstringData:\n  SEAL_READ_TOKEN: "%s"\n' "$2" "$3" "$V" |
      bin/sops encrypt --filename-override "$1" --input-type yaml --output-type yaml > "$T/$2.yaml"
    grep -q '^ *SEAL_READ_TOKEN: ENC\[' "$T/$2.yaml"
    [[ $(bin/sops decrypt --extract '["stringData"]["SEAL_READ_TOKEN"]' "$T/$2.yaml") == "$V" ]]
  }
  seal "$A" write-guard-seal-read-token agents-infra
  seal "$B" workflow-seal-read-token agents-workflows
  mv "$T/write-guard-seal-read-token.yaml" "$A"
  mv "$T/workflow-seal-read-token.yaml" "$B"
  echo "ok: 2 files, one value, both encrypted"
)
```

The guard reads its copy at each call. The providers job of the workflow agents
gives the other copy to the provider `seal-records` within 15 minutes; the read
answers 401 in between, and the merge check then passes no sealed file.

The guard starts with an empty store, so turn the store on when no sealed file
waits for its merge.

## Logs

One line for each refusal, with the tool, the ID of the repository and the
rule:

```text
write-guard result=refused tool=create_or_update_file repository=1 rule=default-branch
```

A read of GitHub that fails logs one more line first, with the path of the read and the HTTP status, or `timeout`, `invalid` (an answer that is not JSON) or `none` (no answer). The path has no query, and the owner, repository, branch and file are left out:

```text
write-guard result=refused step=github path=/repos/{owner}/{repo}/rules/branches/{branch} status=403
```

Never the text that matched, a term or a name. The rules in the log:
`privacy`, `secret`, `betterleaks` (the scanner failed, or its config is
missing), `default-branch`,
`merge-head`, `merge-no-checks`, `merge-checks`, `pr-base`, `merge-check-origin`, `merge-expected`,
`merge-gate-record`, `merge-gate-stale`, `merge-gate-missing`, `gate-list-unresolved`, `symlink`, `person`,
`mention`, `name`, `merge-owner-review`, `not-ask-list`, `ask-list-unresolved`,
`github` (a read failed), `token`, `tool`, `batch`, `json`, `partial`,
`size`, `repository`, `route`, `fault`, `rerun-method`, `rerun-args`,
`rerun-run`, `sub-issue-method`, `sub-issue-replace-parent`, `sub-issue-not-child`, and on `/edit` `edit-path`,
`edit-sha`, `edit-file`, `edit`. With the seal record on, also `seal-digest` and
`seal-unresolved`, with a store `seal-store`, and one line for each call of the seal endpoint: the request
ID, the action, the target, the card ID and the path and digest of each file, or
the status, the reason and the detail of a refusal. Never the bearer or a part of a file.

## Tests

- `observability/tests/test_write_guard.py`: each rule on a fake GitHub
  and a fake scanner, the routes and the ask list (a renamed repository, a
  name in another case), a list that does not resolve, the log, and the
  gateway config. In CI only: the pinned scanner with the flags and the
  config of the guard on a planted key form and on `cognito.tf` whole, and a lab of the gateway at its pin with the
  real config, the guard, a fake GitHub and a fake code host server (a
  clean write passes; a term after 8 KiB, a key form, a batch, a body above
  1 MiB, and a repository on the wrong route are refused and never reach
  the server; the guard never gets the key; a guard that is down refuses
  each write while the reads go on).
- `observability/tests/test_write_guard_seal.py`: [the seal record](#the-seal-record),
  off and on. In CI only: a dummy file that sops seals to an age key of the
  test passes the pinned scanner (OQ-001 of effort 0012).
- `observability/tests/test_write_guard_seal_records.py`: the store (a restart, a
  broken or missing file, the limits), the read and the Component.
- `observability/tests/test_github_edit.py`: the path `/edit`, with the edit
  server ([github-edit.md](github-edit.md)).
- `observability/tests/test_write_guard_config.py`: the config of the
  scanner ([The scanner](#the-scanner)): the copy equals `.betterleaks.toml`,
  each allowlist regex names the placeholder line only, and a missing config
  refuses. With a scanner on the PATH (or `BETTERLEAKS`): `cognito.tf` and
  the config pass whole, and a key form is found, also on the placeholder
  line and in place of a reference.
- `observability/tests/test_write_guard.py` also holds `expected-checks.txt` to the required checks of GitHub Actions in `main.tf`, and each workflow file of tnwks-ops in it to the repository.
- `observability/tests/test_write_guard_ask_list.py`: the derived list.
- `.github/scripts/test_privacy_terms.py`: the Secret of the denylist.

## The way back

Remove `./write-guard/ks.yaml` from `kubernetes/apps/ai/agents/infra/
kustomization.yaml`. Flux prunes the guard, and the write routes then
refuse each request. The reads go on.
