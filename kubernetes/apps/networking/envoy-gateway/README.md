# The rule list of the routes

`rules.yaml` names the access rule of each route object of both sites, by site,
namespace and object name. It is a list for a test: Flux does not apply it.

| Rule | A request with no session |
| --- | --- |
| `open` | Goes to the app |
| `closed` | Is refused, and so is each other request |
| `signed-in` | Goes to the sign-in. Each signed-in user gets in |
| `group <name>` | Goes to the sign-in. Only a member of that group gets in |
| `refused` | Is refused, because the route has no policy of its own. One test route for each Gateway |

A route object is an Ingress or an HTTPRoute, from a manifest or from the values
of a HelmRelease. When a move gives one name both kinds, they share one row, so
both have the same rule.

## The test

`observability/tests/test_edge_routes.py` builds both sites from git and compares
each route with its row. It fails when:

- a route has no row, or a row has no route;
- a route has another rule than its row;
- a route of the Gateway API has two policies, or a policy names a route that
  does not exist;
- a Gateway does not have exactly one policy, the one that refuses each request;
- a route or a policy has a form that the test does not read, such as a chart
  whose names it does not know (`CHARTS` in `edge_routes.py`).

An Ingress of a class that no controller of its site serves is not a route, so
it has no row. The test fails for each one.

Run it with:

```sh
uv run --project observability pytest observability/tests/test_edge_routes.py -q
```

## A change of a route

Change the row in the pull request that adds, removes or renames the route, or
that changes its rule. Write only the four fields: no host, and no comment.

The name of the Prometheus object is in quotes. Without them, the name and its
colon look like an address to observability/tests/test_prometheus_policy.py,
which lists each file that calls Prometheus.

## The internal Gateway

`internal/` holds the Gateway of the LAN hosts. It uses the files of `public/`,
and its patches hold each difference: the names, the client address (the one of
the connection) and the header `X-Homelab-Site`.

- **Listeners.** One for HTTPS and one for HTTP, each with no host name. A route
  names its hosts. On HTTP, a host with no route of its own gets a redirect to
  HTTPS.
- **Addresses.** The Service `edge-internal` has an address of the cluster only.
  The Services in `shared-vip.yaml` hold the shared addresses, which both sites
  announce (docs/wsl/multi-site.md).
- **Check.** The test route answers 403 on each address, with the name of the
  site in `X-Homelab-Site`:

```sh
curl -sS -o /dev/null -D - --connect-to "<test host>:443:10.10.95.204:443" "https://<test host>/"
```
