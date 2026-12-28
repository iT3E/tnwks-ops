"""The in place move of the household onto its shares, and its way back
(tnwks-coe effort 0017).

The shares hold notes before the move, and no step may change one. The stop
tests put a shim in front of each command that writes. It kills the script
after the Nth call, or in the middle of the Nth copy, for each N until a run
ends, so each point between two writes is a stop. After a stop the notes are
whole, and a rerun ends in the same tree as a run with no stop.
"""
import copy
import os
import re
import shutil
import stat
import subprocess
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "kubernetes/apps/ai/agents/shared/scripts"
EXPORTS = {"coordinator": "10.5.0.3:/vault-main", "finance": "10.5.0.3:/vault-finance",
           "health": "10.5.0.3:/agents-household-health"}
SENTINEL = ".openshell-initialized"
INFO = ".tnwks-workspace-moved"
MIRROR = ".tnwks-mirror-start"
WRITERS = ("cp", "mv", "rm", "mkdir", "chmod")

SHIM = """#!/bin/sh
if [ "$STOP_HOW" = half ] && [ NAME != cp ]; then exec REAL "$@"; fi
n=$(($(cat "$SHIM_DIR/count") + 1))
echo "$n" > "$SHIM_DIR/count"
if [ "$n" -eq "$STOP_AT" ]; then
  REAL "$@"
  if [ "$STOP_HOW" = half ]; then
    for last in "$@"; do :; done
    if [ -f "$last" ] && [ ! -L "$last" ]; then printf cut > "$last"; fi
  fi
  # Every process of the script, as the stop of a container.
  top=$(cat "$SHIM_DIR/top")
  up=$PPID
  all=
  while [ "$up" != "$top" ] && [ "$up" -gt 1 ]; do
    all="$all $up"
    up=$(sed 's/.*) . \\([0-9]*\\) .*/\\1/' "/proc/$up/stat")
  done
  kill -9 "$top" $all
  exit 1
fi
exec REAL "$@"
"""

def tree(folder: Path) -> dict:
    """Each path of a folder with its kind and content; no link is followed."""
    out = {}
    for base, dirs, files in os.walk(folder):
        for name in dirs + files:
            p = Path(base) / name
            key = str(p.relative_to(folder))
            if p.is_symlink():
                out[key] = ("link", os.readlink(p))
            elif p.is_dir():
                out[key] = ("dir",)
            elif not p.is_file():
                out[key] = ("special",)
            else:
                out[key] = ("file", p.read_text(), p.stat().st_mode & 0o777)
    return out


class House:
    def __init__(self, tmp: Path, agents=tuple(EXPORTS), fill=None, small=False):
        tmp.mkdir(parents=True, exist_ok=True)
        tmp.chmod(0o700)
        self.agents = agents
        self.place(tmp)
        for d in (self.shares, self.state, self.bin, self.shim):
            d.mkdir(parents=True)
        # A real sync of the whole host for each stop would take minutes.
        self.command(self.bin / "sync", "#!/bin/sh\nexit 0\n")
        for name in WRITERS:
            self.command(self.shim / name, SHIM.replace("REAL", shutil.which(name)).replace("NAME", name))
        self.point()
        for a in agents:
            self.fill(a, small)
        if fill:
            fill(self)
        self.notes = {a: tree(self.share(a)) for a in agents}
        self.old = {a: tree(self.workspace(a)) for a in agents}

    def place(self, tmp):
        self.tmp = tmp
        self.data = tmp / "data"
        self.shares, self.state = tmp / "shares", self.data / "state"
        self.bin, self.shim = tmp / "bin", tmp / "shim"
        self.mounts = tmp / "mounts"
        self.env = dict(os.environ, SHARES=str(self.shares), STATE=str(self.state), RECORDS=str(self.data),
                        MOUNTS=str(self.mounts), SHIM_DIR=str(self.shim), PATH=f"{self.bin}:{os.environ['PATH']}")
        self.specs = [f"{a}={EXPORTS[a]}" for a in self.agents]

    def point(self):
        """The files that name a path of the house."""
        self.mounts.write_text("".join(f"{EXPORTS[a]} {self.share(a)} nfs4 rw,vers=4.1 0 0\n" for a in self.agents))

    def twin(self, tmp):
        """The same house in another folder."""
        shutil.copytree(self.tmp, tmp, symlinks=True)
        house = copy.deepcopy(self)
        house.place(tmp)
        house.point()
        return house

    @staticmethod
    def command(path, text):
        path.write_text(text)
        path.chmod(0o755)

    def share(self, a):
        return self.shares / a

    def workspace(self, a):
        return self.state / f"workspace-{a}"

    def lists(self, a):
        return self.data / ".tnwks-share-move" / a

    def fill(self, a, small):
        share, ws = self.share(a), self.workspace(a)
        (share / "Notes").mkdir(parents=True)
        (share / "Notes/one.md").write_text(f"note of {a}\n")
        (share / "A note.md").write_text("in the root\n")
        (share / ".obsidian").mkdir()
        (share / ".obsidian/app.json").write_text("{}")
        (share / "to a note").symlink_to("Notes/one.md")
        (ws / "memory").mkdir(parents=True)
        (ws / "memory/2026-12-20.md").write_text("day\n")
        (ws / "memory/open.md").symlink_to("2026-12-20.md")
        (ws / "AGENTS.md").write_text(f"agents {a}\n")
        (ws / "run me.sh").write_text("#!/bin/sh\n")
        (ws / "run me.sh").chmod(0o750)
        if small:
            return
        (ws / "-dash").write_text("dash\n")
        (ws / "empty").mkdir()
        (ws / "gone").symlink_to("/no/such/target")
        (ws / ".git").mkdir()
        (ws / ".git/HEAD").write_text("ref\n")

    def run(self, script, *args, stop=None, env=None):
        full = dict(self.env, **(env or {}))
        command = ["sh", str(SCRIPTS / script), *args]
        if stop:
            (self.shim / "count").write_text("0")
            full.update(STOP_AT=str(stop[0]), STOP_HOW=stop[1], PATH=f"{self.shim}:{full['PATH']}")
            command = ["sh", "-c", 'echo $$ > "$SHIM_DIR/top"; exec "$@"', "sh", *command]
        return subprocess.run(command, env=full, capture_output=True, text=True, timeout=120, check=False)

    def guard(self):
        """The record of the guard of mode mirror (sandbox-guard.sh)."""
        (self.data / MIRROR).write_text("2026-12-27T18:00:00Z\n")

    def remote(self):
        """The guard of mode remote passed: no record is left, and the gateway
        runs on the shares."""
        (self.data / MIRROR).unlink()

    def move(self, **kw):
        return self.run("share-move.sh", "in-place", *self.specs, **kw)

    def back(self, **kw):
        return self.run("share-back.sh", "in-place", *self.specs, **kw)

    def assert_notes(self):
        for a in self.agents:
            now = tree(self.share(a))
            assert {k: now.get(k) for k in self.notes[a]} == self.notes[a], a

    def assert_moved(self):
        self.assert_notes()
        for a in self.agents:
            now = tree(self.share(a))
            want = {k: v for k, v in self.old[a].items() if k.split("/")[0] != ".git"}
            assert {k: now.get(k) for k in want} == want, a
            assert set(now) == set(want) | set(self.notes[a]) | {INFO, SENTINEL}, a
            assert now[SENTINEL][1] == "initialized"
            assert tree(self.workspace(a)) == self.old[a], a

    def everything(self):
        return tree(self.shares), tree(self.data)


def ok(result):
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def kept(house, a):
    """The kept files of an agent: the contents of each path, of every run."""
    out = {}
    for folder in (house.state / ".tnwks-replaced").glob(f"{a}-*"):
        for k, v in tree(folder).items():
            if v[0] != "dir" and not k.endswith(".partial"):
                out.setdefault(k, set()).add(v[1])
    return out


def kept_files(house):
    return {k: v for k, v in tree(house.state).items() if k.startswith(".tnwks-replaced/")}


def assert_kept(house, before):
    """No run changed a kept file of an earlier run."""
    now = kept_files(house)
    assert {k: now.get(k) for k in before} == before


def opened(folder):
    """A read only folder can not be removed."""
    for base, dirs, _ in os.walk(folder):
        for name in dirs:
            if not (Path(base) / name).is_symlink():
                (Path(base) / name).chmod(0o755)


def every_stop(tmp_path, prepare, action, after, hows=("after", "half")):
    """Prepares a house, stops the action at each of its points in a twin of
    that house, and calls after with each twin."""
    first = House(tmp_path / "house", agents=("coordinator", "finance"), small=True)
    prepare(first)

    def one(how, n):
        house = first.twin(tmp_path / f"{how}-{n}")
        result = action(house, (n, how))
        if int((house.shim / "count").read_text()) < n:
            ok(result)
            return False
        assert result.returncode != 0, result.stdout + result.stderr
        after(house)
        opened(house.tmp)
        shutil.rmtree(house.tmp)
        return True

    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        for how in hows:
            stopped, whole = 0, True
            while whole:
                part = list(pool.map(partial(one, how), range(stopped + 1, stopped + 17)))
                stopped, whole = stopped + sum(part), all(part)
            assert stopped > 2, "the shim saw too few writes"


# The move.

def test_the_move_copies_the_workspaces_and_keeps_every_note(tmp_path):
    house = House(tmp_path)
    house.guard()
    ok(house.move())
    house.assert_moved()
    house.remote()
    # Later starts in mode remote.
    before = house.everything()
    assert ok(house.move()).stdout.count("result=skipped reason=done") == 3
    assert house.everything() == before


def test_the_lists_say_what_is_a_note(tmp_path):
    house = House(tmp_path)
    house.guard()
    ok(house.move())
    for a in house.agents:
        assert sorted((house.lists(a) / "notes").read_text().splitlines()) == \
            [".obsidian/app.json", "A note.md", "Notes/one.md", "to a note"]
        assert sorted((house.lists(a) / "copy").read_text().splitlines()) == \
            ["d empty", "d memory", "f -dash", "f AGENTS.md", "f gone", "f run me.sh"]


def test_a_stop_at_each_point_of_the_move_and_a_rerun(tmp_path):
    def after(house):
        house.assert_notes()
        assert (house.data / MIRROR).exists()
        # The lists of every agent are there before the first copy.
        if any(set(tree(house.share(a))) - set(house.notes[a]) for a in house.agents):
            assert all((house.lists(a) / x).exists() for a in house.agents for x in ("notes", "copy"))
        ok(house.move())
        house.assert_moved()

    every_stop(tmp_path, House.guard, lambda h, stop: h.move(stop=stop), after)


def test_the_move_and_the_way_back_never_reset_a_sandbox(tmp_path):
    """Only the guard of the start resets a sandbox: a reset here would go past its state file."""
    house = House(tmp_path, small=True)
    log = tmp_path / "sandbox-calls"
    for command in (house.bin / "openshell", tmp_path / "reset.sh"):
        house.command(command, f'#!/bin/sh\necho "$0 $*" >> "{log}"\n')
    house.env["RESET_SCRIPT"] = str(tmp_path / "reset.sh")
    house.guard()
    ok(house.move())
    ok(house.move())
    house.guard()
    ok(house.back())
    ok(house.move())
    assert not log.exists(), log.read_text()


def test_with_no_mirror_record_nothing_is_copied(tmp_path):
    house = House(tmp_path)
    before = house.everything()
    result = house.move()
    assert result.returncode == 1 and result.stderr.count("reason=no-mirror-record-and-not-done") == 3
    assert house.everything() == before
    house.guard()
    ok(house.move())
    house.remote()
    (house.lists("finance") / "done").unlink()
    result = house.move()
    assert result.returncode == 1 and result.stderr.count("agent=finance result=failed") == 1


def test_the_marker_on_the_share_decides_nothing(tmp_path):
    house = House(tmp_path)
    for a in house.agents:
        (house.share(a) / INFO).write_text("an agent wrote this\n")
    house.guard()
    ok(house.move())
    house.assert_moved()
    house.remote()
    (house.share("health") / INFO).unlink()
    (house.share("health") / SENTINEL).unlink()
    before = house.everything()
    ok(house.move())
    assert house.everything() == before


@pytest.mark.parametrize("kind", ["file", "folder", "dead link", "in a folder", "file for a folder"])
def test_a_clash_of_the_last_agent_stops_every_agent_before_a_write(tmp_path, kind):
    house = House(tmp_path)
    share = house.share("health")
    names = ["AGENTS.md"]
    if kind == "file":
        (share / "AGENTS.md").write_text("a note\n")
        (share / "gone").write_text("a note\n")
        names = ["AGENTS.md", "gone"]
    elif kind == "folder":
        (share / "AGENTS.md").mkdir()
    elif kind == "dead link":
        (share / "AGENTS.md").symlink_to("/no/such/target")
    elif kind == "in a folder":
        (share / "memory").mkdir()
        (share / "memory/2026-12-20.md").write_text("day\n")
        names = ["memory/2026-12-20.md"]
    else:
        (share / "memory").symlink_to("Notes")
        names = ["memory"]
    (house.share("finance") / "memory").write_text("a note\n")
    house.guard()
    before = house.everything()
    result = house.move()
    assert result.returncode == 1
    for name in names:
        assert re.search(rf"agent=health clash share=\w+ workspace=\w+ {re.escape(name)}\n", result.stdout)
    sides = {"file": "share=file workspace=file", "folder": "share=folder workspace=file",
             "dead link": "share=link workspace=file", "in a folder": "share=file workspace=file",
             "file for a folder": "share=link workspace=folder"}[kind]
    assert f"agent=health clash {sides} {names[0]}\n" in result.stdout
    assert "agent=finance clash share=file workspace=folder memory\n" in result.stdout
    assert result.stdout.count(" clash ") == len(names) + 1
    assert result.stderr.count("reason=clash") == 2
    assert house.everything() == before


def test_a_note_that_came_after_a_stop_is_a_clash_when_it_is_not_on_the_copy_list(tmp_path):
    house = House(tmp_path)
    house.guard()
    ok(house.move())
    (house.share("finance") / "New.md").write_text("a new note\n")
    (house.workspace("finance") / "New.md").write_text("of the workspace\n")
    before = house.everything()
    for _ in range(2):
        result = house.move()
        assert result.returncode == 1 and "agent=finance clash share=file workspace=file New.md\n" in result.stdout
        assert house.everything() == before


def test_a_git_folder_in_both_is_no_clash_and_is_not_copied(tmp_path):
    house = House(tmp_path)
    (house.share("coordinator") / ".git").mkdir()
    (house.share("coordinator") / ".git/HEAD").write_text("of the notes\n")
    house.notes["coordinator"] = tree(house.share("coordinator"))
    house.guard()
    ok(house.move())
    house.assert_moved()
    house.guard()
    ok(house.back())
    house.assert_moved()


@pytest.mark.parametrize("line", ["", "10.5.0.3:/other {} nfs4 rw 0 0\n", "/dev/sda1 {} ext4 rw 0 0\n"])
def test_a_missing_mount_stops_every_step_before_a_write(tmp_path, line):
    house = House(tmp_path)
    good = house.mounts.read_text()
    broken = "".join(good.splitlines(keepends=True)[:2]) + line.format(house.share("health"))
    house.guard()
    before = house.everything()
    house.mounts.write_text(broken)
    result = house.move()
    assert result.returncode == 1 and "agent=health result=failed reason=no-mount" in result.stderr
    assert house.everything() == before
    house.mounts.write_text(good)
    used(house)
    house.guard()
    before = house.everything()
    house.mounts.write_text(broken)
    assert "agent=health result=failed reason=no-mount" in house.back().stderr
    assert house.everything() == before


@pytest.mark.parametrize("case, reason", [
    ("reserved", "reserved-name"), ("sentinel", "reserved-name"), ("fifo", "special-file"),
    ("newline", "name-with-a-newline-or-backslash"), ("backslash", "name-with-a-newline-or-backslash"),
    ("no workspace", "unreadable-workspace"), ("link", "unreadable-workspace"),
])
def test_a_workspace_that_can_not_be_moved_stops_before_a_write(tmp_path, case, reason):
    house = House(tmp_path)
    ws = house.workspace("health")
    if case == "reserved":
        (ws / INFO).write_text("")
    elif case == "sentinel":
        (ws / SENTINEL).write_text("")
    elif case == "newline":
        (ws / "memory/a\nb").write_text("")
    elif case == "backslash":
        (ws / "memory/a\\b").write_text("")
    elif case == "fifo":
        os.mkfifo(ws / "memory/pipe")
    else:
        ws.rename(tmp_path / "away")
        if case == "link":
            ws.symlink_to(tmp_path / "away")
    house.guard()
    before = tree(house.shares)
    result = house.move()
    assert result.returncode == 1 and f"agent=health result=failed reason={reason}" in result.stderr
    assert tree(house.shares) == before


# The way back and the second switch.

def used(house):
    """The switch ran and the agents worked on their shares."""
    house.guard()
    ok(house.move())
    house.remote()
    house.back_want = {}
    for a in house.agents:
        share = house.share(a)
        (share / "AGENTS.md").write_text("changed\n")
        (share / "memory/2026-12-28.md").write_text("new day\n")
        (share / "run me.sh").unlink()
        (share / "A new note.md").write_text("new\n")
        (share / "Notes/two.md").write_text("two\n")
        now = tree(share)
        house.notes[a].update({k: now[k] for k in ("A new note.md", "Notes/two.md")})
        want = dict(house.old[a])
        want.update({k: now[k] for k in ("AGENTS.md", "memory/2026-12-28.md")})
        del want["run me.sh"]
        house.back_want[a] = want


def assert_back(house):
    house.assert_notes()
    for a in house.agents:
        assert tree(house.workspace(a)) == house.back_want[a], a
        got = kept(house, a)
        assert got["run me.sh"] == {"#!/bin/sh\n"} and got["AGENTS.md"] == {f"agents {a}\n"}
        assert (house.lists(a) / "left").read_text().splitlines() in (
            ["A new note.md", "Notes/two.md"], ["Notes/two.md", "A new note.md"])


def test_the_way_back_copies_the_workspace_files_only(tmp_path):
    house = House(tmp_path)
    used(house)
    shares = tree(house.shares)
    assert "reason=no-mirror-record" in house.back().stderr
    house.guard()
    result = ok(house.back())
    assert_back(house)
    assert result.stdout.count("replaced=2 left-on-the-share=2") == 3
    assert "note" not in result.stdout + result.stderr
    # It wrote nothing on a share, and it runs once.
    assert tree(house.shares) == shares
    (house.workspace("health") / "AGENTS.md").write_text("in mode mirror\n")
    before = house.everything()
    assert ok(house.back()).stdout.count("result=skipped reason=done") == 3
    assert house.everything() == before


def test_a_stop_at_each_point_of_the_way_back_and_a_rerun(tmp_path):
    def prepare(house):
        used(house)
        house.guard()
        house.before = tree(house.shares)

    def after(house):
        assert tree(house.shares) == house.before
        before = kept_files(house)
        ok(house.back())
        assert_back(house)
        assert not any((house.lists(a) / "backing").exists() for a in house.agents)
        assert_kept(house, before)
        assert tree(house.shares) == house.before

    every_stop(tmp_path, prepare, lambda h, stop: h.back(stop=stop), after)


def test_a_way_back_that_stopped_must_end_before_the_next_move(tmp_path):
    house = House(tmp_path, agents=("coordinator", "finance"), small=True)
    used(house)
    house.guard()
    assert house.back(stop=(5, "after")).returncode != 0
    assert (house.lists("coordinator") / "backing").exists()
    before = house.everything()
    result = house.move()
    assert result.returncode == 1 and "agent=coordinator result=failed reason=way-back-not-finished" in result.stderr
    assert house.everything() == before
    ok(house.back())
    ok(house.move())
    house.assert_notes()


def test_a_move_that_stopped_has_nothing_to_copy_back(tmp_path):
    def after(house):
        done = [a for a in house.agents if (house.lists(a) / "done").exists()]
        result = ok(house.back())
        assert result.stdout.count("reason=the-move-never-ended") == 2 - len(done)
        house.assert_notes()
        for a in house.agents:
            assert tree(house.workspace(a)) == house.old[a]

    every_stop(tmp_path, House.guard, lambda h, stop: h.move(stop=stop), after, hows=("after",))


def test_a_link_in_the_old_workspace_is_never_written_through(tmp_path):
    house = House(tmp_path)
    used(house)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "AGENTS.md").write_text("of the gateway\n")
    ws = house.workspace("finance")
    house.guard()
    ok(house.back(stop=None))
    # A second round, with links in the way of the copy.
    for a in house.agents:
        (house.lists(a) / "back").unlink()
        (house.lists(a) / "backing").write_text("")
    shutil.rmtree(ws / "memory")
    (ws / "memory").symlink_to(outside)
    (ws / "AGENTS.md").unlink()
    (ws / "AGENTS.md").symlink_to(outside / "AGENTS.md")
    ok(house.back())
    assert tree(outside) == {"AGENTS.md": ("file", "of the gateway\n", 0o644)}
    assert tree(ws) == house.back_want["finance"]


def mirror_work(house):
    """The gateway works in the old workspaces, in mode mirror."""
    for a in house.agents:
        ws = house.workspace(a)
        (ws / "memory/2026-12-20.md").write_text("day, changed in the workspace only\n")
        (ws / "AGENTS.md").write_text("changed on both sides\n")
        (ws / "memory/2026-12-28.md").write_text("the same day in the workspace\n")
        (ws / "memory/2026-12-30.md").write_text("newest day\n")
        (ws / "a new folder").mkdir()
        (ws / "a new folder/x y.md").write_text("x\n")
    house.want = {}
    for a in house.agents:
        want = tree(house.share(a))
        now = tree(house.workspace(a))
        for k in ("memory/2026-12-20.md", "AGENTS.md", "memory/2026-12-28.md", "memory/2026-12-30.md",
                  "a new folder", "a new folder/x y.md"):
            want[k] = now[k]
        house.want[a] = want
        house.shares_before = {a: tree(house.share(a)) for a in house.agents}


def plain_revert(house):
    used(house)
    house.guard()
    mirror_work(house)


def with_way_back(house):
    used(house)
    house.guard()
    ok(house.back())
    shutil.rmtree(house.state / ".tnwks-replaced")
    mirror_work(house)


def assert_second(house):
    house.assert_notes()
    for a in house.agents:
        now = tree(house.share(a))
        now.pop(INFO)
        house.want[a].pop(INFO, None)
        # run me.sh, deleted on the share and not changed since, is still gone.
        assert now == house.want[a], a
        assert kept(house, a) == {"AGENTS.md": {"changed\n"}, "memory/2026-12-20.md": {"day\n"},
                                  "memory/2026-12-28.md": {"new day\n"}}, a


@pytest.mark.parametrize("before", [plain_revert, with_way_back])
def test_a_second_switch_loses_nothing_and_has_no_clash(tmp_path, before):
    """With a daily memory file on both sides."""
    house = House(tmp_path)
    before(house)
    result = ok(house.move())
    assert " clash " not in result.stdout
    assert result.stdout.count("result=ok new=2 replaced=3") == 3
    assert_second(house)
    # The mark of the copy back is gone before the mirror record goes.
    assert (house.data / MIRROR).exists()
    assert not any((house.lists(a) / "back").exists() for a in house.agents)
    house.remote()
    assert ok(house.move()).stdout.count("result=skipped reason=done") == 3
    # The new paths are on the lists: the next way back takes them.
    assert "d a new folder" in (house.lists("health") / "copy").read_text().splitlines()
    assert "A new note.md" in (house.lists("health") / "notes").read_text().splitlines()
    house.guard()
    (house.share("health") / "a new folder/z.md").write_text("z\n")
    ok(house.back())
    assert (house.workspace("health") / "a new folder/z.md").read_text() == "z\n"


@pytest.mark.parametrize("before", [plain_revert, with_way_back])
def test_a_stop_at_each_point_of_a_second_switch_and_a_rerun(tmp_path, before):
    def after(house):
        house.assert_notes()
        kept_before = kept_files(house)
        ok(house.move())
        assert_second(house)
        assert_kept(house, kept_before)

    every_stop(tmp_path, before, lambda h, stop: h.move(stop=stop), after)


@pytest.mark.parametrize("before", [plain_revert, with_way_back])
def test_the_way_back_after_a_second_switch_that_stopped(tmp_path, before):
    """An agent with no finished copy keeps its old workspace, the newest one.
    An agent with a finished copy gets the share, which has that work too. A stop
    before the old done file is gone is a rollback after a plain revert (Z25):
    the share wins, and the newer files are kept."""
    seen = set()
    def after(house):
        ws = {a: tree(house.workspace(a)) for a in house.agents}
        done = [a for a in house.agents if (house.lists(a) / "done").exists()]
        # A stop before the first write leaves the end of the last way back.
        ended = [a for a in done if (house.lists(a) / "back").exists()]
        shares = tree(house.shares)
        house.guard()
        result = ok(house.back())
        assert tree(house.shares) == shares
        seen.add(tuple(done))
        for a in house.agents:
            now = tree(house.workspace(a))
            if a not in done or a in ended:
                reason = "done" if a in ended else "the-move-never-ended"
                assert f"agent={a} result=skipped reason={reason}" in result.stdout
                assert now == ws[a]
            else:
                copied = tree(house.share(a))["AGENTS.md"] == ws[a]["AGENTS.md"]
                assert (f"agent={a} WARNING" in result.stdout) == (not copied)
                for path in ("AGENTS.md", "memory/2026-12-28.md", "memory/2026-12-30.md", "a new folder/x y.md"):
                    if copied or path not in kept(house, a):
                        assert now[path] == ws[a][path], (a, path)
                    else:
                        assert ws[a][path][1] in kept(house, a)[path], (a, path)

    every_stop(tmp_path, before, lambda h, stop: h.move(stop=stop), after, hows=("after",))
    # A stop between the two agents was one of them.
    assert ("coordinator",) in seen and () in seen


def test_a_second_switch_never_takes_the_place_of_a_note(tmp_path):
    house = House(tmp_path)
    with_way_back(house)
    (house.workspace("health") / "A new note.md").write_text("of the workspace\n")
    (house.workspace("health") / "Notes").mkdir()
    (house.workspace("health") / "Notes/one.md").write_text("of the workspace\n")
    before = house.everything()
    result = house.move()
    assert result.returncode == 1 and result.stdout.count(" clash ") == 2
    for path in ("A new note.md", "Notes/one.md"):
        assert re.search(rf"agent=health clash share=\w+ workspace=\w+ {re.escape(path)}\n", result.stdout), path
    assert house.everything() == before


def assert_rollback(house):
    """The share won, and nothing of the workspace is lost."""
    house.assert_notes()
    for a in house.agents:
        want = dict(house.back_want[a])
        now = tree(house.workspace(a))
        # What is in the workspace only stays there.
        want.update({k: now.get(k) for k in ("memory/2026-12-30.md", "a new folder", "a new folder/x y.md")})
        assert None not in want.values() and now == want, a
        got = kept(house, a)
        assert got["AGENTS.md"] == {"changed on both sides\n"} and got["run me.sh"] == {"#!/bin/sh\n"}
        assert got["memory/2026-12-20.md"] == {"day, changed in the workspace only\n"}
        assert got["memory/2026-12-28.md"] == {"the same day in the workspace\n"}


def test_a_rollback_after_a_plain_revert_copies_the_share_and_keeps_the_newer_files(tmp_path):
    """Z25, the residual risk 5 of the design."""
    house = House(tmp_path)
    plain_revert(house)
    shares = tree(house.shares)
    result = ok(house.back())
    assert_rollback(house)
    assert tree(house.shares) == shares
    assert result.stdout.count("WARNING the old workspace changed after the move") == 3
    for path in ("AGENTS.md", "run me.sh", "memory/2026-12-20.md", "memory/2026-12-28.md"):
        assert len(re.findall(rf"kept in \w+-\w+-\w+: {re.escape(path)}\n", result.stdout)) == 3, result.stdout
    # The next switch takes the files that only the workspace has.
    ok(house.move())
    for a in house.agents:
        assert (house.share(a) / "a new folder/x y.md").read_text() == "x\n"
        assert (house.share(a) / "memory/2026-12-30.md").read_text() == "newest day\n"
        assert (house.share(a) / "AGENTS.md").read_text() == "changed\n"


def test_a_stop_at_each_point_of_a_rollback_after_a_plain_revert(tmp_path):
    def after(house):
        before = kept_files(house)
        # The rerun of a copy that began still warns.
        began = [a for a in house.agents if (house.lists(a) / "backing").exists() and not (house.lists(a) / "back").exists()]
        result = ok(house.back())
        assert all(f"agent={a} WARNING" in result.stdout for a in began)
        assert_rollback(house)
        assert_kept(house, before)

    every_stop(tmp_path, plain_revert, lambda h, stop: h.back(stop=stop), after)


# Links, read only folders, and what the copy can not take.

def hard_files(house, read_only=True):
    """Files that are hard to move, before the first switch."""
    house.read_only = read_only
    for a in house.agents:
        share, ws = house.share(a), house.workspace(a)
        for path in ("docs/x.md", "deep/docs/x.md", "work/k.md", "mod/a.go", "mod/sub/b.go", "locked/w.md"):
            (ws / path).parent.mkdir(parents=True, exist_ok=True)
            (ws / path).write_text(f"{path} of {a}\n")
        (share / "locked").mkdir()
        (share / "locked/note.md").write_text("a note\n")
        house.notes[a], house.old[a] = tree(share), tree(ws)
        for folder in (ws / "mod/sub", ws / "mod", share / "locked"):
            folder.chmod(0o555 if read_only else 0o755)


def modes(root, *paths):
    return [oct((root / p).stat().st_mode & 0o777) for p in paths]


def assert_hard_moved(house):
    house.assert_moved()
    for a in house.agents:
        assert modes(house.share(a), "mod", "mod/sub", "locked", "docs") == ["0o555", "0o555", "0o555", oct(
            (house.workspace(a) / "docs").stat().st_mode & 0o777)]
        assert not (house.lists(a) / "modes-move").exists()


def hard_work(house):
    """In mode remote each agent moves docs to work/docs and leaves a link, and
    puts a link to the workspace of the next agent at deep/docs."""
    house.guard()
    ok(house.move())
    house.remote()
    house.back_want = {}
    for n, a in enumerate(house.agents):
        share, other = house.share(a), house.agents[(n + 1) % len(house.agents)]
        (share / "docs").rename(share / "work/docs")
        (share / "docs").symlink_to("work/docs")
        (share / "work/docs/x.md").write_text(f"newer x of {a}\n")
        shutil.rmtree(share / "deep/docs")
        (share / "deep/docs").symlink_to(f"../../workspace-{other}/docs")
        for folder in ("mod", "mod/sub"):
            (share / folder).chmod(0o755)
        (share / "mod/a.go").write_text(f"newer go of {a}\n")
        (share / "mod/sub/b.go").unlink()
        for folder in ("mod/sub", "mod"):
            (share / folder).chmod(0o555 if house.read_only else 0o755)
        now = tree(share)
        want = {k: v for k, v in house.old[a].items() if k not in ("docs/x.md", "deep/docs/x.md", "mod/sub/b.go")}
        want.update({k: now[k] for k in ("docs", "deep/docs", "work/docs", "work/docs/x.md", "mod/a.go")})
        house.back_want[a] = want
    house.guard()
    house.before = tree(house.shares)


def assert_hard_back(house):
    assert tree(house.shares) == house.before
    for a in house.agents:
        assert tree(house.workspace(a)) == house.back_want[a], a
        assert modes(house.workspace(a), "mod", "mod/sub") == ["0o555" if house.read_only else "0o755"] * 2
        # Each kept file is one of this agent, in its first version.
        assert kept(house, a) == {p: {f"{p} of {a}\n"} for p in ("docs/x.md", "deep/docs/x.md", "mod/a.go", "mod/sub/b.go")}, a
        assert not (house.lists(a) / "modes-back").exists()


@pytest.mark.parametrize("read_only", [False, True])
def test_the_way_back_moves_nothing_through_a_link(tmp_path, read_only):
    house = House(tmp_path, small=True)
    hard_files(house, read_only)
    hard_work(house)
    ok(house.back())
    assert_hard_back(house)
    # A second run of the whole copy finds the links in the workspace.
    for a in house.agents:
        (house.lists(a) / "back").unlink()
        (house.lists(a) / "backing").write_text("same\n")
    ok(house.back())
    assert_hard_back(house)
    ok(house.move())
    assert tree(house.shares).keys() == house.before.keys()


def test_a_stop_at_each_point_of_the_way_back_with_links_and_read_only_folders(tmp_path):
    def prepare(house):
        hard_files(house)
        hard_work(house)

    def after(house):
        before = kept_files(house)
        ok(house.back())
        assert_hard_back(house)
        assert_kept(house, before)

    every_stop(tmp_path, prepare, lambda h, stop: h.back(stop=stop), after)


def test_a_stop_at_each_point_of_a_move_with_read_only_folders(tmp_path):
    def prepare(house):
        hard_files(house)
        house.guard()

    def after(house):
        house.guard()
        ok(house.move())
        assert_hard_moved(house)

    every_stop(tmp_path, prepare, lambda h, stop: h.move(stop=stop), after)


@pytest.mark.parametrize("link", ["docs", "deep/docs"])
def test_a_second_switch_writes_nothing_through_a_link_on_the_share(tmp_path, link):
    house = House(tmp_path, small=True)
    hard_files(house, read_only=False)
    house.guard()
    ok(house.move())
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.rmtree(house.share("finance") / link)
    (house.share("finance") / link).symlink_to(outside)
    (house.workspace("finance") / link / "x.md").write_text("newer\n")
    before = house.everything()
    result = house.move()
    assert result.returncode == 1 and re.search(rf"agent=finance clash share=\w+ workspace=\w+ {re.escape(str(link))}\n", result.stdout), result.stdout + result.stderr
    assert house.everything() == before and not list(outside.iterdir())


@pytest.mark.parametrize("path", ["AGENTS.md", "memory"])
def test_a_folder_in_the_place_of_a_copied_file_stops_the_second_switch(tmp_path, path):
    """What the agent put in that folder can be a note. The other way too."""
    house = House(tmp_path, small=True)
    house.guard()
    ok(house.move())
    there = house.share("finance") / path
    if there.is_dir():
        shutil.rmtree(there)
        there.write_text("a file now\n")
    else:
        there.unlink()
        there.mkdir()
        (there / "part.md").write_text("part\n")
    before = house.everything()
    result = house.move()
    assert result.returncode == 1 and re.search(rf"agent=finance clash share=\w+ workspace=\w+ {re.escape(str(path))}\n", result.stdout)
    assert house.everything() == before


@pytest.mark.parametrize("side", ["share", "workspace"])
@pytest.mark.parametrize("kind", ["pipe", "socket", "newline", "unreadable"])
@pytest.mark.parametrize("action", ["move", "back"])
def test_what_the_copy_can_not_take_stops_it_before_a_write(tmp_path, action, kind, side):
    if kind == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads each file")
    house = House(tmp_path, small=True)
    if action == "back":
        used(house)
        (house.workspace("health") / "AGENTS.md").write_text("differs\n")
    house.guard()
    folder = (house.share if side == "share" else house.workspace)("health") / "memory"
    folder.mkdir(exist_ok=True)
    odd = folder / ("a\nb.md" if kind == "newline" else "odd.md")
    before = house.everything()
    if kind == "pipe":
        os.mkfifo(odd)
    elif kind == "socket":
        # A bind takes no path as long as that of the runner.
        os.mknod(odd, stat.S_IFSOCK | 0o600)
    else:
        odd.write_text("odd\n")
    if kind == "unreadable":
        if action == "move" and side == "share":
            # Only a file on both sides is read there.
            (house.workspace("health") / "memory/odd.md").write_text("odd\n")
            before[1]["state/workspace-health/memory/odd.md"] = ("file", "odd\n", (folder / "odd.md").stat().st_mode & 0o777)
        odd.chmod(0)
    result = getattr(house, action)()
    odd.unlink()
    assert result.returncode == 1 and "agent=health result=failed reason=" in result.stderr, result.stdout + result.stderr
    if kind != "unreadable":
        reason = "name-with-a-newline" if kind == "newline" else "special-file"
        assert f"reason={reason}" in result.stderr
        assert re.search(rf"refused on the {side}: \w memory/{'a' + chr(92) * 2 + 'nb' if kind == 'newline' else 'odd'}\.md\n", result.stdout)
    assert house.everything() == before


def test_a_kept_file_never_takes_the_place_of_another(tmp_path):
    """Names that end in .partial, on both sides of a second switch."""
    house = House(tmp_path, small=True)
    names = [f"{n}{end}" for n in "abcdefgh" for end in ("", ".partial")]
    for text, folder in (("first", house.workspace("finance")),):
        for name in names:
            (folder / name).write_text(f"{text} {name}\n")
    house.guard()
    ok(house.move())
    for name in names:
        (house.share("finance") / name).write_text(f"share {name}\n")
        (house.workspace("finance") / name).write_text(f"workspace {name}\n")
    ok(house.move())
    (folder,) = (house.state / ".tnwks-replaced").glob("finance-*")
    assert {k: v[1] for k, v in tree(folder).items()} == {name: f"share {name}\n" for name in names}


@pytest.mark.parametrize("then", ["back", "move"])
def test_a_stop_between_the_file_back_and_the_end_of_backing(tmp_path, then):
    house = House(tmp_path, small=True)
    used(house)
    house.guard()
    ok(house.back())
    before = house.everything()
    for a in house.agents:
        (house.lists(a) / "backing").write_text("same\n")
    if then == "back":
        assert ok(house.back()).stdout.count("result=skipped reason=done") == 3
        assert house.everything() == before
    ok(house.move())
    assert not any((house.lists(a) / "backing").exists() for a in house.agents)


@pytest.mark.parametrize("action", ["move", "back"])
def test_only_the_files_that_differ_need_space(tmp_path, action):
    house = House(tmp_path, small=True)
    big = house.workspace("finance") / "memory/big.bin"
    big.write_text("x" * 600_000)
    house.old["finance"] = tree(house.workspace("finance"))
    used(house)
    house.guard()
    house.command(house.bin / "df", "#!/bin/sh\necho head\necho fs 1 1 300 1% /\n")
    first = house.back if action == "back" else house.move
    if action == "move":
        (house.workspace("finance") / "AGENTS.md").write_text("small\n")
    ok(first())
    for a in house.agents:
        (house.lists(a) / "back").unlink(missing_ok=True)
    (big if action == "move" else house.share("finance") / "memory/big.bin").write_text("y" * 600_000)
    before = house.everything()
    result = first()
    assert result.returncode == 1 and "agent=finance result=failed reason=no-space" in result.stderr
    assert house.everything() == before


def shared_folder(house):
    """memory/ of finance holds notes before the move."""
    share, ws = house.share("finance"), house.workspace("finance")
    (share / "memory/deep").mkdir(parents=True)
    (share / "memory/a note.md").write_text("a note in memory\n")
    (share / "memory/deep/b.md").write_text("b\n")
    (ws / "memory/deep/own").mkdir(parents=True)
    (ws / "memory/deep/own/c.md").write_text("own\n")


def test_a_folder_in_both_is_merged_and_only_the_copied_paths_come_back(tmp_path):
    house = House(tmp_path, fill=shared_folder)
    house.guard()
    ok(house.move())
    house.assert_moved()
    house.remote()
    share = house.share("finance")
    (share / "memory/2026-12-29.md").write_text("can be a note\n")
    (share / "memory/deep/own/d.md").write_text("in a folder of the copy\n")
    house.guard()
    ok(house.back())
    assert (house.lists("finance") / "left").read_text() == "memory/2026-12-29.md\n"
    want = dict(house.old["finance"])
    want["memory/deep/own/d.md"] = tree(share)["memory/deep/own/d.md"]
    assert tree(house.workspace("finance")) == want


@pytest.mark.parametrize("args", [[], ["coordinator"], ["coordinator=vault"], ["../x=10.5.0.3:/vault-main"]])
def test_a_wrong_spec_is_refused(tmp_path, args):
    house = House(tmp_path)
    house.guard()
    before = house.everything()
    for script in ("share-move.sh", "share-back.sh"):
        assert house.run(script, "in-place", *args).returncode == 2
    assert house.everything() == before


# The names that the scripts keep for themselves (ADDENDUM 15, Z29 to Z32).

ON_SHARE = [".tnwks-copy-in", SENTINEL, INFO]
MOVE_LISTS = ["notes", "copy", "base", "done", "modes-move", "back", "backing", "sandbox"]
BACK_LISTS = ["notes", "copy", "base", "done", "modes-back", "back", "backing", "left"]


def place_of(house, where, name):
    folder = {"share": house.share("coordinator"), "lists": house.lists("coordinator"), "state": house.state}[where]
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name


@pytest.mark.parametrize("kind", ["file of another agent", "file of the state", "pipe"])
@pytest.mark.parametrize("where, name", [("share", n + p) for n in ON_SHARE for p in ("", ".partial")]
                         + [("lists", n + ".partial") for n in ("notes", "copy", "base", "done")])
def test_the_move_writes_through_nothing_at_its_own_names(tmp_path, where, name, kind):
    house = House(tmp_path)
    place = place_of(house, where, name)
    target = house.workspace("finance") / "AGENTS.md" if kind == "file of another agent" else house.state / "openclaw.json"
    (house.state / "openclaw.json").write_text("the state\n")
    before = target.read_text()
    if kind == "pipe":
        os.mkfifo(place)
    else:
        place.symlink_to(target)
    house.guard()
    ok(house.move())
    assert target.read_text() == before
    # .tnwks-copy-in.partial is no name of the move, so it stays as it is.
    if name == ".tnwks-copy-in.partial":
        place.unlink()
    house.assert_moved()


@pytest.mark.parametrize("kind", ["link", "pipe"])
@pytest.mark.parametrize("where, name", [("lists", n + ".partial") for n in ("backing", "left", "base", "back")]
                         + [("state", ".tnwks-back-coordinator")])
def test_the_way_back_writes_through_nothing_at_its_own_names(tmp_path, where, name, kind):
    house = House(tmp_path)
    used(house)
    place = place_of(house, where, name)
    target = house.workspace("finance") / "outside.md"
    target.write_text("of finance\n")
    if kind == "pipe":
        os.mkfifo(place)
    else:
        place.symlink_to(target)
    house.guard()
    ok(house.back())
    assert target.read_text() == "of finance\n"
    assert not os.path.lexists(place)


@pytest.mark.parametrize("partial", ["", ".partial"])
@pytest.mark.parametrize("action, where, name", [("move", "share", n) for n in ON_SHARE] + [("move", "lists", n) for n in MOVE_LISTS]
                         + [("back", "lists", n) for n in BACK_LISTS] + [("back", "state", ".tnwks-back-coordinator")])
def test_a_folder_at_a_name_of_the_step_stops_it_before_a_write(tmp_path, action, where, name, partial):
    house = House(tmp_path)
    if action == "back":
        used(house)
    house.guard()
    place = place_of(house, where, name + partial)
    aside = tmp_path / "aside"
    if place.exists():
        place.rename(aside)
    place.mkdir()
    (place / "note.md").write_text("a note\n")
    before = house.everything()
    result = getattr(house, action)()
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"agent=coordinator result=failed reason=folder-at-a-reserved-name path={place}\n" in result.stderr
    assert house.everything() == before
    # With the folder away the step runs.
    shutil.rmtree(place)
    if aside.exists():
        aside.rename(place)
    ok(getattr(house, action)())


@pytest.mark.parametrize("action", ["move", "back"])
@pytest.mark.parametrize("name", ["state/.tnwks-replaced", ".tnwks-share-move/coordinator"])
def test_a_link_at_a_folder_of_the_scripts_stops_the_step_before_a_write(tmp_path, action, name):
    house = House(tmp_path)
    if action == "back":
        used(house)
    house.guard()
    place = house.data / name
    place.parent.mkdir(exist_ok=True)
    if place.exists():
        place.rename(tmp_path / "aside")
    away = house.workspace("finance") / "away"
    if (tmp_path / "aside").exists():
        shutil.copytree(tmp_path / "aside", away)
    else:
        away.mkdir()
    place.symlink_to(away)
    before = house.everything()
    result = getattr(house, action)()
    assert result.returncode == 1 and f"reason=no-folder-at-a-reserved-name path={place}\n" in result.stderr
    assert house.everything() == before


def test_a_git_link_on_either_side_is_left_alone(tmp_path):
    house = House(tmp_path)
    other = house.workspace("finance") / ".git"
    (house.share("coordinator") / ".git").symlink_to(other)
    shutil.rmtree(house.workspace("coordinator") / ".git")
    (house.workspace("coordinator") / ".git").symlink_to(other)
    before = tree(other)
    house.guard()
    ok(house.move())
    ok(house.back())
    for folder in (house.share("coordinator"), house.workspace("coordinator")):
        assert os.readlink(folder / ".git") == str(other)
    assert tree(other) == before


@pytest.mark.parametrize("todo", ["new", "replace"])
def test_a_link_that_appears_after_the_check_is_not_written_through(tmp_path, todo):
    """A folder of the share becomes a link to the workspace of another agent
    between the check and the copy: the first sync comes after the check."""
    house = House(tmp_path)
    house.guard()
    ok(house.move())
    name = "2026-12-27.md" if todo == "new" else "2026-12-20.md"
    (house.workspace("coordinator") / "memory" / name).write_text("newer of the coordinator\n")
    folder, other = house.share("coordinator") / "memory", house.workspace("finance") / "memory"
    house.command(house.bin / "sync", f"#!/bin/sh\nif [ ! -L '{folder}' ]; then mv '{folder}' '{folder}.was' && ln -s '{other}' '{folder}'; fi\n")
    before = tree(house.workspace("finance"))
    result = house.move()
    assert result.returncode == 1 and "agent=coordinator result=failed reason=link-in-the-way" in result.stderr, result.stdout + result.stderr
    assert tree(house.workspace("finance")) == before


def test_a_name_that_is_refused_is_in_the_log_on_one_line(tmp_path):
    house = House(tmp_path)
    names = {"back" + chr(92) + "slash.md": "back" + chr(92) * 2 + "slash.md", "new" + chr(10) + "line.md": "new" + chr(92) + "nline.md",
             "both" + chr(92) + "n" + chr(10) + chr(27) + ".md": "both" + chr(92) * 2 + "n" + chr(92) + "n?.md"}
    house.guard()
    for name, shown in names.items():
        path = house.workspace("health") / "memory" / name
        path.write_text("x")
        result = house.move()
        assert result.returncode == 1 and "agent=health result=failed reason=name-with-a-newline-or-backslash" in result.stderr
        assert f"share-move: in-place agent=health refused on the workspace: f memory/{shown}\n" in result.stdout
        path.unlink()
    ok(house.move())


def test_the_way_back_warns_of_a_name_that_the_next_move_refuses(tmp_path):
    house = House(tmp_path)
    used(house)
    name = "a" + chr(92) + "b.md"
    (house.share("health") / "memory" / name).write_text("of the agent\n")
    house.guard()
    result = ok(house.back())
    warned = [line for line in result.stdout.splitlines() if "the next move refuses" in line]
    assert len(warned) == 1 and "agent=health WARNING" in warned[0] and warned[0].endswith(": memory/a" + chr(92) * 2 + "b.md")
    assert (house.workspace("health") / "memory" / name).read_text() == "of the agent\n"
    result = house.move()
    assert result.returncode == 1 and "refused on the workspace: f memory/a" + chr(92) * 2 + "b.md\n" in result.stdout


def test_the_refusal_of_a_bare_delete_sends_nobody_to_a_reset():
    env = dict(os.environ, OPENSHELL_GATEWAY_ENDPOINT="https://none.invalid")
    result = subprocess.run(["sh", str(SCRIPTS / "sandbox-reset.sh"), "delete", "oc-1mby7fbturlgxujj"],
                            env=env, capture_output=True, text=True, timeout=30, check=False)
    assert result.returncode != 0 and "refused: a bare delete" in result.stderr
    assert "leave it as it is" in result.stderr and "AgentSandboxToolsFailing" in result.stderr
    assert "with reset" not in result.stderr
