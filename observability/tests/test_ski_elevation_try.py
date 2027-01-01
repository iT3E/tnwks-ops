"""The one try with an elevation tile for the ski planner (docs/apps/ski-elevation.md).

- It is suspended. The pull request that starts it changes this test too.
- Its pod reaches one host, and no other pod of the namespace reaches anything.
- It prints the relief beside each miss, and it proposes no limit.
"""

import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

import yaml

ROOT = Path(__file__).resolve().parents[2]
TRY = ROOT / "kubernetes/apps/ski-elevation"
NAME = "ski-elevation-try"
HOST = "prd-tnm.s3.amazonaws.com"


def objects():
    return [d for p in sorted(TRY.rglob("*.yaml")) for d in yaml.safe_load_all(p.read_text()) if d]


def test_it_is_suspended():
    (job,) = [o for o in objects() if o["kind"] == "CronJob"]
    assert job["spec"]["suspend"] is True


def test_it_reaches_one_host():
    """Rules add up, so one more policy here could open the namespace."""
    (job,) = [o for o in objects() if o["kind"] == "CronJob"]
    labels = job["spec"]["jobTemplate"]["spec"]["template"]["metadata"]["labels"]
    dns = {
        "io.kubernetes.pod.namespace": "kube-system",
        "k8s-app": "kube-dns",
        "io.cilium.k8s.policy.cluster": "$" + "{CLUSTER_NAME}",
    }
    found = {o["metadata"]["name"]: o["spec"] for o in objects() if o["kind"].endswith("NetworkPolicy")}
    assert found == {
        "default-deny": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        NAME: {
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
    }


def test_it_prints_the_relief_and_proposes_no_limit(monkeypatch, tmp_path, capsys):
    """Five made-up marks: each misses by 1.2 m, and the ground at each has another relief."""
    spec = spec_from_file_location("ski_elevation_measure", TRY / "app/scripts/measure.py")
    measure = module_from_spec(spec)
    spec.loader.exec_module(measure)
    names = "pid,lat,lon,height_m,datum,on_structure,condition,last_seen"
    places = [(9.8, -19.8), (9.8, -19.2), (9.2, -19.8), (9.2, -19.2), (9.3, -19.3)]
    rows = [
        f"T{i},{lat},{lon},{100 + 20 * i},NAD 83(2011),no,GOOD,2020" for i, (lat, lon) in enumerate(places)
    ]
    (tmp_path / "marks.csv").write_text("\n".join([names, *rows]) + "\n")
    cells = [100 + (2.5 * i if k == 8 else 0) for i in range(5) for k in range(9)]
    for name, values in (
        ("cells", cells),
        ("converted", [101.2 + 20 * i for i in range(5)]),
        ("original", [100.5 + 20 * i for i in range(5)]),
    ):
        (tmp_path / name).write_text("".join(f"{v}\n" for v in values))
    reader = SimpleNamespace(LIMIT_M=None, NAD83_2011="x", METRES="m", Stated=dict)
    reader.KnownPoint = lambda *values: values
    reader.load = lambda *_: SimpleNamespace(fault=None if reader.LIMIT_M >= 1.2 else "missed")
    monkeypatch.setitem(sys.modules, "ski_planner", SimpleNamespace(elevation_file=reader))
    monkeypatch.setattr(measure, "WORK", tmp_path)
    monkeypatch.setattr(measure, "MARKS", tmp_path / "marks.csv")
    monkeypatch.setenv("TILE_URL", "https://example.invalid/made_n10w020_up.tif")
    assert measure.main() == 0
    lines = capsys.readouterr().out.splitlines()
    printed = {line for line in lines if line.startswith("T")}
    assert printed == {f"T{i} +1.20 +0.50 {2.5 * i:.2f}" for i in range(5)}
    assert lines[-1] == (
        "RESULT the reader takes the file with a limit of 1.5 m, not with less. "
        "This is the largest miss, rounded up. It is no proposal for the limit."
    )
