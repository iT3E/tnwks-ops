# OpenAI cost

Grafana's **Observability → Cloud Cost** dashboard has an **OpenAI** tab
next to **AWS**: the organization's month-to-date spend, today's spend,
the spend by line item, an allocation of the realtime voice cost to each
agent, and the time of the last successful collection. Months and days
begin at 00:00 UTC.

## What it reads

The CronJob `openai-cost` in `monitoring` runs every four hours on
homelab-wsl ([openai-cost](../../kubernetes/apps/monitoring/openai-cost/app/cronjob.yaml)).
Its script,
[openai_cost.py](../../kubernetes/apps/monitoring/openai-cost/app/scripts/openai_cost.py),
reads the [Costs API](https://platform.openai.com/docs/api-reference/usage/costs)
(`GET /v1/organization/costs`) for the daily buckets since the 1st of the
month, grouped by line item, follows every page, and PUTs three gauges to
the in-cluster Pushgateway group `openai_cost`. Its network policy lets it
reach api.openai.com and the Pushgateway, nothing else:

| Series | Value |
| --- | --- |
| `tnwks_openai_cost_month_usd{line_item}` | Month-to-date cost of each line item; past the 20 largest, the rest are summed as `other` |
| `tnwks_openai_cost_today_usd` | Cost of the current UTC day |
| `tnwks_openai_cost_collected_timestamp_seconds` | Time of the collection |

The Pushgateway keeps only these series and their `line_item` label
(`kubernetes/apps/monitoring/pushgateway/app/helmrelease.yaml`). The
script reads and sums every page before it pushes, so an HTTP or parse
error fails the run and leaves the last snapshot in place. It logs
neither the key nor any amount. A push replaces the whole group, so a
line item with no cost this month disappears.

## The admin key

The Costs API takes an OpenAI Admin key, not the project key LiteLLM
calls the models with. Create one in the OpenAI platform (organization
settings, Admin keys) with **read-only** permissions: it can read usage
and costs, and can't change the organization, its projects, members or
keys. The job reads it as OPENAI_ADMIN_KEY from the Secret
`openai-cost-admin-key`, which is SOPS-encrypted in
[secret.sops.yaml](../../kubernetes/apps/monitoring/openai-cost/app/secret.sops.yaml).
Anyone who can read the Secrets of `monitoring` can read it, so keep it
read-only.

To rotate it, give the file a new data key first ([sops.md](sops.md), "A new
value"). Then read the new key from a file, so the value never appears in
the shell history or in an argument:

```sh
f=kubernetes/apps/monitoring/openai-cost/app/secret.sops.yaml
bin/sops --rotate --in-place "$f"
tr -d '\r\n ' < file | jq -Rs . | bin/sops set --value-stdin "$f" '["stringData"]["OPENAI_ADMIN_KEY"]'
```

Then delete the file and merge the change. Revoke the old key in OpenAI
after the next run succeeds.

## Realtime voice cost by agent

Realtime Talk (gpt-realtime through LiteLLM) on the Gateways uses the one
OpenAI key of LiteLLM, so OpenAI sees a single caller and can't split the
cost by agent. The panel is an **allocation**, not a measurement. It takes
the month-to-date cost of the line items whose name contains
`realtime` and splits it by each LiteLLM key's (`api_key_alias`) share
of the `gpt-realtime*` tokens, weighted by list price per million tokens
(input 32, output 64), from `litellm_input_tokens_metric_total` and
`litellm_output_tokens_metric_total`. The key of the metrics scrape is
left out, as on the AI board.

- The share comes from the selected range (30 days by default), the cost
  from the UTC month, so early in a month the two windows differ.
- The weights are the audio prices. LiteLLM's counters don't separate
  text, audio and cached tokens, which cost less, so a key that sends
  more text gets a slightly larger share than it costs.
- A realtime call that doesn't go through LiteLLM is in the cost but in
  no key's share; the shares still add up to the whole realtime cost.

## Lag

OpenAI's cost data lags by up to a day. Today's spend often reads low or
$0 until the next day, and the month-to-date figure can miss the last
hours. Costs of the last day of a month can land after the month's last
snapshot. For invoice figures, use OpenAI's usage page.

## Verify after deployment

1. Confirm that Flux reconciled the Kustomizations `openai-cost` and
   `pushgateway`.
2. Wait for the next scheduled run, or start one:
   `kubectl -n monitoring create job --from=cronjob/openai-cost openai-cost-manual`.
   The job logs "Published the OpenAI cost snapshot" and the number of
   line items, no amounts.
3. Open Cloud Cost, tab OpenAI, and compare the month-to-date spend and
   the line items with OpenAI's usage page, allowing for the lag.

If the last collection is from a previous UTC month or is at least 14
hours old, the cost panels show missing evidence; today's spend also
needs a snapshot from today. A failed job raises KubeJobFailed. Check its
log: HTTP 401 means the key
is invalid or revoked, 403 that it can't read usage and costs. Then check
that Prometheus scrapes the Pushgateway. A Pushgateway restart discards
its in-memory snapshot, so the next run repopulates current metrics.
