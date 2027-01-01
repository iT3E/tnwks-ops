"""Writes the inputs of test_edge_policies.py as JSON (run.sh calls it).

The test runs in a plain Python image with no YAML parser. The policies are
the ones of git, with made-up domains for the variables of Flux. The CRDs are
the ones of the edge lab. They leave out the fields of an external processor
and of a Wasm module, so failOpen is added there, as in the release.
"""

import json
import sys
from pathlib import Path

import yaml

ADMISSION = Path(__file__).resolve().parents[1]
CRDS = ADMISSION.parents[2] / "ai/agents/lab/edge-lab/app/crds"
DOMAINS = {"INTERNAL_DOMAIN": "internal.example.test", "SECRET_DOMAIN": "example.test"}


def main(out):
    text = (ADMISSION / "policy.yaml").read_text(encoding="utf-8")
    for name, value in DOMAINS.items():
        text = text.replace("$" + "{" + name + "}", value)
    policies = list(yaml.safe_load_all(text))
    crds = [json.loads((CRDS / f"{name}.json").read_text(encoding="utf-8"))
            for name in ("envoyextensionpolicies", "securitypolicies")]
    spec = crds[0]["spec"]["versions"][0]["schema"]["openAPIV3Schema"]["properties"]["spec"]["properties"]
    for name in ("extProc", "wasm"):
        spec[name]["items"].setdefault("properties", {})["failOpen"] = {"type": "boolean"}
    for name, value in {"policies": policies, "crds": crds, "domains": DOMAINS}.items():
        (out / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")


main(Path(sys.argv[1]))
