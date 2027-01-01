"""The target list of the seal and its wiring (docs/apps/seal.md; effort 0012
of tnwks-coe, task 4.4, contract C2).

The recipients of a copy are the public recipients of the first rule of
.sops.yaml that matches its path, as sops picks it. So the seal
never encrypts to a recipient that .sops.yaml does not name, and leaves none
out. This file reads no encrypted file.
"""

import json
import math
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "kubernetes/apps/ai/agents/infra"
CONFIG = INFRA / "agent/config"
LIST = CONFIG / "seal-targets.yaml"
RULES = ROOT / ".sops.yaml"
CLUSTER = "${CLUSTER_NAME}"

# As parseTargets of plugins/seal/lib.js in tnwks-agent-image.
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PATH = re.compile(r"kubernetes(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+\.sops\.yaml")
USERNAME = re.compile(r"[a-z_][a-z0-9_-]{0,62}")
FIELDS = {"name", "domain", "kind", "copies", "recipients", "card"}


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def targets() -> list[dict]:
    listed = yaml.safe_load(LIST.read_text())
    assert list(listed) == ["targets"]
    return listed["targets"]


def named(name: str) -> dict:
    (target,) = [t for t in targets() if t["name"] == name]
    return target


def first_rule(path: str, rules: list[dict]) -> dict:
    """The rule that sops takes: the first one whose path_regex is in the path."""
    return next(r for r in rules if re.search(r.get("path_regex", ""), path))


def recipients(rule: dict) -> dict[str, list[str]]:
    # The plugin takes age and KMS only. A rule with another kind needs a
    # change of the plugin first.
    assert set(rule) <= {"path_regex", "encrypted_regex", "age", "kms"}, sorted(rule)
    return {kind: sorted(r.strip() for r in rule.get(kind, "").split(",") if r.strip()) for kind in ("age", "kms")}


def own_recipients(target: dict) -> bool:
    """Each copy names its recipients, and the target names none."""
    return "recipients" not in target


def of_copies(target: dict) -> list[dict]:
    """The recipients of each copy, in the order of the copies."""
    return [(c if own_recipients(target) else target)["recipients"] for c in target["copies"]]


def faults(target: dict, rules: list[dict]) -> list[str]:
    """What differs between a target and the first rule of each of its paths."""
    out = []
    for copy, given in zip(target["copies"], of_copies(target), strict=True):
        have = {kind: sorted(given.get(kind, [])) for kind in ("age", "kms")}
        rule = first_rule(copy["path"], rules)
        if have != recipients(rule):
            out.append(f"recipients of {copy['path']}")
        # ENCRYPTED_REGEX of plugins/seal/sops.js.
        if rule.get("encrypted_regex") != "^(data|stringData)$":
            out.append(f"encrypted_regex of {copy['path']}")
    return out


def rules() -> list[dict]:
    return yaml.safe_load(RULES.read_text())["creation_rules"]


# ---- the list ----


@pytest.mark.parametrize("target", targets(), ids=lambda t: t["name"])
def test_the_recipients_are_those_of_the_first_rule(target):
    assert faults(target, rules()) == []


def test_a_planted_difference_is_found():
    target = named("dummy-marker")
    age, kms = target["recipients"]["age"], target["recipients"]["kms"]
    for change in ({"age": age[1:], "kms": kms}, {"age": [*age, "age1other"], "kms": kms}, {"age": age},
                   {"age": age, "kms": [kms[0].split("+")[0]]}):
        assert faults({**target, "recipients": change}, rules()), change
    # The recipients of one copy at the other one: both copies differ.
    login = named("postgres-ski-planner")
    one, two = login["copies"]
    swapped = [{**one, "recipients": two["recipients"]}, {**two, "recipients": one["recipients"]}]
    assert len(faults({**login, "copies": swapped}, rules())) == 2
    # An earlier rule that matches the path wins over the one of today.
    before = [{"path_regex": "kubernetes/apps/ai/.*", "age": age[0]}, *rules()]
    assert len(faults(target, before)) == 2


def test_the_list_holds_these_targets_only():
    """A new target changes this test, so that no target comes in by accident."""
    assert [t["name"] for t in targets()] == [
        "dummy-marker", "bridge-key-infra", "govee2mqtt-api-key", "govee2mqtt-mqtt-password",
        "openai-cost-admin-key", "postgres-ski-planner", "model-key-ski-planner"]


def test_the_dummy_target_reaches_no_pod():
    target = named("dummy-marker")
    assert (target["name"], target["domain"], target["card"]) == ("dummy-marker", "test", False)
    # Typed: the value is the entry SEAL_DUMMY_MARKER of the owner.
    assert target["kind"] == "typed"
    (copy,) = target["copies"]
    folder = (ROOT / copy["path"]).parent
    # No kustomization applies the file, so its value reaches no pod.
    assert not (folder / "kustomization.yaml").exists()
    for path in INFRA.rglob("kustomization.yaml"):
        assert folder.name not in path.read_text(), path


@pytest.mark.parametrize("target", targets(), ids=lambda t: t["name"])
def test_the_form_is_the_one_of_the_plugin(target):
    made = {"length", "alphabet"} if target["kind"] == "made" else set()
    own = {"recipients"} if own_recipients(target) else set()
    login = {"username"} & set(target)
    assert set(target) == (FIELDS - own) | made | login
    if login:
        assert made and USERNAME.fullmatch(target["username"])
        assert {c["key"] for c in target["copies"]} == {"password"}
    assert target["kind"] in ("typed", "made") and isinstance(target["card"], bool)
    assert NAME.fullmatch(target["name"]) and NAME.fullmatch(target["domain"])
    for copy in target["copies"]:
        assert set(copy) == {"path", "secret", "namespace", "key"} | own
        assert PATH.fullmatch(copy["path"]) and ".." not in copy["path"]


def readers() -> set[tuple[str, str, Path]]:
    """Each Secret and data key that a plain manifest names, and the manifest."""
    found = set()
    for path in (ROOT / "kubernetes").rglob("*.yaml"):
        if ".sops." in path.name:
            continue
        text = path.read_text()
        found |= {(name, key, path) for name, key in
                  re.findall(r"^ +name: (\S+)\n +key: (\S+)$", text, re.MULTILINE)}
    return found


def test_the_bridge_key_of_infra_lists_each_copy():
    """A copy that is not in the list keeps the old value after a rotation."""
    target = named("bridge-key-infra")
    assert (target["domain"], target["kind"], target["card"]) == ("infra", "made", False)
    # docs/apps/litellm.md: 32 characters or more, and not from sk-ant-.
    assert target["length"] >= 32 and set(target["alphabet"]) == set("0123456789abcdef")
    copies = {c["secret"] for c in target["copies"]}
    # Every reader has its copy, and every copy has a reader that restarts.
    assert {name for name, key, _ in readers() if key == "BRIDGE_KEY_INFRA"} == copies
    for name, key, path in readers():
        if name in copies:
            # A seal writes the whole file, so nothing reads another key of it.
            assert key == "BRIDGE_KEY_INFRA", path
            assert 'reloader.stakater.com/auto: "true"' in path.read_text(), path
    for copy in target["copies"]:
        assert copy["key"] == "BRIDGE_KEY_INFRA"
        path = ROOT / copy["path"]
        assert path.is_file()
        assert f"./{path.name}" in yaml.safe_load((path.parent / "kustomization.yaml").read_text())["resources"]


def test_the_targets_of_govee2mqtt():
    """The files come with the first create, so this test does not need them."""
    key, password = named("govee2mqtt-api-key"), named("govee2mqtt-mqtt-password")
    copies = [*key["copies"], *password["copies"]]
    for target in (key, password):
        # A domain that is not infra: each call waits for a card of the owner.
        assert (target["domain"], target["card"]) == ("home-automation", True)
    assert {c["namespace"] for c in copies} == {"home-automation"}
    assert (key["kind"], [c["key"] for c in key["copies"]]) == ("typed", ["GOVEE_API_KEY"])
    # 128 bits or more, as the plugin asks of a made value.
    assert password["kind"] == "made" and password["length"] * math.log2(len(set(password["alphabet"]))) >= 128
    # The init script of mosquitto writes the value in a line user:password.
    assert password["alphabet"].isalnum()
    assert [c["key"] for c in password["copies"]] == ["GOVEE_MQTT_PASSWORD"] * 2
    assert [c["path"].split("/")[3] for c in password["copies"]] == ["govee2mqtt", "mosquitto"]
    # A seal writes the whole file, so nothing reads another key of it.
    keys = {(c["secret"], c["key"]) for c in copies}
    assert {(name, key) for name, key, _ in readers() if name in {s for s, _ in keys}} <= keys


def test_the_target_of_the_openai_cost_job():
    target = named("openai-cost-admin-key")
    assert (target["domain"], target["kind"], target["card"]) == ("infra", "typed", True)
    (copy,) = target["copies"]
    assert (copy["namespace"], copy["key"]) == ("monitoring", "OPENAI_ADMIN_KEY")
    path = ROOT / copy["path"]
    assert path.is_file()
    assert f"./{path.name}" in yaml.safe_load((path.parent / "kustomization.yaml").read_text())["resources"]
    # A seal writes the whole file, so nothing reads another key of it.
    assert {key for name, key, _ in readers() if name == copy["secret"]} == {copy["key"]}


def test_the_login_of_the_ski_planner():
    """The files come with the first create, so this test does not need them."""
    target = named("postgres-ski-planner")
    # A domain that is not infra: each call waits for a card of the owner.
    assert (target["domain"], target["kind"], target["card"]) == ("ski-planner", "made", True)
    assert target["length"] * math.log2(len(set(target["alphabet"]))) >= 128 and target["alphabet"].isalnum()
    db, app = target["copies"]
    assert [c["namespace"] for c in (db, app)] == ["databases", "ski-planner"]
    # The role and the Secret that components/cnpg-cluster reads.
    folder = ROOT / "kubernetes/apps/ski-planner"
    (cluster,) = [d for d in docs(folder / "ks.yaml") if d["metadata"]["name"] == "ski-planner-db"]
    values = cluster["spec"]["postBuild"]["substitute"]
    assert target["username"] == values["CNPG_USER"]
    assert "CNPG_USER_SECRET" not in values
    assert {c["secret"] for c in (db, app)} == {f"postgres-{values['CNPG_APP']}"}
    # The folders that the Kustomizations of the database and of the app apply.
    assert [(ROOT / c["path"]).parent for c in (db, app)] == [folder / "db", folder / "app"]
    for copy in (db, app):
        path = ROOT / copy["path"]
        listed = yaml.safe_load((path.parent / "kustomization.yaml").read_text()).get("resources", [])
        # A listed file that is not there stops the whole Kustomization.
        assert path.is_file() or f"./{path.name}" not in listed, path


def test_the_model_key_of_the_ski_planner():
    """The files come with the first create, so this test does not need them."""
    target = named("model-key-ski-planner")
    # A domain that is not infra: each call waits for a card.
    assert (target["domain"], target["kind"], target["card"]) == ("ski-planner", "made", True)
    assert (target["length"], target["alphabet"]) == (64, "0123456789abcdef")
    # Not a login: with a username, the data key of each copy must be password.
    assert "username" not in target
    assert [(c["path"], c["secret"], c["namespace"], c["key"]) for c in target["copies"]] == [
        ("kubernetes/apps/ai/litellm/app/secret-key-ski-planner.sops.yaml",
         "litellm-key-ski-planner", "ai", "key"),
        ("kubernetes/apps/ski-planner/app/secret-model-key.sops.yaml",
         "ski-planner-model-key", "ski-planner", "SUMMARY_MODEL_KEY")]
    for copy in target["copies"]:
        path = ROOT / copy["path"]
        listed = yaml.safe_load((path.parent / "kustomization.yaml").read_text())["resources"]
        # A listed file that is not there stops the whole Kustomization.
        assert path.is_file() or f"./{path.name}" not in listed, path


def test_no_two_targets_share_a_name_or_a_path():
    names = [t["name"] for t in targets()]
    paths = [c["path"] for t in targets() for c in t["copies"]]
    assert len(set(names)) == len(names) and len(set(paths)) == len(paths)


# ---- the plugin, its files and its way to the guard ----


@pytest.mark.parametrize("name", ["openclaw.json", "openclaw-port.json"])
def test_the_config_loads_the_plugin_and_gives_the_tool_to_infra(name):
    config = json.loads((CONFIG / name).read_text())
    plugins = config["plugins"]
    assert "seal" in plugins["allow"]
    assert "/opt/openclaw/local-plugins/seal" in plugins["load"]["paths"]
    assert plugins["entries"]["seal"] == {"enabled": True, "config": {
        "targetsFile": "/home/node/config/seal-targets.yaml",
        "guard": {"url": "http://write-guard.agents-infra.svc.cluster.local:8081/seal",
                  "tokenFile": "/var/run/seal-token/SEAL_TOKEN"},
        "kms": {"credentialsFile": "/var/run/seal-session/credentials"}}}
    allowed = (config["tools"]["sandbox"]["tools"]["alsoAllow"], config["agents"]["entries"]["infra"]["tools"]["alsoAllow"])
    for tools in allowed:
        assert "seal" in tools
        # The masked prompt that puts a value into the store for the seal.
        assert "secrets" in tools


def test_only_infra_has_the_secrets_tool():
    """No config of another agent names the tool."""
    others = [p for p in INFRA.parent.glob("*/agent/config/openclaw*.json") if INFRA not in p.parents]
    assert others
    for path in others:
        assert '"secrets"' not in re.sub(r'"secrets"\s*:', "", path.read_text()), path


def test_the_files_of_the_config_are_in_the_gateway_container():
    kustomization = yaml.safe_load((INFRA / "agent/app/kustomization.yaml").read_text())
    (config,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "agent-config"]
    assert "seal-targets.yaml=../config/seal-targets.yaml" in config["files"]
    (agent,) = [d for d in docs(INFRA / "agent/app/deployment.yaml") if d["kind"] == "Deployment"]
    spec = agent["spec"]["template"]["spec"]
    (volume,) = [v for v in spec["volumes"] if v["name"] == "seal-token"]
    # Optional: the agent starts when the Secret is not there.
    assert volume["secret"] == {"secretName": "write-guard-seal-token", "optional": True, "defaultMode": 0o440,
                                "items": [{"key": "SEAL_TOKEN", "path": "SEAL_TOKEN"}]}
    having = {c["name"]: m for c in [*spec["initContainers"], *spec["containers"]]
              for m in c.get("volumeMounts", []) if m["name"] == "seal-token"}
    assert having == {"agent": {"name": "seal-token", "mountPath": "/var/run/seal-token", "readOnly": True}}


def ports(rule: dict) -> list[str]:
    return [p["port"] for t in rule["toPorts"] for p in t["ports"]]


def test_only_the_gateway_pod_reaches_the_seal_port():
    (service,) = [d for d in docs(INFRA / "write-guard/app/deployment.yaml") if d["kind"] == "Service"]
    assert {p["name"]: p["port"] for p in service["spec"]["ports"]} == {"http": 8080, "seal": 8081}
    (guard,) = docs(INFRA / "write-guard/app/networkpolicy.yaml")
    into = [r for r in guard["spec"]["ingress"] if "8081" in ports(r)]
    assert into == [{"fromEndpoints": [{"matchLabels": {
        "io.kubernetes.pod.namespace": "agents-infra", "app.kubernetes.io/name": "agent",
        "io.cilium.k8s.policy.cluster": CLUSTER}}], "toPorts": [{"ports": [{"port": "8081", "protocol": "TCP"}]}]}]
    (agent,) = docs(INFRA / "agent/app/networkpolicy.yaml")
    out = [r for r in agent["spec"]["egress"] for e in r.get("toEndpoints", [])
           if e["matchLabels"].get("app.kubernetes.io/name") == "write-guard"]
    # Not 8080: that port is for the MCP gateway.
    assert [ports(r) for r in out] == [["8081"]]
    # One pod has the label of the agent.
    labelled = [p for p in INFRA.rglob("*.yaml") if ".sops." not in p.name
                and re.search(r"^ {8}app\.kubernetes\.io/name: agent$", p.read_text(), re.MULTILINE)]
    assert labelled == [INFRA / "agent/app/deployment.yaml"]


def test_the_gateway_pod_reaches_the_kms_endpoint_of_the_key():
    (agent,) = docs(INFRA / "agent/app/networkpolicy.yaml")
    names = {n["matchName"] for r in agent["spec"]["egress"] for n in r.get("toFQDNs", [])}
    regions = {k.split(":")[3] for t in targets() for r in of_copies(t) for k in r.get("kms", [])}
    assert {f"kms.{r}.amazonaws.com" for r in regions} <= names
