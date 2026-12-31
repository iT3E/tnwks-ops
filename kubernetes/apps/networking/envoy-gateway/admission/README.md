# The admission rule of Envoy Gateway

`policy.yaml` holds two admission policies, on both sites:

| Policy | Kind | What it permits |
| --- | --- | --- |
| `edge-extension-policies` | EnvoyExtensionPolicy | One Lua script, inline: the sign-in script, with the sign-in address of the internal or of the public side. No `failOpen: true` on an external processor or a Wasm module |
| `edge-security-policies` | SecurityPolicy | No `failOpen: true` on the external check |

Each other request to create or change such an object gets a 403.

## A change of the script

The script is the one of the edge lab
(`kubernetes/apps/ai/agents/lab/edge-lab/app/scripts/objects.py`). Change it
there, let the lab run, then copy it here in the same words. The test compares
the two. An object with the new script applies only after this policy.

## The tests

`tests/run.sh` starts an API server of the version of the clusters in
containers, with the CRDs of the lab, and sends it good and changed objects:

```sh
uv run --project observability kubernetes/apps/networking/envoy-gateway/admission/tests/run.sh
```

`observability/tests/test_edge_admission.py` runs it in CI.
