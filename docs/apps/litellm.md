# LiteLLM

An OpenAI-compatible proxy in `ai` (WSL),
`litellm-app.ai.svc.cluster.local:4000`, in front of local models (Ollama on
the WSL host), Claude Sonnet on AWS Bedrock, and Claude Opus for the agent
platform (through the model bridge on the Claude plan, or on Bedrock).
Manifests: `kubernetes/apps/ai/litellm/`. Its state (keys, spend) is the cnpg
`litellm` database.

| Model | Backend |
| --- | --- |
| `gemma3:12b`, `llama3.1:8b`, `qwen3:8b` | Ollama on the WSL host's GPU (`OLLAMA_BASE_URL`) |
| `claude-sonnet` | Bedrock, `us.anthropic.claude-sonnet-5-5` (Converse API, us-east-1) |
| `claude-opus-bridge-main`, `claude-opus-bridge-finance`, `claude-opus-bridge-health`, `claude-opus-bridge-infra` | The model bridge (`claude-opus-5-6` on the Claude plan), each with the bridge key of its trust domain |
| `claude-opus-bridge-workflows` | The model bridge (`claude-opus-5-5` on the Claude plan), with the bridge key of workflows |
| `claude-opus-bedrock` | Bedrock, `us.anthropic.claude-opus-5-5` (Invoke API, us-east-1) |
| `agents-infra-bedrock` | The same Bedrock model, on a name that only the infra key lists: the second model of the infra agent ([The second model of the infra agent](#the-second-model-of-the-infra-agent)) |
| `claude-haiku-bridge-infra`, `claude-sonnet-bridge-infra` | The model bridge (`claude-haiku-5-5`, `claude-sonnet-5-5` on the Claude plan) with the bridge key of infra: the recall models of the infra agent's active memory, in use ([The recall models of the infra agent](#the-recall-models-of-the-infra-agent)) |
| `agents-infra-haiku-bedrock`, `agents-infra-sonnet-bedrock` | Bedrock, `us.anthropic.claude-haiku-5-5` and `us.anthropic.claude-sonnet-5-5` (Invoke API, us-east-1): the backup of those two |
| `claude-haiku-bridge-main`, `claude-sonnet-bridge-main`, `claude-haiku-bridge-finance`, `claude-sonnet-bridge-finance` | The same models on the model bridge with the bridge key of main or finance: the recall models of the main and the finance agent |
| `agents-main-haiku-bedrock`, `agents-main-sonnet-bedrock`, `agents-finance-haiku-bedrock`, `agents-finance-sonnet-bedrock` | The same two Bedrock models: the backup of those |
| `agents-lab-haiku-bedrock` | Bedrock, `us.anthropic.claude-haiku-5-5` (Invoke API, us-east-1): the backup entry of the name `agents-lab` of the lab ([The lab](#the-lab)) |
| `agents-household-haiku-bedrock`, `agents-household-sonnet-bedrock` | The same two Bedrock models: the backup of the household's recall, which runs on `claude-haiku-bridge-main` (the bridge of the coordinator; the household is one trust domain) |
| `agents-finance-embeddings` | Ollama on the WSL host (`embeddinggemma-300m-q8`, `/api/embed`): the embeddings of the finance agent's memory search |
| `agents-main-embeddings` | The same model, for the main agent's memory search |
| `agents-coordinator-embeddings`, `agents-health-embeddings`, `agents-infra-embeddings` | The same model, for the memory search of the coordinator and the health agent of the household, and of the infra agent |
| `agents-main`, `agents-finance`, `agents-workflows`, `agents-coordinator`, `agents-health`, `agents-infra` | Names, not entries: each points at one `claude-opus-*` entry ([The agent platform](#the-agent-platform)) |

## Prompt caching

Claude only caches the parts of a prompt marked with `cache_control`, and
most clients mark nothing. So `litellm_settings.enable_anthropic_prompt_caching`
is on: for every Claude model (Anthropic, Bedrock, Vertex AI, Azure AI),
LiteLLM marks the system prompt and the last turn. A repeated prefix within
5 minutes is read back at a tenth of the input price, and a growing
conversation only writes its new turns. Other providers are untouched
(OpenAI and Gemini cache on their own; Ollama has nothing to cache).

- A client that sends its own `cache_control` keeps its own marks; the
  defaults stand down.
- A cache write costs 1.25x the input price, so a one-off call that nothing
  reuses within 5 minutes pays 25% more on its prompt.
- There is no off switch per request or per key while the global flag is on
  (a key's `enable_prompt_caching` can only turn it on). Opting a model out
  means turning the flag off and opting the others in per key.
- The cache is per AWS account, shared by every key on these credentials.

Check it in the spend logs (`/spend/logs?summarize=false`):
`metadata.usage_object` has `cache_creation_input_tokens` (writes) and
`cache_read_input_tokens` (reads) per request.

## The agent platform

Every model call of an agent of the agent platform
(`docs/apps/agent-platform.md`) comes here, to the name of its trust domain.
The provider behind each name is Claude Opus on the owner's Claude plan,
through the model bridge, or Claude Opus on Bedrock. Only a person moves a
name from one to the other, by one line in git.

### The entries

| Entry | Provider | Credential |
| --- | --- | --- |
| `claude-opus-bridge-main` | The model bridge, `anthropic/claude-opus-5-6` with `api_base` the bridge Service | `BRIDGE_KEY_MAIN` |
| `claude-opus-bridge-finance` | The same | `BRIDGE_KEY_FINANCE` |
| `claude-opus-bridge-workflows` | The model bridge, `anthropic/claude-opus-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_WORKFLOWS` |
| `claude-opus-bridge-health` | The model bridge, `anthropic/claude-opus-5-6` with `api_base` the bridge Service | `BRIDGE_KEY_HEALTH` |
| `claude-opus-bridge-infra` | The model bridge, `anthropic/claude-opus-5-6` with `api_base` the bridge Service | `BRIDGE_KEY_INFRA` |
| `claude-opus-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-opus-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-infra-bedrock` | The same | The same |
| `claude-haiku-bridge-infra` | The model bridge, `anthropic/claude-haiku-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_INFRA` |
| `claude-sonnet-bridge-infra` | The model bridge, `anthropic/claude-sonnet-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_INFRA` |
| `agents-infra-haiku-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-haiku-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-infra-sonnet-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-sonnet-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `claude-haiku-bridge-main` | The model bridge, `anthropic/claude-haiku-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_MAIN` |
| `claude-sonnet-bridge-main` | The model bridge, `anthropic/claude-sonnet-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_MAIN` |
| `agents-main-haiku-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-haiku-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-main-sonnet-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-sonnet-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `claude-haiku-bridge-finance` | The model bridge, `anthropic/claude-haiku-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_FINANCE` |
| `claude-sonnet-bridge-finance` | The model bridge, `anthropic/claude-sonnet-5-5` with `api_base` the bridge Service | `BRIDGE_KEY_FINANCE` |
| `agents-finance-haiku-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-haiku-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-finance-sonnet-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-sonnet-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-household-haiku-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-haiku-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-lab-haiku-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-haiku-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-household-sonnet-bedrock` | Bedrock, `bedrock/invoke/us.anthropic.claude-sonnet-5-5` (cross-region inference profile, us-east-1) | The Bedrock credentials of the pod |
| `agents-finance-embeddings` | Ollama on the WSL host, `ollama/embeddinggemma-300m-q8` with `api_base` `OLLAMA_BASE_URL` | None |
| `agents-main-embeddings` | The same | None |
| `agents-coordinator-embeddings`, `agents-health-embeddings`, `agents-infra-embeddings` | The same | None |

- **The bridge entries.** The model bridge
  (`http://model-bridge.ai.svc.cluster.local:8080`, `POST /v1/messages`)
  holds the sign-in of the plan; this pod never does. LiteLLM sends the
  `api_key` of an `anthropic/` entry with an `api_base` in the `x-api-key`
  header, and the bridge knows the trust domain of a call by that key. Each
  bridge key is in `litellm-bridge-key-<domain>` (an env var of the `app`
  container) and, with the same value, in `model-bridge-key-<domain>` (data
  key `BRIDGE_KEY_<DOMAIN>` in both). The keys are 32 characters
  or more and don't start with `sk-ant-` (the bridge README has why).
  `forward_llm_provider_auth_headers` stays off, so the key of the caller
  never goes on to the bridge.
- **The Bedrock entry** uses the Invoke API, not Converse: on `/v1/messages`
  LiteLLM sends a `bedrock/invoke/` Claude model to Bedrock in the Messages
  format as it came (tools, thinking, cache marks), while a
  `bedrock/converse/` model goes through its chat-completion translation.
  The agents call `/v1/messages`.
- **The embedding entries** serve `/v1/embeddings` for the memory search of
  the pilot agent ([agent-platform.md](agent-platform.md#the-pilot-agent))
  and of the finance agent, one entry each, on the key of its trust domain.
  It is on the Ollama of the host, so no vendor gets the text of the
  memory. Each is an entry, not a name in `model_group_alias`, and doesn't
  move with a name. They set no `num_retries`, as the other entries that
  aren't the bridge: the router default (2 retries) applies.
- Agent keys can't call an entry by its own name; only the master key can.
  The exceptions are the embedding entries, each listed by the key of its
  own trust domain only: `agents-finance-embeddings` by `agents-finance`,
  and `agents-main-embeddings` by `agents-main` once the owner adds it (below).
  The finance agent of the household lists `agents-finance-embeddings` with
  its own key, and each other agent of the household and infra lists its
  own embeddings entry. The infra key also lists `agents-infra-bedrock`
  ([below](#the-second-model-of-the-infra-agent)) and the four names of its
  recall models ([below](#the-recall-models-of-the-infra-agent)).

### The names

`router_settings.model_group_alias` in `app/configmap.yaml` gives each trust
domain one name, on one line, pointing at one entry:

```yaml
model_group_alias:
  agents-main: claude-opus-bridge-main
  agents-finance: claude-opus-bridge-finance
  agents-workflows: claude-opus-bridge-workflows
  agents-coordinator: claude-opus-bridge-main
  agents-health: claude-opus-bridge-health
  agents-infra: claude-opus-bridge-infra
  agents-lab: claude-haiku-bridge-infra
```

- The household and infra trust domains (effort 0007, Design Doc 4.1.1):
  the coordinator of the household uses the bridge key `main`, the finance
  agent of the household calls `agents-finance` (bridge key `finance`) with
  a key of its own, and the health agent and the infra agent have a bridge
  key each.
- The router resolves an alias on `/v1/messages` like on every other model
  route, and the key check takes a key that lists the alias name.

### Moving a name, and back

1. In a pull request, change the one line of the name:
   `agents-main: claude-opus-bedrock` (or back to
   `claude-opus-bridge-main`). The finance agent follows the main agent, so
   the same pull request changes `agents-finance` too.
2. Merge it. Flux applies the ConfigMap, and Reloader restarts LiteLLM:
   calls to every model fail for the time of one start.
3. The way back is a revert of that merge.

Nothing else changes: no agent pod, no key, no secret. A conversation that
comes back to the bridge after a move starts there again, with its history
as one text (the bridge README).

### Nothing moves without a person

- This config has no `fallbacks`, `context_window_fallbacks`,
  `content_policy_fallbacks` or `default_fallbacks`, and no `order` on an
  entry. Keep it that way.
- Each agent key lists its one name. A call to any other name or entry gets
  403. The infra key is the exception: it also lists `agents-infra-bedrock`
  ([below](#the-second-model-of-the-infra-agent)) and the four names of its recall
  models ([below](#the-recall-models-of-the-infra-agent)).

- A caller can name fallbacks in a request (`fallbacks` in the body, or in
  `router_settings_override`). LiteLLM checks each one against the key's
  model list before the call, so a fallback to another entry gets 403.
- The config of each agent names one model and has no fallback list.
- The `router_settings` that the admin UI can save in the database merge
  over this file. Don't save any there; the master key is the owner's.

### The second model of the infra agent

The infra agent has two models. `agents-infra` (Claude Opus 5.6 on the bridge, on the plan)
is the default: each session starts on it. `agents-infra-bedrock` is Claude
Opus on Bedrock, for one session at a time, without a pull request:

- **Switch.** In the Control UI of the infra agent, pick
  "Claude Opus 5.5 on Bedrock" in the model picker of the chat, or send
  `/model litellm/agents-infra-bedrock` (Telegram too). The choice holds for
  that session only.
- **Back.** Pick `agents-infra` again, or `/model default`. A new session
  starts on `agents-infra`.
- **What allows it.** The entry `agents-infra-bedrock` in `model_list`
  (`app/configmap.yaml`), the model list of the key `agents-infra`
  (pinned in `ensure_keys.py`), and the two names in
  `modelPolicy.allow` of the agent's `openclaw.json`. The picker and
  `/model` offer only the names of that list.
- **The agent can switch too.** Its `session_status` tool sets the same
  override for its session (a decision of the owner, 2026-12-02). Bedrock
  bills each token, and there is no spend limit on the key.
- **Not a trust domain.** It is an entry, not a name of `model_group_alias`:
  it doesn't move with a name, and its calls count under the key
  `agents-infra` (metrics, `ModelGatewayCallsFailing`), with
  `requested_model` `agents-infra-bedrock`. It keeps the router default of
  2 retries, like `claude-opus-bedrock`.
- **The whole trust domain** still moves by its one line
  ([Moving a name, and back](#moving-a-name-and-back)).

### The recall models of the infra agent

The active memory of the infra agent recalls on each eligible turn
(`mode: always`, the direct chats of the infra agent only) on a model of
its own. The model bridge comes first (the Claude plan of the owner); Bedrock
is the backup.

| Name | Backend | Use |
| --- | --- | --- |
| `claude-haiku-bridge-infra` | The model bridge, `claude-haiku-5-5`, the bridge key of infra | The recall model |
| `claude-sonnet-bridge-infra` | The model bridge, `claude-sonnet-5-5`, the bridge key of infra | To switch to |
| `agents-infra-haiku-bedrock` | Bedrock, `us.anthropic.claude-haiku-5-5` | Backup, per token |
| `agents-infra-sonnet-bedrock` | Bedrock, `us.anthropic.claude-sonnet-5-5` | Backup, per token |

- **What sets it.** `plugins.entries.active-memory.config` in
  `agents/infra/agent/config/openclaw.json`: `"mode": "always"` and
  `"model": "litellm/claude-haiku-bridge-infra"`.
- **Switch.** One line, `config.model`, to one of the other three names. Bedrock
  is a manual backup, not a failover: the gateway has no fallbacks (above),
  and `modelFallback` of the plugin is only the last name of its chain.
- **Names.** A bridge entry is named `claude-<model>-bridge-<domain>` (the
  plan usage metrics read the trust domain from it); the agent calls these
  two by name, the one exception to "agents never call an entry by name".
  The Bedrock ones end in `-bedrock`, like `agents-infra-bedrock`.
- **What allows them.** The entries in `model_list`, the `agents-infra` key
  (`AGENT_KEYS` of `ensure_keys.py`), the `litellm` provider of
  the agent, and both `modelPolicy.allow` lists of the agent. The allow lists
  also put all four in the model picker of the Control UI. One more key lists
  one of them: `ski-planner` lists `claude-sonnet-bridge-infra`, only while that
  app has one user. Its calls go through the bridge key of infra, so the plan
  usage metrics count them for infra.
- **The bridge.** Each recall has its own system prompt and history, so it is a
  conversation of its own on the bridge. At `BRIDGE_MAX_CONVERSATIONS` (24) a new
  one ends the one idle longest; an ended conversation is rebuilt from its
  history at its next call. Recall uses the windows of the plan
  (`five_hour`, `seven_day`, `seven_day_sonnet`). The plan usage metrics count
  the Haiku and Sonnet calls under their models.
- **Time.** `timeoutMs` 25000: an eligible reply waits for the recall, up to 25 s.

- **Main and finance.** The same form, on the bridge key of their trust
  domain: `claude-haiku-bridge-main` and `claude-haiku-bridge-finance` are their
  recall models, with `claude-sonnet-bridge-<domain>` and
  `agents-<domain>-{haiku,sonnet}-bedrock` to switch to. Only the key of the
  trust domain lists them (`agents-main`, `agents-finance`).
- **The household.** `mode: always`, but no model of its own: the coordinator
  and the finance agent share one active-memory config, and the plugin takes one
  `config.model` for every agent of it. One model would send the recall of
  one trust domain through the bridge key of the other. So each agent recalls
  on the model of its session, on its own key and bridge domain.

### One attempt to the bridge

Each bridge entry has `num_retries: 0` (a decision of the owner,
2026-11-14), so the gateway sends a request to the bridge one time and gives
the caller the answer of the bridge, an error too. Every other entry keeps
the router default of 2 retries (3 attempts).

- **Why.** At the usage limit of the plan the bridge answers 429. With the
  default, each request reached the bridge 3 times, and each attempt starts
  an engine and sends one more refused request to the plan. The caller tries
  again by itself (the Anthropic SDK 2 times, an agent framework more), so
  the retries of the gateway multiplied the attempts.
- **Every error.** The value counts for a 429, a 5xx, a timeout, and an
  error event of a stream before its content. No `retry_policy` or
  `model_group_retry_policy` is set, so no error class has a count of its
  own.
- **It follows the entry, not the name.** A name moved to
  `claude-opus-bedrock` gets the retries of that entry (the default). The
  router reads `model_group_retry_policy` by the name in the request (the
  alias or the entry), so that knob would follow a name, and it is not used.
- **A request can change it.** `num_retries` in the body of a request comes
  before the value of the entry (LiteLLM `router_python_core.py`,
  `async_function_with_retries`). The agents don't send it. A request with
  `"num_retries": 2` gets 3 attempts again.
- **What changes for a caller.** A 503 of the bridge during its drain now
  reaches the caller at once. The Anthropic SDK of the caller tries it again
  (2 times), and the new bridge pod answers.

### Test a name

With the master key in a variable and never on the screen:

```sh
kubectl -n ai port-forward svc/litellm-app 4000:4000 &
KEY=$(kubectl -n ai get secret litellm-master-key -o jsonpath='{.data.LITELLM_MASTER_KEY}' | base64 -d)
curl -s localhost:4000/v1/messages \
  -H "x-api-key: $KEY" -H 'anthropic-version: 2023-06-01' -H 'Content-Type: application/json' \
  -d '{"model":"agents-infra","max_tokens":32,"messages":[{"role":"user","content":"Say ok"}]}'
```

The same call with an agent key works for its own name only; with
`"fallbacks":["claude-sonnet"]` added, it gets 403.

### The lab

The lab (`agents-lab` at site 2, [agent-platform.md](agent-platform.md#the-lab))
calls the name `agents-lab`, which points at the entry
`claude-haiku-bridge-infra`: Claude Haiku on the plan, a small model that
calls tools, and never an opus entry. Its calls count on the plan as infra.
Bedrock is the last resort: `agents-lab-haiku-bedrock` is the backup only. The name is a line of
`model_group_alias` like the others, so a move is a pull request too.

Its key `agents-lab` lists that name and `gpt-realtime-2.1` (realtime Talk)
and has a spend limit, so a POC that loops stops at the limit and nothing
else of the lab costs money. Its
fields are in `DECLARED` of `ensure_keys.py`, and its value is in the Secret
`litellm-key-agents-lab` and in the Secret of the lab, key
`LITELLM_API_KEY`.

The lab reaches the gateway from site 2 as the transcriber does, on
`LITELLM_URL` of the cluster-settings of site 2: the LAN bridge of the site 1
host to the peer Service of `app/helmrelease.yaml`.

## Bedrock credentials

Bedrock is in its own AWS account, outside Terraform by design. LiteLLM
uses the account's existing IAM Roles Anywhere setup (the same certificate,
trust anchor, profile and role as the workstation's Bedrock profile); nothing
was created in AWS for it.

- `app/secret-roles-anywhere.sops.yaml`: the client certificate and key, and
  the trust anchor, profile and role ARNs.
- The `aws-credentials` sidecar runs `aws_signing_helper serve`: it exchanges
  the certificate for short-lived STS credentials, refreshes them, and serves
  them as an EC2 metadata endpoint on `127.0.0.1:9911`, inside the pod only.
  LiteLLM's boto3 finds it through `AWS_EC2_METADATA_SERVICE_ENDPOINT`.
- The helper binary is fetched at its pinned release and checked against its
  SHA-256 by the `fetch-signing-helper` init container, as
  `aws-backup-credentials` does.
- **It expires 2027-03-28.** An alert in `app/prometheusrule.yaml` fires
  from 2027-02-26. Renewing: replace the PEM files in the Secret, and move
  the date in the rule.

## Keys

Each app gets its own LiteLLM virtual key, limited to the models it needs.
Keys are declared, not created by hand:

- Each key value has one Secret, `litellm-key-<alias>`, data key `key`
  (`app/secret-key-<alias>.sops.yaml`). The pod mounts them as one folder with
  one file for each alias. The key `metrics-scrape` comes from the Secret that
  Prometheus reads, `litellm-metrics-scrape`.
- `DECLARED` in `app/scripts/ensure_keys.py` holds the other fields of each
  alias, in plain text: its `"models"`, and for some a spend limit:
  `"max_budget"` (US dollars) and `"budget_duration"` (when the spend
  resets, such as `"30d"`). LiteLLM refuses the key's calls once it has spent
  the limit, and counts the spend in its database. An alias may also set
  `"allowed_routes"`, the only routes that its key may call.
- The `ensure-keys` sidecar (`app/scripts/ensure_keys.py`) creates each key
  with that exact value, or updates its models (and its limit, when the entry
  sets one) if it exists, then re-checks every 6 hours. Keys not in the folder
  are left alone, but for the four agent keys of the household and infra
  trust domains (`AGENT_KEYS`): each other key with that alias is deleted
  before the key of the file is made or updated, so a new value in the file
  retires the old one. LiteLLM takes one key for each alias, so the old key
  goes first, and the agent has no key for the moment until the new one is
  made in the same pass. The log line names the alias and a count. An agent
  entry with no value is refused, and nothing is deleted. Removing a limit from an
  entry doesn't remove it from the key: change it in the admin UI. Reloader restarts the pod when the Secret
  changes, so an edit applies on the next reconcile.
- The app gets the same value in its own Secret.

| Alias | Models | Used by |
| --- | --- | --- |
| `transcriber` | `claude-sonnet` | the transcriber's daily summaries (`docs/apps/transcriber.md`) |
| `ski-planner` | `claude-sonnet-bridge-infra`, `gemma3:12b`, `llama3.1:8b`, `qwen3:8b` | the test of the models for the summary of the ski planner (`docs/apps/ski-planner.md`). The Sonnet name is on this key only while that app has one user, and comes off before a second person uses it. No other hosted name, and no Bedrock name |
| `metrics-scrape` | `["no-default-models"]`, routes `["/metrics"]` | the scrape of the metrics by Prometheus, and its daily check ([Metrics](#metrics)) |

The value of `ski-planner` is made by the seal (`model-key-ski-planner` in
[seal.md](seal.md)) and has no `sk-`. So the key is `sk-ski-planner-` and then the value:
`PREFIXES` in `ensure_keys.py` puts it in front at the gateway, and the manifest of the app
at the app. No other alias has that, so LiteLLM still refuses a value of theirs with no
`sk-`. For this alias the sidecar logs the status of a refusal and not its text, which can
quote a part of the key.

The alias is not in `AGENT_KEYS`, so the sidecar deletes no old key of it, and LiteLLM
refuses a second key with the same alias. After the merge of a `rotate`, delete the old key
in the admin UI. Until then the new key does not work. The sidecar tries again each minute.

To add one: add the alias and its models to `DECLARED`, generate a value
(`sk-<app>-` and random hex), put it in a new `app/secret-key-<alias>.sops.yaml`,
name that file in `app/kustomization.yaml` and in the volume `keys` of
`app/helmrelease.yaml`, and put the value in the app's Secret. An alias with no
file, and a file that `DECLARED` does not name, is an error in the log of the
sidecar, and the other keys go on. Add the alias to the
declared names of the scrape too ([Metrics](#metrics)), or its calls read
`undeclared` on the AI board.

### Secrets

Each value has one SOPS file, one Secret and one data key, all in the
namespace `ai`:

| Secret | Data key | Read by |
| --- | --- | --- |
| `litellm-key-<alias>` | `key` | The `ensure-keys` sidecar, and the daily key check for the agent keys of the household and infra |
| `litellm-metrics-scrape` | `token` | Prometheus, the sidecar and the daily key check |
| `litellm-bridge-key-<domain>` | `BRIDGE_KEY_<DOMAIN>` | The `app` container |
| `litellm-master-key` | `LITELLM_MASTER_KEY` | The `app` container and the sidecar |
| `litellm-database` | `DATABASE_PASSWORD` | The `app` container |
| `litellm-openai`, `litellm-elevenlabs` | `OPENAI_API_KEY`, `ELEVENLABS_API_KEY` | The `app` container |
| `model-bridge-oauth` | `CLAUDE_CODE_OAUTH_TOKEN` | The model bridge |
| `model-bridge-key-<domain>` | `BRIDGE_KEY_<DOMAIN>` | The model bridge |

`observability/tests/test_model_secrets.py` holds the list of the files
(`COPIES`), and fails when a file, a resource or a reader does not match it.

### Keys of the agent platform

Each trust domain of the agent platform (`docs/apps/agent-platform.md`) gets
one key of its own, whose model list is the name of that trust domain and
nothing else, and no key serves two trust domains. Most keys also
list the embedding entry and the recall names of their trust domain. The agents of a trust
domain call `http://litellm-app.ai.svc.cluster.local:4000` with it (the chart
names the Service `litellm-app`).

| Alias | Models | Trust domain (namespace) | The agent's copy |
| --- | --- | --- | --- |
| `agents-main` | `["agents-main", "agents-main-embeddings", "claude-haiku-bridge-main", "claude-sonnet-bridge-main", "agents-main-haiku-bedrock", "agents-main-sonnet-bedrock"]` | `agents-main` | Secret `agent-secret`, key `LITELLM_API_KEY` |
| `agents-finance` | `["agents-finance"]`, then `["agents-finance", "agents-finance-embeddings"]`, and the recall names `claude-haiku-bridge-finance`, `claude-sonnet-bridge-finance`, `agents-finance-haiku-bedrock`, `agents-finance-sonnet-bedrock` | `agents-finance` | Secret `agent-secret`, key `LITELLM_API_KEY` |
| `agents-workflows` | `["agents-workflows"]` | `agents-workflows` | Secret `workflow-providers-secret`, key `MODEL_GATEWAY_KEY`: the provider `model-gateway` of the sandbox gateway holds it, and a sandbox gets a placeholder ([agent-platform.md](agent-platform.md#the-run-receiver)) |
| `agents-coordinator` | `["agents-coordinator", "agents-coordinator-embeddings"]`, then the recall names `claude-haiku-bridge-main`, `claude-sonnet-bridge-main`, `agents-household-haiku-bedrock`, `agents-household-sonnet-bedrock` | `agents-household` | The Secret of the household agent, key `LITELLM_KEY_COORDINATOR` |
| `agents-household-finance` | `["agents-finance", "agents-finance-embeddings"]`, then the recall names `claude-haiku-bridge-main`, `claude-sonnet-bridge-main`, `agents-household-haiku-bedrock`, `agents-household-sonnet-bedrock` | `agents-household` | The same Secret, key `LITELLM_KEY_FINANCE` |
| `agents-health` | `["agents-health", "agents-health-embeddings"]` | `agents-household` | The same Secret, key `LITELLM_KEY_HEALTH` |
| `agents-infra` | `["agents-infra", "agents-infra-embeddings", "agents-infra-bedrock", "claude-haiku-bridge-infra", "claude-sonnet-bridge-infra", "agents-infra-haiku-bedrock", "agents-infra-sonnet-bedrock"]` | `agents-infra` | The Secret of the infra agent, key `LITELLM_KEY_INFRA` |
| `agents-lab` | `["agents-lab", "gpt-realtime-2.1"]`, with `max_budget` and `budget_duration` ([The lab](#the-lab)) | `agents-lab`, at site 2 | Secret `agent-secret`, key `LITELLM_API_KEY` |

- **The household and infra trust domains.** The household pod runs three
  agents, and each has a key of its own, so the metrics name the agent of
  each call. The finance agent of the household calls the names of finance
  with its key `agents-household-finance`, beside the key `agents-finance`
  of the finance agent of today, which goes with its pod. `ensure_keys.py`
  pins the model list of these four keys in plain text (`AGENT_KEYS`), as
  for the key of the scrape, so git shows what each key may call. The
  values were made in an editor step of `sops`, never shown, and wait in an
  encrypted file for the workstreams that make the Secrets of the two
  domains.

- The owner adds the file of each key, with its value
  (`sk-agents-<name>-` and random hex), when the agent of that trust domain
  is ready to use it. The same value goes in that trust domain's own Secret.
- No spend limit for now: the entries set no `max_budget` until the pilot
  has measured the use. LiteLLM counts spend at the API list price, also on
  the plan, so the spend logs show use and not money paid.
- The entry `agents-main-embeddings` is the same: the key `agents-main`
  lists it from the start.
- The entry `agents-finance-embeddings` is in the models of `agents-finance`
  in `DECLARED`.
- Never leave `models` empty: a key with an empty list can call every model,
  each embedding entry and each `claude-opus-*` entry too, so the text of one
  trust domain could go to the entry of another.

## Metrics

The gateway serves Prometheus metrics on `/metrics` (its `prometheus`
callback), and Prometheus scrapes them each minute. The AI board shows them
on its Model calls tab: calls, failed calls, the time of a call and tokens,
by key ([the AI board](../operations/observability-implementation.md#the-ai-board)).
`ModelGatewayCallsFailing` reads them
([runbook](agent-platform-runbook.md#modelgatewaycallsfailing)).

- **A keep list, not a drop list.** `litellm_settings.prometheus_metrics_config`
  in `app/configmap.yaml` names 5 metrics: all calls, failed calls, the time
  of a call (a histogram), input tokens and output tokens. Each keeps 4
  labels: the name of the key (`api_key_alias`), the name it asked for
  (`requested_model`), the provider (`api_provider`) and the status
  (`status_code`, or `exception_status` on a failed call). Each other metric
  is not made, and each other label is dropped, also a new one of a later
  release. Never add `end_user`, `user`, `user_email`, `client_ip`,
  `user_agent` or `hashed_api_key`, and no spend metric:
  `observability/tests/test_model_gateway_metrics.py` fails on any label not
  in its list.
- **A cap.** `prometheus_metrics_max_series_per_metric: 100`: each label set
  after the first 100 of a metric goes to one series whose labels all read
  `other`. The worst case is about 2,400 series, under the gate of 5,000 of
  the design. A name that the gateway does not know reads `other` too.
- **A key of its own.** `/metrics` asks for a key, and a key that is not an
  admin key may read it only when its `allowed_routes` list `/metrics`. The
  key `metrics-scrape` has the model list `["no-default-models"]` (a name
  that is no model: an empty list would give the key each model) and the
  routes `["/metrics"]`. `ensure_keys.py` pins both in plain text (`PINNED`)
  and refuses an entry with any other value, so git shows what the key can
  do without a decrypt. Prometheus reads the same value from the Secret
  `litellm-metrics-scrape` (`app/secret-metrics-scrape.sops.yaml`, key
  `token`), as the `serviceMonitor` of `app/helmrelease.yaml` says.
- **Declared names.** A key made by hand in the admin UI can have any name.
  The scrape keeps the names of these keys (`agents-main`,
  `agents-finance`, `agents-workflows`, `agents-coordinator`,
  `agents-household-finance`, `agents-health`, `agents-infra`, `transcriber`,
  `metrics-scrape`, `agents-lab`), `None` (a call with no valid key) and `other` (the cap),
  and writes `undeclared` for each other name. Two undeclared keys that call
  the same name with the same status make one series: Prometheus keeps the
  sample of the first one only, so the count of `undeclared` is a sign that
  such a key is in use, not a number.
- **The daily check.** The CronJob `litellm-key-check` (`app/key-check.yaml`,
  `app/scripts/key_check.py`, 05:41 UTC) calls each model name of the config
  with the key of the scrape, and one name that is no model, with a prompt
  of one word. Each call must get 403. A 200 (the key can call that name),
  a 401 (the gateway does not know the key) or any other answer fails the
  Job, and `KubeJobFailed` fires. The alert clears when the failed Job is
  deleted, 26 hours after it ended: about 2 hours after the next good run.
  A next run that fails too keeps it firing. Both alerts fire for one
  cause: from 26 hours after the last success, `AgentPlatformCheckStale`
  fires as well, until a run passes
  ([`agent-platform-runbook.md`](agent-platform-runbook.md#agentplatformcheckstale)).
  With no next run (the CronJob suspended, or its runs stop),
  `KubeJobFailed` clears with no good run when the Job goes, and
  `AgentPlatformCheckStale` keeps firing alone.
  Then it calls, with the key of each agent of the household and infra
  (`AGENT_KEYS` in the CronJob, the same list as `ensure_keys.py`), each
  name that is not in the model list of that key, and the name that is no
  model: each call must get 403 too. A name of `model_group_alias` that points at
  an entry of that list is left out: it is the same model, so the gateway lets
  the key call it. The model list of each agent key is
  the one of `PINNED` in `ensure_keys.py` (the CronJob loads that file), so
  no model name is copied. It reads those keys from their Secrets
  (`litellm-key-<alias>`, mounted as a folder), and never calls a name of the key, so the check makes no
  model call. An agent key with no entry fails the Job before any call.
  It prints one line for each call, with the alias of the key, never the
  key. The AI board shows the CronJob on its Checks tab. The refused calls
  of the scrape key show on the metrics as the key `metrics-scrape` with
  status 403, and the board and the alert leave them out. The refused calls
  of an agent key (about 20 a day, each 403, at 05:41) show as failed calls
  of that key on the board. `ModelGatewayCallsFailing` does not fire on
  them: the burst leaves its 15-minute window before its hold of 20 minutes.
- **What it costs.** A few hundred series with the use of today, and the memory
  of Prometheus for them. `count by (__name__) ({__name__=~"litellm_.+"})`
  counts them.
- **The way back.** Revert the change: the callback is off, and the scrape
  and the check go with it.
