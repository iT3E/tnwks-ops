# Test routes with a sign-in

Two routes on the internal Gateway of homelab-wsl-02, for the host
`edge-test`. No name leads to them. They answer by themselves after the check
of the group, so no app is behind them.

| Path | Group | No session | A session |
| --- | --- | --- | --- |
| `/sign-in-test/right-group` | `admins` | 302 to the sign-in | 200 for a member of the group |
| `/sign-in-test/wrong-group` | `edge-test-nobody`, which no user has | 302 to the sign-in | 403 |

The check goes to the Service `auth/oauth2-proxy` of this site, and from there
to the sign-in server on homelab-wsl
(`kubernetes/apps/auth/oauth2-proxy/site2`). With no answer, both give 503.

To remove them, delete this folder, `sign-in-tests-ks.yaml`, its line in the list
of the site, the two rows in `rules.yaml` and their tests in
`observability/tests/test_edge_sign_in_site_2.py`. The Service stays.
