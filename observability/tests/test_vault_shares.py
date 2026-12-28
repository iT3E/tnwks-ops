"""The vault shares on the NFS server of the cluster
(docs/apps/agent-platform.md, "The vault shares").

Each trust domain with a vault has a claim of its own in `storage`, in the
form of the drop box claim, and an export of its own: read and write for the
nodes of this site only, each client squashed to one uid (UIDS).
The exports of today keep their ids, so the file handles of their clients
stay valid when the server restarts.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "kubernetes/apps/storage/nfs-server/app"
KS = ROOT / "kubernetes/clusters/wsl/apps/nfs-server-ks.yaml"
SITES = ROOT / "kubernetes/apps/production/sites/app/deployment.yaml"
SHARES = {
    "nfs-vault-main": "/vault-main",
    "nfs-vault-finance": "/vault-finance",
    "nfs-vault-infra": "/vault-infra",
    # The share of the infra agent, its workspace (effort 0017).
    "nfs-agents-infra": "/agents-infra",
    # The share of the health agent of the household, its workspace.
    "nfs-agents-household-health": "/agents-household-health",
}
# The uid that each share squashes its clients to: the uid of the sandbox
# (10001) for a share that is the workspace of an agent (effort 0017), else
# the user of the agent image.
UIDS = {
    "/vault-main": "10001",
    "/vault-finance": "10001",
    "/vault-infra": "1000",
    "/agents-infra": "10001",
    "/agents-household-health": "10001",
}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def claims() -> dict[str, dict]:
    return {
        d["metadata"]["name"]: d
        for d in docs(APP / "pvc.yaml")
        if d["kind"] == "PersistentVolumeClaim"
    }


def pod() -> dict:
    (deployment,) = [d for d in docs(APP / "deployment.yaml") if d["kind"] == "Deployment"]
    return deployment["spec"]["template"]["spec"]


def exports() -> dict[int, str]:
    """Each EXPORT block of the config, by its Export_Id."""
    (config,) = docs(APP / "configmap.yaml")
    text = config["data"]["ganesha.conf"]
    blocks = {}
    for match in re.finditer(r"^EXPORT \{\n(.*?)^\}$", text, re.MULTILINE | re.DOTALL):
        block = match.group(1)
        (export_id,) = re.findall(r"Export_Id = (\d+);", block)
        assert int(export_id) not in blocks, export_id
        blocks[int(export_id)] = block
    return blocks


def setting(block: str, name: str) -> list[str]:
    return re.findall(rf"^\s*{name} = ([^;]+);", block, re.MULTILINE)


def nodes_of_this_site() -> set[str]:
    """The read-write clients of the drop box export on the network of the
    server: the nodes of homelab-wsl."""
    server = next(v["nfs"]["server"] for v in pod_volumes(SITES) if "nfs" in v)
    network = server.rsplit(".", 1)[0] + "."
    block = exports()[2]
    clients = set()
    for client in re.findall(r"CLIENT \{(.*?)\}", block, re.DOTALL):
        if setting(client, "Access_Type") == ["RW"]:
            for (value,) in [setting(client, "Clients")]:
                clients |= {c.strip() for c in value.split(",") if c.strip().startswith(network)}
    return clients


def owners(script: str) -> dict[str, str]:
    """The uid that each loop of export-perms gives its roots, with mode 0700."""
    found = {}
    pattern = r'for root in ([^;]+); do\n\s*chown (\d+):\2 "\$root"\n\s*chmod 0700 "\$root"'
    for paths, uid in re.findall(pattern, script):
        for path in paths.split():
            found[path] = uid
    return found


def pod_volumes(path: Path) -> list[dict]:
    (deployment,) = [d for d in docs(path) if d["kind"] == "Deployment"]
    return deployment["spec"]["template"]["spec"]["volumes"]


def test_each_share_has_a_claim_in_the_form_of_the_drop_box():
    found = claims()
    drop_box = found["nfs-gdrive-sync"]
    for name in SHARES:
        claim = found[name]
        assert claim["metadata"]["namespace"] == "storage"
        assert claim["spec"]["accessModes"] == drop_box["spec"]["accessModes"]
        assert claim["spec"]["storageClassName"] == drop_box["spec"]["storageClassName"]


def test_the_server_mounts_each_share_where_it_exports_it():
    spec = pod()
    volumes = {
        v["name"]: v["persistentVolumeClaim"]["claimName"]
        for v in spec["volumes"]
        if "persistentVolumeClaim" in v
    }
    (server,) = spec["containers"]
    (init,) = spec["initContainers"]
    for claim, path in SHARES.items():
        (volume,) = [name for name, c in volumes.items() if c == claim]
        assert {"name": volume, "mountPath": path} in server["volumeMounts"]
        assert {"name": volume, "mountPath": path} in init["volumeMounts"]
        # The root belongs to the squash uid, mode 0700.
        assert owners(init["command"][-1]).get(path) == UIDS[path], path


def test_the_exports_of_today_keep_their_ids():
    found = exports()
    assert setting(found[1], "Path") == ["/export"]
    assert setting(found[2], "Path") == ["/gdrive-sync"]


def test_each_share_is_for_the_nodes_of_this_site_squashed_to_one_uid():
    nodes = nodes_of_this_site()
    assert len(nodes) == 3
    found = exports()
    by_path = {setting(b, "Path")[0]: b for b in found.values()}
    assert set(SHARES.values()) <= set(by_path)
    for path in SHARES.values():
        block = by_path[path]
        assert setting(block, "Pseudo") == [path]
        assert setting(block, "Squash") == ["All_Squash"]
        assert setting(block, "Anonymous_Uid") == [UIDS[path]]
        assert setting(block, "Anonymous_Gid") == [UIDS[path]]
        assert setting(block, "SecType") == ["sys"]
        assert setting(block, "Protocols") == ["4"]
        clients = re.findall(r"CLIENT \{(.*?)\}", block, re.DOTALL)
        assert len(clients) == 1
        assert setting(clients[0], "Access_Type") == ["RW"]
        (value,) = setting(clients[0], "Clients")
        assert {c.strip() for c in value.split(",")} == nodes
        # The export itself grants nothing: only the listed clients.
        outside = re.sub(r"CLIENT \{.*?\}", "", block, flags=re.DOTALL)
        assert setting(outside, "Access_Type") == ["None"]


def test_the_kustomization_still_waits_for_each_object():
    # The claims bind when the server mounts them, so `wait: true` holds.
    (ks,) = docs(KS)
    assert ks["spec"]["wait"] is True


# The options of BusyBox find, the find of the image of export-perms, that
# its script may use. BusyBox find has no -uid or -gid: -user and -group take
# a name or an id, and an unknown option stops find with an error.
BUSYBOX_FIND = {"-user", "-group", "-type", "-name", "-maxdepth", "-mindepth", "-print", "-exec"}


def test_export_perms_uses_only_options_of_busybox_find():
    (init,) = pod()["initContainers"]
    assert "/busybox:" in init["image"]
    script = init["command"][-1]
    calls = re.findall(r"\bfind\b([^|;\n]*)", script)
    assert calls
    for call in calls:
        # The words after -exec are the command that find runs.
        head = call.split(" -exec ")[0]
        options = {word for word in head.split() if word.startswith("-")}
        if " -exec " in call:
            options.add("-exec")
        assert options <= BUSYBOX_FIND, call
    # A failed count must not read as 0 in the log.
    assert "count failed" in script


def test_flux_never_deletes_the_claim_of_a_share():
    """The Kustomization prunes, and local-path deletes the folder of a claim
    that is deleted. So each claim with files of an agent has the annotation,
    also when a revert takes it out of the file."""
    kept = {
        name for name, claim in claims().items()
        if claim["metadata"].get("annotations", {}).get("kustomize.toolkit.fluxcd.io/prune") == "disabled"
    }
    assert kept == set(SHARES) == {
        "nfs-vault-main", "nfs-vault-finance", "nfs-vault-infra", "nfs-agents-infra", "nfs-agents-household-health",
    }
