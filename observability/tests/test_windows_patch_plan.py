"""infrastructure/ansible/scripts/windows-patch-plan.py: the plan, the request
and the check summary of a Windows patch window (Design Doc 0008 of the CoE,
sections 4.1.3, 4.1.4 and 7, Appendices B and C).

The script runs as the play runs it, `python -I` in a process of its own, with
files in a temporary folder. It calls no `gh` and reaches no network; the
environment of each run still has no GitHub credential and a `gh` on PATH that
fails, so a change that adds a call can not reach the real one.

All update IDs, KB numbers and titles here are made up.
"""

import copy
import datetime as dt
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infrastructure/ansible/scripts/windows-patch-plan.py"
RULES = ROOT / "infrastructure/ansible/inventory/patch-rules"

WINDOW = "2026-12-10"
START = "2026-12-10T11:00:00Z"
SEARCHED = "2026-12-09T18:04:11Z"


@pytest.fixture(scope="module")
def isolated(tmp_path_factory):
    """An environment with no GitHub credential, an empty gh config, and a gh
    on PATH that fails loudly. Checked before the first run."""
    base = tmp_path_factory.mktemp("isolated")
    stub = base / "bin"
    stub.mkdir()
    gh = stub / "gh"
    gh.write_text("#!/bin/sh\necho 'the test reached gh' >&2\nexit 97\n")
    gh.chmod(0o755)
    (base / "gh-config").mkdir()
    env = {k: v for k, v in os.environ.items()
           if k not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_HOST", "GH_CONFIG_DIR")}
    env["GH_CONFIG_DIR"] = str(base / "gh-config")
    env["PATH"] = f"{stub}:/usr/bin:/bin"
    assert shutil.which("gh", path=env["PATH"]) == str(gh)
    assert subprocess.run(["gh", "auth", "status"], env=env, capture_output=True, check=False).returncode == 97
    return env


def guid(n):
    return f"{n:08x}-0000-4000-8000-{n:012x}"


def update(n, kb, cls="Security Updates", release="2026-12-08", browse_only=False, revision=200):
    return {"update_id": guid(n), "revision": revision, "kb": kb, "title": f"Made-up title {n}",
            "classification": cls, "release_date": release, "browse_only": browse_only}


def offered(*updates, wsl="3.0.5.0", local_date="2026-12-09", searched=SEARCHED):
    return {"version": 1, "searched_at_utc": searched, "local_date": local_date, "error": None,
            "reboot_pending": False, "wsl_installed_version": wsl, "updates": list(updates)}


def rule(**change):
    base = yaml.safe_load((RULES / "site2.yml").read_text())
    base.update(change)
    return base


class Run:
    def __init__(self, env, folder):
        self.env, self.folder = env, folder

    def file(self, name, content):
        path = self.folder / name
        if isinstance(content, (bytes, str)):
            path.write_bytes(content if isinstance(content, bytes) else content.encode())
        elif name.endswith(".yml"):
            path.write_text(yaml.safe_dump(content, sort_keys=False))
        else:
            path.write_text(json.dumps(content))
        return str(path)

    def __call__(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], env=self.env, cwd=self.folder,
                              capture_output=True, text=True, timeout=60, check=False)

    def plan(self, offer, the_rule=None, blocked=(), soak=None, host_key="site2", window=WINDOW, start=START,
             dry_run=None):
        the_rule = the_rule if the_rule is not None else rule()
        args = ["plan", "--rule", self.file("rule.yml", the_rule), "--offered", self.file("offered.json", offer),
                "--blocked", self.file("blocked.json", list(blocked)), "--host-key", host_key,
                "--window-date", window, "--window-start-utc", start,
                "--plan-out", str(self.folder / "plan.json"), "--summary-out", str(self.folder / "summary.md"),
                "--digest-out", str(self.folder / "digest")]
        if soak is not None:
            args += ["--soak", self.file("soak.json", soak)]
        if dry_run is not None:
            args += ["--dry-run", dry_run]
        result = self(*args)
        plan = json.loads((self.folder / "plan.json").read_text()) if result.returncode in (0, 2) else None
        summary = (self.folder / "summary.md").read_text() if (self.folder / "summary.md").exists() else ""
        return result, plan, summary


@pytest.fixture
def run(isolated, tmp_path):
    return Run(isolated, tmp_path)


def kbs(plan):
    return [u["kb"] for u in plan["updates"]]


def reasons(plan):
    return {d["kb"]: d["reason"] for d in plan["decisions"]}


# --- The rule files of the repo -------------------------------------------------------------


@pytest.mark.parametrize("key", ["site1", "site2"])
def test_the_rule_file_of_each_host_is_valid(run, key):
    the_rule = yaml.safe_load((RULES / f"{key}.yml").read_text())
    assert the_rule["host_key"] == key
    result, plan, _ = run.plan(offered(update(1, "KB5000001")), the_rule=the_rule, host_key=key,
                               soak={"version": 1, "window_id": "2026-12-05-1", "state": "done",
                                     "ended_utc": "2026-12-05T13:00:00Z",
                                     "installed": [{"update_id": guid(1), "revision": 200, "kb": "KB5000001"}]})
    assert result.returncode == 0, result.stderr
    assert kbs(plan) == ["KB5000001"]


def test_site_1_soaks_after_site_2_and_site_2_waits_two_days():
    site1 = yaml.safe_load((RULES / "site1.yml").read_text())
    site2 = yaml.safe_load((RULES / "site2.yml").read_text())
    assert site1["soak"] == {"after": "site2", "hours": 72} and site1["min_age_days"] is None
    assert site2["soak"] is None and site2["min_age_days"] == 2
    assert site1["wsl"] == site2["wsl"]
    assert site1["max_updates"] == site2["max_updates"] == 10


# --- Determinism ------------------------------------------------------------------------------


def test_the_same_inputs_give_the_same_plan_byte_for_byte(run):
    items = [update(n, f"KB50000{n:02d}") for n in range(1, 8)]
    first, plan, _ = run.plan(offered(*items))
    assert first.returncode == 0, first.stderr
    one = (run.folder / "plan.json").read_bytes()
    random.Random(4).shuffle(items)
    again, _, _ = run.plan(offered(*items))
    assert again.returncode == 0
    # A shuffled offer is other bytes, so only offered_sha256 may differ.
    two = json.loads((run.folder / "plan.json").read_bytes())
    assert {**json.loads(one), "offered_sha256": None} == {**two, "offered_sha256": None}
    third, _, _ = run.plan(offered(*items))
    assert third.returncode == 0
    assert (run.folder / "plan.json").read_bytes() == json.dumps(two, indent=2).encode() + b"\n"
    assert plan["updates"] == sorted(plan["updates"], key=lambda u: u["update_id"])


def test_digest_vector():
    """The digest of the contract (the executor of task 2.1 recomputes it)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("windows_patch_plan", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    updates = [{"update_id": guid(1), "revision": 200, "kb": "KB5000001"},
               {"update_id": guid(2), "revision": 1, "kb": "KB5000002"}]
    text = (f"tnwks-windows-patch-plan 1\nupdate {guid(1)} 200 KB5000001\n"
            f"update {guid(2)} 1 KB5000002\nwsl none\n")
    assert module.canonical(updates, None) == text.encode("ascii")
    assert module.digest(updates, None) == hashlib.sha256(text.encode("ascii")).hexdigest()
    # The same vector is in the contract of the executor.
    assert module.digest(updates, None) == "2e3ef727a40a5349ab45ba4b8cf9a38cc1750486ff02e9e82487d5831a239c83"
    wsl = {"version": "3.0.5", "msi_sha256": "a" * 64}
    assert module.canonical([], wsl) == f"tnwks-windows-patch-plan 1\nwsl 3.0.5 {'a' * 64}\n".encode()


# --- The rule --------------------------------------------------------------------------------


def test_each_reason(run):
    the_rule = rule(extra=[{"kb": "KB5000009", "reason": "a made-up fix outside the classes"}])
    result, plan, _ = run.plan(offered(
        update(1, "KB5000001"),
        update(2, "KB5000002", cls="Drivers"),
        update(3, "KB5000003", cls="Tools"),
        update(4, "KB5000004", cls="Updates", browse_only=True),
        update(5, None),
        update(6, "KB5000006", release="2026-12-09"),
        update(7, "KB5000007", cls="Definition Updates"),
        update(9, "KB5000009", cls="Tools"),
    ), the_rule=the_rule)
    assert result.returncode == 0, result.stderr
    assert kbs(plan) == ["KB5000001", "KB5000009"]
    assert reasons(plan) == {
        "KB5000001": "class Security Updates", "KB5000002": "excluded_class", "KB5000003": "not_in_classes",
        "KB5000004": "optional", None: "no_kb", "KB5000006": "too_new", "KB5000007": "excluded_class",
        "KB5000009": "extra: a made-up fix outside the classes"}
    assert plan["counts"] == {"offered": 8, "selected": 2, "no_classification": 0, "no_release_date": 0,
                              "excluded_class": 2, "not_in_classes": 1,
                              "optional": 1, "no_kb": 1, "blocked": 0, "too_new": 1, "not_soaked": 0,
                              "over_cap": 0}


def test_the_minimum_age_counts_to_the_window_date(run):
    # Released 2026-12-08: two days old on 2026-12-10, one day on 2026-12-09.
    result, plan, _ = run.plan(offered(update(1, "KB5000001")))
    assert result.returncode == 0 and kbs(plan) == ["KB5000001"]
    result, plan, _ = run.plan(offered(update(1, "KB5000001")), window="2026-12-09", start="2026-12-09T19:00:00Z")
    assert result.returncode == 2 and kbs(plan) == []


def test_the_cap_keeps_the_oldest_releases(run):
    items = [update(n, f"KB50000{n:02d}", release=f"2026-11-{n:02d}") for n in range(1, 13)]
    result, plan, _ = run.plan(offered(*items))
    assert result.returncode == 0
    assert sorted(kbs(plan)) == [f"KB50000{n:02d}" for n in range(1, 11)]
    assert plan["counts"]["over_cap"] == 2
    assert reasons(plan)["KB5000011"] == reasons(plan)["KB5000012"] == "over_cap"


# --- The blocked list ------------------------------------------------------------------------


def test_a_block_holds_until_its_end(run):
    blocked = [{"kb": "KB5000002", "reason": "made up", "until": "2026-12-20"},
               {"kb": "KB5000003", "reason": "made up", "until": "2026-12-09"}]
    result, plan, _ = run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002"), update(3, "KB5000003")),
                               blocked=blocked)
    assert result.returncode == 0, result.stderr
    assert kbs(plan) == ["KB5000001", "KB5000003"]
    assert reasons(plan)["KB5000002"] == "blocked"


@pytest.mark.parametrize("until", ["2026-12-24", None])
def test_a_block_past_14_days_or_with_no_end_fails(run, until):
    blocked = [{"kb": "KB5000002", "reason": "made up", "until": until}]
    result, plan, summary = run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002")), blocked=blocked)
    assert result.returncode == 1 and plan is None
    assert "blocked[0].until" in result.stderr
    assert "KB5000002" not in result.stderr + result.stdout + summary


def test_a_block_of_14_days_passes(run):
    blocked = [{"kb": "KB5000002", "reason": "made up", "until": "2026-12-23"}]
    result, _, _ = run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002")), blocked=blocked)
    assert result.returncode == 0, result.stderr


def test_the_public_output_holds_no_blocked_kb_no_title_and_no_time(run):
    blocked = [{"kb": "KB5000002", "reason": "a made-up regression", "until": "2026-12-20"}]
    result, plan, summary = run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002"),
                                             update(3, "KB5000003", cls="Drivers")), blocked=blocked)
    assert result.returncode == 0
    public = summary + result.stdout + result.stderr
    assert "KB5000001" in summary and plan["plan_digest"] in summary
    for secret in ("KB5000002", "KB5000003", "regression", "Made-up title", "11:00", "18:04", "T11", "T18",
                   guid(1), "site_wsl", "WSL-02", "DESKTOP"):
        assert secret not in public, secret
    assert "blocked 1" in summary
    # The plan file on the host keeps every decision.
    assert reasons(plan)["KB5000002"] == "blocked"


# --- The soak of site 1 ----------------------------------------------------------------------


def soak_record(ended="2026-12-06T13:00:00Z", state="done", ids=(1,)):
    return {"version": 1, "window_id": "2026-12-06-1", "state": state, "ended_utc": ended,
            "installed": [{"update_id": guid(n), "revision": 200, "kb": f"KB50000{n:02d}"} for n in ids]}


def site1(run, soak, start=START):
    return run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002", release="2026-11-11")),
                    the_rule=yaml.safe_load((RULES / "site1.yml").read_text()), host_key="site1", soak=soak,
                    start=start)


def test_site_1_takes_only_what_a_green_site_2_window_installed_72_hours_before(run):
    result, plan, _ = site1(run, soak_record())
    assert result.returncode == 0, result.stderr
    assert kbs(plan) == ["KB5000001"]
    assert reasons(plan)["KB5000002"] == "not_soaked"


@pytest.mark.parametrize("soak", [None, soak_record(state="failed"), soak_record(ended="2026-12-07T11:00:01Z")])
def test_no_soak_record_a_failed_window_or_a_short_soak_soaks_nothing(run, soak):
    result, plan, _ = site1(run, soak)
    assert result.returncode == 2
    assert kbs(plan) == [] and plan["counts"]["not_soaked"] == 2


def test_a_soak_of_exactly_72_hours_passes(run):
    result, plan, _ = site1(run, soak_record(ended="2026-12-07T11:00:00Z"))
    assert result.returncode == 0 and kbs(plan) == ["KB5000001"]


# --- WSL -------------------------------------------------------------------------------------


def test_wsl_is_in_the_plan_only_when_the_host_runs_another_version(run):
    _, plan, summary = run.plan(offered(update(1, "KB5000001"), wsl="3.0.5.0"))
    assert plan["wsl"] is None and "| WSL | no change |" in summary
    _, plan, summary = run.plan(offered(update(1, "KB5000001"), wsl="3.0.3.0"))
    site2 = yaml.safe_load((RULES / "site2.yml").read_text())["wsl"]
    assert plan["wsl"] == {"version": "3.0.5",
                           "url": "https://github.com/microsoft/WSL/releases/download/3.0.5/wsl.3.0.5.0.x64.msi",
                           "msi_sha256": site2["msi_sha256"]}
    assert "3.0.3" not in summary


def test_a_wsl_change_alone_is_a_plan(run):
    result, plan, _ = run.plan(offered(wsl="3.0.3.0"))
    assert result.returncode == 0 and plan["updates"] == [] and plan["wsl"]


def test_a_host_that_does_not_report_its_wsl_fails(run):
    result, _, _ = run.plan(offered(update(1, "KB5000001"), wsl=None))
    assert result.returncode == 1 and "wsl_installed_version" in result.stderr


# --- Dates, inputs, errors -------------------------------------------------------------------


@pytest.mark.parametrize(("window", "start", "why"), [
    ("2026-12-17", "2026-12-17T11:00:00Z", "more than 7 days"),
    ("2026-12-08", "2026-12-08T11:00:00Z", "before the host's date"),
    ("2026-12-09", "2026-12-09T17:00:00Z", "not after the search"),
    ("2026-12-10", "2026-12-13T11:00:00Z", "not on the window date"),
])
def test_a_window_date_out_of_range_fails(run, window, start, why):
    result, _, _ = run.plan(offered(update(1, "KB5000001")), window=window, start=start)
    assert result.returncode == 1 and why in result.stderr, result.stderr


def test_seven_days_ahead_passes(run):
    result, _, _ = run.plan(offered(update(1, "KB5000001", release="2026-11-11")), window="2026-12-16",
                            start="2026-12-16T11:00:00Z")
    assert result.returncode == 0, result.stderr


def test_an_empty_plan_arms_only_a_dry_run(run):
    """A real arm of an empty plan installs nothing: it is refused. A dry run
    of an empty plan opens and closes the window, so the executor is tested
    when the host offers nothing to install."""
    for dry_run in (None, "false"):
        result, _, summary = run.plan(offered(), dry_run=dry_run)
        assert result.returncode == 2 and "nothing to arm" in result.stderr
        assert "no update" in summary and "empty list" not in summary
    result, plan, summary = run.plan(offered(), dry_run="true")
    assert result.returncode == 0, result.stderr
    assert plan["updates"] == [] and plan["wsl"] is None
    # The digest of an empty list: the header line and `wsl none`.
    assert plan["plan_digest"] == hashlib.sha256(b"tnwks-windows-patch-plan 1\nwsl none\n").hexdigest()
    assert (run.folder / "digest").read_text() == plan["plan_digest"] + "\n"
    assert "Dry run, empty list" in summary


@pytest.mark.parametrize("change", [
    {"classification": None}, {"release_date": None}, {"kb": "KB12345"}, {"kb": "KB123456789"}, {"kb": "5000001"},
])
def test_an_update_out_of_the_limits_is_left_out_and_the_rest_counts(run, change):
    odd = {**update(2, "KB5000002"), **change}
    result, plan, _ = run.plan(offered(update(1, "KB5000001"), odd))
    assert result.returncode == 0, result.stderr
    assert kbs(plan) == ["KB5000001"]
    (decision,) = [d for d in plan["decisions"] if d["update_id"] == guid(2)]
    assert decision["reason"] == {"classification": "no_classification", "release_date": "no_release_date"}.get(
        next(iter(change)), "no_kb")


def test_an_extra_with_no_classification_is_left_out(run):
    the_rule = rule(extra=[{"kb": "KB5000002", "reason": "made up"}])
    result, plan, _ = run.plan(offered(update(1, "KB5000001"), update(2, "KB5000002", cls=None)), the_rule=the_rule)
    assert result.returncode == 0 and kbs(plan) == ["KB5000001"]
    assert reasons(plan)["KB5000002"] == "no_classification"


def test_a_revision_of_0_fails_the_offered_list(run):
    result, _, summary = run.plan(offered(update(1, "KB5000001", revision=0)))
    assert result.returncode == 1 and "offered.updates[0].revision" in result.stderr
    assert "Refused: offered.updates[0].revision" in summary


@pytest.mark.parametrize("cap", [11, 50])
def test_a_cap_above_10_fails_the_rule(run, cap):
    result, _, _ = run.plan(offered(update(1, "KB5000001")), the_rule=rule(max_updates=cap))
    assert result.returncode == 1 and "rule.max_updates" in result.stderr


@pytest.mark.parametrize(("field", "value", "why"), [
    ("revision", 0, "revision"), ("kb", "KB1234", "kb"), ("classification", None, "classification"),
    ("release_date", None, "release_date"),
])
def test_the_request_refuses_a_plan_out_of_the_limits(run, field, value, why):
    plan = make_plan(run, update(1, "KB5000001"))
    plan["updates"][0][field] = value
    plan["plan_digest"] = __import__("hashlib").sha256(
        f"tnwks-windows-patch-plan 1\nupdate {guid(1)} {plan['updates'][0]['revision']} "
        f"{plan['updates'][0]['kb']}\nwsl none\n".encode()).hexdigest()
    result, _ = request(run, plan)
    assert result.returncode == 1 and f"plan.updates[0].{why}" in result.stderr, result.stderr


@pytest.mark.parametrize("change", [
    {"host_key": "site1"}, {"version": 2}, {"min_age_days": None}, {"max_updates": 0},
    {"classes": ["Drivers"]}, {"extra": [{"kb": "5000001", "reason": "x"}]}, {"unknown": 1},
    {"wsl": {"version": "3.0.5", "msi_sha256": "00", "previous": "3.0.3", "previous_msi_sha256": "a" * 64}},
    {"soak": {"after": "site2", "hours": 72}},
])
def test_a_bad_rule_fails(run, change):
    result, _, _ = run.plan(offered(update(1, "KB5000001")), the_rule=rule(**change))
    assert result.returncode == 1 and result.stderr.startswith("refused: rule"), result.stderr


def test_an_offered_list_with_an_error_or_a_duplicate_fails(run):
    broken = offered(update(1, "KB5000001"))
    broken["error"] = "made-up search failure"
    result, _, _ = run.plan(broken)
    assert result.returncode == 1 and "made-up search failure" not in result.stderr
    twice = offered(update(1, "KB5000001"), update(1, "KB5000001"))
    result, _, _ = run.plan(twice)
    assert result.returncode == 1 and "listed twice" in result.stderr
    result, _, _ = run.plan(b"\xef\xbb\xbf" + json.dumps(offered(update(1, "KB5000001"))).encode())
    assert result.returncode == 0, result.stderr


def test_an_offered_list_with_a_pending_restart_fails(run):
    pending = offered(update(1, "KB5000001"))
    pending["reboot_pending"] = True
    result, _, _ = run.plan(pending)
    assert result.returncode == 1 and "a restart is pending" in result.stderr, result.stderr


# --- The request -----------------------------------------------------------------------------


def make_plan(run, *items, wsl="3.0.5.0", host_key="site2"):
    the_rule = yaml.safe_load((RULES / f"{host_key}.yml").read_text())
    soak = soak_record(ids=range(1, 10)) if host_key == "site1" else None
    result, plan, _ = run.plan(offered(*items, wsl=wsl), the_rule=the_rule, host_key=host_key, soak=soak)
    assert result.returncode in (0, 2), result.stderr
    return plan


def plus_hour(text):
    moment = dt.datetime.fromisoformat(text) + dt.timedelta(hours=1)
    return moment.isoformat()


def request(run, plan, digest=None, host_key="site2", now="2026-12-09T20:00:00-08:00",
            not_before="2026-12-10T03:00:00-08:00", deadline=None, others=(), run_id="12345678901",
            approver="owner-login", session="stop", dry_run="false", window=WINDOW):
    path = run.file("plan.json", plan)
    result = run("request", "--plan", path, "--digest", digest or plan["plan_digest"], "--host-key", host_key,
                 "--window-date", window, "--now-local", now, "--not-before-local", not_before,
                 "--deadline-local", deadline or plus_hour(not_before),
                 "--others", run.file("others.json", list(others)),
                 "--run-id", run_id, "--approver", approver, "--session", session, "--dry-run", dry_run,
                 "--out", str(run.folder / "request.json"), "--summary-out", str(run.folder / "armed.md"))
    req = json.loads((run.folder / "request.json").read_text()) if result.returncode == 0 else None
    return result, req


def test_the_request_has_the_fields_of_appendix_c(run):
    plan = make_plan(run, update(1, "KB5000001"), update(2, "KB5000002"))
    result, req = request(run, plan)
    assert result.returncode == 0, result.stderr
    assert req == {
        "version": 1, "window_id": "2026-12-10-12345678901", "host_key": "site2",
        "not_before_local": "2026-12-10T03:00:00-08:00", "start_deadline_local": "2026-12-10T04:00:00-08:00",
        "marker_hard_end_utc": "2026-12-10T17:00:00Z", "max_boots": 5, "session": None, "dry_run": False,
        "updates": plan["updates"], "wsl": None, "plan_digest": plan["plan_digest"], "run_id": "12345678901",
        "approver": "owner-login"}
    armed = (run.folder / "armed.md").read_text()
    assert "KB5000001, KB5000002" in armed and "03:00" not in armed and "T03" not in armed


def test_session_is_for_site_1_only(run):
    plan = make_plan(run, update(1, "KB5000001"), host_key="site1")
    result, req = request(run, plan, host_key="site1", session="end")
    assert result.returncode == 0, result.stderr
    assert req["session"] == "end"


def test_a_digest_that_is_not_the_printed_one_fails(run):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, digest="0" * 64)
    assert result.returncode == 1 and "not the digest that the plan job printed" in result.stderr


def test_a_plan_changed_on_the_host_fails(run):
    plan = make_plan(run, update(1, "KB5000001"))
    changed = copy.deepcopy(plan)
    changed["updates"][0]["revision"] = 201
    result, _ = request(run, changed)
    assert result.returncode == 1 and "does not match its list" in result.stderr
    added = copy.deepcopy(plan)
    added["updates"].append({"update_id": guid(9), "revision": 1, "kb": "KB5000009",
                             "classification": "Updates", "release_date": "2026-12-01"})
    result, _ = request(run, added)
    assert result.returncode == 1


@pytest.mark.parametrize(("now", "not_before", "why"), [
    ("2026-12-10T10:04:11-08:00", "2026-12-10T11:00:00-08:00", "24 hours old"),
    ("2026-12-10T03:00:00-08:00", "2026-12-10T03:00:00-08:00", "has passed"),
    ("2026-12-09T20:00:00-08:00", "2026-12-11T03:00:00-08:00", "not on the window date"),
])
def test_an_old_plan_or_a_passed_start_fails(run, now, not_before, why):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, now=now, not_before=not_before)
    assert result.returncode == 1 and why in result.stderr, result.stderr


def test_a_plan_for_another_host_or_date_fails(run):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, host_key="site1")
    assert result.returncode == 1 and "another host" in result.stderr
    result, _ = request(run, plan, window="2026-12-11", not_before="2026-12-11T03:00:00-08:00")
    assert result.returncode == 1 and "another window date" in result.stderr


def test_an_empty_plan_arms_a_dry_run_only_and_a_dry_run_arms_its_list(run):
    plan = make_plan(run)
    result, _ = request(run, plan, dry_run="false")
    assert result.returncode == 1 and "nothing to arm" in result.stderr
    # The same checks as a list: the digest, the host, the date, the deadline and the hard end.
    result, req = request(run, plan, dry_run="true")
    assert result.returncode == 0, result.stderr
    assert req["updates"] == [] and req["wsl"] is None and req["dry_run"] is True
    assert req["plan_digest"] == plan["plan_digest"] and req["marker_hard_end_utc"] == "2026-12-10T17:00:00Z"
    assert "yes, empty list" in (run.folder / "armed.md").read_text()
    for change, why in [({"digest": "0" * 64}, "digest"), ({"host_key": "site1"}, "another host"),
                        ({"deadline": "2026-12-10T03:30:00-08:00"}, "one hour")]:
        result, _ = request(run, plan, dry_run="true", **change)
        assert result.returncode == 1 and why in result.stderr, (change, result.stderr)
    result, req = request(run, make_plan(run, update(1, "KB5000001")), dry_run="true")
    assert result.returncode == 0 and req["dry_run"] is True and len(req["updates"]) == 1
    result, req = request(run, make_plan(run, wsl="3.0.3.0"), dry_run="true")
    assert result.returncode == 0 and req["updates"] == [] and req["wsl"]


def test_the_deadline_is_the_host_time_one_hour_later_across_a_clock_change(run):
    plan = make_plan(run, update(1, "KB5000001"))
    # A start of 01:30 on a night the clock goes back at 02:00: the deadline
    # is 01:30 again, with the new offset.
    result, req = request(run, plan, not_before="2026-12-10T01:30:00-07:00",
                          deadline="2026-12-10T01:30:00-08:00")
    assert result.returncode == 0, result.stderr
    assert req["start_deadline_local"] == "2026-12-10T01:30:00-08:00"
    result, _ = request(run, plan, deadline="2026-12-10T04:30:00-08:00")
    assert result.returncode == 1 and "not one hour after" in result.stderr


def other(key="site1", marker=False, request_=None, used=False):
    return {"host_key": key, "marker": marker, "used": used,
            "request": None if request_ is None else json.dumps(request_)}


def staged(not_before="2026-12-10T02:00:00-08:00", deadline=None, hard_end="2026-12-10T16:00:00Z"):
    return {"version": 1, "window_id": "2026-12-10-1", "not_before_local": not_before,
            "start_deadline_local": deadline or plus_hour(not_before), "marker_hard_end_utc": hard_end}


@pytest.mark.parametrize(("others", "why"), [
    ([other(marker=True)], "has a window open"),
    ([other(request_=staged())], "overlaps this one"),
    # It ends 5 minutes after this one starts.
    ([other(request_=staged("2026-12-09T23:00:00-08:00", hard_end="2026-12-10T11:05:00Z"))], "overlaps"),
    ([other(request_="not json")], "does not parse"),
])
def test_one_host_takes_updates_at_a_time(run, others, why):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, others=others)
    assert result.returncode == 1 and why in result.stderr and "site1" in result.stderr, result.stderr


@pytest.mark.parametrize("others", [
    [other()],
    [other(request_=staged(), used=True)],
    # Its window ends when this one starts.
    [other(request_=staged("2026-12-09T23:00:00-08:00", hard_end="2026-12-10T11:00:00Z"))],
    # Another night.
    [other(request_=staged("2026-12-11T02:00:00-08:00", hard_end="2026-12-11T16:00:00Z"))],
    # Its start deadline passed, so it never starts.
    [other(request_=staged("2026-12-09T18:00:00-08:00", hard_end="2026-12-10T08:00:00Z"))],
])
def test_another_window_that_does_not_overlap_passes(run, others):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, others=others)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("field", "value"), [("approver", "not a login"), ("run_id", "12a"), ("session", "x")])
def test_bad_inputs_fail(run, field, value):
    plan = make_plan(run, update(1, "KB5000001"))
    result, _ = request(run, plan, **{field: value})
    assert result.returncode == 1


# --- The check summary -----------------------------------------------------------------------


def check(run, req=None, marker=None, result=None, now="2026-12-13T18:00:00Z"):
    out = run.folder / "check.md"
    args = ["check", "--host-key", "site2", "--now-utc", now, "--summary-out", str(out)]
    for flag, name, node in (("--request", "request.json", req), ("--marker", "window.open", marker),
                             ("--result", "last-result.json", result)):
        if node is not None:
            args += [flag, run.file(name, node)]
    done = run(*args)
    assert done.returncode == 0, done.stderr
    return out.read_text()


LAST = {"window_id": "2026-11-12-1", "state": "done", "dry_run": False, "updates_approved": 2,
        "updates_installed": 2, "updates_failed": 0, "updates_skipped": 0, "boots": 3,
        "outage_seconds": 2400, "approver": "owner-login", "run_id": "1", "ended_utc": "2026-11-12T12:34:56Z"}


def test_the_check_summary_has_counts_and_no_time(run):
    _, req = request(run, make_plan(run, update(1, "KB5000001")))
    marker = {"version": 1, "window_id": req["window_id"], "hard_end_utc": "2026-12-10T17:00:00Z"}
    text = check(run, req, marker, LAST)
    assert "HARD END PASSED" in text and "window 2026-12-10-12345678901, 1 updates" in text
    assert "installed 2" in text and "40 minutes" in text and "owner-login" in text
    for secret in ("03:00", "04:00", "17:00", "12:34", "T1", "T0", "deadline"):
        assert secret not in text, secret


@pytest.mark.parametrize("now", ["2026-12-09T08:00:00Z", "2026-12-10T12:00:00Z", "2026-12-11T20:00:00Z"])
def test_the_check_summary_leaves_the_window_state_out_near_the_window_date(run, now):
    _, req = request(run, make_plan(run, update(1, "KB5000001")))
    marker = {"version": 1, "window_id": req["window_id"], "hard_end_utc": "2026-12-10T17:00:00Z"}
    for with_marker in (marker, None):
        text = check(run, req, with_marker, LAST, now=now)
        assert "not shown near the window date" in text
        assert "| Window open | no |" not in text and "HARD END" not in text


def test_the_check_summary_of_a_host_with_nothing_and_with_an_unreadable_marker(run):
    text = check(run)
    assert "none staged" in text and "| Window open | no |" in text
    text = check(run, marker="2026-12-10-1 2026-12-10T17:00:00Z")
    assert "not shown near the window date" in text
