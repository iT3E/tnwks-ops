"""The start guard of the sandboxes in mode remote (tnwks-coe effort 0017).

shared/scripts/sandbox-guard.sh and the real sandbox-reset.sh run here against
a fake sandbox gateway that keeps its sandboxes in a file. The table of the
design (section 4.1.3, "guard") is written a second time in expected(), and
each state meets each sandbox.
"""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / "kubernetes/apps/ai/agents"
SCRIPTS = AGENTS / "shared/scripts"
GUARD = SCRIPTS / "sandbox-guard.sh"
POLICY = AGENTS / "household/agent/config/sandbox-policy.yaml"
NAMES = {"coordinator": "oc-1mby7fbturlgxujj", "finance": "oc-5acepqz0eukpja2x", "health": "oc-25avgnm0dieobjqf"}
EXPORTS = {"coordinator": "10.5.0.3:/vault-main", "finance": "10.5.0.3:/vault-finance",
           "health": "10.5.0.3:/agents-household-health"}
NEW = "ghcr.io/it3e/tnwks-sandbox-image:0.1.0@sha256:" + "2" * 64
OLD = "docker.io/library/python:3.13-slim@sha256:" + "1" * 64
ENDPOINT = "https://sandboxes.example.invalid:8080"
OWN, GONE = "id-0000own", "id-000gone"

FAKE = r'''#!PYTHON -I
"""openshell, mv and rm of the tests. World: $FAKE/world.json."""
import json, os, select, signal, subprocess, sys
from pathlib import Path

fake = Path(os.environ["FAKE"])
tool = Path(sys.argv[0]).name


def end(code, out="", err=""):
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.stdout.flush()
    os._exit(code)


def wrote():
    """One write is done. At the write STOP_AT the whole guard dies, as with its pod."""
    count = fake / "count"
    now = int(count.read_text()) + 1 if count.exists() else 1
    count.write_text(str(now))
    if str(now) != os.environ.get("STOP_AT"):
        return
    parent = {}
    for p in Path("/proc").glob("[0-9]*/stat"):
        try:
            parent[int(p.parent.name)] = int(p.read_text().rsplit(")", 1)[1].split()[1])
        except OSError:
            pass
    tree = [int((fake / "pid").read_text())]
    for pid in tree:
        tree += [c for c, up in parent.items() if up == pid]
    for pid in tree:
        if pid != os.getpid():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    os._exit(137)


if tool != "openshell":
    code = subprocess.run([f"/usr/bin/{tool}", *sys.argv[1:]]).returncode
    wrote()
    end(code)

args = sys.argv[3:]
if (fake / "down").exists():
    end(1, err="Error: transport error\n")
world = json.loads((fake / "world.json").read_text())
boxes = world["boxes"]
world["log"].append(" ".join(args[:3]))


def keep():
    (fake / "world.new").write_text(json.dumps(world))
    os.replace(fake / "world.new", fake / "world.json")


verb = args[1]
if args[:3] == ["sandbox", "create", "--help"]:
    end(0, "      --detach    x\n")
name = args[args.index("--name") + 1] if "--name" in args else args[2]
box = boxes.get(name)
if verb == "create":
    assert box is None, "made twice"
    source = args[args.index("--annotation") + 1].split("=", 1)[1]
    world["made"] += 1
    plan = world["plan"].get(name) or []
    boxes[name] = {"id": f"id-made{world['made']:04d}", "phase": "Ready", "claim": "share", "source": source,
                   **(plan.pop(0) if plan else {})}
    keep()
    wrote()
    end(0)
if box is None:
    keep()
    end(1, err="Error: sandbox not found\n")
if verb == "get":
    keep()
    select.select([], [], [], box.get("slow", 0))
    out = {"id": box["id"], "name": name, "phase": box["phase"], "annotations": {"openclaw.ai/creation-source": box["source"]}}
    end(0, json.dumps(out, indent=2) + "\n")
if verb == "delete":
    if box["claim"] != "share" and box.get("work"):
        world["lost"].append(name)
    del boxes[name]
    keep()
    wrote()
    end(0)
if verb == "start":
    if box.get("dead"):
        keep()
        if box.get("hangs"):
            os.execvp("tail", ["tail", "-f", "/dev/null"])
        end(1, err="Error: not ready\n")
    box["phase"] = "Ready"
    keep()
    wrote()
    end(0)
assert verb == "exec", args
keep()
if box["phase"] != "Ready" or box.get("mute"):
    end(1, err="Error: supervisor relay failed\n")
root = Path(os.environ["SHARE_OF"].replace("NAME", name)) if box["claim"] == "share" else fake / f"local-{name}"
run = args[args.index("--") + 1:]
if run[0] == "cat":
    file = root / Path(run[1]).relative_to("/sandbox")
    if not file.exists():
        end(1, err=f"cat: {run[1]}: No such file or directory\n")
    end(0, file.read_text())
assert run[:2] == ["sh", "-c"], run
done = subprocess.run(["sh", "-c", run[2].replace("cd /sandbox ", f"cd '{root}' ")], capture_output=True, text=True)
end(done.returncode, done.stdout, done.stderr)
'''

# CI has node; a workstation can miss it.
pytestmark = pytest.mark.skipif(shutil.which("node") is None and not os.environ.get("CI"), reason="no node here")


def source(image):
    ids = [f"image:{image}", f"sha256:{hashlib.sha256(POLICY.read_bytes()).hexdigest()}"]
    return "v1:" + hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()


class House:
    """The state volume, the three shares and the sandbox gateway."""

    def __init__(self, tmp):
        tmp.mkdir(parents=True, exist_ok=True)
        tmp.chmod(0o700)
        self.tmp, self.fake, self.data, self.shares = tmp, tmp / "fake", tmp / "data", tmp / "shares"
        for folder in (tmp / "bin", tmp / "tmp", self.fake, self.data / "state", tmp / "mounted"):
            folder.mkdir(parents=True)
        for tool in ("openshell", "mv", "rm"):
            self.command(tool, FAKE.replace("PYTHON", sys.executable))
        # The pauses of the scripts take no time here.
        self.command("sleep", "#!/bin/sh\nexit 0\n")
        lines = []
        for agent, name in NAMES.items():
            (self.shares / agent / "Notes").mkdir(parents=True)
            (self.shares / agent / "Notes/one.md").write_text(f"note of {agent}\n")
            (self.fake / f"local-{name}").mkdir()
            (tmp / f"mounted/workspace-{agent}").symlink_to(self.shares / agent)
            (tmp / f"of-{name}").symlink_to(self.shares / agent)
            lines += [f"{EXPORTS[agent]} {self.shares / agent} nfs4 rw 0 0\n",
                      f"{EXPORTS[agent]} {tmp}/mounted/workspace-{agent} nfs4 rw 0 0\n"]
        (tmp / "mounts").write_text("".join(lines))
        shutil.copy(POLICY, tmp / "policy.yaml")
        (tmp / "policy.yaml").chmod(0o600)
        self.world({"boxes": {}, "plan": {}, "log": [], "lost": [], "made": 0})
        self.config()

    def command(self, name, text):
        (self.tmp / "bin" / name).write_text(text)
        (self.tmp / "bin" / name).chmod(0o755)

    def world(self, value=None):
        path = self.fake / "world.json"
        if value is not None:
            path.write_text(json.dumps(value))
        return json.loads(path.read_text())

    def config(self, mode="remote", image=NEW, **more):
        entry = {"mode": mode, "from": image, "gatewayEndpoint": ENDPOINT, "policy": str(self.tmp / "policy.yaml"), **more}
        (self.tmp / "openclaw.json").write_text(json.dumps({"plugins": {"entries": {"openshell": {"config": entry}}}}))

    def box(self, agent, **change):
        world = self.world()
        world["boxes"][NAMES[agent]] = {"id": OWN, "phase": "Ready", "claim": "share", "source": source(NEW), "work": True, **change}
        self.world(world)

    def plan(self, agent, *made):
        world = self.world()
        world["plan"][NAMES[agent]] = list(made)
        self.world(world)

    def moved(self, *agents):
        """The copy of these agents is done, and the record is still there."""
        for agent in agents or NAMES:
            self.file(agent).parent.mkdir(parents=True, exist_ok=True)
            (self.file(agent).parent / "done").write_text("x\n")
        self.record.write_text("2026-12-27T00:00:00Z\n")

    @property
    def record(self):
        return self.data / ".tnwks-mirror-start"

    def file(self, agent):
        return self.data / ".tnwks-share-move" / agent / "sandbox"

    def known(self, agent, line=None):
        if line is not None:
            self.file(agent).write_text(line + "\n")
        return self.file(agent).read_text().strip() if self.file(agent).exists() else None

    def env(self, **more):
        return {**os.environ, "PATH": f"{self.tmp}/bin:{os.environ['PATH']}", "FAKE": str(self.fake), "TMPDIR": str(self.tmp / "tmp"),
                "OPENCLAW_CONFIG_PATH": str(self.tmp / "openclaw.json"), "DATA": str(self.data),
                "MOUNTED": str(self.tmp / "mounted"), "MOUNTS": str(self.tmp / "mounts"),
                "SHARE_OF": str(self.tmp / "of-NAME"), "RESET_SCRIPT": str(SCRIPTS / "sandbox-reset.sh"),
                "GUARD_SANDBOXES": " ".join(f"{a}={n}" for a, n in NAMES.items()), "GUARD_SECONDS": "100",
                "GUARD_EXPORTS": " ".join(f"{a}={e}" for a, e in EXPORTS.items()),
                # Long enough for a busy machine. SHORT is for a sandbox that never gets Ready.
                "GUARD_READY_SECONDS": "12", "GUARD_HOLD_SECONDS": "0", "GUARD_HOLD_FILE": str(self.tmp / "guard.hold"),
                **more}

    def start(self, *args, **more):
        run = f'echo $$ > "$FAKE/pid"; exec sh {GUARD} "$@"'
        return subprocess.Popen(["sh", "-c", run, "guard", *args], env=self.env(**more), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def run(self, *args, **more):
        (self.fake / "count").unlink(missing_ok=True)
        guard = self.start(*args, **more)
        out, _ = guard.communicate(timeout=150)
        return guard.returncode, out

    def good(self):
        """What must be true when the gateway starts in mode remote."""
        world = self.world()
        for agent, name in NAMES.items():
            box = world["boxes"][name]
            assert (box["claim"], box["source"], box["phase"]) == ("share", source(NEW), "Ready"), (agent, box)
            assert self.known(agent) == f"proved {box['id']}"
        assert not self.record.exists() and world["lost"] == []

    def shares_are_clean(self):
        for agent in NAMES:
            assert (self.shares / agent / "Notes/one.md").read_text() == f"note of {agent}\n"
            assert not list((self.shares / agent).glob(".tnwks-share-proof-*"))


@pytest.fixture
def house(tmp_path):
    return House(tmp_path)


def many(jobs, work):
    """Runs work for each job at the same time; each failure is named."""
    def one(job):
        try:
            work(job)
        except AssertionError as error:
            return f"{job}: {error}"
        return None
    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        bad = [r for r in pool.map(one, jobs) if r]
    assert not bad, "\n".join(bad)


SHORT = {"GUARD_READY_SECONDS": "3"}
KNOWN = {"absent": None, "resetting own, absent": f"resetting {OWN} absent", "resetting own, held": f"resetting {OWN} held",
         "resetting other, held": f"resetting {GONE} held", "resetting other, absent": f"resetting {GONE} absent",
         "resetting none": "resetting none held", "proved own": f"proved {OWN}", "proved other": f"proved {GONE}",
         "failed own": f"failed {OWN}", "failed other": f"failed {GONE}"}
BOXES = {"none": None, "good": {}, "other image": {"source": source(OLD)}, "wrong claim": {"claim": "local"},
         "old sandbox": {"claim": "local", "source": source(OLD)}, "no answer": {"mute": True},
         "stopped": {"phase": "Stopped"}, "stopped, wrong claim": {"phase": "Stopped", "claim": "local"},
         "stopped for good": {"phase": "Stopped", "dead": True}, "error": {"phase": "Error", "dead": True},
         "never ready": {"phase": "Provisioning"}}


CAN_HOLD_WORK = ("resetting own, held", "proved own", "proved other", "failed own", "failed other")


def expected(known, box):
    """The table of the design: "ok", "reset", or the reason of the stop."""
    if box == "none":
        return "reset"
    if known == "absent" and box in ("other image", "old sandbox"):
        return "reset"
    if box in ("stopped for good", "error", "never ready"):
        return "reset" if known not in CAN_HOLD_WORK or known in ("proved own", "resetting own, held") else "not-ready"
    if box in ("good", "stopped"):
        return "ok"
    if box == "other image":
        return "reset"
    if box == "no answer":
        return "no-answer" if known in CAN_HOLD_WORK else "reset"
    return "not-on-its-share" if known in CAN_HOLD_WORK else "reset"


def test_each_state_meets_each_sandbox_as_in_the_table(tmp_path):
    def case(job):
        known, box = job
        house = House(tmp_path / f"{list(KNOWN).index(known)}-{list(BOXES).index(box)}")
        house.moved()
        for agent in ("coordinator", "health"):
            house.box(agent)
            house.known(agent, f"proved {OWN}")
        if BOXES[box] is not None:
            house.box("finance", work=known in CAN_HOLD_WORK, **BOXES[box])
        if KNOWN[known]:
            house.known("finance", KNOWN[known])
        code, out = house.run(**(SHORT if box in ("stopped for good", "error", "never ready") else {}))
        world, want = house.world(), expected(known, box)
        name = NAMES["finance"]
        house.shares_are_clean()
        if want in ("ok", "reset"):
            assert code == 0, out
            assert (world["boxes"][name]["id"] == OWN) == (want == "ok"), out
            house.good()
        else:
            assert code == 1 and f"reason={want} agent=finance name={name}" in out, out
            assert 'runbook="The guard of mode remote stopped the start"' in out
            assert world["boxes"][name]["id"] == OWN and world["made"] == 0 and world["lost"] == [], out
            assert house.known("finance") == (f"failed {OWN}" if want == "not-on-its-share" else KNOWN[known])
            assert house.record.exists()
    many([(k, b) for k in KNOWN for b in BOXES], case)


def first_switch(house):
    house.moved()
    for agent in NAMES:
        house.box(agent, claim="local", source=source(OLD), work=False)


def no_sandbox(house):
    house.moved()


def three_ways(house):
    house.moved()
    house.box("coordinator")
    house.known("coordinator", f"proved {OWN}")
    house.box("finance", claim="local", source=source(OLD), work=False)
    house.box("health", source=source(OLD))
    house.known("health", f"proved {OWN}")


def all_stopped(house):
    house.moved()
    for agent in NAMES:
        house.box(agent, phase="Stopped")
        house.known(agent, f"proved {OWN}")


STORIES = [first_switch, no_sandbox, three_ways, all_stopped]


@pytest.mark.parametrize("story", STORIES, ids=lambda s: s.__name__)
def test_a_stop_after_each_write_and_a_rerun(tmp_path, story):
    whole = House(tmp_path / "whole")
    story(whole)
    code, out = whole.run()
    assert code == 0 and out.splitlines()[-1] == "sandbox-guard result=ok mode=remote proved=3", out
    whole.good()
    writes = int((whole.fake / "count").read_text())
    assert writes >= 10

    def case(at):
        house = House(tmp_path / str(at))
        story(house)
        code, out = house.run(STOP_AT=str(at))
        # The last write is the removal of the work folder, after the end.
        assert code != 0 or at == writes, out
        # No record means that each sandbox is proved.
        if not house.record.exists():
            house.good()
        code, out = house.run()
        assert code == 0, out
        house.good()
        house.shares_are_clean()
    many(range(1, writes + 1), case)


def test_a_sandbox_with_work_on_another_claim_survives_a_stop_after_each_write(tmp_path):
    """Z18: the reset for a new image stopped before its delete, and the claim is wrong now."""
    def case(at):
        house = House(tmp_path / str(at))
        house.moved()
        house.known("coordinator", f"resetting {OWN} held")
        house.box("coordinator", claim="local", source=source(OLD))
        for more in ({"STOP_AT": str(at)}, {}, {}):
            code, out = house.run(**more)
            assert code != 0, out
            world = house.world()
            assert world["boxes"][NAMES["coordinator"]]["id"] == OWN and world["lost"] == [], out
        assert house.known("coordinator") == f"failed {OWN}"
    many(range(1, 8), case)


@pytest.mark.parametrize("line", [f"resetting {GONE} held", f"resetting {GONE} absent"])
def test_a_later_reset_does_not_change_the_line_of_the_first(tmp_path, line):
    """Z22: a sandbox with another ID than the old one held no work, so no stop
    in its reset may make it look like one that did."""
    def prepare(at):
        house = House(tmp_path / str(at))
        house.moved()
        for agent in ("finance", "health"):
            house.box(agent)
            house.known(agent, f"proved {OWN}")
        house.known("coordinator", line)
        house.box("coordinator", claim="local", work=False)
        return house

    whole = prepare("whole")
    code, out = whole.run()
    assert code == 0, out
    writes = int((whole.fake / "count").read_text())

    def case(at):
        house = prepare(at)
        house.run(STOP_AT=str(at))
        if house.world()["boxes"].get(NAMES["coordinator"], {}).get("id") == OWN:
            assert house.known("coordinator") == line
        code, out = house.run()
        assert code == 0, out
        house.good()
    many(range(1, writes + 1), case)


def test_one_reset_at_most_for_each_agent_and_start(house):
    first_switch(house)
    house.plan("finance", {"claim": "local"}, {"claim": "local"})
    code, out = house.run()
    assert code == 1 and "reason=no-second-reset why=not-on-its-share agent=finance" in out, out
    assert house.known("finance") == f"resetting {OWN} absent" and house.record.exists()
    assert house.world()["made"] == 2
    # The next start tries again, and coordinator stays as it is.
    code, out = house.run()
    assert code == 1 and house.world()["made"] == 3, out
    code, out = house.run()
    assert code == 0 and house.world()["made"] == 5, out
    house.good()


def test_a_sandbox_that_the_guard_made_gets_one_reset(house):
    house.moved()
    house.plan("coordinator", {"phase": "Error", "dead": True})
    code, out = house.run(**SHORT)
    assert code == 0 and house.world()["made"] == 4, out
    house.good()


@pytest.mark.parametrize("fault", ["down", "no-mount", "no-copy", "id", "phase"])
def test_a_failed_read_or_a_missing_part_changes_nothing(house, fault):
    first_switch(house)
    if fault == "down":
        (house.fake / "down").touch()
    elif fault == "no-mount":
        text = (house.tmp / "mounts").read_text().splitlines(keepends=True)
        (house.tmp / "mounts").write_text("".join(text[:-1]))
    elif fault == "no-copy":
        (house.file("health").parent / "done").unlink()
    else:
        house.box("coordinator", **{fault: ""})
    before = house.world()["boxes"]
    code, out = house.run()
    reason = {"no-mount": "share-not-mounted agent=health", "no-copy": "copy-not-done agent=health"}.get(fault, "read agent=coordinator")
    assert code == 1 and f"reason={reason}" in out, out
    assert house.world()["boxes"] == before and house.record.exists()
    assert not any(house.known(a) for a in NAMES)


@pytest.mark.parametrize("text", ["", "proved\n", f"proved {OWN}\nfailed {OWN}\n", f"resetting {OWN}\n", None])
def test_a_state_file_that_can_not_be_read_stops_the_start(house, text):
    all_stopped(house)
    if text is None:
        house.file("finance").unlink()
        house.file("finance").mkdir()
    else:
        house.file("finance").write_text(text)
    code, out = house.run()
    assert code == 1 and "reason=state-file agent=finance" in out and 'state="unreadable"' in out, out
    assert "finance" not in str(house.world()["log"]) and house.world()["made"] == 0 and house.record.exists()


@pytest.mark.parametrize("what", ["state", "share", "record"])
def test_a_write_that_fails_stops_the_start(house, what):
    # A folder at the name: root in a test container can write any file.
    first_switch(house)
    if what == "state":
        house.file("coordinator").with_name("sandbox.partial").mkdir()
    elif what == "share":
        (house.shares / "coordinator/.tnwks-share-proof-x").mkdir()
    else:
        house.record.unlink()
        house.record.mkdir()
    code, out = house.run()
    reason = {"state": "state-write agent=coordinator", "share": "proof-write agent=coordinator", "record": "record"}[what]
    assert code == 1 and f"reason={reason}" in out, out
    if what == "state":
        assert house.world()["boxes"][NAMES["coordinator"]]["id"] == OWN


@pytest.mark.parametrize("mode,image,reason", [("remote", OLD, "image-of-mode-mirror-in-mode-remote"),
                                               ("mirror", NEW, "image-of-mode-remote-in-mode-mirror")])
def test_a_mode_with_the_image_of_the_other_mode_stops_the_start(house, mode, image, reason):
    first_switch(house)
    house.config(mode, image)
    code, out = house.run()
    assert code == 1 and f"reason={reason}" in out and house.world()["log"] == [], out


def failed(house):
    """finance worked on another claim, and the guard found it."""
    all_stopped(house)
    house.box("finance", claim="local")
    (house.fake / f"local-{NAMES['finance']}/work.md").write_text("only here\n")


def pair(agent):
    return f"{agent}={NAMES[agent]}"


def test_a_person_deletes_the_failed_sandbox_and_the_next_start_makes_it(house):
    failed(house)
    code, out = house.run("delete", pair("finance"))
    assert code == 1 and "reason=delete-refused no-guard-waits" in out, out
    guard = house.start(GUARD_HOLD_SECONDS="100")
    try:
        assert any("reason=not-on-its-share agent=finance" in line for line in iter(guard.stdout.readline, ""))
        assert guard.poll() is None and (house.tmp / "guard.hold").exists()
        world = house.world()
        assert world["boxes"][NAMES["finance"]]["claim"] == "local"
        code, out = house.run("compare", pair("finance"))
        assert code == 3 and "./work.md" in out and "result=differs files=1" in out, out
        # Another name, and a gateway that listens.
        code, out = house.run("delete", "infra=oc-1xq4os1q6gv2p7xa")
        assert code == 1 and "not-a-sandbox-of-this-guard" in out, out
        proc = house.tmp / "proc"
        (proc / "net").mkdir(parents=True)
        (proc / str(guard.pid)).symlink_to(f"/proc/{guard.pid}")
        (proc / "net/tcp").write_text("  sl  local_address rem_address   st\n   0: 00000000:4965 00000000:0000 0A 0\n")
        code, out = house.run("delete", pair("finance"), PROC=str(proc))
        assert code == 1 and "reason=delete-refused the-gateway-runs" in out, out
        assert NAMES["finance"] in house.world()["boxes"]
        (proc / "net/tcp").write_text("  sl  local_address rem_address   st\n   0: 00000000:4965 00000000:0000 01 0\n")
        code, out = house.run("delete", pair("finance"), PROC=str(proc))
        assert code == 0 and "agent=finance name=oc-5acepqz0eukpja2x result=deleted" in out, out
        (house.tmp / "guard.hold").unlink()
        assert guard.wait(timeout=60) == 1
    finally:
        if guard.poll() is None:
            guard.send_signal(signal.SIGKILL)
        guard.communicate()
    world = house.world()
    # The person saved the file first.
    assert world["lost"] == [NAMES["finance"]]
    house.world({**world, "lost": []})
    code, out = house.run()
    assert code == 0, out
    house.good()


def test_a_hold_file_of_a_dead_guard_allows_no_delete(house):
    failed(house)
    for text in ("", "x", str(os.getpid()), "999999999"):
        (house.tmp / "guard.hold").write_text(text)
        code, out = house.run("delete", pair("finance"))
        assert code == 1 and "reason=delete-refused no-guard-waits" in out, out
    assert NAMES["finance"] in house.world()["boxes"]


def test_compare_reads_both_sides_and_changes_nothing(house):
    all_stopped(house)
    house.box("health")
    (house.shares / "health/link").symlink_to("Notes/one.md")
    code, out = house.run("compare", pair("health"))
    assert code == 0 and "result=same files=2" in out, out
    house.box("health", mute=True)
    code, out = house.run("compare", pair("health"))
    assert code == 1 and "reason=compare-no-answer" in out, out
    house.box("health", claim="local")
    local = house.fake / f"local-{NAMES['health']}"
    (local / "Notes").mkdir()
    (local / "Notes/one.md").write_text("newer\n")
    (local / "gone").symlink_to("nowhere")
    before = house.world()["boxes"]
    code, out = house.run("compare", pair("health"))
    assert code == 3 and "result=differs files=2" in out and "link:nowhere  ./gone" in out, out
    assert house.world()["boxes"] == before


def copy(house, script):
    env = house.env(SHARES=str(house.shares), STATE=str(house.data / "state"), RECORDS=str(house.data))
    done = subprocess.run(["sh", str(SCRIPTS / script), "in-place", *(f"{a}={EXPORTS[a]}" for a in NAMES)],
                          env=env, capture_output=True, text=True, timeout=100, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("back", ["way back", "plain revert"])
def test_a_failed_proof_then_the_way_back_then_a_second_switch(house, back):
    def mirror():
        house.config("mirror", OLD)
        code, out = house.run()
        assert code == 0 and out.splitlines()[-1] == "sandbox-guard result=ok mode=mirror other-image-sandboxes=0", out
        assert not any(b["source"] == source(NEW) for b in house.world()["boxes"].values())

    def switch():
        house.config()
        copy(house, "share-move.sh")
        assert not any(house.known(a) for a in NAMES)
        code, out = house.run()
        assert code == 0, out
        house.good()

    for agent in NAMES:
        house.box(agent, claim="local", source=source(OLD), work=False)
        workspace = house.data / f"state/workspace-{agent}"
        workspace.mkdir()
        (workspace / "AGENTS.md").write_text(f"first {agent}\n")
    mirror()
    switch()
    # Each later start copies nothing.
    copy(house, "share-move.sh")
    assert house.run()[0] == 0
    (house.shares / "health/AGENTS.md").write_text("in mode remote\n")
    world = house.world()
    world["boxes"][NAMES["finance"]].update(claim="local", work=False)
    house.world(world)
    code, out = house.run()
    assert code == 1 and "reason=not-on-its-share agent=finance" in out, out
    assert house.known("finance").startswith("failed ") and not house.record.exists()
    mirror()
    assert house.world()["boxes"] == {}
    workspace = house.data / "state/workspace-health/AGENTS.md"
    if back == "way back":
        copy(house, "share-back.sh")
        assert workspace.read_text() == "in mode remote\n"
    else:
        assert workspace.read_text() == "first health\n"
    workspace.write_text("in mode mirror\n")
    for agent in NAMES:
        house.box(agent, claim="local", source=source(OLD), work=False)
    switch()
    assert (house.shares / "health/AGENTS.md").read_text() == "in mode mirror\n"
    house.shares_are_clean()


@pytest.mark.parametrize("case", ["another agent", "another server", "swapped", "covered", "no export"])
def test_a_share_from_another_export_stops_the_start_before_a_change(house, case):
    """The guard and the sandbox can have the same wrong share: the proof
    passes then, so the source of the mount decides."""
    house.moved()
    for agent in NAMES:
        house.box(agent, claim="local")
    mounts = (house.tmp / "mounts").read_text()
    path = f"{house.tmp}/mounted/workspace-finance"
    more, reason = {}, "share-of-another-export"
    if case == "another agent":
        mounts = mounts.replace(f"{EXPORTS['finance']} {path} ", f"{EXPORTS['health']} {path} ")
    elif case == "another server":
        mounts = mounts.replace(f"{EXPORTS['finance']} {path} ", f"10.5.0.4:/vault-finance {path} ")
    elif case == "swapped":
        more["GUARD_EXPORTS"] = " ".join(f"{a}={EXPORTS[b]}" for a, b in
                                         (("coordinator", "coordinator"), ("finance", "health"), ("health", "finance")))
    elif case == "covered":
        mounts += f"{EXPORTS['coordinator']} {path} nfs4 rw 0 0\n"
    else:
        more["GUARD_EXPORTS"] = f"coordinator={EXPORTS['coordinator']} health={EXPORTS['health']}"
        reason = "no-export"
    (house.tmp / "mounts").write_text(mounts)
    before = house.world()["boxes"]
    code, out = house.run(**more)
    assert code == 1 and f"reason={reason} agent=finance" in out, out
    assert house.world()["boxes"] == before and house.record.exists()
    house.shares_are_clean()


def test_a_start_that_hangs_does_not_take_the_limit_more_than_once(house):
    """Each start may wait for the whole limit, so a second one after the limit
    would double the time."""
    house.moved()
    for agent in NAMES:
        house.box(agent)
        house.known(agent, f"proved {OWN}")
    house.box("coordinator", phase="Stopped", dead=True, hangs=True)
    house.known("coordinator", f"failed {OWN}")
    code, out = house.run()
    assert code == 1 and "reason=not-ready agent=coordinator" in out, out
    starts = [line for line in house.world()["log"] if line == f"sandbox start {NAMES['coordinator']}"]
    assert len(starts) == 1, starts


@pytest.mark.parametrize("line", ["proved", "failed"])
def test_a_first_look_slower_than_the_limit_still_gets_a_start(house, line):
    """The limit begins with the first answer. Else a slow sandbox gateway leads
    to a reset, or to a stop, with no start tried."""
    house.moved()
    for agent in NAMES:
        house.box(agent)
        house.known(agent, f"proved {OWN}")
    house.box("coordinator", phase="Stopped", slow=6)
    house.known("coordinator", f"{line} {OWN}")
    code, out = house.run(GUARD_READY_SECONDS="5")
    assert code == 0, out
    world = house.world()
    assert world["log"].count(f"sandbox start {NAMES['coordinator']}") == 1 and world["made"] == 0, world["log"]
    house.good()
