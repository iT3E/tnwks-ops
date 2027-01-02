"""Make LiteLLM's virtual keys match git: the declarative way to give an app
its own key. Runs as a sidecar in the LiteLLM pod (Reloader restarts the pod
when the keys Secret changes, so this runs again).

KEYS_DIR is a folder with one file for each alias: the name of the file is the
alias, and its content is the key value and nothing else. Each file comes from
a Secret of its own (helmrelease.yaml, the volume keys). DECLARED below holds
each other field of each alias, in plain text, so a change of a model list or
of a limit needs no SOPS edit (effort 0012). A file of an alias that DECLARED
does not name is refused, and so is an alias with no file or an empty one; the
other keys go on.

With no KEYS_DIR, the script reads the older form, KEYS_FILE, a JSON list from
one SOPS Secret:
  [{"alias": "transcriber", "key": "sk-...", "models": ["claude-sonnet"]}]

An entry may also set a spend limit: "max_budget" (US dollars) and
"budget_duration" (how often the spend resets, such as "30d"). LiteLLM then
refuses the key's calls once its spend reaches the limit. An entry may also
set "allowed_routes", the only routes that its key may call.

The fields of a key in PINNED are fixed here, in plain text, and not only in
the encrypted list: an entry with that alias and any other value is refused,
and its key is neither made nor changed. So git shows what the key of the
metrics scrape and the key of each agent of the household and infra trust
domains can do without a decrypt (tests/test_model_gateway_metrics.py).

In keys.json, an entry of an alias of AGENT_KEYS may leave out "models": it then
takes the models of PINNED. An entry of those aliases that lists models must
still list the models of PINNED. The other entries keep their form: the scrape
key must list its fields, and an entry of another alias with no models gets
each model, as before.
The daily key check (key_check.py) loads this file and takes the models of
each agent key from PINNED in the same way.

For each entry the key is created (POST /key/generate with that exact key
value) or, if it exists, updated (models, alias, and the limit when the entry
sets one). Keys LiteLLM has that are not in the file are left alone, but for
the aliases of AGENT_KEYS: before the key of the file is made or updated,
each other key with that alias is deleted (prune()), so a new value in the
file retires the old one. LiteLLM takes one key for each alias, so the old
key goes first, and the agent of that alias has no key until the new one is
made, a moment later in the same pass. An entry of those aliases with no
key value is refused and deletes nothing. Key values are never logged.
"""

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get("LITELLM_URL", "http://127.0.0.1:4000").rstrip("/")
# Read with a default: the daily key check (key_check.py) loads this file for
# PINNED and has no master key. The sidecar still stops at its start with none.
MASTER = os.environ.get("LITELLM_MASTER_KEY", "")
KEYS_FILE = os.environ.get("KEYS_FILE", "/keys/keys.json")
# The folder of the key files. Empty: read KEYS_FILE.
KEYS_DIR = os.environ.get("KEYS_DIR", "")
RECHECK_SECONDS = int(os.environ.get("RECHECK_SECONDS", "21600"))
# Optional fields of an entry that go to LiteLLM as they are.
OPTIONAL_FIELDS = ("max_budget", "budget_duration", "allowed_routes")
# The key of the scrape of /metrics (docs/apps/litellm.md, "Metrics"). Its
# model list is a name that is no model: an empty list would give it each
# model. LiteLLM lets a key that is not an admin key read /metrics only when
# the key lists that route.
# The key of each agent of the household and infra trust domains (effort
# 0007) lists its own two names: its model name and its embeddings name. The
# finance agent of the household calls the names of finance with a key of its
# own. The daily key check (key_check.py) calls each other name with each of
# these keys, and each call must be refused. The infra key lists more names:
# agents-infra-bedrock, Claude Opus on Bedrock for a session that a person
# moves there, and the recall models of its active memory: Haiku and Sonnet on
# the model bridge (in use) and the same two on Bedrock (the backup). The two
# household keys list the recall models of the household: the bridge of the
# coordinator (main) and agents-household-*-bedrock (configmap.yaml).
AGENT_KEYS = {
    "agents-coordinator": [
        "agents-coordinator", "agents-coordinator-embeddings",
        "claude-haiku-bridge-main", "claude-sonnet-bridge-main",
        "agents-household-haiku-bedrock", "agents-household-sonnet-bedrock",
        # Realtime Talk of the household Gateway (effort 0019).
        "gpt-realtime-2.1",
    ],
    "agents-household-finance": [
        "agents-finance", "agents-finance-embeddings",
        "claude-haiku-bridge-main", "claude-sonnet-bridge-main",
        "agents-household-haiku-bedrock", "agents-household-sonnet-bedrock",
    ],
    "agents-health": ["agents-health", "agents-health-embeddings"],
    "agents-infra": [
        "agents-infra", "agents-infra-embeddings", "agents-infra-bedrock",
        "claude-haiku-bridge-infra", "claude-sonnet-bridge-infra",
        "agents-infra-haiku-bedrock", "agents-infra-sonnet-bedrock",
        # Speech of split-mode Talk, the voice spike of effort 0019.
        "voice-stt", "voice-tts", "voice-tts-elevenlabs", "gpt-realtime-2.1",
    ],
}
PINNED = {"metrics-scrape": {"models": ["no-default-models"], "allowed_routes": ["/metrics"]},
          **{alias: {"models": models} for alias, models in AGENT_KEYS.items()}}
# Each alias of the key folder with each of its fields but the key value. The
# aliases that PINNED does not name have their fields here. Never leave
# "models" out: a key with no model list can call each model.
DECLARED = {
    **PINNED,
    "agents-main": {"models": [
        "agents-main", "agents-main-embeddings",
        "claude-haiku-bridge-main", "claude-sonnet-bridge-main",
        "agents-main-haiku-bedrock", "agents-main-sonnet-bedrock",
    ]},
    "agents-finance": {"models": [
        "agents-finance", "agents-finance-embeddings",
        "claude-haiku-bridge-finance", "claude-sonnet-bridge-finance",
        "agents-finance-haiku-bedrock", "agents-finance-sonnet-bedrock",
    ]},
    "agents-workflows": {"models": ["agents-workflows"]},
    "agents-pilot": {"models": ["agents-pilot", "agents-pilot-embeddings"]},
    "agents-lab": {"models": ["agents-lab", "gpt-realtime-2.1"], "max_budget": 10, "budget_duration": "30d"},
    # The local models, and one hosted name: Claude Sonnet on the model bridge.
    # That name is here only while the app has one user. Take it off this list
    # before a second person uses the app. No other hosted name, and no Bedrock one.
    "ski-planner": {"models": ["claude-sonnet-bridge-infra", "gemma3:12b", "llama3.1:8b", "qwen3:8b"]},
    "transcriber": {"models": ["claude-sonnet"]},
}
# The value of these aliases is made by the seal and has no "sk-", and LiteLLM takes
# only a key that starts with it. So the text here goes in front, and the app puts the
# same text in front of its copy (a test compares them). For no other alias: LiteLLM
# must still refuse a wrong value of it.
PREFIXES = {"ski-planner": "sk-ski-planner-"}


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        URL + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {MASTER}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def wait_ready() -> None:
    for _ in range(300):
        try:
            with urllib.request.urlopen(URL + "/health/readiness", timeout=5) as r:
                if r.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(2)
    sys.exit("litellm never became ready")


def ensure(entry: dict) -> str:
    # An agent key with no model list takes the models of PINNED, as a copy,
    # so that neither the entry nor PINNED changes. An agent entry that lists
    # models is still checked against PINNED below.
    if entry.get("alias") in AGENT_KEYS and "models" not in entry:
        entry = {**entry, "models": list(PINNED[entry["alias"]]["models"])}
    key, alias, models = entry["key"], entry["alias"], entry.get("models", [])
    pinned = PINNED.get(alias, {})
    wrong = sorted(field for field, value in pinned.items() if entry.get(field) != value)
    # An agent key with no value: LiteLLM would make a random key with that
    # alias, and prune() would then delete nothing.
    if alias in AGENT_KEYS and (not isinstance(key, str) or not key.strip()):
        raise RuntimeError(f"{alias}: refused, no key value in the file")
    if wrong:
        raise RuntimeError(f"{alias}: refused, {', '.join(wrong)} must be as PINNED in ensure_keys.py")
    spec = {"key": key, "key_alias": alias, "models": models, "metadata": {"managed_by": "tnwks-ops"}}
    for field in OPTIONAL_FIELDS:
        if field in entry:
            spec[field] = entry[field]
    status, _ = call("GET", "/key/info?" + urllib.parse.urlencode({"key": key}))
    if status == 200:
        status, body = call("POST", "/key/update", spec)
        verb = "updated"
    else:
        status, body = call("POST", "/key/generate", spec)
        verb = "created"
    if status != 200:
        detail = str(body.get("error") or body.get("detail") or body)[:200]
        if alias in PREFIXES:  # an answer of LiteLLM can quote a part of the key
            detail = "its answer is not shown"
        raise RuntimeError(f"{alias}: {verb[:-1]} failed ({status}): {detail}")
    budget = ""
    if "max_budget" in entry:
        budget = f", budget: {entry['max_budget']} USD per {entry.get('budget_duration', 'key lifetime')}"
    routes = ""
    if "allowed_routes" in entry:
        routes = f", routes: {', '.join(entry['allowed_routes'])}"
    return f"{alias}: {verb} (models: {', '.join(models) or 'all'}{budget}{routes})"


def prune(entry: dict) -> str:
    """For an alias of AGENT_KEYS: delete each key of LiteLLM with that alias
    that is not the key of the entry. LiteLLM keeps the SHA-256 of a key as
    its token. Nothing is deleted while the entry has no key value or while
    the list fails; either error stops the entry before ensure(). Logs the
    alias and a count only."""
    alias, key = entry.get("alias"), entry.get("key")
    if alias not in AGENT_KEYS:
        return ""
    if not isinstance(key, str) or not key.strip():
        raise RuntimeError(f"{alias}: no key value in the file, nothing deleted")
    own = hashlib.sha256(key.encode()).hexdigest()
    query = urllib.parse.urlencode({"key_alias": alias, "return_full_object": "true", "size": 100})
    status, body = call("GET", "/key/list?" + query)
    if status != 200 or not isinstance(body.get("keys"), list):
        raise RuntimeError(f"{alias}: key list failed ({status}), nothing deleted")
    tokens = [k.get("token") for k in body["keys"] if isinstance(k, dict) and k.get("key_alias") == alias]
    other = sorted(t for t in tokens if t and t != own)
    if not other:
        return f"{alias}: no other key"
    status, body = call("POST", "/key/delete", {"keys": other})
    if status != 200:
        raise RuntimeError(f"{alias}: delete of {len(other)} other key(s) failed ({status})")
    return f"{alias}: deleted {len(other)} other key(s)"


def folder_entries(folder: str) -> tuple[list[dict], list[str]]:
    """The entries of a key folder, and an error for each alias that has none.
    Kubernetes adds names that start with ".." to a mounted volume, so a name
    with a leading dot is no key file. No error holds a key value."""
    names = {name for name in os.listdir(folder) if not name.startswith(".")}
    errors = [f"{name}: refused, DECLARED in ensure_keys.py does not name it" for name in sorted(names - set(DECLARED))]
    entries = []
    for alias, fields in DECLARED.items():
        try:
            with open(os.path.join(folder, alias)) as f:
                key = f.read().strip()
        except (OSError, ValueError) as e:
            errors.append(f"{alias}: the key file can not be read ({type(e).__name__})")
            continue
        if key:
            entries.append({"alias": alias, "key": PREFIXES.get(alias, "") + key, **fields})
        else:
            errors.append(f"{alias}: refused, the key file is empty")
    return entries, errors


def run_once() -> bool:
    errors: list[str] = []
    if KEYS_DIR:
        entries, errors = folder_entries(KEYS_DIR)
    else:
        with open(KEYS_FILE) as f:
            entries = json.load(f)
    for error in errors:
        print(f"ERROR {error}", flush=True)
    ok = not errors
    for entry in entries:
        try:
            # The other keys of an agent alias go first: LiteLLM refuses a
            # second key with the same alias.
            line = prune(entry)
            if line:
                print(line, flush=True)
            print(ensure(entry), flush=True)
        except Exception as e:  # keep going: one bad entry shouldn't block the rest
            ok = False
            print(f"ERROR {e}", flush=True)
    return ok


if __name__ == "__main__":
    if not MASTER:
        sys.exit("LITELLM_MASTER_KEY is not set")
    while True:
        wait_ready()
        ok = run_once()
        # Retry soon after a failure; otherwise re-check now and then (a
        # restored database, say).
        time.sleep(60 if not ok else RECHECK_SECONDS)
