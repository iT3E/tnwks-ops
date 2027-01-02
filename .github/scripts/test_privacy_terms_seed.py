"""Tests of privacy-terms-seed.py, with a stub of gh.

    python3 -m unittest discover -s .github/scripts -p 'test_privacy_terms_seed.py' -v
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).with_name("privacy-terms-seed.py")
TERMS = "made-up-term-one\nmade-up-term-two"
STUB = '''#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "world.json")) as f:
    world = json.load(f)
args = sys.argv[1:]
name = (args[1] if args[0] == "api" else args[4]).split("/")[2 if args[0] == "api" else 1]
repo = world.get(name)
def stop(code):
    sys.stderr.write("gh: made-up-term-one (HTTP %d)" % code)
    sys.exit(1)
if args[0] == "api":
    if repo is None:
        stop(404)
    if "/actions/secrets/" in args[1]:
        if repo["secret"] != 200:
            stop(repo["secret"])
        print("PRIVACY_TERMS")
    else:
        print(json.dumps([repo["private"], False], separators=(",", ":")))
else:
    if repo.get("refuse"):
        stop(403)
    with open(os.path.join(here, "set-" + name), "w") as f:
        f.write(sys.stdin.read())
'''


class Seed(unittest.TestCase):
    def seed(self, repos, world, terms=TERMS, token="made-up"):
        with tempfile.TemporaryDirectory() as folder:
            d = pathlib.Path(folder)
            (d / "gh").write_text(STUB)
            (d / "gh").chmod(0o755)
            (d / "world.json").write_text(json.dumps(world))
            (d / "repos.txt").write_text(repos)
            run = subprocess.run(
                [sys.executable, "-I", str(SCRIPT), "--gh", str(d / "gh"), "--repos", str(d / "repos.txt")],
                env={"PATH": os.environ["PATH"], "PRIVACY_TERMS": terms, "GH_TOKEN": token},
                capture_output=True, text=True, check=False)
            self.assertNotIn("made-up-term", run.stdout + run.stderr)
            done = {p.name[4:]: p.read_text() for p in d.glob("set-*")}
            return run.returncode, run.stdout, done

    def test_sets_only_the_missing_one(self):
        code, _, done = self.seed("# a comment\nnew  # why\nold\n", {
            "new": {"private": False, "secret": 404}, "old": {"private": False, "secret": 200}})
        self.assertEqual((code, done), (0, {"new": TERMS}))

    def test_private_is_refused_and_the_rest_is_done(self):
        code, out, done = self.seed("hidden\nnew\n", {
            "hidden": {"private": True, "secret": 404}, "new": {"private": False, "secret": 404}})
        self.assertEqual((code, done), (1, {"new": TERMS}))
        self.assertIn("private or archived", out)

    def test_unclear_answers_set_nothing(self):
        for world in ({}, {"new": {"private": False, "secret": 403}}):
            code, _, done = self.seed("new\n", world)
            self.assertEqual((code, done), (1, {}))

    def test_refused_write_fails(self):
        code, out, _ = self.seed("new\n", {"new": {"private": False, "secret": 404, "refuse": True}})
        self.assertEqual(code, 1)
        self.assertIn("HTTP 403", out)

    def test_empty_values_and_bad_names_stop_first(self):
        world = {"new": {"private": False, "secret": 404}}
        self.assertEqual(self.seed("new\n", world, terms=" \n")[::2], (1, {}))
        self.assertEqual(self.seed("new\n", world, token="")[::2], (1, {}))
        self.assertEqual(self.seed("new\nother/new\n", world)[::2], (1, {}))

    def test_the_real_list_is_valid(self):
        root = SCRIPT.parents[2]
        listed = root / "infrastructure/terraform/environments/prod/github/privacy-terms-repos.txt"
        found = [x for x in (line.split("#")[0].strip() for line in listed.read_text().splitlines()) if x]
        self.assertEqual(len(found), len(set(found)))
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()
