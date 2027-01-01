"""The CRDs of the Gateway API and of Envoy Gateway
(kubernetes/apps/networking/envoy-gateway/crds).

The first tests read git only: the pins, the entry of each site, and that no
setting can delete a CRD. The tests of the charts pull both charts by digest,
drop what the sources ignore, load and render them as Helm does, and compare
the CRDs with CRDS and with those of the commit of the release. Each check has
faults that it must find.

With no registry in reach, a run outside CI packs the charts from the commit.

An upgrade changes TAG, COMMIT, the digests in CHARTS and, where the release
changes them, CRDS.
"""

import base64
import copy
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kubernetes/apps/flux-system/admission"))

import classlist

CRD_DIR = ROOT / "kubernetes/apps/networking/envoy-gateway/crds"
URL = "https://github.com/envoyproxy/gateway"
TAG = "v1.10.1"
COMMIT = "e2c83b25ec870dfaec99f116ef971ddc08c8b075"
# The chart of each release, and the digest of its manifest in the registry.
CHARTS = {
    "gateway-api-crds": (
        "gateway-crds-helm", "sha256:731e9ac1052f7b7fd59b3a580344f2b805301f7a1ba152dedef0fb10902fff99"),
    "envoy-gateway-crds": (
        "gateway-helm", "sha256:5f9c690878489c3560d841a73a9d1228ed6616bbb4e40844aee9a853e0fdee9a"),
}
LAYER = "application/vnd.cncf.helm.chart.content.v1.tar+gzip"
KEEP = "helm.sh/resource-policy"
CRD = "CustomResourceDefinition"
# Helm stores a release in one Secret, and a Secret holds 1 MiB. The rest is
# room for the next release of the chart.
SECRET_LIMIT = 1024 * 1024
ROOM = 0.9

GATEWAY_API = {
    "backendtlspolicies": {"v1", "v1alpha3"},
    "gatewayclasses": {"v1", "v1beta1"},
    "gateways": {"v1", "v1beta1"},
    "grpcroutes": {"v1"},
    "httproutes": {"v1", "v1beta1"},
    "listenersets": {"v1"},
    "referencegrants": {"v1", "v1beta1"},
    "tcproutes": {"v1", "v1alpha2"},
    "tlsroutes": {"v1", "v1alpha2", "v1alpha3"},
    "udproutes": {"v1", "v1alpha2"},
}
ENVOY_GATEWAY = (
    "backends", "backendtrafficpolicies", "clienttrafficpolicies", "envoyextensionpolicies",
    "envoypatchpolicies", "envoyproxies", "httproutefilters", "securitypolicies",
)
CRDS = {
    "gateway-api-crds": {f"{name}.gateway.networking.k8s.io": versions for name, versions in GATEWAY_API.items()},
    "envoy-gateway-crds": {f"{name}.gateway.envoyproxy.io": {"v1alpha1"} for name in ENVOY_GATEWAY},
}


def read_git() -> dict:
    docs = [d for p in sorted((CRD_DIR / "app").glob("*.yaml")) for d in yaml.safe_load_all(p.read_text())]
    return {
        "entry": yaml.safe_load((CRD_DIR / "ks.yaml").read_text()),
        **{(d["kind"], d["metadata"]["name"]): d for d in docs if "metadata" in d},
    }


def release(git: dict, name: str) -> dict:
    return git["HelmRelease", name]["spec"]


# ---------------------------------------------------------------- git only


def check_entry(git: dict) -> None:
    spec = git["entry"]["spec"]
    assert git["entry"]["metadata"]["name"] == "envoy-gateway-crds"
    assert spec["prune"] is False
    assert spec.get("deletionPolicy", "MirrorPrune") in ("MirrorPrune", "Orphan")
    assert spec["wait"] is True
    assert spec["path"] == "./" + str((CRD_DIR / "app").relative_to(ROOT))
    assert spec["sourceRef"] == {"kind": "GitRepository", "name": "flux-system"}


def check_objects(git: dict) -> None:
    assert {key for key in git if isinstance(key, tuple)} == {
        (kind, name) for name in CRDS for kind in ("OCIRepository", "HelmRelease")}


def check_pins(git: dict) -> None:
    for name, (chart, digest) in CHARTS.items():
        spec = git["OCIRepository", name]["spec"]
        assert spec["url"] == f"oci://docker.io/envoyproxy/{chart}", name
        # Renovate changes the two together. Flux pulls the digest.
        assert spec["ref"] == {"tag": TAG, "digest": digest}, name
        # Flux reads ignore only when it extracts the layer.
        assert spec["layerSelector"] == {"mediaType": LAYER, "operation": "extract"}, name
        assert release(git, name)["chartRef"] == {"kind": "OCIRepository", "name": name}
        assert "chart" not in release(git, name), name


def check_no_delete(git: dict) -> None:
    for name in CRDS:
        spec = release(git, name)
        for action in ("install", "upgrade"):
            assert spec[action].get("strategy") == {"name": "RetryOnFailure"}, (name, action)
            assert not {"remediation", "cleanupOnFail", "force"} & set(spec[action]), (name, action)
        assert not {"rollback", "uninstall"} & set(spec), name
        # The release stays under its first name and place: a change of one
        # of these is an uninstall and a new install.
        assert not {"releaseName", "targetNamespace", "storageNamespace", "serviceAccountName"} & set(spec), name
    crds = release(git, "envoy-gateway-crds")
    assert (crds["install"]["crds"], crds["upgrade"]["crds"]) == ("CreateReplace", "CreateReplace")


GIT_CHECKS = (check_entry, check_objects, check_pins, check_no_delete)


@pytest.mark.parametrize("check", GIT_CHECKS, ids=lambda c: c.__name__)
def test_git(check):
    check(read_git())


def at(*path, value):
    """A fault: sets the value at a path of the documents of git."""
    def fault(git: dict) -> None:
        node = git
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return fault


API = ("HelmRelease", "gateway-api-crds")
ENVOY = ("HelmRelease", "envoy-gateway-crds")
SOURCE = ("OCIRepository", "gateway-api-crds")


@pytest.mark.parametrize(("check", "fault"), [
    (check_entry, at("entry", "spec", "prune", value=True)),
    (check_entry, at("entry", "spec", "deletionPolicy", value="Delete")),
    (check_entry, at("entry", "spec", "wait", value=False)),
    (check_entry, at("entry", "spec", "path", value="./kubernetes/apps/networking")),
    (check_entry, at("entry", "spec", "sourceRef", "name", value="other")),
    (check_objects, at(("ConfigMap", "more"), value={})),
    (check_pins, at(SOURCE, "spec", "ref", "digest", value="sha256:" + "0" * 64)),
    (check_pins, at(SOURCE, "spec", "ref", value={"tag": TAG})),
    (check_pins, at(SOURCE, "spec", "ref", "tag", value="v1.10.0")),
    (check_pins, at(SOURCE, "spec", "url", value="oci://registry.example.org/gateway-crds-helm")),
    (check_pins, at(SOURCE, "spec", "layerSelector", "operation", value="copy")),
    (check_pins, at(API, "spec", "chartRef", "name", value="envoy-gateway-crds")),
    (check_no_delete, at(API, "spec", "install", value={"remediation": {"retries": 3}})),
    (check_no_delete, at(API, "spec", "install", "remediation", value={"remediateLastFailure": True})),
    (check_no_delete, at(API, "spec", "upgrade", "strategy", "name", value="RemediateOnFailure")),
    (check_no_delete, at(API, "spec", "upgrade", "cleanupOnFail", value=True)),
    (check_no_delete, at(API, "spec", "rollback", value={"cleanupOnFail": True})),
    (check_no_delete, at(API, "spec", "releaseName", value="other")),
    (check_no_delete, at(ENVOY, "spec", "upgrade", "crds", value="Skip")),
])
def test_git_finds_a_fault(check, fault):
    git = read_git()
    fault(git)
    with pytest.raises(AssertionError):
        check(git)


@pytest.mark.parametrize("site", classlist.SITES)
def test_each_site_has_the_entry(site):
    child = classlist.walk(site)["flux-system/envoy-gateway-crds"]
    check_entry({"entry": child.doc})
    assert not {"patches", "targetNamespace"} & set(child.doc["spec"])


# ---------------------------------------------------------------- the charts


def get(url: str, **headers) -> bytes:
    request = urllib.request.Request(url)
    for key, value in headers.items():
        # The registry sends a blob to another host, which must not get the token.
        request.add_unredirected_header(key, value)
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read()


def pull(chart: str, digest: str) -> dict[str, bytes]:
    """The files of a published chart. Each part must have its digest."""
    scope = f"repository:envoyproxy/{chart}:pull"
    token = json.loads(get(f"https://auth.docker.io/token?service=registry.docker.io&scope={scope}"))["token"]

    def part(kind: str, want: str, accept: str) -> bytes:
        data = get(f"https://registry-1.docker.io/v2/envoyproxy/{chart}/{kind}/{want}",
                   Authorization=f"Bearer {token}", Accept=accept)
        assert "sha256:" + hashlib.sha256(data).hexdigest() == want
        return data
    manifest = json.loads(part("manifests", digest, "application/vnd.oci.image.manifest.v1+json"))
    (layer,) = [la["digest"] for la in manifest["layers"] if la["mediaType"] == LAYER]
    with tarfile.open(fileobj=io.BytesIO(part("blobs", layer, LAYER))) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def git_run(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True,
                          timeout=300).stdout


@pytest.fixture(scope="module")
def packed(tmp_path_factory) -> dict[str, dict[str, bytes]]:
    """The files of both charts from the commit of the release."""
    path = tmp_path_factory.mktemp("upstream")
    try:
        git_run(path, "init", "-q")
        git_run(path, "fetch", "-q", "--depth", "1", URL + ".git", COMMIT)
        git_run(path, "checkout", "-q", "FETCH_HEAD")
    except subprocess.CalledProcessError as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"no fetch of the commit: {error.stderr[-200:]}")
    return {name: {str(f.relative_to(path / "charts")): f.read_bytes()
                   for f in sorted((path / "charts" / chart).rglob("*")) if f.is_file()}
            for name, (chart, _) in CHARTS.items()}


@pytest.fixture(scope="module")
def published() -> dict[str, dict[str, bytes]] | None:
    """The files of both charts from the registry, or None with no registry in
    reach. In CI that is an error."""
    try:
        return {name: pull(chart, digest) for name, (chart, digest) in CHARTS.items()}
    except OSError:
        if os.environ.get("CI"):
            raise
        return None


@pytest.fixture(scope="module")
def charts(published, packed, tmp_path_factory) -> dict[str, Path]:
    """A folder for each release with the files of its chart, in the index of
    a Git repository, so that Git can read the ignore rules."""
    out = {}
    for name, files in (published or packed).items():
        out[name] = tmp_path_factory.mktemp(name)
        for path, data in files.items():
            (out[name] / path).parent.mkdir(parents=True, exist_ok=True)
            (out[name] / path).write_bytes(data)
        git_run(out[name], "init", "-q")
        git_run(out[name], "add", "-f", "-A")
    return out


def artifact(git: dict, folder: Path, name: str, tmp_path: Path) -> dict[str, str]:
    """The files that the source leaves in the artifact."""
    rules = tmp_path / "ignore"
    rules.write_text(git["OCIRepository", name]["spec"]["ignore"])

    def files(*args):
        return set(git_run(folder, "ls-files", "-c", *args).split("\n")) - {""}
    return {path: (folder / path).read_text() for path in sorted(files() - files("-i", "-X", str(rules)))}


def load(files: dict[str, str], name: str) -> list[dict[str, str]]:
    """The chart and its subcharts, as Helm loads an archive: one top folder,
    and a Chart.yaml in each chart."""
    assert len({path.split("/")[0] for path in files}) == 1, name

    def one(chart: dict[str, str]) -> list[dict[str, str]]:
        assert "Chart.yaml" in chart, f"{name}: a chart with no Chart.yaml"
        own, below = {}, {}
        for path, text in chart.items():
            if path.startswith("charts/"):
                _, sub, rest = path.split("/", 2)
                below.setdefault(sub, {})[rest] = text
            else:
                own[path] = text
        # Helm takes a chart with a missing subchart too, and then has no CRD of it.
        needs = {d["name"] for d in yaml.safe_load(own["Chart.yaml"]).get("dependencies") or []}
        assert needs == set(below), f"{name}: the subcharts"
        return [own, *(c for sub in below.values() for c in one(sub))]
    return one({path.split("/", 1)[1]: text for path, text in files.items()})


def post_render(spec: dict, docs: list[dict]) -> list[dict]:
    for renderer in spec.get("postRenderers", []):
        for patch in renderer["kustomize"]["patches"]:
            body = yaml.safe_load(patch["patch"])
            hit = [d for d in docs if classlist.matches("post renderer", patch["target"], d)]
            assert hit, f"a patch with no object: {patch['target']}"
            if body.get("$patch") == "delete":
                docs = [d for d in docs if d not in hit]
                continue
            meta = {k: v for k, v in body["metadata"].items() if k != "name"}
            docs = [classlist.merge("post renderer", d, {"metadata": meta}) if d in hit else d for d in docs]
    return docs


def render(git: dict, folder: Path, name: str, tmp_path: Path) -> dict:
    """What Helm makes of one release: the objects of its crds/ folders, the
    objects of its templates, and the size of its record."""
    spec = release(git, name)
    loaded = load(artifact(git, folder, name, tmp_path), name)
    values = yaml.safe_load(loaded[0].get("values.yaml", "{}"))
    crds, objects = [], []
    for path, text in [item for chart in loaded for item in chart.items()]:
        if path.startswith("crds/"):
            crds += [d for d in yaml.load_all(text, Loader=yaml.CSafeLoader) if d]
        elif path.startswith("templates/"):
            # The one form of a template that this test reads: a file of plain
            # objects in one condition on the values of the channel.
            lines = text.strip().split("\n")
            condition = ('{{- if and .Values.crds.gatewayAPI.enabled '
                         '(eq .Values.crds.gatewayAPI.channel "standard") }}')
            assert [line for line in lines if "{{" in line] == [condition, "{{- end }}"], path
            chosen = classlist.merge("values", values, spec.get("values", {}))["crds"]["gatewayAPI"]
            if chosen["enabled"] is True and chosen["channel"] == "standard":
                body = "\n".join(line for line in lines if "{{" not in line)
                objects += [d for d in yaml.load_all(body, Loader=yaml.CSafeLoader) if d]
    objects = post_render(spec, objects)
    manifest = "---\n".join(yaml.dump(d, Dumper=yaml.CSafeDumper) for d in objects)
    return {"crds": crds, "objects": objects, "version": yaml.safe_load(loaded[0]["Chart.yaml"])["version"],
            "size": record_size(loaded[0], values, spec, manifest)}


def record_size(chart: dict, values: dict, spec: dict, manifest: str) -> int:
    """The size of the release in its Secret: the JSON of the release, with
    each file of the chart in base64, then gzip, then base64 (encodeRelease in
    the release storage of Helm). It does not hold the subcharts."""
    def entry(path):
        return {"name": path, "data": base64.b64encode(chart[path].encode()).decode(),
                "modtime": "2026-12-31T00:00:00.000000000Z"}
    templates = [entry(p) for p in chart if p.startswith("templates/")]
    files = [entry(p) for p in chart if not p.startswith("templates/") and p not in ("Chart.yaml", "values.yaml")]
    record = {"chart": {"metadata": yaml.safe_load(chart["Chart.yaml"]), "templates": templates,
                        "values": values, "files": files},
              "config": spec.get("values", {}), "manifest": manifest, "version": 1, "namespace": "networking"}
    return len(base64.b64encode(gzip.compress(json.dumps(record).encode(), 9)))


def check_charts(git: dict, charts: dict[str, Path], tmp_path: Path) -> dict[str, dict]:
    out = {}
    for name, want in CRDS.items():
        made = out[name] = render(git, charts[name], name, tmp_path)
        for doc in made["crds"] + made["objects"]:
            assert doc["kind"] == CRD, f"{name}: {doc['kind']} {doc['metadata']['name']}"
        got = {d["metadata"]["name"]: {v["name"] for v in d["spec"]["versions"]}
               for d in made["crds"] + made["objects"]}
        assert got == want, name
        for doc in made["objects"]:
            assert doc["metadata"]["annotations"].get(KEEP) == "keep", doc["metadata"]["name"]
        assert made["size"] < ROOM * SECRET_LIMIT, (name, made["size"])
    assert not out["envoy-gateway-crds"]["objects"]
    return out


def test_the_charts_hold_the_crds_and_nothing_else(charts, tmp_path):
    made = check_charts(read_git(), charts, tmp_path)
    print({name: one["size"] for name, one in made.items()})


def test_the_published_charts_have_the_crds_of_the_commit(published, packed, charts, tmp_path):
    if not published:
        pytest.skip("no registry in reach")
    made = check_charts(read_git(), charts, tmp_path)
    source = {
        "gateway-api-crds": ["gateway-crds-helm/templates/standard-gatewayapi-crds.yaml"],
        "envoy-gateway-crds": [p for p in packed["envoy-gateway-crds"] if "/crds/crds/generated/" in p],
    }
    for name, paths in source.items():
        assert made[name]["version"] == TAG, name
        assert paths, name
        for path in paths:
            assert published[name][path] == packed[name][path], path


def ignore_less(name: str, line: str):
    """A fault: a source has one of its ignore rules less."""
    def fault(git: dict) -> None:
        spec = git["OCIRepository", name]["spec"]
        assert line + "\n" in spec["ignore"]
        spec["ignore"] = spec["ignore"].replace(line + "\n", "", 1)
    return fault


def patch_less(index: int):
    """A fault: the post renderer has one patch less."""
    def fault(git: dict) -> None:
        del release(git, "gateway-api-crds")["postRenderers"][0]["kustomize"]["patches"][index]
    return fault


@pytest.mark.parametrize("fault", [
    patch_less(0), patch_less(1), patch_less(2),
    ignore_less("gateway-api-crds", "/gateway-crds-helm/templates/*"),
    ignore_less("gateway-api-crds", "!/gateway-crds-helm/Chart.yaml"),
    ignore_less("envoy-gateway-crds", "/gateway-helm/*"),
    ignore_less("envoy-gateway-crds", "!/gateway-helm/charts"),
    ignore_less("envoy-gateway-crds", "/gateway-helm/charts/crds/*"),
    ignore_less("envoy-gateway-crds", "!/gateway-helm/charts/crds/Chart.yaml"),
    ignore_less("envoy-gateway-crds", "/gateway-helm/charts/crds/crds/*"),
    ignore_less("envoy-gateway-crds", "!/gateway-helm/charts/crds/crds/generated"),
    at(API, "spec", "values", "crds", "gatewayAPI", "channel", value="experimental"),
    at(API, "spec", "values", "crds", "gatewayAPI", "enabled", value=False),
], ids=["no keep", "with the policy", "with its binding", "each channel", "no Chart.yaml",
        "the controller", "no subchart", "the template of the subchart", "no Chart.yaml of the subchart",
        "the other CRD file", "no CRD of Envoy Gateway", "another channel", "off"])
def test_the_charts_find_a_fault(fault, charts, tmp_path):
    git = copy.deepcopy(read_git())
    fault(git)
    with pytest.raises(AssertionError):
        check_charts(git, charts, tmp_path)


def test_a_release_over_the_limit_is_found(charts, tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "ROOM", 0.5)
    with pytest.raises(AssertionError):
        check_charts(read_git(), charts, tmp_path)
