# Test addresses of the internal Gateway

Test Services in `networking`, on addresses that nothing else uses. No name
leads to them, and no app is behind them.

| Service | Address | Site | Form |
| --- | --- | --- | --- |
| `edge-test-shared` | `10.10.95.20` | Both, homelab-wsl first | A shared address, policy Cluster |
| `edge-test-own` | `10.10.95.21` | homelab-wsl | The address of one app, policy Local |
| `edge-test-site` | `10.5.0.219`, `10.6.0.219` | Each site its own | The site address |
| `edge-test-site-next` | The same as `edge-test-site` | Each site its own | The Service that gets the address next |

The path of the Flux entry of a site names the state:

| State | What the Services select | homelab-wsl | homelab-wsl-02 |
| --- | --- | --- | --- |
| `old-edge` | The internal ingress-nginx | `shared`, `own`, `site` | `shared`, `site` |
| `new-edge` | `shared` and `own` the internal Gateway, `site` as before | `shared`, `own`, `site` | `shared`, `site` |
| `handover` | The internal Gateway | `own`, `site-next` | `shared`, `site-next` |

A request for the test host `edge-test` shows which one answers: 404 from
ingress-nginx, which has no route for it, and 403 from the Gateway. The header
`X-Homelab-Site` of the answer names the site.

`sign-in-tests/` has two routes on homelab-wsl-02 that answer by themselves
after a sign-in: `/sign-in-test/right-group` for the group `admins`, and
`/sign-in-test/wrong-group` for a group that no user has.

`observability/tests/test_edge_address_tests.py` builds each state. To remove
all of it, revert the pull request that added it.
