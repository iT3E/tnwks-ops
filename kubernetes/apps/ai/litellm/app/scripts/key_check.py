"""The key of the metrics scrape calls no model (docs/apps/litellm.md, "Metrics"),
and the key of each agent of the household and infra trust domains calls its
own names only.

The CronJob litellm-key-check (key-check.yaml) runs this once a day. It reads
each model name of the gateway config (each `model_name` of `model_list` and
each name of `router_settings.model_group_alias`), adds one name that is no
model, and calls each one with the key of the scrape and a prompt of one fixed
word. The gateway must refuse each call with 403: a key that may not call that
name. Any other answer fails the Job:

  200       the key can call that name;
  401       the gateway does not know the key (no entry in keys.json, or the
            Secret litellm-metrics-scrape holds another value);
  other     the gateway did not answer as planned.

Then, for each alias of AGENT_KEYS (a comma list), it reads that key from the
key folder of the gateway (AGENT_KEYS_DIR, one file for each alias with the key
value only, as the ensure-keys sidecar reads it; with no AGENT_KEYS_DIR, from
AGENT_KEYS_FILE, a keys.json) and the model list of that key from PINNED of ensure_keys.py
(ENSURE_KEYS_FILE, in the ConfigMap of this script), as the ensure-keys
sidecar does: the entry of an agent may hold only its alias and its key
(effort 0012), and no model name is copied here. It calls each name that is
not in that list, and the one name that is no model, with that key. A name of
model_group_alias that points at an entry of that list is left out too: it is
the same model, so the gateway lets the key call it. Each
call must get 403 too. It never calls a name of the list, so the check costs
no model call. An alias with no entry, with no key or with no names, and an
entry that lists other models than PINNED (the sidecar refuses it, so the
gateway does not hold its key) fail the Job before any call. An alias that
PINNED does not name takes the model list of its entry, as before.

KubeJobFailed fires for a failed Job, and the AI board shows the CronJob on
its Checks tab. One JSON line for each call, with the alias of the key (the scrape
key is metrics-scrape). A key and the body of an answer are never printed.
Standard library only.
"""

import importlib.util
import json
import os
import re
import sys
import urllib.error
import urllib.request

URL = os.environ.get("LITELLM_URL", "http://litellm-app.ai.svc.cluster.local:4000").rstrip("/")
CONFIG_FILE = os.environ.get("CONFIG_FILE", "/config/config.yaml")
KEY_FILE = os.environ.get("KEY_FILE", "/key/token")
AGENT_KEYS_FILE = os.environ.get("AGENT_KEYS_FILE", "/agent-keys/keys.json")
# The folder of the key files, one for each alias. Empty: read AGENT_KEYS_FILE.
AGENT_KEYS_DIR = os.environ.get("AGENT_KEYS_DIR", "")
AGENT_KEYS = [alias for alias in os.environ.get("AGENT_KEYS", "").split(",") if alias]
# The script of the ensure-keys sidecar, in the ConfigMap of this script
# (kustomization.yaml): PINNED there holds the models of each agent key.
ENSURE_KEYS_FILE = os.environ.get(
    "ENSURE_KEYS_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ensure_keys.py"))
# The one word of each call. A call that the gateway lets through costs one
# output token at most (max_tokens).
WORD = "ping"
# A name that is no model: the pinned model list of the key.
NOT_A_MODEL = "no-default-models"
REFUSED = 403


def alias_targets(text: str) -> dict[str, str]:
    """The entry behind each name of `model_group_alias`. The config is the one of
    configmap.yaml, a known form, so a line parse is enough and the image needs
    no YAML library."""
    targets = {}
    lines = text.splitlines()
    for index, line in enumerate(lines):
        start = re.match(r"^(\s*)model_group_alias:\s*$", line)
        if not start:
            continue
        indent = len(start.group(1))
        for item in lines[index + 1:]:
            if not item.strip() or item.strip().startswith("#"):
                continue
            if len(item) - len(item.lstrip()) <= indent:
                break
            alias = re.match(r"^\s*([^\s:#]+):\s*([^\s#]+)", item)
            if alias:
                targets[alias.group(1)] = alias.group(2)
    return targets


def model_names(text: str) -> list[str]:
    """Each model name of the config: the `model_name` entries and the names of
    `model_group_alias`."""
    names = re.findall(r"(?m)^\s*- model_name:\s*(\S+)\s*$", text)
    return sorted({*names, *alias_targets(text)})


def call(name: str, key: str) -> int | str:
    body = json.dumps({"model": name, "messages": [{"role": "user", "content": WORD}],
                       "max_tokens": 1}).encode()
    request = urllib.request.Request(URL + "/v1/chat/completions", data=body, method="POST",
                                     headers={"Authorization": "Bearer " + key,
                                              "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            answer.read()
            return answer.status
    except urllib.error.HTTPError as error:
        error.read()
        return error.code
    except (urllib.error.URLError, OSError) as error:
        return type(error).__name__


def pinned_models() -> dict[str, list[str]]:
    """The models of each agent key: PINNED of ensure_keys.py, for each alias of
    its AGENT_KEYS. The one plain list of those names; the check copies none."""
    spec = importlib.util.spec_from_file_location("ensure_keys_pinned", ENSURE_KEYS_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {alias: list(module.PINNED[alias]["models"]) for alias in module.AGENT_KEYS}


def key_entries() -> dict[str, dict]:
    """The entry of each alias that has one, from the key folder or keys.json."""
    if not AGENT_KEYS_DIR:
        with open(AGENT_KEYS_FILE) as f:
            return {entry["alias"]: entry for entry in json.load(f)}
    entries = {}
    for alias in AGENT_KEYS:
        with open(os.path.join(AGENT_KEYS_DIR, alias)) as f:
            entries[alias] = {"alias": alias, "key": f.read().strip()}
    return entries


def agent_keys() -> dict[str, tuple[str, list[str]]] | str:
    """The key and the model list of each alias of AGENT_KEYS, or why not. An
    alias of PINNED takes its models from there, as the sidecar does: its entry
    may leave them out, and an entry that lists other models fails."""
    if not AGENT_KEYS:
        return {}
    try:
        entries = key_entries()
    except (OSError, ValueError, KeyError, TypeError):
        return "the key list can not be read"
    try:
        pinned = pinned_models()
    except (OSError, ImportError, SyntaxError, AttributeError, KeyError, TypeError):
        return "the models of PINNED in ensure_keys.py can not be read"
    out = {}
    for alias in AGENT_KEYS:
        entry = entries.get(alias)
        models = entry.get("models") if entry and "models" in entry else pinned.get(alias)
        if not entry or not entry.get("key") or not models:
            return f"{alias}: no entry with a key and its names"
        if alias in pinned and models != pinned[alias]:
            return f"{alias}: the entry lists other models than PINNED in ensure_keys.py"
        out[alias] = (entry["key"], list(models))
    return out


def main() -> int:
    with open(KEY_FILE) as f:
        key = f.read().strip()
    with open(CONFIG_FILE) as f:
        text = f.read()
    names, targets = model_names(text), alias_targets(text)
    agents = agent_keys()
    failures = 0
    detail = ("no key" if not key else "no model names in the config" if len(names) < 2
              else agents if isinstance(agents, str) else "")
    if detail:
        print(json.dumps({"check": "model-gateway-key", "result": "failed", "detail": detail}), flush=True)
        return 1
    calls = [("metrics-scrape", key, name) for name in [*names, NOT_A_MODEL]]
    for alias, (agent_key, own) in agents.items():
        calls += [(alias, agent_key, name) for name in [*names, NOT_A_MODEL]
                  if name not in own and targets.get(name) not in own]
    for alias, value, name in calls:
        got = call(name, value)
        ok = got == REFUSED
        failures += not ok
        print(json.dumps({"check": "model-gateway-key", "key": alias, "name": name, "expected": REFUSED,
                          "got": got, "result": "refused" if ok else "failed"}), flush=True)
    print(json.dumps({"check": "model-gateway-key", "names": len(names) + 1, "keys": 1 + len(agents),
                      "calls": len(calls), "failed": failures, "result": "ok" if not failures else "failed"}),
          flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
