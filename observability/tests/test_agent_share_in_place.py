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
import shutil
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
        assert f"agent=health clash {name}\n" in result.stdout
    assert "agent=finance clash memory\n" in result.stdout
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
        assert result.returncode == 1 and "agent=finance clash New.md\n" in result.stdout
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
    An agent with a finished copy gets the share, which has that work too."""
    seen = set()
    def after(house):
        ws = {a: tree(house.workspace(a)) for a in house.agents}
        done = [a for a in house.agents if (house.lists(a) / "done").exists()]
        shares = tree(house.shares)
        house.guard()
        result = ok(house.back())
        assert tree(house.shares) == shares
        seen.add(tuple(done))
        for a in house.agents:
            now = tree(house.workspace(a))
            if a not in done:
                assert f"agent={a} result=skipped reason=the-move-never-ended" in result.stdout
                assert now == ws[a]
            else:
                for path in ("AGENTS.md", "memory/2026-12-28.md", "memory/2026-12-30.md", "a new folder/x y.md"):
                    assert now[path] == ws[a][path], (a, path)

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
    assert "agent=health clash A new note.md\n" in result.stdout
    assert "agent=health clash Notes/one.md\n" in result.stdout
    assert house.everything() == before


def test_a_way_back_after_a_plain_revert_keeps_the_newer_workspace(tmp_path):
    house = House(tmp_path)
    plain_revert(house)
    before = house.everything()
    assert ok(house.back()).stdout.count("reason=the-old-workspace-is-newer") == 3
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
