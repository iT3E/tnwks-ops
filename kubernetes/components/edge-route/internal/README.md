# The parts of a route of the internal Gateway

A route of the internal Gateway has a folder of its own with one rule part of
`kubernetes/components/edge-route`, and then `internal`. A few routes need one
more part.

| Part | Place | What it adds |
| --- | --- | --- |
| `internal` | After the rule | The HTTPS listener of the internal Gateway as the parent, the label `edge.home.arpa/gateway: internal`, the headers of `headers`, and the sign-in of the internal hosts |
| `headers` | Never in a route | `X-Real-IP`, `X-Forwarded-For` and `X-Forwarded-Host`, for the part of a Gateway |
| `https-backend` | Before `internal` | A BackendTLSPolicy: the app speaks HTTPS, and the Gateway checks its certificate |
| `authorization-from-check` | Before `internal` | The app gets `Authorization` from the answer of the sign-in server. For `signed-in` and `group` |
| `drop-authorization` | After `internal` | The app does not get the `Authorization` of the client. For `open` |
| `plain-http` | After `internal` | The route answers on HTTP too, with no redirect. For `open` and `closed` |

```yaml
# app/routes/example/kustomization.yaml
resources:
  - ./httproute.yaml
components:
  - ../../../../../../components/edge-route/group
  - ../../../../../../components/edge-route/https-backend
  - ../../../../../../components/edge-route/internal
```

The parts change the first rule of the HTTPRoute. A second rule writes the three
headers itself, and removes `Authorization` itself where the first one does.

## An app that speaks HTTPS

The HTTPRoute has two annotations, and the build fails without one of them:

- `edge.home.arpa/backend-ca`: the Secret in the namespace of the route that has
  the CA in its key `ca.crt`. For a certificate of cert-manager, that is the
  Secret of the certificate itself. The CA stays the same when cert-manager
  renews the certificate, so a renewal needs no change here.
- `edge.home.arpa/backend-host`: a DNS name in the certificate. The Gateway asks
  for this name, and refuses a certificate without it.

The policy is for the Service of the first rule, so it counts for each route to
that Service. When the check fails, the client gets an error and the app gets
no request. No part turns the check off.

`observability/tests/test_edge_internal_route_parts.py` holds the parts, their
order and the folders.
