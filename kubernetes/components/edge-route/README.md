# The parts of a route of the Gateway API

Each route of the edge has exactly one access rule. A Gateway refuses each
request of a route that has none. These Kustomize components give a route its
rule, and what the routes of a Gateway share.

| Part | A request with no session | What it adds |
| --- | --- | --- |
| `open` | Goes to the app | A SecurityPolicy that permits each request |
| `closed` | Is refused with 403 | A SecurityPolicy that refuses each request |
| `signed-in` | Goes to the sign-in | A SecurityPolicy with the check of the sign-in server, the redirect to the sign-in, and the cookie of a renewed session |
| `group` | Goes to the sign-in. A user of another group gets 403 | The same, with the group in the check |
| `public` | | The public Gateway as the parent, the label `edge.home.arpa/gateway: public`, and the headers `X-Real-IP`, `X-Forwarded-For` and `X-Forwarded-Host` |

## A route

Each route has a folder of its own, `app/routes/<name of the route>/`, and the
`app/kustomization.yaml` of the app lists it. The parts read the one HTTPRoute
of that folder, so two routes never share a folder.

```yaml
# app/routes/example/kustomization.yaml
resources:
  - ./httproute.yaml
components:
  - ../../../../../../components/edge-route/open
  - ../../../../../../components/edge-route/public
```

- List one rule part, and then `public`: its label also goes on the policy.
- The HTTPRoute has no `parentRefs`. The part adds them.
- Its first rule has a list `filters`, also when that list is empty
  (`filters: []`), because the parts append to it. The build fails without it.
  A second rule writes the three headers itself.
- With `group`, the HTTPRoute has the annotation `edge.home.arpa/group` with the
  name of the group. The build fails without it.
- An app that reads the user from `X-Auth-Request-*` headers adds them to
  `headersToBackend` of its SecurityPolicy, with a patch in its folder.

The name of a route object is also its row in the rule list.
`observability/tests/test_edge_route_parts.py` holds the parts and the folders.
