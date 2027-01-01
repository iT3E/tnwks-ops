"""The Secret names of things-api (production/things-api/app).

Every secretKeyRef of the Deployment names a Secret that the same
Kustomization ships. Flux applies a Secret before a Deployment in one
reconcile, so a rename of both in one change is safe, but only when the
Secret file carries the new name too. A change that renames the
references without the file would leave the new pod in
CreateContainerConfigError.

The test reads only the kind and metadata.name of the Secret file. Both
are plain text there (.sops.yaml encrypts data and stringData only); no
value is read or decrypted.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/production/things-api/app"


def resources(app: Path) -> list[Path]:
    """The files of a kustomization, with those of each folder it lists."""
    kustomization = yaml.safe_load((app / "kustomization.yaml").read_text())
    paths = [app / r for r in kustomization["resources"]]
    return [f for p in paths for f in (resources(p) if p.is_dir() else [p])]


def shipped_secrets(app: Path) -> set[str]:
    names = set()
    for path in resources(app):
        for doc in yaml.safe_load_all(path.read_text()):
            if doc and doc.get("kind") == "Secret":
                names.add(doc["metadata"]["name"])
    return names


def secret_refs(app: Path) -> set[str]:
    refs = set()
    for path in resources(app):
        for doc in yaml.safe_load_all(path.read_text()):
            if not doc or doc.get("kind") != "Deployment":
                continue
            for c in doc["spec"]["template"]["spec"]["containers"]:
                for env in c.get("env", []):
                    ref = env.get("valueFrom", {}).get("secretKeyRef")
                    if ref:
                        refs.add(ref["name"])
                for src in c.get("envFrom", []):
                    if "secretRef" in src:
                        refs.add(src["secretRef"]["name"])
    return refs


def test_every_secret_ref_is_shipped_by_the_app():
    refs = secret_refs(APP)
    assert refs, "the Deployment reads its Stripe keys and the Postgres login from a Secret"
    assert refs <= shipped_secrets(APP)


def test_the_app_has_one_deployment_and_one_service_named_things_api():
    kinds = {}
    for path in resources(APP):
        for doc in yaml.safe_load_all(path.read_text()):
            if doc and doc.get("kind") in ("Deployment", "Service", "Secret"):
                kinds.setdefault(doc["kind"], []).append(doc["metadata"]["name"])
    assert kinds["Deployment"] == ["things-api"]
    assert kinds["Service"] == ["things-api"]
    assert kinds["Secret"] == ["things-api-secret"]


def test_the_check_finds_a_reference_to_a_secret_that_is_not_shipped(tmp_path):
    (tmp_path / "kustomization.yaml").write_text(
        "resources:\n  - ./secret.yaml\n  - ./deployment.yaml\n"
    )
    (tmp_path / "secret.yaml").write_text("kind: Secret\nmetadata:\n  name: a-secret\n")
    (tmp_path / "deployment.yaml").write_text(
        "kind: Deployment\nspec:\n  template:\n    spec:\n      containers:\n        - env:\n"
        "            - valueFrom:\n                secretKeyRef:\n                  name: b-secret\n"
    )
    assert secret_refs(tmp_path) == {"b-secret"}
    assert not secret_refs(tmp_path) <= shipped_secrets(tmp_path)
