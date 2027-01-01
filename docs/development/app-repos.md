# App repos

The repos that hold application source and are deployed by this one follow
one standard: CI on every PR, Renovate, pre-commit hooks, Changie releases,
labels, and secret and privacy scanning. Two public repos keep it:

- [iT3E/app-repo-template](https://github.com/iT3E/app-repo-template), the
  Copier template. Its README is the reference for the standard: what a
  repo gets, how to create one, how updates reach the repos, and how the
  template is released.
- [iT3E/github-workflows](https://github.com/iT3E/github-workflows), what
  the repos run at CI time: the reusable workflows and the Renovate
  presets. Its README documents every workflow, its inputs and secrets,
  and how versions and pins work.

In short, each app repo keeps thin caller workflows pinned to a
github-workflows release (`uses:
iT3E/github-workflows/.github/workflows/<x>.yaml@<sha> # vX.Y.Z`), and
Copier manages the shared files (`.copier-answers.yml`). The template owns
that pin: a github-workflows release becomes a template release, and a
template release reaches every repo as a Renovate `copier update` PR,
labeled `renovate/template`, which that repo's CI tests and Renovate then
merges.

Releases flow here without a hand merge anywhere. A Renovate merge in an
app repo that changes what goes into the image (Go or Python dependencies,
the Dockerfile) releases a patch by itself (github-workflows'
`release.yaml`, `auto-fragment`); a person's PR releases through its own
Changie fragment. The release builds `:<version>`, and Renovate here opens
a PR for it that automerges behind Build Success, at every update type and
any time of day (the rule of our own images in
`.github/renovate/autoMerge.json5`,
[docs/operations/renovate.md](../operations/renovate.md)). The image of the
host server of main is the one that a person reviews, as the other MCP
servers are. The live site of the ski planner waits for a merge by hand, after
its dev site ([ski-dev.md](../apps/ski-dev.md)).

| Repo | Language | Image | Pinned here as |
| --- | --- | --- | --- |
| `iT3E/tnwks-packing-api` | Go | `ghcr.io/it3e/tnwks-packing-api` | `:<version>@sha256` (`kubernetes/apps/production/packing-api`) |
| the storefront API | Go | `ghcr.io/it3e/<repo>` | `:<version>@sha256` (`kubernetes/apps/production/things-api`) |
| `iT3E/tnwks-finance-sync` | Python | `ghcr.io/it3e/tnwks-finance-sync` | `:<version>@sha256` (`kubernetes/apps/production/finance-sync`) |
| `iT3E/tnwks-ski-planner` | Python | `ghcr.io/it3e/tnwks-ski-planner` | `:<version>@sha256` (`kubernetes/apps/ski-planner/app`) |
| `iT3E/tnwks-transcriber` | Python | `ghcr.io/it3e/tnwks-transcriber` | `:<version>@sha256` (`kubernetes/apps/production/transcriber`) |
| `iT3E/tnwks-transcriber-web` | Node (Angular) | `ghcr.io/it3e/tnwks-transcriber-web` | `:<version>@sha256` (`kubernetes/apps/production/transcriber`) |
| `iT3E/tnwks-model-bridge` | Node | `ghcr.io/it3e/tnwks-model-bridge` | `:<version>@sha256` (`kubernetes/apps/ai/model-bridge`) |
| `iT3E/tnwks-vault-mcp` | Node | `ghcr.io/it3e/tnwks-vault-mcp` | `:<version>@sha256` (`kubernetes/apps/ai/agents/finance/vault-server`) |

The image tags these pins rely on are part of the standard's contract
(github-workflows' `image.yaml`): `:main` and `:sha-<short>` from `main`
(repos answered `image_push_main: true`), `:<version>` and `:sha-<short>`
from `v*` tags, never `:latest`. Every deploy here pins a release,
`:<version>@sha256:<index digest>`, so Renovate can follow it; `:main` is
for trying a build, not for deploying. Don't change a pin's tag scheme here
without the template.

What stays here:

- The privacy denylist, `.github/privacy-terms.sops.yaml`. Every app repo
  (and the two public repos above) reads it from its `PRIVACY_TERMS`
  Actions secret. `task privacy:edit` here copies a changed list to every
  repository of the account that has that secret, found through the API
  (`bin/privacy-terms`); `task privacy:sync` here retries a failed copy. A
  new public repo gets the secret from the Deploy job "Privacy terms" once its
  name is in `privacy-terms-repos.txt` of the GitHub Terraform root; from then
  on edits here reach it. Every repo
  must read the secret the same way (one term per line, `#` comments, as
  `bin/privacy-check` does), since they all get the same value.
- The shared Renovate presets `commitMessage.json5`, `labels.json5` and
  `semanticCommits.json5`, which github-workflows' `renovate/default.json5`
  extends.
- `bin/privacy-check`: app-repo-template's `template/bin/privacy-check`
  (and github-workflows' copy) have the same matching. A change here is
  ported there and released.

Adding an app repo: follow "Create a new app repo" in the
app-repo-template README, then add it to the table above.
