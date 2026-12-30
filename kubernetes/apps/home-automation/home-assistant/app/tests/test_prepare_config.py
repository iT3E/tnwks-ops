"""The one-time copy of the house content by scripts/prepare-config.sh, and the
layout that goes with it (docs/apps/home-assistant.md, "The house content").

The tests run the whole script against a scratch volume. The add-ons that it
installs are marked as installed, so nothing is downloaded. The house content
of git comes as a ConfigMap volume shows it: links into ..data."""

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

APP = Path(__file__).resolve().parents[1]
CONFIG = APP / "config"
SCRIPT = APP / "scripts/prepare-config.sh"
TEXT = SCRIPT.read_text()
VALUES = yaml.safe_load((APP / "helmrelease.yaml").read_text())["spec"]["values"]
INIT = VALUES["controllers"]["home-assistant"]["initContainers"]["prepare-config"]


def listed(name):
    return re.search(rf"^{name}=\(\n(.*?)^\)", TEXT, re.MULTILINE | re.DOTALL)[1].split()


FOLDERS, FILES = listed("house_folders"), listed("house_files")
HOUSE = FOLDERS + FILES
MARK = ".tnwks-house/copied"


def content(path):
    """The files below a folder, or the file, with their bytes."""
    if path.is_file():
        return path.read_bytes()
    return {str(f.relative_to(path)): f.read_bytes() for f in sorted(path.rglob("*")) if f.is_file()}


GIT = {p: content(CONFIG / p) for p in HOUSE}


def mounts():
    """(container, path, ConfigMap, subPath) of each ConfigMap mount."""
    for item in VALUES["persistence"].values():
        if item["type"] == "configMap":
            for container, places in item["advancedMounts"]["home-assistant"].items():
                for m in places:
                    yield container, m["path"], item["name"], m.get("subPath")


class PrepareConfig(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.volume, self.house, self.bin = (self.root / n for n in ("volume", "house", "bin"))
        for d in (self.volume, self.house, self.bin):
            d.mkdir()
        for path in FOLDERS:
            self.config_map(path)
        # The folders of the lovelace ConfigMaps hold infra.yaml too.
        for path in {str(Path(f).parent) for f in FILES}:
            self.config_map(path)
        self.env = {**INIT["env"], "HOUSE_SOURCE": str(self.house), "HOME": str(self.root),
                    "PATH": f"{self.bin}:{os.environ['PATH']}"}
        self.stub("curl", 'echo "curl: no download in this test" >&2; exit 9')
        self.installed()

    def config_map(self, path):
        folder = self.house / path
        version = folder / "..2026_12_30"
        shutil.copytree(CONFIG / path, version)
        (folder / "..data").symlink_to("..2026_12_30")
        for entry in version.iterdir():
            (folder / entry.name).symlink_to(f"..data/{entry.name}")

    def installed(self):
        found = re.findall(r'^install \S+ "\$\{(\w+)\}" \\\n\s+"\$\{config\}/(\S+)"', TEXT, re.MULTILINE)
        self.assertGreater(len(found), 5)
        for variable, path in found:
            (self.volume / path).mkdir(parents=True)
            (self.volume / path / ".tnwks-version").write_text(INIT["env"][variable] + "\n")
        connector = self.volume / "custom_components/xiaomi_cloud_map_extractor/connector"
        (connector / "vacuums").mkdir(parents=True)
        (connector / "__init__.py").write_text("if await asyncio.to_thread(self._should_get_map):\n")
        (connector / "vacuums/vacuum_roborock.py").write_text(
            "map_name = (await asyncio.to_thread(self._vacuum.map))[0]\n")

    def stub(self, name, body):
        (self.bin / name).write_text(f"#!/bin/bash\n{body}\n")
        (self.bin / name).chmod(0o755)

    def run_script(self, ok=True, **env):
        r = subprocess.run(["bash", str(SCRIPT), str(self.volume)], env={**self.env, **env},
                           capture_output=True, text=True, check=False)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        else:
            self.assertNotEqual(r.returncode, 0, r.stdout)
        return r.stdout + r.stderr

    def assert_from_git(self):
        self.assertTrue((self.volume / MARK).is_file())
        for path in HOUSE:
            self.assertEqual(content(self.volume / path), GIT[path], path)
        self.assertFalse((self.volume / ".tnwks-house/staged").exists())

    def kept(self):
        return content(self.volume / ".tnwks-house/kept")

    def test_a_fresh_volume_gets_the_house_content_as_plain_files_it_can_change(self):
        self.run_script()
        self.assert_from_git()
        self.assertEqual(self.kept(), {})
        for path in HOUSE:
            place = self.volume / path
            for f in [place, *place.rglob("*")]:
                self.assertFalse(f.is_symlink(), f)
                self.assertFalse(f.name.startswith(".."), f)
                self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o755 if f.is_dir() else 0o644, f)
                self.assertEqual(f.stat().st_uid, os.getuid(), f)
        self.assertTrue((self.volume / "custom_components/pacific_power_credits/translations/en.json").is_file())

    def test_what_infra_owns_is_not_copied_and_its_folders_are_there(self):
        self.run_script()
        for folder in ("lovelace/resources", "lovelace/dashboards"):
            self.assertEqual([f.name for f in (self.volume / folder).iterdir()], ["house.yaml"])
        self.assertEqual(list((self.volume / "dashboards-infra").iterdir()), [])
        self.assertEqual(list(self.volume.rglob("monitoring.yaml")), [])

    def test_a_later_start_keeps_each_change_on_the_volume(self):
        self.run_script()
        (self.volume / "dashboards/house.yaml").write_text("title: changed\n")
        (self.volume / "lovelace/resources/house.yaml").write_text("[]\n")
        (self.volume / "packages/new.yaml").write_text("{}\n")
        (self.volume / "packages/lights.yaml").unlink()
        shutil.rmtree(self.volume / "www/tnwks-security")
        want, mark = content(self.volume), (self.volume / MARK).stat()
        # And a change in git after the copy has no effect.
        (self.house / "packages/..data/robovac.yaml").write_text("from: git\n")
        out = self.run_script()
        self.assertIn("git is not read", out)
        self.assertEqual(content(self.volume), want)
        self.assertEqual((self.volume / MARK).stat().st_mtime_ns, mark.st_mtime_ns)
        # With no source too (the old pod spec, or git with no house content).
        self.run_script(HOUSE_SOURCE="")
        self.assertEqual(content(self.volume), want)

    def test_a_copy_that_stops_at_any_step_leaves_no_half_folder_and_ends_well_the_next_time(self):
        # Each file command counts itself, and number STOP kills the script,
        # before or after it did its work.
        for name in ("cp", "mv", "rmdir", "chmod"):
            real = shutil.which(name)
            self.stub(name, f'n=$(($(cat "$COUNT") + 1)); echo "$n" >"$COUNT"\n'
                            f'[[ "$n-$WHEN" == "$STOP-before" ]] && {{ kill -9 $PPID; exit 1; }}\n'
                            f'{real} "$@"; r=$?\n'
                            f'[[ "$n-$WHEN" == "$STOP-after" ]] && kill -9 $PPID\nexit $r')
        count = self.root / "count"
        clean = self.root / "clean"
        shutil.copytree(self.volume, clean)
        for path in FOLDERS:
            (clean / path).mkdir(parents=True)
        steps = None
        stop = 0
        while steps is None or stop <= steps:
            for when in ("before", "after"):
                shutil.rmtree(self.volume)
                shutil.copytree(clean, self.volume)
                count.write_text("0\n")
                env = {"COUNT": str(count), "STOP": str(stop), "WHEN": when}
                if stop == 0:
                    self.run_script(**env)
                    steps = int(count.read_text())
                    self.assertGreaterEqual(steps, 3 * len(HOUSE))
                    continue
                self.run_script(ok=False, **env)
                for path in HOUSE:
                    place = self.volume / path
                    if place.exists() and content(place):
                        self.assertEqual(content(place), GIT[path], (stop, when, path))
                if (self.volume / MARK).exists():
                    self.assertEqual((stop, when), (steps, "after"))
                self.run_script(**{**env, "STOP": "0"})
                self.assert_from_git()
                self.assertEqual(self.kept(), {}, (stop, when))
            stop += 1

    def test_an_empty_folder_of_the_old_mounts_is_replaced(self):
        for path in FOLDERS:
            (self.volume / path).mkdir(parents=True)
            # As the runtime makes a mount point: the user of the script has
            # no right to write in it.
            (self.volume / path).chmod(0o555)
        out = self.run_script()
        self.assertEqual(out.count("removed the empty folder"), len(FOLDERS))
        self.assert_from_git()
        (self.volume / "packages/new.yaml").write_text("{}\n")
        self.assertEqual(self.kept(), {})

    def test_other_content_with_no_mark_is_kept_and_not_in_use(self):
        old = self.volume / "packages"
        old.mkdir()
        (old / "old.yaml").write_text("mine: true\n")
        (self.volume / "lovelace/dashboards").mkdir(parents=True)
        (self.volume / "lovelace/dashboards/house.yaml").write_text("mine: true\n")
        out = self.run_script()
        self.assertEqual(out.count("had other content, kept in"), 2)
        self.assert_from_git()
        self.assertEqual({k.split("/", 1)[1]: v for k, v in self.kept().items()}, {
            "packages/old.yaml": b"mine: true\n", "lovelace/dashboards/house.yaml": b"mine: true\n"})

    def test_a_removed_mark_copies_git_again_and_keeps_the_content_of_the_volume(self):
        self.run_script()
        (self.volume / "dashboards/house.yaml").write_text("title: changed\n")
        (self.volume / MARK).unlink()
        self.run_script()
        self.assert_from_git()
        self.assertIn(b"title: changed\n", self.kept().values())

    @unittest.skipIf(os.getuid() == 0, "root may move each folder")
    def test_other_content_that_can_not_move_stops_the_start_and_stays(self):
        old = self.volume / "packages"
        old.mkdir()
        (old / "old.yaml").write_text("mine: true\n")
        # A folder of another user: a rename into another folder needs the
        # right to write in it.
        old.chmod(0o555)
        self.addCleanup(old.chmod, 0o755)
        out = self.run_script(ok=False)
        self.assertIn("packages has content that is not from git", out)
        self.assertEqual(content(old), {"old.yaml": b"mine: true\n"})
        self.assertFalse((self.volume / MARK).exists())

    def test_the_old_pod_spec_starts_with_the_new_script(self):
        (self.volume / "packages").mkdir()
        before = content(self.volume)
        env = {k: v for k, v in self.env.items() if k != "HOUSE_SOURCE"}
        subprocess.run(["bash", str(SCRIPT), str(self.volume)], env=env, check=True, capture_output=True)
        added = {k for k in content(self.volume) if k not in before}
        self.assertEqual(added, {"automations.yaml", "scripts.yaml", "scenes.yaml"})
        self.run_script()
        self.assert_from_git()

    def test_a_source_that_is_not_whole_changes_nothing(self):
        (self.volume / "packages").mkdir()
        shutil.rmtree(self.house / "dashboards")
        self.assertIn("dashboards is not there", self.run_script(ok=False))
        self.assertEqual(list((self.volume / "packages").iterdir()), [])
        self.assertFalse((self.volume / "dashboards").exists())
        self.assertFalse((self.volume / MARK).exists())


class Layout(unittest.TestCase):
    def test_the_init_container_gets_the_house_content_and_the_app_does_not(self):
        source = INIT["env"]["HOUSE_SOURCE"]
        want = {*FOLDERS, *(str(Path(f).parent) for f in FILES)}
        self.assertEqual({p for c, p, _, _ in mounts() if c == "prepare-config" and p != "/scripts"},
                         {f"{source}/{p}" for p in want})
        app = {p: s for c, p, _, s in mounts() if c == "app"}
        self.assertEqual(app, {
            "/config/configuration.yaml": "configuration.yaml",
            "/config/dashboards-infra": None,
            "/config/lovelace/resources/infra.yaml": "infra.yaml",
            "/config/lovelace/dashboards/infra.yaml": "infra.yaml",
        })
        for place in app:
            for path in HOUSE:
                self.assertFalse(f"{place}/".startswith(f"/config/{path}/"), place)

    def test_each_mount_shows_the_files_of_its_folder_in_git(self):
        generators = yaml.safe_load((APP / "kustomization.yaml").read_text())["configMapGenerator"]
        maps = {m["name"]: m["files"] for m in generators}
        for container, path, name, _ in mounts():
            if path == "/scripts":
                continue
            folder = Path(path).relative_to("/house" if container == "prepare-config" else "/config")
            if (CONFIG / folder).is_file():
                self.assertIn(f"config/{folder}", maps[name])
            else:
                self.assertEqual(sorted(maps[name]), sorted(
                    str(f.relative_to(APP)) for f in (CONFIG / folder).rglob("*") if f.is_file()))

    def test_the_cards_and_the_dashboards_are_the_ones_from_before_the_move(self):
        config = (CONFIG / "configuration.yaml").read_text()
        self.assertIn("  resources: !include_dir_merge_list lovelace/resources\n", config)
        self.assertIn("  dashboards: !include_dir_merge_named lovelace/dashboards\n", config)
        cards, dashboards = [], {}
        for name in ("house.yaml", "infra.yaml"):
            cards += yaml.safe_load((CONFIG / "lovelace/resources" / name).read_text())
            more = yaml.safe_load((CONFIG / "lovelace/dashboards" / name).read_text())
            self.assertFalse(set(more) & set(dashboards))
            dashboards.update(more)
        self.assertEqual({c["url"].split("?v=")[0] for c in cards}, {
            "/local/tnwks-kitchen/kitchen-cards.js", "/local/tnwks-security/person-alerts-card.js",
            "/local/advanced-camera-card/advanced-camera-card.js", "/local/kiosk-mode/kiosk-mode.js",
            "/local/xiaomi-vacuum-map-card/xiaomi-vacuum-map-card.js"})
        self.assertTrue(all(c["type"] == "module" and "?v=" in c["url"] for c in cards))
        self.assertEqual({k: (d["title"], d["icon"], d.get("require_admin")) for k, d in dashboards.items()}, {
            "home-security": ("Security", "mdi:cctv", None), "home-hub": ("Home", "mdi:home", None),
            "home-monitoring": ("Monitoring", "mdi:chart-timeline-variant", True),
            "kitchen-display": ("Wall display", "mdi:tablet-dashboard", None)})
        for d in dashboards.values():
            self.assertEqual(d["mode"], "yaml")
            self.assertTrue((CONFIG / d["filename"]).is_file(), d["filename"])

    def test_renovate_finds_the_version_of_each_third_party_card(self):
        """The cache-bust manager of .github/renovate.json5, run on its file, and
        the version that prepare-config.sh installs."""
        place = "/kubernetes/apps/home-automation/home-assistant/app/config/lovelace/resources/infra.yaml"
        (renovate,) = [p / ".github/renovate.json5" for p in [APP, *APP.parents] if (p / ".github/renovate.json5").is_file()]
        (block,) = re.findall(r'"managerFilePatterns": \[\s*("/kubernetes/apps/home-automation/[^\n]*")\s*\],\s*'
                              r'"matchStrings": \[\s*("[^\n]*")\s*\]', renovate.read_text())
        files, pattern = (json.loads(x) for x in block)
        self.assertRegex(place, files[1:-1])
        pattern = pattern.replace("(?<", "(?P<")
        text = (CONFIG / "lovelace/resources/infra.yaml").read_text()
        found = {m["depName"]: m["currentValue"] for m in re.finditer(pattern, text)}
        self.assertEqual(len(found), len(yaml.safe_load(text)))
        release = (APP / "helmrelease.yaml").read_text()
        for name, version in found.items():
            pin = re.search(rf"datasource=github-releases depName={re.escape(name)}\n\s*\w+_VERSION: (\S+)\n", release)
            self.assertEqual(pin[1].removeprefix("v"), version, name)
        self.assertNotIn("cache-bust", (CONFIG / "lovelace/resources/house.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
