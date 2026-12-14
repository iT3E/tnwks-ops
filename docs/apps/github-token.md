# The token job of the App of the main agent

A CronJob in `agents-main` that makes an installation token of the App of
the main agent each 30 minutes and writes it into one Secret, which the
proxy of the code host server reads (Design Doc of effort 0003, section
4.2.6, "The credential of the code host server"; task 6.20). The private
key of the App stays in the pod of this job. The code host server, the
gateway and the agent never hold it (R2). In the read step the token has
read rights only; the write step widens one env var of the CronJob.

**Listed with the key.** `kubernetes/apps/ai/agents/main/kustomization.yaml`
lists `./github-token/ks.yaml` only with the key: the owner runs
[the key step](#the-key), and the same pull request lists the folder.
The proxy of the code host server reads the token of this job
([mcp-gateway.md](mcp-gateway.md), "The read servers of main"), and its
Kustomization depends on the one of this job.

Manifests: `kubernetes/apps/ai/agents/main/github-token/`.

## Pieces

| Piece | Where |
| --- | --- |
| CronJob | `github-token`, at minutes 13 and 43, `scripts/github_token.py` in the pinned Python image (it has `openssl`) |
| The key | Secret `main-github-app`, key `private-key.pem`, in `app/secret.sops.yaml`, mounted as a file in the job only (mode 0440) |
| The token | Secret `github-mcp-app-token`, key `GITHUB_MCP_TOKEN`, in `app/secret-token.yaml`. Flux makes it once with the placeholder `pending` (`kustomize.toolkit.fluxcd.io/ssa: IfNotPresent`) and never writes it again, so the job owns its data |
| Account | `github-token`: `update` on the Secret `github-mcp-app-token` by name, and nothing else |
| Network policy | `github-token`: out to `api.github.com` on 443, to the API server, and DNS for that one name. Nothing comes in |

## A run

1. A JWT of the App, signed by `openssl` with the key file, that lives 10
   minutes at most (its start is one minute back, for clock skew). The
   script never reads the key.
2. The installation of the App on the ops repository. When it has less
   than the token asks for, the run fails. When it has more than the
   permissions of the App by the design (`GITHUB_APP_INSTALLED`: Metadata
   read, Contents write, Pull requests write, Actions read, Issues read
   and write; D138, D140), or more repositories, the run logs
   `github-token result=drift what=<what>` and goes on: the token stays
   narrow. `MainGithubAppDrift` fires on it.
3. One installation token for the ops repository only, with exactly the
   permissions of `GITHUB_APP_PERMISSIONS`. In the read step that is each
   of the five, read only (Design Doc, section 4.2.6). The write step
   widens this one value, never above `GITHUB_APP_INSTALLED`. The run
   fails when the token that comes back has other permissions, another
   repository, or a life of more than one hour.
4. An update of the Secret `github-mcp-app-token`, with no read first. A
   PUT replaces the labels, so the body carries the two owner labels of
   Flux: a prune of the Kustomization still removes the Secret.

One line for each run:

- `github-token result=ok secret=github-mcp-app-token expires=<time>`
- `github-token result=failed step=<config|jwt|installation|token|secret> <reason>`

The line never holds the token, the key or the body of an answer.

A failed run fails its Job, and `AgentPlatformCronJobFailed` fires. No
good run in 35 minutes fires `MainGithubTokenStale`, and a drift line fires
`MainGithubAppDrift` ([the runbook](agent-platform-runbook.md#maingithubtokenstale)).
The last token stays in the Secret, valid for at least 30 minutes after the
last good run. Run it now with
`kubectl -n agents-main create job --from=cronjob/github-token github-token-now`.

## The job of infra

`kubernetes/apps/ai/agents/infra/github-token/` holds the job of the infra
agent (Design Doc of effort 0007, section 5.11; ADR-049). It is the job of
main, with these differences:

- **Its own App.** The App of infra, App ID `6002650`, with its own key in
  the Secret `infra-github-app`.
- **Each repository of the installation.** The App is installed on each
  repository of the account, and the token asks for no repository list,
  so it reaches each of them. The run fails when the token comes back for
  another repository selection than the installation has
  (`repositories=not-as-installed`).
- **Two tokens.** Two containers run the same script, each with its own
  permissions and Secret:

  | Container | Secret, key | Permissions |
  | --- | --- | --- |
  | `token` | `github-mcp-app-token`, `GITHUB_MCP_TOKEN` | Write on Contents, Pull requests, Issues, Actions and Workflows, for the writes of the routes `infra-github` and `infra-github-ask`, which the write guard checks first ([write-guard.md](write-guard.md)); the guard holds Actions to the rerun of a pull request run. Workflows write lets infra push a workflow file on a branch; the guard refuses the merge of such a pull request without the review of the owner at its head (`merge-workflow-review`). Read on Metadata, Checks and Commit statuses |
  | `guard-token` | `github-guard-token`, `GITHUB_GUARD_TOKEN` | Read on Metadata, Contents, Pull requests, Actions, Checks, Commit statuses and Issues: the write guard reads the name and default branch of a repository, a pull request and its checks, the workflow run of a rerun, and the sub-issues of an issue |

- **The ceiling of drift** (`GITHUB_APP_INSTALLED`): the permissions the
  owner installed the App with, kept on purpose (Design Doc of effort
  0007, section 4.2.8), and Workflows write, which the owner granted after
  the guard rule `merge-workflow-review`. A normal run logs no drift; more is drift
  (`github-token result=drift what=permissions`), and
  `InfraGithubAppDrift` fires. The tokens ask for less.
- **Alerts:** `InfraGithubTokenStale` and `InfraGithubAppDrift`, the rules
  of main for `agents-infra`.
- **Tests:** `observability/tests/test_infra_github_token.py`. They run the
  script against the fake API of the main tests, check both containers and
  the account of the two Secrets, and hold the script to the script of
  main, line by line, except for the repositories of the token.

## The key

The key of the App enters once, at the terminal of the owner. It stays out
of each transcript of a lead or agent session, each log and each argument.
It is not out of reach of the Linux user that runs the script: that user
reads the age key too, which is the trust model of each encrypted value of
this repository.

The owner downloads a private key of the App from its settings at the code
host, to a place that the account of the distro can read, then runs, from
the root of a clean checkout of the commit that the lead names (`git
status` clean, `git log -1` that commit):

```bash
bin/main-app-key --app-id <the ID of the App> <path of the .pem>
```

- It checks the file with `openssl`: an RSA private key of 2048 bits or
  more, with no passphrase. It prints a flag only.
- It puts the key into `app/secret.sops.yaml` in the editor step of
  `bin/sops`, so the key is never an argument, an env var or a line of
  output. It reads the key back through `bin/sops -d --extract` in a pipe,
  compares it with the file, and prints a flag only.
- It sets the ID of the App (no secret) in `app/cronjob.yaml`.
- Its last line tells the owner to delete the download.

Each stop before the write leaves the files as they were. Each stop after
sops wrote the file (`read-back=differs`, `encrypted=no`) puts back the
bytes of the old encrypted file, or removes a new one, so the Secret and
the CronJob stay as they were. A key file that the user can not read stops
with `key file read=denied`.

A file that holds a key stays as it is. `--replace` puts a new key in its
place, for a new key of the App. Then the owner deletes the old key in the
settings of the App.

The owner deletes each copy of the `.pem` for good (not only to a trash).
A run that is cut in the editor step can leave the clear temporary file of
sops in a new folder under `$TMPDIR` (or `/tmp`): delete it too.

## After the listing

The listing adds a child of the class with the admission policy at Deny.
Flux applies the lists (`flux-admission`) and the new child
(`cluster-apps`) at the same new revision, and nothing orders the two.
Read `flux-admission` and then `cluster-apps` Ready at the commit of the
merge. If `cluster-apps` reports a refusal of `flux-child-scope` for
`agents-main-github-token`, it applies at its next run, in 30 minutes at
most (its interval, with no retry interval), and nothing is lost: the
code host server still reads its stopgap token until its own switch. In
that time the CronJob is absent, so `MainGithubTokenStale` fires after 5
minutes (its clause `absent()`). It ends by itself when the child applies:
do not chase it. The short cut, which is a write and ends it sooner: when
`flux-admission` is Ready at the commit of the merge,
`flux -n flux-system reconcile kustomization cluster-apps`.

Then, read only:

| Read | Pass rule |
| --- | --- |
| `flux -n flux-system get kustomization flux-admission` | Ready at the commit of the merge |
| `flux -n flux-system get kustomization cluster-apps` | Ready at the commit of the merge, after `flux-admission` |
| `flux -n flux-system get kustomization agents-main-github-token` | Ready, at the commit of the merge |
| `kubectl -n agents-main get cronjob github-token` | Present, not suspended |
| The first run at minute 13 or 43, or one made with `create job --from` | The line `github-token result=ok` and no `result=drift` line |
| `ALERTS{alertname=~"MainGithubTokenStale\|MainGithubAppDrift"}` | None firing after the first good run |

## The way back

- **Stop the tokens at once:** the owner deletes the private key in the
  settings of the App, or suspends the installation. Each token that the
  job made then stops working within one hour at most, and the next run
  fails.
- **Take the job out:** first the code host server, which needs its
  token; then the line `./github-token/ks.yaml`, its row of `AI_SCHEDULES`
  in `observability/inventory.py` (then `observability/generate.py` and
  `classlist.py write`), and the two rules `MainGithubTokenStale` and
  `MainGithubAppDrift` with their rule tests: the stale rule fires when the
  CronJob is gone. Flux prunes the CronJob,
  the account and the two Secrets.

## Tests

`observability/tests/test_main_github_token.py` runs `bin/main-app-key` in
a copy of its files with a fake sops and throwaway keys, and checks that
no line of the key reaches the output, an argument or an env var. It runs
the script of the job against a fake API of the code host, which checks
the signature of the JWT, and a fake API server. Each check of a run has a
case that fails. It also reads the manifests: the permissions, the
schedule, the one account and Secret, the policy, and the listing with the
key.
