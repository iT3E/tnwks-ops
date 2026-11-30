#!/usr/bin/env python3
"""The plan, the request and the check summary of a Windows patch window.

.github/workflows/windows-patch.yaml runs playbooks/windows-patch.yml, and the
play runs this script on the runner (docs/operations/windows-patching.md).
It reads files that the play fetched from the host and writes files that the
play copies back. It reaches no host and no network itself.

    windows-patch-plan.py plan --rule R --offered O --blocked B [--soak S]
        --host-key K --window-date D --window-start-utc T [--dry-run true|false]
        --plan-out P --summary-out M --digest-out G
    windows-patch-plan.py request --plan P --digest G --host-key K
        --window-date D --now-local N --not-before-local L --deadline-local E
        --others H --run-id I --approver A --session stop|end
        --dry-run true|false --out R --summary-out M
    windows-patch-plan.py check [--request R] [--marker W] [--result S]
        --host-key K --now-utc N --summary-out M

`plan` applies the rule file of the host (inventory/patch-rules/<key>.yml)
to the updates that the host offers (offered.json, from the plan task on the
host) and writes the plan file. The same inputs give the same bytes: the
plan holds no clock time of its own. `request` checks a plan before the arm
writes its request file: its digest, its age, its date, and that no other
host has a window open or armed that overlaps it. `check` sums up the state
of a host for the check mode.

The repository is public, and so is the run log. A summary holds the host
key, the window date, the KB numbers of the selected list, counts and the
digest: never a title, a time, a host name, or a KB that the rule did not
select (a blocked one above all). The plan file holds every decision, and
it stays on the host. An error message names a field or an index, never a
blocked KB.

The formats are in the docstrings of the functions below:
validate_rule (the rule file), validate_offered (offered.json), plan (the
plan file), canonical (the digest), request (the request file).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

FORMAT = 1
# The limits of a request, the same in the executor (contracts-B2.md, the
# limits table): a KB of 6 to 8 digits, a revision of 1 or more, a
# classification and a release date on each selected update, and at most 10
# updates (Appendix C).
KB = re.compile(r"KB[0-9]{6,8}")
MAX_UPDATES = 10
MAX_REVISION = 2**31 - 1
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SHA256 = re.compile(r"[0-9a-f]{64}")
HOST_KEY = re.compile(r"site[0-9]+")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
LOCAL = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}")

# A block ends in 14 days or less (Design Doc 0008, section 4.1.3): after 14
# days from release an offered update fails updates-pending of the host check.
BLOCK_DAYS = 14
# The arm refuses a date more than 7 days ahead (section 4.1.4).
AHEAD_DAYS = 7
# The arm refuses a plan whose search is this old (Appendix F).
PLAN_HOURS = 24
# Appendix C: the start deadline, the hard end of the marker, the boot cap.
DEADLINE = dt.timedelta(hours=1)
HARD_END = dt.timedelta(hours=6)
MAX_BOOTS = 5
# Appendix C: the arm input `session` is for the host with a desktop session.
SESSION_HOSTS = {"site1"}
MSI_URL = "https://github.com/microsoft/WSL/releases/download/{0}/wsl.{0}.0.x64.msi"
REASONS = ("no_classification", "excluded_class", "not_in_classes", "optional", "no_kb",
           "no_release_date", "blocked", "too_new", "not_soaked", "over_cap")


class PlanError(Exception):
    """A refusal. Its text goes to the encrypted log and to stderr."""


def fail(message):
    raise PlanError(message)


def utc(text, field):
    if not isinstance(text, str) or not UTC.fullmatch(text):
        fail(f"{field}: not a UTC time YYYY-MM-DDTHH:MM:SSZ")
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)


def local(text, field):
    if not isinstance(text, str) or not LOCAL.fullmatch(text):
        fail(f"{field}: not a local time YYYY-MM-DDTHH:MM:SS+HH:MM")
    return dt.datetime.fromisoformat(text)


def day(text, field):
    try:
        if not isinstance(text, str) or len(text) != 10:
            raise ValueError
        return dt.date.fromisoformat(text)
    except ValueError:
        fail(f"{field}: not a date YYYY-MM-DD")


def utc_text(moment):
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def keys(node, field, required, optional=()):
    if not isinstance(node, dict):
        fail(f"{field}: not a mapping")
    missing = [k for k in required if k not in node]
    unknown = [k for k in node if k not in required and k not in optional]
    if missing:
        fail(f"{field}: missing {', '.join(missing)}")
    if unknown:
        fail(f"{field}: unknown {', '.join(map(str, unknown))}")


def names(node, field):
    if not isinstance(node, list) or not all(isinstance(n, str) and n for n in node):
        fail(f"{field}: not a list of names")
    return list(node)


def integer(node, field, low, high):
    if isinstance(node, bool) or not isinstance(node, int) or not low <= node <= high:
        fail(f"{field}: not a whole number from {low} to {high}")
    return node


def validate_rule(rule, host_key):
    """The rule file of a host (Design Doc 0008, Appendix B):

        version: 1
        host_key: site2                    # the file name, and the workflow input
        classes: [Security Updates, ...]   # classification names of the update API
        excluded_classes: [Drivers, ...]   # never selected, even in `classes`
        skip_optional: true                # leave out BrowseOnly (optional, preview)
        min_age_days: 2                    # days from release to the window date, or null
        soak: null                         # or {after: site2, hours: 72}
        max_updates: 10                    # the cap of one window, 1 to 10
        extra: []                          # [{kb: KB..., reason: ...}]: outside the classes
        wsl: {version, msi_sha256, previous, previous_msi_sha256}

    At least one of min_age_days and soak is set. The blocked list is not
    here: it is the encrypted host variable windows_patch_blocked."""
    keys(rule, "rule", ("version", "host_key", "classes", "excluded_classes", "skip_optional",
                        "min_age_days", "soak", "max_updates", "extra", "wsl"))
    if rule["version"] != FORMAT:
        fail(f"rule: version {rule['version']!r} is not {FORMAT}")
    if rule["host_key"] != host_key:
        fail(f"rule: host_key {rule['host_key']!r} is not {host_key!r}")
    classes = names(rule["classes"], "rule.classes")
    excluded = names(rule["excluded_classes"], "rule.excluded_classes")
    if set(classes) & set(excluded):
        fail("rule: a class is both in classes and in excluded_classes")
    if not isinstance(rule["skip_optional"], bool):
        fail("rule.skip_optional: not true or false")
    if rule["min_age_days"] is not None:
        integer(rule["min_age_days"], "rule.min_age_days", 0, 60)
    if rule["soak"] is not None:
        keys(rule["soak"], "rule.soak", ("after", "hours"))
        if not isinstance(rule["soak"]["after"], str) or not HOST_KEY.fullmatch(rule["soak"]["after"]) \
                or rule["soak"]["after"] == host_key:
            fail("rule.soak.after: not the key of another host")
        integer(rule["soak"]["hours"], "rule.soak.hours", 1, 24 * 14)
    if rule["min_age_days"] is None and rule["soak"] is None:
        fail("rule: neither min_age_days nor soak is set")
    integer(rule["max_updates"], "rule.max_updates", 1, MAX_UPDATES)
    if not isinstance(rule["extra"], list):
        fail("rule.extra: not a list")
    for index, item in enumerate(rule["extra"]):
        keys(item, f"rule.extra[{index}]", ("kb", "reason"))
        if not isinstance(item["kb"], str) or not KB.fullmatch(item["kb"]):
            fail(f"rule.extra[{index}].kb: not KB and digits")
        if not isinstance(item["reason"], str) or not item["reason"].strip():
            fail(f"rule.extra[{index}].reason: empty")
    wsl = rule["wsl"]
    keys(wsl, "rule.wsl", ("version", "msi_sha256", "previous", "previous_msi_sha256"))
    for field in ("version", "previous"):
        if not isinstance(wsl[field], str) or not VERSION.fullmatch(wsl[field]):
            fail(f"rule.wsl.{field}: not three numbers")
    for field in ("msi_sha256", "previous_msi_sha256"):
        if not isinstance(wsl[field], str) or not SHA256.fullmatch(wsl[field]):
            fail(f"rule.wsl.{field}: not 64 lowercase hex digits")
    return rule


def validate_offered(offered):
    """offered.json, which the plan task writes on the host as SYSTEM:

        {"version": 1, "searched_at_utc": "YYYY-MM-DDTHH:MM:SSZ",
         "local_date": "YYYY-MM-DD", "error": null, "reboot_pending": false,
         "wsl_installed_version": "3.0.3.0" | null,
         "updates": [{"update_id": "<lowercase GUID>", "revision": 200,
                      "kb": "KB5099999" | null, "title": "...",
                      "classification": "Security Updates" | null,
                      "release_date": "YYYY-MM-DD" | null, "browse_only": false}]}

    An update ID may appear once only, and a revision is 1 or more. A KB that
    is not KB and 6 to 8 digits, no classification or no release date leaves
    that update out of the plan (with its reason); the rest of the list
    still counts."""
    keys(offered, "offered", ("version", "searched_at_utc", "local_date", "error", "reboot_pending",
                              "wsl_installed_version", "updates"))
    if offered["version"] != FORMAT:
        fail(f"offered: version {offered['version']!r} is not {FORMAT}")
    if offered["error"] is not None:
        fail("offered: the plan task on the host reports an error (the encrypted log has it)")
    utc(offered["searched_at_utc"], "offered.searched_at_utc")
    day(offered["local_date"], "offered.local_date")
    if not isinstance(offered["reboot_pending"], bool):
        fail("offered.reboot_pending: not true or false")
    if offered["reboot_pending"]:
        # The plan task reads it as SYSTEM. The window would abort on it.
        fail("offered: a restart is pending on the host: restart it, then plan again")
    installed = offered["wsl_installed_version"]
    if installed is None:
        fail("offered.wsl_installed_version: the host does not report its WSL version")
    if not isinstance(installed, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+){2,3}", installed):
        fail("offered.wsl_installed_version: not a version")
    if not isinstance(offered["updates"], list):
        fail("offered.updates: not a list")
    seen = set()
    for index, item in enumerate(offered["updates"]):
        field = f"offered.updates[{index}]"
        keys(item, field, ("update_id", "revision", "kb", "title", "classification", "release_date",
                           "browse_only"))
        if not isinstance(item["update_id"], str) or not GUID.fullmatch(item["update_id"]):
            fail(f"{field}.update_id: not a lowercase GUID")
        if item["update_id"] in seen:
            fail(f"{field}.update_id: listed twice")
        seen.add(item["update_id"])
        integer(item["revision"], f"{field}.revision", 1, MAX_REVISION)
        if item["kb"] is not None and not isinstance(item["kb"], str):
            fail(f"{field}.kb: not text, or null")
        if not isinstance(item["title"], str):
            fail(f"{field}.title: not text")
        if item["classification"] is not None and not isinstance(item["classification"], str):
            fail(f"{field}.classification: not text, or null")
        if item["release_date"] is not None:
            day(item["release_date"], f"{field}.release_date")
        if not isinstance(item["browse_only"], bool):
            fail(f"{field}.browse_only: not true or false")
    return offered


def active_blocks(blocked, local_date, window_date):
    """The encrypted host variable windows_patch_blocked, as JSON:
    [{"kb": "KB...", "reason": "...", "until": "YYYY-MM-DD"}]. A block with no
    end, or an end more than 14 days after the host's local date, fails the
    plan. A block whose end is before the window date blocks nothing."""
    if not isinstance(blocked, list):
        fail("blocked: not a list")
    kbs = set()
    for index, item in enumerate(blocked):
        keys(item, f"blocked[{index}]", ("kb", "reason", "until"))
        if not isinstance(item["kb"], str) or not KB.fullmatch(item["kb"]):
            fail(f"blocked[{index}].kb: not KB and digits")
        if not isinstance(item["reason"], str) or not item["reason"].strip():
            fail(f"blocked[{index}].reason: empty")
        if item["until"] is None:
            fail(f"blocked[{index}].until: a block needs an end")
        until = day(item["until"], f"blocked[{index}].until")
        if (until - local_date).days > BLOCK_DAYS:
            fail(f"blocked[{index}].until: more than {BLOCK_DAYS} days after the host's date")
        if until >= window_date:
            kbs.add(item["kb"])
    return kbs


def soaked(soak, record, window_start):
    """The update IDs that the green window of the host of soak.after
    installed, if that window ended soak.hours or more before the window
    start. last-done.json of that host: {"version": 1, "window_id": "...",
    "state": "done", "ended_utc": "...", "installed": [{"update_id",
    "revision", "kb"}]}. No record soaks nothing."""
    if soak is None:
        return None
    if record is None:
        return set()
    keys(record, "soak record", ("version", "window_id", "state", "ended_utc", "installed"))
    if record["version"] != FORMAT:
        fail(f"soak record: version {record['version']!r} is not {FORMAT}")
    if record["state"] != "done":
        return set()
    ended = utc(record["ended_utc"], "soak record.ended_utc")
    if window_start - ended < dt.timedelta(hours=soak["hours"]):
        return set()
    if not isinstance(record["installed"], list):
        fail("soak record.installed: not a list")
    ids = set()
    for index, item in enumerate(record["installed"]):
        if not isinstance(item, dict) or not isinstance(item.get("update_id"), str) \
                or not GUID.fullmatch(item["update_id"]):
            fail(f"soak record.installed[{index}].update_id: not a lowercase GUID")
        ids.add(item["update_id"])
    return ids


def canonical(updates, wsl):
    """The text whose SHA-256 is plan_digest. ASCII, each line ended by LF:

        tnwks-windows-patch-plan 1
        update <update_id> <revision> <kb>     (each update, in array order)
        wsl <version> <msi_sha256>             (or: wsl none)

    The executor builds the same text from the request file, in the order of
    its array, and compares the digest before it installs anything."""
    lines = [f"tnwks-windows-patch-plan {FORMAT}"]
    lines += [f"update {u['update_id']} {u['revision']} {u['kb']}" for u in updates]
    lines.append(f"wsl {wsl['version']} {wsl['msi_sha256']}" if wsl else "wsl none")
    return "".join(line + "\n" for line in lines).encode("ascii")


def digest(updates, wsl):
    return hashlib.sha256(canonical(updates, wsl)).hexdigest()


def short_version(text):
    return ".".join(text.split(".")[:3])


def plan(rule, rule_bytes, offered, offered_bytes, blocked, soak_record, host_key, window_date,
         window_start):
    """The plan file:

        {"version": 1, "host_key", "window_date", "window_start_utc",
         "searched_at_utc", "rule_sha256", "offered_sha256",
         "updates": [{"update_id", "revision", "kb", "classification", "release_date"}],
         "wsl": {"version", "url", "msi_sha256"} | null,
         "decisions": [{"update_id", "revision", "kb", "selected", "reason"}],
         "counts": {"offered", "selected", <each reason of REASONS>},
         "plan_digest"}

    Each offered update, in the order of its ID, goes through these steps,
    and the first that applies decides: it has no classification, its class
    is excluded (unless it is an extra), its class is not a class of the rule
    (unless it is an extra), it is optional and the rule skips optional
    updates (unless an extra), it has no KB of 6 to 8 digits, it has no
    release date, it is blocked, it is younger than min_age_days at the window
    date, it is not in a soaked green window of soak.after. The rest is
    selected. Over the cap, the oldest releases stay in (the 14 days of the
    host check run from release) and the rest are "over_cap". WSL is in the
    plan when the installed version is not rule.wsl.version."""
    validate_rule(rule, host_key)
    validate_offered(offered)
    local_date = day(offered["local_date"], "offered.local_date")
    searched = utc(offered["searched_at_utc"], "offered.searched_at_utc")
    ahead = (window_date - local_date).days
    if ahead < 0:
        fail("window date: before the host's date")
    if ahead > AHEAD_DAYS:
        fail(f"window date: more than {AHEAD_DAYS} days after the host's date")
    if window_start <= searched:
        fail("window start: not after the search of the host")
    if window_start.astimezone(dt.UTC).date() not in (window_date - dt.timedelta(days=1), window_date,
                                                       window_date + dt.timedelta(days=1)):
        fail("window start: not on the window date")
    blocks = active_blocks(blocked, local_date, window_date)
    soak_ids = soaked(rule["soak"], soak_record, window_start)
    extra = {item["kb"]: item["reason"] for item in rule["extra"]}
    counts = dict.fromkeys(("offered", "selected", *REASONS), 0)
    decisions, chosen = [], []
    for item in sorted(offered["updates"], key=lambda u: u["update_id"]):
        counts["offered"] += 1
        kb, cls = item["kb"], item["classification"]
        is_extra = kb in extra
        reason = None
        if cls is None:
            reason = "no_classification"
        elif not is_extra and cls in rule["excluded_classes"]:
            reason = "excluded_class"
        elif not is_extra and cls not in rule["classes"]:
            reason = "not_in_classes"
        elif not is_extra and rule["skip_optional"] and item["browse_only"]:
            reason = "optional"
        elif kb is None or not KB.fullmatch(kb):
            reason = "no_kb"
        elif item["release_date"] is None:
            reason = "no_release_date"
        elif kb in blocks:
            reason = "blocked"
        elif rule["min_age_days"] is not None and \
                (window_date - day(item["release_date"], "release_date")).days < rule["min_age_days"]:
            reason = "too_new"
        elif soak_ids is not None and item["update_id"] not in soak_ids:
            reason = "not_soaked"
        decision = {"update_id": item["update_id"], "revision": item["revision"], "kb": kb,
                    "selected": reason is None,
                    "reason": reason or (f"extra: {extra[kb]}" if is_extra else f"class {cls}")}
        decisions.append(decision)
        if reason is None:
            chosen.append(item)
        else:
            counts[reason] += 1
    by_age = sorted(chosen, key=lambda u: (u["release_date"], u["kb"], u["update_id"]))
    over = {u["update_id"] for u in by_age[rule["max_updates"]:]}
    for decision in decisions:
        if decision["update_id"] in over:
            decision["selected"], decision["reason"] = False, "over_cap"
            counts["over_cap"] += 1
    updates = [{"update_id": u["update_id"], "revision": u["revision"], "kb": u["kb"],
                "classification": u["classification"], "release_date": u["release_date"]}
               for u in chosen if u["update_id"] not in over]
    counts["selected"] = len(updates)
    want = rule["wsl"]
    wsl = None
    if short_version(offered["wsl_installed_version"]) != want["version"]:
        wsl = {"version": want["version"], "url": MSI_URL.format(want["version"]),
               "msi_sha256": want["msi_sha256"]}
    return {
        "version": FORMAT,
        "host_key": host_key,
        "window_date": window_date.isoformat(),
        "window_start_utc": utc_text(window_start),
        "searched_at_utc": offered["searched_at_utc"],
        "rule_sha256": hashlib.sha256(rule_bytes).hexdigest(),
        "offered_sha256": hashlib.sha256(offered_bytes).hexdigest(),
        "updates": updates,
        "wsl": wsl,
        "decisions": decisions,
        "counts": counts,
        "plan_digest": digest(updates, wsl),
    }


def empty(found):
    """A plan or request with no update and no WSL change. Only a dry run may
    have one: it opens and closes the marker and installs nothing, so the
    executor is tested when the host offers nothing to install."""
    return not found["updates"] and not found["wsl"]


def plan_summary(result, dry_run=False):
    """The public summary of a plan: the KB numbers, the counts, the digest."""
    counts = result["counts"]
    kbs = sorted(u["kb"] for u in result["updates"])
    left = ", ".join(f"{name.replace('_', ' ')} {counts[name]}" for name in REASONS if counts[name])
    lines = [
        f"### Windows patch plan: {result['host_key']}, window {result['window_date']}",
        "",
        "| | |",
        "| --- | --- |",
        f"| Selected updates | {counts['selected']} of {counts['offered']} offered |",
        f"| Not selected | {left or 'none'} |",
        f"| WSL | {result['wsl']['version'] if result['wsl'] else 'no change'} |",
        f"| Plan digest | `{result['plan_digest']}` |",
        "",
        f"Approve to install exactly: {', '.join(kbs) if kbs else 'no update'}"
        + (f", and WSL {result['wsl']['version']}." if result["wsl"] else "."),
        "",
    ]
    if empty(result) and dry_run:
        lines[-2] = "Dry run, empty list: approve to open and close the window with nothing to install."
    return "\n".join(lines)


def check_plan(found, want_digest, host_key, window_date):
    """A plan file read back from the host, before the arm: its own fields,
    and its digest computed again from its list."""
    keys(found, "plan", ("version", "host_key", "window_date", "window_start_utc", "searched_at_utc",
                         "rule_sha256", "offered_sha256", "updates", "wsl", "decisions", "counts",
                         "plan_digest"))
    if found["version"] != FORMAT:
        fail(f"plan: version {found['version']!r} is not {FORMAT}")
    if found["host_key"] != host_key:
        fail("plan: made for another host")
    if found["window_date"] != window_date.isoformat():
        fail("plan: made for another window date")
    if not isinstance(want_digest, str) or not SHA256.fullmatch(want_digest):
        fail("digest: not 64 lowercase hex digits")
    if not isinstance(found["updates"], list):
        fail("plan.updates: not a list")
    for index, item in enumerate(found["updates"]):
        keys(item, f"plan.updates[{index}]", ("update_id", "revision", "kb", "classification",
                                               "release_date"))
        if not isinstance(item["update_id"], str) or not GUID.fullmatch(item["update_id"]):
            fail(f"plan.updates[{index}].update_id: not a lowercase GUID")
        integer(item["revision"], f"plan.updates[{index}].revision", 1, MAX_REVISION)
        if not isinstance(item["kb"], str) or not KB.fullmatch(item["kb"]):
            fail(f"plan.updates[{index}].kb: not KB and 6 to 8 digits")
        if not isinstance(item["classification"], str) or not item["classification"].strip():
            fail(f"plan.updates[{index}].classification: empty")
        day(item["release_date"], f"plan.updates[{index}].release_date")
    if len(found["updates"]) > MAX_UPDATES:
        fail(f"plan.updates: more than {MAX_UPDATES}")
    if found["wsl"] is not None:
        keys(found["wsl"], "plan.wsl", ("version", "url", "msi_sha256"))
        if found["wsl"]["url"] != MSI_URL.format(found["wsl"]["version"]) \
                or not SHA256.fullmatch(str(found["wsl"]["msi_sha256"])):
            fail("plan.wsl: not a release MSI with its hash")
    if digest(found["updates"], found["wsl"]) != found["plan_digest"]:
        fail("plan: its digest does not match its list")
    if found["plan_digest"] != want_digest:
        fail("plan: its digest is not the digest that the plan job printed")
    return found


def check_others(others, not_before, hard_end, now):
    """One host takes updates at a time (Design Doc 0008, section 5). The
    play reads each other host as the soak does: whether its window-open
    marker exists, its staged request.json, and whether the window folder of
    that request exists (the window started). As JSON:

        [{"host_key": "site1", "marker": false, "request": "<text>" | null,
          "used": false}]

    The arm refuses while another host has a window open, or a request that
    can still start (not used, start deadline not passed) whose span from
    not_before_local to marker_hard_end_utc overlaps this one."""
    if not isinstance(others, list):
        fail("others: not a list")
    for index, other in enumerate(others):
        keys(other, f"others[{index}]", ("host_key", "marker", "request", "used"))
        key = other["host_key"]
        if not isinstance(key, str) or not HOST_KEY.fullmatch(key):
            fail(f"others[{index}].host_key: not site and a number")
        if other["marker"] is not False:
            fail(f"the host {key} has a window open: one host takes updates at a time")
        if other["request"] is None or other["used"] is True:
            continue
        try:
            staged = json.loads(other["request"])
            start = local(staged["not_before_local"], "request.not_before_local")
            deadline = local(staged["start_deadline_local"], "request.start_deadline_local")
            end = utc(staged["marker_hard_end_utc"], "request.marker_hard_end_utc")
        except (TypeError, KeyError, ValueError, PlanError):
            fail(f"the host {key} has a staged request that does not parse: cancel it first")
        if deadline <= now:
            continue
        if start < hard_end and not_before < end:
            fail(f"the host {key} has a window armed that overlaps this one: one host takes updates "
                 "at a time")


def request(found, want_digest, host_key, window_date, now_local, not_before, deadline, others,
            run_id, approver, session, dry_run):
    """The request file (Design Doc 0008, Appendix C):

        {"version": 1, "window_id": "<window date>-<run id>", "host_key",
         "not_before_local", "start_deadline_local", "marker_hard_end_utc",
         "max_boots": 5, "session": "stop" | "end" | null, "dry_run",
         "updates": [...the plan's, in its order...], "wsl": {...} | null,
         "plan_digest", "run_id", "approver"}

    not_before_local and start_deadline_local come from the host: the window
    date at the encrypted start time, and one hour later, each with the
    host's offset at that moment (a clock change in that hour moves it).
    A plan with no update and no WSL change arms only a dry run: the window
    opens and closes its marker, and installs nothing."""
    check_plan(found, want_digest, host_key, window_date)
    searched = utc(found["searched_at_utc"], "plan.searched_at_utc")
    age = now_local - searched
    if age >= dt.timedelta(hours=PLAN_HOURS):
        fail(f"plan: its search is {PLAN_HOURS} hours old or more: arm again")
    if age < -dt.timedelta(minutes=10):
        fail("plan: its search is later than the host's clock")
    if not_before.date() != window_date:
        fail("not_before_local: not on the window date")
    if not_before <= now_local:
        fail("not_before_local: the start time of the window date has passed")
    if (window_date - now_local.date()).days > AHEAD_DAYS:
        fail(f"window date: more than {AHEAD_DAYS} days ahead")
    if not isinstance(run_id, str) or not run_id.isdigit():
        fail("run id: not digits")
    if not isinstance(approver, str) or not LOGIN.fullmatch(approver):
        fail("approver: not a GitHub login")
    if session not in ("stop", "end"):
        fail("session: not stop or end")
    if empty(found) and not dry_run:
        fail("plan: nothing to install: nothing to arm (only a dry run may have an empty list)")
    if deadline - not_before != DEADLINE:
        fail("start_deadline_local: not one hour after not_before_local")
    hard_end = not_before + HARD_END
    check_others(others, not_before, hard_end, now_local)
    return {
        "version": FORMAT,
        "window_id": f"{window_date.isoformat()}-{run_id}",
        "host_key": host_key,
        "not_before_local": not_before.isoformat(),
        "start_deadline_local": deadline.isoformat(),
        "marker_hard_end_utc": utc_text(hard_end),
        "max_boots": MAX_BOOTS,
        "session": session if host_key in SESSION_HOSTS else None,
        "dry_run": dry_run,
        "updates": found["updates"],
        "wsl": found["wsl"],
        "plan_digest": found["plan_digest"],
        "run_id": run_id,
        "approver": approver,
    }


def request_summary(req):
    kbs = sorted(u["kb"] for u in req["updates"])
    return "\n".join([
        f"### Windows patch armed: {req['host_key']}, window {req['window_id']}",
        "",
        "| | |",
        "| --- | --- |",
        f"| Updates | {len(kbs)}: {', '.join(kbs) if kbs else 'none'} |",
        f"| WSL | {req['wsl']['version'] if req['wsl'] else 'no change'} |",
        f"| Dry run | {('yes, empty list: the window installs nothing' if empty(req) else 'yes: the window stops after the download') if req['dry_run'] else 'no'} |",
        f"| Approved by | {req['approver']} |",
        f"| Plan digest | `{req['plan_digest']}` |",
        "",
    ])


def near(node, now):
    """Whether the window of a request or a marker is on the day before, the
    day of, or the day after now (UTC), or can not be read."""
    try:
        date = day(str(node["window_id"])[:10], "window_id")
    except (KeyError, TypeError, PlanError):
        return True
    return abs((date - now.date()).days) <= 1


def check_summary(host_key, now, req, marker, result):
    """The check mode: what is staged, whether a window is open, and the
    counts of the last window. No time of day. Next to the public time of the
    run, whether a window is open would show its start time (R1), so near the
    window date of the request or the marker (a day either side) the summary
    leaves the window state out: the encrypted log has it."""
    rows = []
    hide = (req is not None and near(req, now)) or (marker is not None and near(marker, now))
    if req is None:
        rows.append("| Request | none staged |")
    else:
        try:
            kbs = sorted(u["kb"] for u in req["updates"])
            rows.append(f"| Request | window {req['window_id']}, {len(kbs)} updates"
                        f"{', WSL ' + req['wsl']['version'] if req['wsl'] else ''}"
                        f"{', dry run' if req['dry_run'] else ''}, approved by {req['approver']} |")
        except (KeyError, TypeError):
            rows.append("| Request | present, unreadable |")
    if hide:
        rows.append("| Window open | not shown near the window date: the encrypted log has it |")
    elif marker is None:
        rows.append("| Window open | no |")
    else:
        try:
            passed = utc(marker["hard_end_utc"], "marker.hard_end_utc") <= now
            rows.append(f"| Window open | yes, window {marker['window_id']}"
                        f"{', HARD END PASSED: run restore' if passed else ''} |")
        except (KeyError, TypeError, PlanError):
            rows.append("| Window open | yes, marker unreadable |")
    if result is None:
        rows.append("| Last window | none |")
    else:
        try:
            rows.append(f"| Last window | {result['window_id']}: {result['state']}"
                        f"{' (dry run)' if result.get('dry_run') else ''} |")
            rows.append(f"| Updates | approved {int(result['updates_approved'])}, installed "
                        f"{int(result['updates_installed'])}, failed {int(result['updates_failed'])}, "
                        f"skipped {int(result['updates_skipped'])} |")
            rows.append(f"| Boots, outage | {int(result['boots'])}, "
                        f"{int(result['outage_seconds']) // 60} minutes |")
            rows.append(f"| Approved by | {result['approver']} (run {result['run_id']}) |")
        except (KeyError, TypeError, ValueError):
            rows.append("| Last window | present, unreadable |")
    return "\n".join([f"### Windows patch check: {host_key}", "", "| | |", "| --- | --- |", *rows, ""])


def read_json(path):
    if path is None:
        return None, b""
    data = Path(path).read_bytes()
    try:
        return json.loads(data.decode("utf-8-sig")), data
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail(f"{Path(path).name}: not JSON")


def write(path, text):
    Path(path).write_text(text, encoding="utf-8", newline="\n")


def dumps(node):
    return json.dumps(node, indent=2, sort_keys=False, ensure_ascii=True) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--rule", required=True)
    p.add_argument("--offered", required=True)
    p.add_argument("--blocked", required=True)
    p.add_argument("--soak")
    p.add_argument("--host-key", required=True)
    p.add_argument("--window-date", required=True)
    p.add_argument("--window-start-utc", required=True)
    p.add_argument("--plan-out", required=True)
    p.add_argument("--summary-out", required=True)
    p.add_argument("--digest-out", required=True)
    p.add_argument("--dry-run", default="false", choices=("true", "false"))
    r = sub.add_parser("request")
    r.add_argument("--plan", required=True)
    r.add_argument("--digest", required=True)
    r.add_argument("--host-key", required=True)
    r.add_argument("--window-date", required=True)
    r.add_argument("--now-local", required=True)
    r.add_argument("--not-before-local", required=True)
    r.add_argument("--deadline-local", required=True)
    r.add_argument("--others", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--approver", required=True)
    r.add_argument("--session", required=True)
    r.add_argument("--dry-run", required=True, choices=("true", "false"))
    r.add_argument("--out", required=True)
    r.add_argument("--summary-out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--request")
    c.add_argument("--marker")
    c.add_argument("--result")
    c.add_argument("--host-key", required=True)
    c.add_argument("--now-utc", required=True)
    c.add_argument("--summary-out", required=True)
    args = parser.parse_args(argv)
    try:
        if not HOST_KEY.fullmatch(args.host_key):
            fail("host key: not site and a number")
        if args.command == "plan":
            rule_bytes = Path(args.rule).read_bytes()
            try:
                rule = yaml.safe_load(rule_bytes)
            except yaml.YAMLError:
                fail("rule: not YAML")
            offered, offered_bytes = read_json(args.offered)
            blocked, _ = read_json(args.blocked)
            soak_record, _ = read_json(args.soak)
            result = plan(rule, rule_bytes, offered, offered_bytes, blocked, soak_record, args.host_key,
                          day(args.window_date, "window date"),
                          utc(args.window_start_utc, "window start"))
            write(args.plan_out, dumps(result))
            dry_run = args.dry_run == "true"
            write(args.summary_out, plan_summary(result, dry_run))
            write(args.digest_out, result["plan_digest"] + "\n")
            if empty(result) and not dry_run:
                print("the plan selects no update and no WSL change: nothing to arm "
                      "(only a dry run may have an empty list)", file=sys.stderr)
                return 2
        elif args.command == "request":
            found, _ = read_json(args.plan)
            others, _ = read_json(args.others)
            req = request(found, args.digest, args.host_key, day(args.window_date, "window date"),
                          local(args.now_local, "now"), local(args.not_before_local, "not before"),
                          local(args.deadline_local, "deadline"), others, args.run_id, args.approver,
                          args.session, args.dry_run == "true")
            write(args.out, dumps(req))
            write(args.summary_out, request_summary(req))
        else:
            # A file that is there but does not parse shows as "unreadable".
            def lenient(path):
                try:
                    return read_json(path)[0]
                except PlanError:
                    return {}
            req, marker, result = lenient(args.request), lenient(args.marker), lenient(args.result)
            write(args.summary_out, check_summary(args.host_key, utc(args.now_utc, "now"), req, marker,
                                                  result))
    except PlanError as error:
        # A refusal names a field, an index or a host key, never a blocked KB
        # or a time, so the plan's public summary may carry it.
        print(f"refused: {error}", file=sys.stderr)
        if args.command == "plan":
            write(args.summary_out, f"### Windows patch plan: {args.host_key}\n\nRefused: {error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
