"""The CloudNativePG cluster of the household gateway (effort 0017 WS4, task
4.4, tnwks-ops 3030; section 4.1.5 of the Design Doc of effort 0017 in
tnwks-coe).

The cluster is the cnpg-cluster component in agents-household, with the
patches of kubernetes/apps/ai/agents/household/db/app, the same as the
cluster of the infra gateway (test_infra_database.py). These tests hold the
rows of 4.1.5 that git shows: two instances on two nodes, a synchronous
standby with dataDurability preferred, PostgreSQL 17 pinned by digest, the
three extensions, the runtime role and its limit, max_connections, and the
network policy, and the backups: the WAL archive and the base backups under
the prefix cnpg-household/ of the bucket, with the session of the household
backup role, in a barman folder of its own.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "kubernetes/apps/ai/agents/household/db"
COMPONENT = ROOT / "kubernetes/components/cnpg-cluster"
DIGEST = "sha256:034bc0737e924b25221dacf499905f5775f4a5bcfc97e39558180bfad345b758"
APP = "openclaw-household"
CLUSTER = f"{APP}-pg"
ROLE = "openclaw_household"
SITE = "${CLUSTER_NAME}"


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def doc(path: Path) -> dict:
    (only,) = docs(path)
    return only


def ks() -> dict:
    return doc(DB / "ks.yaml")


def substitute() -> dict:
    return ks()["spec"]["postBuild"]["substitute"]


def patches() -> list[dict]:
    return doc(DB / "app/kustomization.yaml")["patches"]


def cluster_ops() -> list[dict]:
    (patch,) = [p for p in patches() if p.get("target", {}).get("kind") == "Cluster"]
    return yaml.safe_load(patch["patch"])


def op(path: str) -> dict:
    found = [o for o in cluster_ops() if o["path"] == path]
    assert len(found) == 1, path
    return found[0]


def component_cluster() -> dict:
    return doc(COMPONENT / "cluster.yaml")


def test_the_component_builds_in_the_namespace_of_the_gateway():
    spec = ks()["spec"]
    assert ks()["metadata"]["name"] == "agents-household-db"
    assert spec["targetNamespace"] == "agents-household"
    assert spec["path"] == "./kubernetes/apps/ai/agents/household/db/app"
    (component,) = spec["components"]
    assert (ROOT / spec["path"] / component).resolve() == COMPONENT.resolve()
    assert {"name": "cloudnative-pg-app"} in spec["dependsOn"]
    # The plugin of the archive and the refresher of the session it reads.
    assert {"name": "cloudnative-pg-plugin-barman-cloud"} in spec["dependsOn"]
    assert {"name": "kopiur-agents-household-repository"} in spec["dependsOn"]
    assert spec["wait"] is True
    (check,) = spec["healthCheckExprs"]
    assert check["kind"] == "Cluster"
    assert "Ready" in check["current"]
    assert "decryption" not in spec


def test_the_kustomization_is_listed_in_the_namespace_of_household():
    parent = doc(ROOT / "kubernetes/apps/ai/agents/household/kustomization.yaml")
    assert "./db/ks.yaml" in parent["resources"]


def test_the_names_and_the_connections():
    values = substitute()
    assert values["CNPG_APP"] == APP
    assert values["CNPG_USER"] == ROLE
    assert values["CNPG_DATABASE"] == ROLE
    assert values["CNPG_INSTANCES"] == "2"
    # Substituted into max_connections, where the quotes keep it a string.
    assert values["CNPG_MAX_CONNECTIONS"] == '"100"'
    assert yaml.safe_load(values["CNPG_MAX_CONNECTIONS"]) == "100"
    params = component_cluster()["spec"]["postgresql"]["parameters"]
    assert params["max_connections"].startswith("${CNPG_MAX_CONNECTIONS")


def test_two_instances_on_two_nodes():
    assert op("/spec/affinity")["value"] == {
        "enablePodAntiAffinity": True,
        "podAntiAffinityType": "required",
        "topologyKey": "kubernetes.io/hostname",
    }
    assert "nodeSelector" not in str(cluster_ops())


def test_a_synchronous_standby_that_the_primary_can_go_on_without():
    assert op("/spec/postgresql/synchronous")["value"] == {
        "method": "any",
        "number": 1,
        "dataDurability": "preferred",
    }


def test_postgresql_17_pinned_by_digest():
    catalog = doc(DB / "app/imagecatalog.yaml")
    assert catalog["kind"] == "ImageCatalog"
    (entry,) = catalog["spec"]["images"]
    assert entry["major"] == 17
    assert entry["image"].startswith("ghcr.io/cloudnative-pg/postgresql:17.")
    assert "-standard-" in entry["image"]
    assert entry["image"].endswith("@" + DIGEST)
    assert op("/spec/imageCatalogRef")["value"] == {
        "apiGroup": "postgresql.cnpg.io",
        "kind": "ImageCatalog",
        "name": catalog["metadata"]["name"],
        "major": 17,
    }
    # imageName and imageCatalogRef exclude each other.
    assert "imageName" not in component_cluster()["spec"]


def test_the_three_extensions():
    spec = doc(DB / "app/database.yaml")["spec"]
    assert spec["cluster"]["name"] == CLUSTER
    assert spec["name"] == substitute()["CNPG_DATABASE"]
    assert spec["owner"] == ROLE
    assert spec["databaseReclaimPolicy"] == "retain"
    assert {e["name"]: e["ensure"] for e in spec["extensions"]} == {
        "vector": "present",
        "pg_trgm": "present",
        "unaccent": "present",
    }


def test_the_runtime_role_has_no_superuser_and_a_limit_of_40():
    # The component has one role, the owner, which /spec/managed/roles/0 replaces.
    assert len(component_cluster()["spec"]["managed"]["roles"]) == 1
    replaced = op("/spec/managed/roles/0")
    assert replaced["op"] == "replace"
    role = replaced["value"]
    assert role["name"] == ROLE
    assert role["login"] is True
    for right in ("superuser", "createdb", "createrole", "replication", "bypassrls"):
        assert role[right] is False, right
    assert role["connectionLimit"] == 40
    assert "passwordSecret" not in role


def test_the_app_secret_is_the_one_of_the_cluster():
    assert component_cluster()["spec"]["bootstrap"]["initdb"]["secret"]
    assert op("/spec/bootstrap/initdb/secret")["op"] == "remove"


def test_the_backups_go_under_cnpg_household_with_the_session_of_the_household_role():
    # The plugin, the ObjectStore and the ScheduledBackup of the component stay.
    assert component_cluster()["spec"]["plugins"]
    assert not [o for o in cluster_ops() if o["path"] == "/spec/plugins"]
    assert not [p for p in patches() if p["patch"].startswith("$patch: delete")]
    (patch,) = [p for p in patches() if p.get("target", {}).get("kind") == "ObjectStore"]
    ops = {o["path"]: o for o in yaml.safe_load(patch["patch"])}
    assert {o["op"] for o in ops.values()} == {"replace"}
    assert ops["/spec/configuration/destinationPath"]["value"] == "s3://${BACKUP_S3_BUCKET}/cnpg-household"
    store = doc(COMPONENT / "objectstore.yaml")["spec"]["configuration"]
    for key in store["s3Credentials"]:
        assert ops[f"/spec/configuration/s3Credentials/{key}/name"]["value"] == "aws-backup-sts-agents-household"
    assert len(ops) == 1 + len(store["s3Credentials"])
    # The barman folder is the cluster, not the site; the retention is the
    # default of the component.
    assert substitute()["CNPG_SERVER_NAME"] == CLUSTER
    assert "CNPG_BACKUP_RETENTION" not in substitute()


def test_the_network_policy():
    spec = doc(DB / "app/networkpolicy.yaml")["spec"]
    assert spec["endpointSelector"] == {"matchLabels": {"cnpg.io/cluster": CLUSTER}}
    rules = {}
    for rule in spec["ingress"]:
        (peer,) = rule["fromEndpoints"]
        labels = dict(peer["matchLabels"])
        assert labels.pop("io.cilium.k8s.policy.cluster") == SITE
        ports = sorted(p["port"] for t in rule["toPorts"] for p in t["ports"])
        rules[tuple(sorted(labels.items()))] = ports
    operator = (("app.kubernetes.io/name", "cloudnative-pg"), ("io.kubernetes.pod.namespace", "databases"))
    prometheus = (("app.kubernetes.io/name", "prometheus"), ("io.kubernetes.pod.namespace", "monitoring"))
    assert rules == {
        operator: ["5432", "8000"],
        (("cnpg.io/cluster", CLUSTER),): ["5432", "8000"],
        (("app.kubernetes.io/name", "agent"),): ["5432"],
        prometheus: ["9187"],
    }
    egress = spec["egress"]
    assert len(egress) == 3
    # S3 for the barman-cloud sidecar: the rule of the kopiur movers.
    (mover,) = [d for d in docs(ROOT / "kubernetes/apps/ai/agents/household/backup-mover.yaml")
                if d["metadata"]["name"] == "backup-mover"]
    (s3,) = [r for r in egress if "toFQDNs" in r]
    assert s3 in mover["spec"]["egress"]
    assert {"toEntities": ["kube-apiserver"]} in egress
    (peers,) = [r for r in egress if "toEndpoints" in r]
    (peer,) = peers["toEndpoints"]
    assert peer["matchLabels"] == {"cnpg.io/cluster": CLUSTER, "io.cilium.k8s.policy.cluster": SITE}


def test_the_barman_folder_is_new_and_its_own():
    # Never a site name (the default of the component) and never the folder
    # of another cluster: a new archive starts in an empty folder.
    server = substitute()["CNPG_SERVER_NAME"]
    assert server not in ("homelab-wsl", "homelab-wsl-02", SITE)
    infra = doc(ROOT / "kubernetes/apps/ai/agents/infra/db/ks.yaml")
    assert server != infra["spec"]["postBuild"]["substitute"]["CNPG_SERVER_NAME"]


def test_the_image_is_the_one_of_the_infra_cluster():
    mine = doc(DB / "app/imagecatalog.yaml")["spec"]["images"]
    infra = doc(ROOT / "kubernetes/apps/ai/agents/infra/db/app/imagecatalog.yaml")["spec"]["images"]
    assert mine == infra


def test_the_size_for_three_agents():
    # Larger than infra for three agents; shared_buffers and CPU stay as on infra.
    values = substitute()
    assert values["CNPG_SIZE"] == "10Gi"
    assert values["CNPG_MEMORY_LIMIT"] == "2Gi"
    assert values["CNPG_SHARED_BUFFERS"] == "128MB"
    assert "CNPG_CPU_REQUEST" not in values
