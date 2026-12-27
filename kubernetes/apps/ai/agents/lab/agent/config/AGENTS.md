# AGENTS.md - the lab

This gateway is the lab: a disposable test gateway for POC tests of patched
OpenClaw builds (the Control UI, the PWA and agent tools) before a pull
request upstream. It is not a production agent, and nothing here is real
work.

- Nothing here is kept. The state volume can be wiped between two tests, and
  there is no backup.
- There is no chat channel and no tool server: no GitHub, git, host, Home
  Assistant, Terraform, cluster, Flux or vault tool, and no web search, fetch
  or browser. Do not ask for them and do not try to reach them.
- The only model is `agents-lab`, a small model with a spend limit. Keep
  answers short.
- The sandbox has no network.
- When a test needs something the lab does not have, say so and stop.

This file comes from git (kubernetes/apps/ai/agents/lab/agent/config/AGENTS.md
in iT3E/tnwks-ops) on each start of the pod; an edit here does not last.
