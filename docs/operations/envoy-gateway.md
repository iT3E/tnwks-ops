# Envoy Gateway

Envoy Gateway serves web apps from the objects of the Gateway API. This page
says what runs, how to check it, and how to go back.

## What runs

All of it is in the namespace `networking`, from
[`kubernetes/apps/networking/envoy-gateway/`](../../kubernetes/apps/networking/envoy-gateway).

| Part | Name | Site |
| --- | --- | --- |
| CRDs | Flux entry `envoy-gateway-crds`, with no prune | Both |
| Controller, 2 pods | Flux entry, HelmRelease and Deployment `envoy-gateway` | 1 |
| Class | GatewayClass `edge` | 1 |
| Public Gateway | Gateway `public`, Flux entry `envoy-gateway-public` | 1 |
| Its proxies, 2 pods | EnvoyProxy `public`, Deployment `edge-public` | 1 |
| Its Service | `edge-public`, type ClusterIP, port 443 | 1 |
| Its three policies | SecurityPolicy, ClientTrafficPolicy and BackendTrafficPolicy `public` | 1 |
| Its test route | HTTPRoute `edge-test-public` | 1 |

The labels of the pods, for a network policy or a query:

| Pods | Labels |
| --- | --- |
| Controller | `control-plane: envoy-gateway`, `app.kubernetes.io/instance: envoy-gateway` |
| Proxies of the public Gateway | `gateway.envoyproxy.io/owning-gateway-name: public`, `gateway.envoyproxy.io/owning-gateway-namespace: networking` |

## A route

- **The listener.** The public Gateway has one listener for each host, and each
  admits one namespace. A new public host needs a listener in
  `public/gateway.yaml`. The name of the listener is the first label of the
  host. A route names the Gateway and its host, and no listener.
- **The rule.** The Gateway refuses each request. A route needs a policy of its
  own to answer, and the parts in `kubernetes/components/edge-route` give it one.
- **Settings of its own.** A BackendTrafficPolicy of a route needs
  `mergeType: StrategicMerge`. Without it, the route loses the compression and
  the timeouts of the Gateway.

## Check it

```sh
kubectl -n networking get gateway public
kubectl -n networking get deployment envoy-gateway edge-public
kubectl get httproute -A
```

- The Gateway is `Programmed`, and both Deployments have 2 ready pods.
- A route is `Accepted` and has `ResolvedRefs` in its status.
- Ask a host from inside the cluster, with no change of a public name:

```sh
curl -sS -o /dev/null -w '%{http_code}\n' \
  --connect-to "<host>:443:edge-public.networking.svc.cluster.local:443" \
  "https://<host>/"
```

## Go back

| What moved | Way back |
| --- | --- |
| A public host: its rule in the tunnel config | Revert the pull request of the rule |
| The routes of an app | Revert the pull request. First, no tunnel rule may send its host here |
| A setting or a policy of the Gateway | Revert the pull request. The proxies take the change with no restart |
| The version: the chart of the controller and the two of the CRDs | Revert the pull request. The CRDs go back with the controller |
| The public Gateway or the controller | Revert the pull request, after no host uses it. The CRDs stay |

## Alerts

### EdgeRefusalFailed

The test route has no policy, so it must answer 403. The probe asks it once a
minute through the blackbox exporter.

1. Look at the status of the SecurityPolicy: `kubectl -n networking describe securitypolicy public`.
2. A 200 says that the policy does not apply. Revert the last change of
   `public/policies.yaml`.
3. No answer says that the Gateway or the certificate has a fault. See the
   pods and the conditions of the Gateway.
4. Move no host until the alert ends.

### EdgeProxyPodsLow

Describe the pods of the Deployment `edge-public`. A proxy that starts needs a
controller pod, so check the Deployment `envoy-gateway` too.

### EdgeServerErrorsHigh

The access log of the `edge-public` pods has one JSON line for each request.
`response_flags` gives the reason: `UH` or `UF` says that the app does not
answer, and `UAEX` that the sign-in check refused or failed.

### EnvoyGatewayPodsLow

The proxies keep their config while the controller is away. Do not restart a
proxy in that time. Read the log of the controller pods, and revert the last
change of `controller/` if it does not start.

### EdgeSiteMemoryLow

The 15-minute mean of the available memory of the site is under 6 GiB. Start no
new Gateway. If the memory does not come back, revert the last Gateway.

### EnvoyGatewaySupportEnds

The minor version in git has two months of support left
([matrix](https://gateway.envoyproxy.io/news/releases/matrix/)). Upgrade, and
set the date in `controller/prometheusrule.yaml` to two months before the end
of support of the new version.
