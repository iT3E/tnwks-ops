"""The one try with an elevation tile for the ski planner (docs/apps/ski-elevation.md).

- It is on for one run. The pull request that suspends it again changes this test too.
- Its pod reaches one host, and no other pod of the namespace reaches anything.
- The rule for the marks was decided before any miss was known, so a change of it is seen here.
- It prints the relief beside each miss, and it proposes no limit.
"""

import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TRY = ROOT / "kubernetes/apps/ski-elevation"
NAME = "ski-elevation-try"
HOST = "prd-tnm.s3.amazonaws.com"
SOUTH_WEST, SOUTH_EAST, NORTH_WEST, NORTH_EAST = (9.2, -19.8), (9.2, -19.2), (9.8, -19.8), (9.8, -19.2)


def objects(*kinds):
    """Each one, also two with the same name."""
    files = sorted(p for p in TRY.rglob("*") if p.suffix in (".yaml", ".yml"))
    found = [d for p in files for d in yaml.safe_load_all(p.read_text()) if d]
    return [d for d in found if d["kind"].endswith(kinds)]


def test_it_is_on_for_one_run():
    """One minute of one day, in UTC. A start that is missed is not made up later, and a
    run that fails is not tried again."""
    (job,) = objects("CronJob")
    spec = job["spec"]
    assert (spec["suspend"], spec["schedule"]) == (False, "7 3 2 1 *")
    assert "timeZone" not in spec
    assert (spec["concurrencyPolicy"], spec["startingDeadlineSeconds"]) == ("Forbid", 600)
    assert spec["jobTemplate"]["spec"]["backoffLimit"] == 0
    assert spec["jobTemplate"]["spec"]["template"]["spec"]["restartPolicy"] == "Never"


def test_it_reaches_one_host():
    """Rules add up, so one more policy here could open the namespace."""
    (job,) = objects("CronJob")
    labels = job["spec"]["jobTemplate"]["spec"]["template"]["metadata"]["labels"]
    dns = {
        "io.kubernetes.pod.namespace": "kube-system",
        "k8s-app": "kube-dns",
        "io.cilium.k8s.policy.cluster": "$" + "{CLUSTER_NAME}",
    }
    found = [(o["metadata"]["name"], o["spec"]) for o in objects("NetworkPolicy")]
    assert sorted(found, key=lambda x: x[0]) == [
        ("default-deny", {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}),
        (
            NAME,
            {
                "endpointSelector": {"matchLabels": labels},
                "egress": [
                    {
                        "toEndpoints": [{"matchLabels": dns}],
                        "toPorts": [
                            {
                                "ports": [{"port": "53", "protocol": "ANY"}],
                                "rules": {"dns": [{"matchName": HOST}]},
                            }
                        ],
                    },
                    {
                        "toFQDNs": [{"matchName": HOST}],
                        "toPorts": [{"ports": [{"port": "443", "protocol": "TCP"}]}],
                    },
                ],
            },
        ),
    ]


def test_the_namespace_has_room_for_this_job_only():
    (namespace,) = objects("Namespace")
    enforced = {k: v for k, v in namespace["metadata"]["labels"].items() if "pod-security" in k}
    assert enforced == {
        "pod-security.kubernetes.io/enforce": "restricted",
        "pod-security.kubernetes.io/enforce-version": "latest",
    }
    (quota,) = objects("ResourceQuota")
    none = ("count/deployments.apps", "count/statefulsets.apps", "count/ingresses.networking.k8s.io")
    assert quota["spec"] == {
        "hard": {
            "pods": "1",
            "requests.cpu": "100m",
            "requests.memory": "256Mi",
            "limits.cpu": "1",
            "limits.memory": "512Mi",
            "count/cronjobs.batch": "1",
            **dict.fromkeys((*none, "persistentvolumeclaims", "secrets", "services"), "0"),
        }
    }


@pytest.fixture
def measure(monkeypatch, tmp_path):
    spec = spec_from_file_location("ski_elevation_measure", TRY / "app/scripts/measure.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "WORK", tmp_path)
    monkeypatch.setattr(module, "MARKS", tmp_path / "marks.csv")
    monkeypatch.setenv("TILE_URL", "https://example.invalid/made_n10w020_up.tif")
    return module


def run(measure, monkeypatch, capsys, marks):
    """Made-up marks: pid, place, height, miss of the file and relief around it."""
    rows = ["pid,lat,lon,height_m,datum,on_structure,condition,last_seen"]
    rows += [f"{pid},{at[0]},{at[1]},{high},NAD 83(2011),no,GOOD,2020" for pid, at, high, *_ in marks]
    measure.MARKS.write_text("\n".join(rows) + "\n")
    for name, values in (
        ("cells", [high + (relief if k == 8 else 0) for *_, high, _, relief in marks for k in range(9)]),
        ("converted", [high + miss for *_, high, miss, _ in marks]),
        ("original", [high + 0.5 for *_, high, _, _ in marks]),
    ):
        (measure.WORK / name).write_text("".join(f"{v}\n" for v in values))
    known = []
    reader = SimpleNamespace(LIMIT_M=None, NAD83_2011="x", METRES="m", Stated=dict)
    reader.KnownPoint = lambda *values: values

    def load(path, points, stated, box):
        known[:] = points
        return SimpleNamespace(fault=None if reader.LIMIT_M >= 1.2 else "missed")

    reader.load = load
    monkeypatch.setitem(sys.modules, "ski_planner", SimpleNamespace(elevation_file=reader))
    assert measure.main() == 0
    return capsys.readouterr().out.splitlines(), [point[2] for point in known]


def test_the_rule_for_the_marks_is_as_decided(measure):
    numbers = (measure.MOST_MARKS, measure.LEAST_MARKS, measure.LEAST_QUARTERS)
    assert (*numbers, measure.MOST_RELIEF_M, measure.LEAST_SPREAD_M) == (8, 5, 3, 10.0, 50.0)
    assert measure.SEEN_SINCE == 2000


def test_each_reason_of_the_rule_refuses_a_mark(measure, capsys):
    """Each mark differs from a good one in one thing only. The heights come from the file."""
    flat = [100.0] * 9
    asked = (
        ("good", {}, flat, None),
        ("good_and_not_seen_since", {"last_seen": "1999"}, flat, None),
        ("only_seen_in_2000", {"condition": "MONUMENTED", "last_seen": "2000"}, flat, None),
        ("only_seen_in_1999", {"condition": "MONUMENTED", "last_seen": "1999"}, flat, "condition"),
        ("not_found", {"condition": "MARK NOT FOUND"}, flat, "condition"),
        ("poor", {"condition": "POOR"}, flat, "condition"),
        ("older_datum", {"datum": "NAD 83(1991)"}, flat, "other datum"),
        ("no_version_of_the_datum", {"datum": "NAD 83"}, flat, "other datum"),
        ("structure", {"on_structure": "yes"}, flat, "on a structure"),
        ("structure_not_known", {"on_structure": ""}, flat, "on a structure"),
        ("hole", {}, [*flat[:8], -9999.0], "no height in the file"),
        ("empty_line", {}, ["", *flat[1:]], "no height in the file"),
        ("relief_10_m", {}, [*flat[:8], 110.0], None),
        ("relief_10_01_m", {}, [*flat[:8], 110.01], "steep ground"),
    )
    good = {"lat": "10.5", "lon": "-19.5", "height_m": "100.0", "datum": "NAD 83(2011)"}
    good |= {"on_structure": "no", "condition": "GOOD", "last_seen": "2020"}
    rows = [{"pid": name} | good | change for name, change, *_ in asked]
    lines = [",".join(rows[0]), *(",".join(row.values()) for row in rows)]
    measure.MARKS.write_text("\n".join(lines) + "\n")
    (measure.WORK / "cells").write_text("".join(f"{h}\n" for _, _, cells, _ in asked for h in cells))
    cells = measure.heights("cells", 9 * len(asked))
    found = {m["pid"]: measure.why_not(m, cells[9 * i : 9 * i + 9]) for i, m in enumerate(measure.marks())}
    assert found == {name: reason for name, _, _, reason in asked}
    # The script asks the same rule. All marks are at one place, so it ends before any miss.
    assert measure.main() == 0
    counts = {"condition": 3, "other datum": 2, "on a structure": 2, "no height in the file": 2, "steep ground": 1}
    out = capsys.readouterr().out
    assert "14 given, 4 fit the rule" in out and f"not taken: {counts}" in out and "RESULT not known" in out


def test_it_prints_the_relief_and_proposes_no_limit(measure, monkeypatch, capsys):
    """Each mark misses by 1.2 m, and the ground at each has another relief."""
    places = (NORTH_WEST, NORTH_EAST, SOUTH_WEST, SOUTH_EAST, SOUTH_EAST)
    marks = [(f"T{i}", at, 100 + 20 * i, 1.2, 2.5 * i) for i, at in enumerate(places)]
    lines, _ = run(measure, monkeypatch, capsys, marks)
    printed = {line for line in lines if line.startswith("T")}
    assert printed == {f"T{i} +1.20 +0.50 {2.5 * i:.2f}" for i in range(5)}
    assert lines[-1] == (
        "RESULT the reader takes the file with a limit of 1.5 m, not with less. "
        "This is the largest miss, rounded up. It is no proposal for the limit."
    )


def test_it_takes_eight_in_order_and_prints_the_others(measure, monkeypatch, capsys):
    """In turn from each quarter by the ID, and not by the line of the list. The others miss by
    9 m: they are printed, and they change no result."""
    places = {
        SOUTH_WEST: ("T09", "T01", "T05", "T07"),
        SOUTH_EAST: ("T02",),
        NORTH_WEST: ("T11", "T08", "T03", "T10"),
        NORTH_EAST: ("T04", "T00", "T06"),
    }
    taken = ["T01", "T02", "T03", "T00", "T05", "T08", "T04", "T07"]
    others = ["T06", "T09", "T10", "T11"]
    marks = [
        (pid, at, 100 + 10 * int(pid[1:]), 1.2 if pid in taken else 9.0, 3.0)
        for at, pids in places.items()
        for pid in pids
    ]
    lines, known = run(measure, monkeypatch, capsys, marks)
    assert [line for line in lines if line.startswith("T")] == [
        *(f"{pid} +1.20 +0.50 3.00" for pid in taken),
        *(f"{pid} +9.00 +0.50 3.00 not taken" for pid in others),
    ]
    assert known == [100 + 10 * int(pid[1:]) for pid in taken]
    assert any(line.startswith("MISS largest 1.20 m.") for line in lines)
