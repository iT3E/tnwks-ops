"""The lists of the admission policies of NFS volumes
(kubernetes/apps/storage/nfs-server/admission/nfsvolumes.yaml) match git.

The rules themselves run on a throwaway API server in
admission/tests/run.sh, which the last test here starts, with Docker. The
other tests check what that harness can not see: that
each NFS volume of a pod in the manifests of this repository is on the list
of pods, that the list holds nothing else, that the volumes of the shares
come in pairs, that the PersistentVolumes in git are the ones of the list
and each one and its claim name each other, and that the bindings deny.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml
from test_hand_written_rules import docker

ROOT = Path(__file__).resolve().parents[2]
ADMISSION = ROOT / "kubernetes/apps/storage/nfs-server/admission"
CLUSTER = ROOT / "kubernetes/clusters/wsl/apps/kustomization.yaml"
# The users of the two exports of today, and the namespace that each one's
# pod runs in.
USERS = {
    "kubernetes/apps/production/sites/app/deployment.yaml": "production",
    "kubernetes/apps/tools/actions-runner-controller/runner/app/helmrelease.yaml": "tools",
    "kubernetes/apps/networking/unifi/app/gdrive-copy.yaml": "networking",
}
# The volumes and claims of the share of each trust domain with a vault.
SHARES = {
    "main": ROOT / "kubernetes/apps/ai/agents/main/vault-share",
    "finance": ROOT / "kubernetes/apps/ai/agents/finance/vault-share",
    "household": ROOT / "kubernetes/apps/ai/agents/household/vault-share",
    "infra": ROOT / "kubernetes/apps/ai/agents/infra/vault-share",
    # The share of the infra agent, its workspace (effort 0017).
    "infra-workspace": ROOT / "kubernetes/apps/ai/agents/infra/workspace-share",
    # The shares of the three household agents, their workspaces.
    "household-workspace": ROOT / "kubernetes/apps/ai/agents/household/workspace-share",
}


def policies() -> dict[str, dict]:
    docs = [d for d in yaml.safe_load_all((ADMISSION / "nfsvolumes.yaml").read_text()) if d]
    return {f"{d['kind']}/{d['metadata']['name']}": d for d in docs}


def allowed(policy: str) -> list[list[str]]:
    """The list of the variable `allowed`: a CEL list of lists of strings."""
    (variable,) = [
        v
        for v in policies()[f"ValidatingAdmissionPolicy/{policy}"]["spec"]["variables"]
        if v["name"] == "allowed"
    ]
    return ast.literal_eval(variable["expression"])


def nfs_sources(node):
    if isinstance(node, dict):
        if isinstance(node.get("nfs"), dict) and "server" in node["nfs"]:
            yield node["nfs"]
        for value in node.values():
            yield from nfs_sources(value)
    elif isinstance(node, list):
        for value in node:
            yield from nfs_sources(value)


def docs_with_nfs():
    for path in sorted((ROOT / "kubernetes").rglob("*.yaml")):
        text = path.read_text()
        if re.search(r"^\s*nfs:\s*$", text, re.MULTILINE):
            for doc in yaml.safe_load_all(text):
                if doc:
                    yield str(path.relative_to(ROOT)), doc


def nfs_in_git() -> dict[str, list[dict]]:
    """The NFS volumes of pods, by file: each NFS source but a PersistentVolume."""
    found = {}
    for path, doc in docs_with_nfs():
        if doc.get("kind") == "PersistentVolume":
            continue
        sources = list(nfs_sources(doc))
        if sources:
            found.setdefault(path, []).extend(sources)
    return found


def volumes_in_git() -> dict[str, tuple[str, dict]]:
    """Each PersistentVolume with an NFS source, by name, with its file."""
    found = {}
    for path, doc in docs_with_nfs():
        if doc.get("kind") == "PersistentVolume" and "nfs" in doc["spec"]:
            assert doc["metadata"]["name"] not in found, doc["metadata"]["name"]
            found[doc["metadata"]["name"]] = (path, doc)
    return found


def claims_of_share(domain: str) -> dict[str, dict]:
    """The claims of a share, by namespace and name. The namespace is the
    targetNamespace of its Flux Kustomization, as Flux applies it."""
    (ks,) = [d for d in yaml.safe_load_all((SHARES[domain] / "ks.yaml").read_text()) if d]
    namespace = ks["spec"]["targetNamespace"]
    docs = [d for d in yaml.safe_load_all((SHARES[domain] / "app/claims.yaml").read_text()) if d]
    claims = {}
    for doc in docs:
        assert doc["kind"] == "PersistentVolumeClaim"
        assert doc["metadata"].get("namespace", namespace) == namespace
        claims[(namespace, doc["metadata"]["name"])] = doc
    return claims


def test_each_nfs_volume_in_git_is_on_the_list_of_pods():
    pods = allowed("nfs-pod-volumes")
    found = nfs_in_git()
    assert set(found) == set(USERS), (
        "a new user of an NFS export goes on the list of nfsvolumes.yaml"
    )
    for path, sources in found.items():
        for source in sources:
            assert [USERS[path], source["server"], source["path"]] in pods, (path, source)


def test_the_list_of_pods_holds_only_the_users_of_today():
    used = {
        (USERS[p], s["server"], s["path"]) for p, sources in nfs_in_git().items() for s in sources
    }
    assert {tuple(a) for a in allowed("nfs-pod-volumes")} == used


def test_the_harness_renders_the_same_users():
    text = (ADMISSION / "tests/render.py").read_text()
    for path, namespace in USERS.items():
        assert f'("{namespace}", ' in text and f'"{path}"' in text, path


def test_each_share_has_one_volume_to_write_and_one_to_read():
    server = {s["server"] for sources in nfs_in_git().values() for s in sources}
    assert len(server) == 1
    shares = {}
    for name, entry_server, path, read_only, namespace, claim in allowed("nfs-persistent-volumes"):
        assert entry_server in server, name
        assert read_only in ("true", "false"), name
        assert namespace.startswith("agents-"), name
        domain = namespace.removeprefix("agents-")
        if claim.startswith("workspace-share"):
            # The share of an agent (effort 0017): nfs-ws-<domain> to write,
            # and one to read for its link check. The household has three
            # agents: nfs-ws-household-<agent>, claim workspace-share-<agent>.
            assert name == f"nfs-ws-{domain}{claim.removeprefix('workspace-share')}", name
            assert claim.endswith("-ro") == (read_only == "true"), name
        else:
            assert name == f"nfs-vault-{domain}-{'ro' if read_only == 'true' else 'rw'}", name
        shares.setdefault(path, set()).add((read_only, namespace, claim))
    assert shares == {
        # The vault of main, which the coordinator of the household takes
        # (effort 0007): the volumes of both stay until agents-main goes.
        "/vault-main": {
            ("false", "agents-main", "vault-rw"),
            ("true", "agents-main", "vault-ro"),
            ("false", "agents-household", "vault-rw"),
            ("true", "agents-household", "vault-ro"),
            # The workspace of the coordinator, in place (effort 0017).
            ("false", "agents-household", "workspace-share-coordinator"),
            ("true", "agents-household", "workspace-share-coordinator-ro"),
        },
        "/vault-infra": {
            ("false", "agents-infra", "vault-rw"),
            ("true", "agents-infra", "vault-ro"),
        },
        "/vault-finance": {
            ("false", "agents-finance", "vault-rw"),
            ("true", "agents-finance", "vault-ro"),
            # The workspace of the finance agent, in place (effort 0017).
            ("false", "agents-household", "workspace-share-finance"),
            ("true", "agents-household", "workspace-share-finance-ro"),
        },
        "/agents-household-health": {
            ("false", "agents-household", "workspace-share-health"),
            ("true", "agents-household", "workspace-share-health-ro"),
        },
        # The share of the infra agent (effort 0017): its sandbox, its
        # gateway and its backup mover use the claim to write, its link
        # check the claim to read.
        "/agents-infra": {
            ("false", "agents-infra", "workspace-share"),
            ("true", "agents-infra", "workspace-share-ro"),
        },
    }


def test_the_bindings_deny():
    # Effort 0017, phase 2: each user is on the lists, so both rules deny.
    # The way back is ["Audit", "Warn"].
    found = policies()
    for name in ("nfs-pod-volumes", "nfs-persistent-volumes"):
        binding = found[f"ValidatingAdmissionPolicyBinding/{name}"]["spec"]
        policy = found[f"ValidatingAdmissionPolicy/{name}"]["spec"]
        assert binding["policyName"] == name
        assert binding["validationActions"] == ["Deny"]
        assert "matchResources" not in binding, "each namespace"
        assert policy["failurePolicy"] == "Fail"


def test_homelab_wsl_lists_the_policies():
    resources = yaml.safe_load(CLUSTER.read_text())["resources"]
    assert "./nfs-admission-ks.yaml" in resources
    (ks,) = [
        d for d in yaml.safe_load_all((CLUSTER.parent / "nfs-admission-ks.yaml").read_text()) if d
    ]
    assert ks["spec"]["path"] == "./kubernetes/apps/storage/nfs-server/admission"
    assert yaml.safe_load((ADMISSION / "kustomization.yaml").read_text())["resources"] == [
        "./nfsvolumes.yaml"
    ]


def test_the_volumes_in_git_are_the_volumes_of_the_list():
    found = volumes_in_git()
    listed = allowed("nfs-persistent-volumes")
    assert sorted(found) == sorted(entry[0] for entry in listed)
    for name, server, path, read_only, namespace, claim in listed:
        source, doc = found[name]
        spec = doc["spec"]
        assert source.startswith("kubernetes/apps/ai/agents/"), source
        assert spec["nfs"] == {"server": server, "path": path, "readOnly": read_only == "true"}, (
            name
        )
        assert spec["claimRef"] == {"namespace": namespace, "name": claim}, name
        assert spec["persistentVolumeReclaimPolicy"] == "Retain", name
        assert spec["storageClassName"] == "", name
        assert "namespace" not in doc["metadata"], name


def test_each_volume_names_its_claim_and_each_claim_its_volume():
    volumes = volumes_in_git()
    claims = {}
    for domain in SHARES:
        claims.update(claims_of_share(domain))
    by_ref = {
        (doc["spec"]["claimRef"]["namespace"], doc["spec"]["claimRef"]["name"]): name
        for name, (_, doc) in volumes.items()
    }
    assert sorted(by_ref) == sorted(claims)
    for key, claim in claims.items():
        name = by_ref[key]
        volume = volumes[name][1]["spec"]
        spec = claim["spec"]
        assert spec["volumeName"] == name, key
        assert spec["storageClassName"] == "", key
        assert spec["accessModes"] == volume["accessModes"], key
        assert parse_size(spec["resources"]["requests"]["storage"]) <= parse_size(
            volume["capacity"]["storage"]
        )
        assert "selector" not in spec and not claim["metadata"].get("labels"), key


def test_the_writer_mounts_hard_and_the_readers_soft():
    for name, (_, doc) in volumes_in_git().items():
        spec = doc["spec"]
        options = spec["mountOptions"]
        assert options[0] == "nfsvers=4.1", name
        if spec["nfs"]["readOnly"]:
            assert name.endswith("-ro") and spec["accessModes"] == ["ReadOnlyMany"], name
            # ro: the kubelet takes the read-only flag from the pod, not
            # from nfs.readOnly, so the option makes the mount read only.
            assert options == ["nfsvers=4.1", "soft", "timeo=50", "retrans=2", "actimeo=3", "ro"], name
        else:
            assert spec["accessModes"] == ["ReadWriteMany"], name
            if name.startswith("nfs-ws-"):
                # The share of an agent: its sandbox and its gateway both
                # write it (design 0017, section 4.1.3).
                assert options == ["nfsvers=4.1", "hard", "actimeo=3", "nosuid", "nodev"], name
            else:
                assert name.endswith("-rw"), name
                assert options == ["nfsvers=4.1", "hard"], name


def test_each_share_is_applied_after_the_policies():
    for base in SHARES.values():
        (ks,) = [d for d in yaml.safe_load_all((base / "ks.yaml").read_text()) if d]
        spec = ks["spec"]
        assert ks["metadata"]["name"] == f"agents-{base.parent.name}-{base.name}"
        assert spec["targetNamespace"] == f"agents-{base.parent.name}"
        assert spec["path"] == f"./{base.relative_to(ROOT)}/app"
        assert {"name": "nfs-admission"} in spec["dependsOn"]
        assert spec["wait"] is True
        parent = yaml.safe_load((base.parent / "kustomization.yaml").read_text())["resources"]
        assert f"./{base.name}/ks.yaml" in parent
        # A share with a read only claim also has its link check (design 0017,
        # section 4.1.4; test_agent_gateway_invariants.py checks it).
        extra = ["./link-check.yaml"] if (base / "app/link-check.yaml").exists() else []
        assert yaml.safe_load((base / "app/kustomization.yaml").read_text())["resources"] == [
            "./volumes.yaml",
            "./claims.yaml",
            *extra,
        ]


def parse_size(size: str) -> int:
    units = {"Ki": 2**10, "Mi": 2**20, "Gi": 2**30, "Ti": 2**40}
    number, unit = re.fullmatch(r"(\d+)(Ki|Mi|Gi|Ti)", size).groups()
    return int(number) * units[unit]


def test_the_rules_on_a_throwaway_api_server():
    docker()
    env = dict(os.environ, PYTHON=sys.executable)
    env.pop("KUBECONFIG", None)
    result = subprocess.run(["bash", str(ADMISSION / "tests/run.sh")], capture_output=True, text=True,
                            timeout=900, check=False, env=env)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-12000:]
    cases = re.findall(r"^    def (test_\w+)\(", (ADMISSION / "tests/test_nfs_volumes.py").read_text(), re.MULTILINE)
    assert "test_a_deleted_volume_off_the_list_can_lose_finalizers_and_nothing_more" in cases
    for case in cases:
        assert re.search(rf"^{case} \(", output, re.MULTILINE), (case, output[-6000:])
    assert re.search(rf"^Ran {len(cases)} tests in ", output, re.MULTILINE), output[-6000:]
    assert "skipped" not in output, output[-6000:]
