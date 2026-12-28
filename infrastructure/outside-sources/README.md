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
| A source that no class fits | `gaps`, with the files and a reason. The check prints each gap on each run |
| Not a source, for example an API group | `exclusions`, with a reason, and with the files when only some files hold it |

A new class also needs a case in [`test_outside_sources.py`](../../.github/scripts/test_outside_sources.py) and a change of the copy job.

## What the check finds

- Addresses of `github.com`, `ghcr.io`, `githubusercontent.com` and `github.io`, in each file.
- The `url` of each `HelmRepository`, on any host, because a domain of its own can point to GitHub Pages.
- Terraform providers and modules of the Terraform registry, and Homebrew taps in a Taskfile. Their files do not name GitHub, but the download comes from there.

`--list` prints each address with its class, file and line.

## What it cannot find

- An address that a program builds at run time, or that an outside file names.
- A source on another host that sends the download to GitHub, except the kinds above.
