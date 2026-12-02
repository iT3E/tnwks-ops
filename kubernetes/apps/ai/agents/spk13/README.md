# agents-spk13: the SPK-13 rig on site 2 (for the time of the spike)

The rig of SPK-13 (tnwks-coe design 0007, Code Mode on OpenClaw 2026.12.1, QuickJS executor):
gateways with fake keys against stand-ins of the model, the MCP gateway and Telegram, all in
the namespace `agents-spk13` on wsl-02. Nothing here talks to a real service.

Every file under `app/` is generated (tnwks-coe spike workspace, `gitops/_tools/render.sh` +
`gen.py`); every object has its final name. Each kustomization.yaml has only `resources`:
no nameSuffix, labels, patches or generators (the Flux admission walk, classlist.py, reads
every child path and accepts only its READ_KEYS).

- `namespace.yaml`: namespace (PSS restricted, NOT prune-disabled), quota, limits,
  default deny, in-namespace traffic and DNS for `*.agents-spk13.svc.cluster.local` only.
- `ks.yaml`: two Flux children, both `prune: true`.
  - `agents-spk13-stubs` -> `app/stubs`: 14 stand-ins, every shared ConfigMap, fake keys (`wait: true`).
  - `agents-spk13-run` -> `app/wave-infra` | `app/wave-house` | `app/wave-cmnode`: the gateways
    of one wave and its runner Job (`dependsOn` stubs, `wait: false`, no `force`).
- `app/variants/<v>`: gateway `agent-<v>`, its Telegram stand-in `tg-stub-<v>`, its config
  `spk13-config-<v>`. Waves: infra = mirror, cminfra, cminfra-ts; house = cmhouse,
  cmhouse-spawn; cmnode = cmnode (optional).
- `app/wave-<w>/runner.yaml`: Job `spk13-runner-<w>-r<RUN_ID>`.

Next wave: change `spec.path` of `agents-spk13-run`. Same wave again: a new RUN_ID (the Job
name changes, so Flux creates the new Job and prunes the old one).

Teardown: remove the line `- ../../../apps/ai/agents/spk13` from
`kubernetes/clusters/wsl-02/apps/kustomization.yaml` (Flux deletes the namespace and all
in it), delete this folder, and revert the three `agents-spk13` RoleBindings in
`infra/site2/read-access/app/`, `agents-spk13` in `NO_READ` of
`observability/tests/test_main_read_servers_site2.py`, and the admission list edits.
