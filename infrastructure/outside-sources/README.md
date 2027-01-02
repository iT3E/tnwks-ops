# Outside sources

[`inventory.yaml`](inventory.yaml) lists what this repository takes from GitHub, in 13 classes. Each class has an id, its address patterns and the method of copy. The job that makes copies of outside sources will read this file.

The CI check [`outside-sources.py`](../../.github/scripts/outside-sources.py) reads each file that Git tracks. It fails when a file names a GitHub address that the inventory does not cover.

## Add a source

1. Run the check. It names the file, the line and the address in the form that the inventory uses. It needs `yq`.

   ```bash
   python3 .github/scripts/outside-sources.py
   ```

2. Put the address in the class that fits, below the method that can copy it. An image on GHCR needs no entry, because one pattern covers each image.
3. Write the pattern as narrow as you can: one repository, one chart or one release path. The check refuses a pattern that also covers sources that nobody listed.
4. Run the check again, and commit the inventory with the file that uses the source.

| The address is | Put it in |
| --- | --- |
| A source of a class | `classes`, below a method of `methods` |
| A source that stays without a copy | `not_copied`, with the files and a reason that says what stops, or does not stop, without GitHub |
| Not a source, for example an API group | `exclusions`, with a reason, and with the files when only some files hold it |

Use `not_copied` only for a source that no cluster, rebuild or restore needs. The check prints each entry with its reason on each run.

A new class also needs a case in [`test_outside_sources.py`](../../.github/scripts/test_outside_sources.py) and a change of the copy job. A new entry of `not_copied` also needs a case there.

## What the check finds

- Addresses of `github.com`, `ghcr.io`, `githubusercontent.com` and `github.io`, in each file.
- The `url` of each `HelmRepository`, on any host, because a domain of its own can point to GitHub Pages.
- Terraform providers and modules of the Terraform registry, and Homebrew taps in a Taskfile. Their files do not name GitHub, but the download comes from there.

`--list` prints each address with its class, file and line.

## What it cannot find

- An address that a program builds at run time, or that an outside file names.
- A chart repository that a playbook adds from a domain of its own. `02-cni-bootstrap.yml` adds `helm.cilium.io` this way, and the class `pages-charts` has it.
- An installer on another host that downloads from GitHub.

These installers were found on 2026-12-28 by a search of the playbooks, the Taskfiles and the scripts:

| Where | What it runs | What comes from GitHub | Does a class have it? |
| --- | --- | --- | --- |
| `04-flux-install.yml` | `https://fluxcd.io/install.sh`, only when the flux program is missing | The newest release of flux | Yes, `rebuild-tools`, at the version that Git pins |
| The role `windows_coral_detector` | `uv python install` | Python 3.9.25, from the python-build-standalone project | No. `windows-files` has uv, and not Python |
| `AnsibleTasks.yml`, task `init` | `uv sync` | Python from the same project, only when the machine has no Python 3.13 or later | No. `rebuild-tools` has uv, and not Python |
| `Taskfile.yml`, task `init` | `brew install` | The packages of Homebrew, from GitHub Packages | In part. `rebuild-tools` has age, flux, sops, task and uv, and not the other tools of the list |
| The role `qmd`, which is opt-in | An npm package that needs better-sqlite3 | A built file of better-sqlite3, from its GitHub release. Without it, npm builds the module from source | No |
