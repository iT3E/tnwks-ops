# Ski dev

A second site of the [ski planner](ski-planner.md) that shows work before its
release: `http://ski-dev.home.arpa`, on the home network and the VPN only. It runs
on homelab-wsl-02. Manifests: `kubernetes/apps/ski-dev/`.

Its code can be work that nobody has reviewed, so the site treats it as hostile:

- **No way out.** The namespace has no egress rule at all, DNS included. The init
  container `no-egress` tries DNS, the API server and the internet, and the page
  starts only when each one fails.
- **Nothing to take.** No Secret, no database, no service account token. The page
  shows sample results, and fixed drive times from public towns, both from
  `/app/examples` in its image. It never asks the router of the live site.
- **Small.** A quota and limits, because the live site is on the same node.
- **A name outside `tnwks.us`.** The cookie of the sign-in proxy is on
  `.tnwks.us`. A browser would send it to a dev site with a name there.

The site uses plain http, because no issuer of the clusters covers the name. The
browser says "Not secure". Enter no real address.

The name does not exist on the internet: `home.arpa` is reserved for home networks
(RFC 8375), and the public DNS says that there is no such name. The record is
`wsl02_ski_dev` in `dns-sites.tf`. The public tunnel sends only names of
`tnwks.us` into the cluster. No probe watches the site (`UNPROBED` in
`observability/inventory.py`).

## Show other work

The page can show a release, which Renovate moves together with the live site, or
a branch, which stays until a pull request changes it. To show a branch:

1. The workflow `preview.yaml` of `tnwks-ski-planner` pushes an image
   `preview-<sha>` for each pull request of an `agent/*` branch there.
2. Change the image of the container `web` in `app/deployment.yaml`, with its
   digest. The branch must hold `examples/` in its Dockerfile (release 0.6.0 or
   later). Leave the image of `no-egress`: it stays a release.
3. After the merge, look at the two parts:

```bash
kubectl -n ski-dev get pod
kubectl -n ski-dev logs deploy/ski-dev -c no-egress
```

The page does not follow `main` of `tnwks-ski-planner` by itself: no image is
built for a commit on `main` there, only for a pull request and for a release.

## The old name

The site was `ski-preview` until 2026-12-31. The Flux Kustomization keeps that
name. A new name would make Flux delete the object and its account at the same
time, and an object with no account can not prune, so the old site could stay.

So the same object moves its site from the namespace `ski-preview` to
`ski-dev`:

1. Flux makes the namespace `ski-dev`, with its deny and its quota, and the rights
   of the account there.
2. The object applies the site in `ski-dev`, then prunes the old Deployment,
   Service, Ingress and network policy in `ski-preview`.
3. The router gets the record `ski-dev.home.arpa` and loses the old one. This runs
   beside 1 and 2, so for some minutes a name can lead to no page.

The namespace `ski-preview` stays until then, empty, with its deny and its quota.
Check that nothing of the site is left there:

```bash
kubectl -n ski-preview get deploy,rs,pod,svc,ingress,networkpolicy
```

Only `default-deny` may be in the list. Then one pull request removes the rest: the
`LEAVING` entry in `classlist.py` (last day 2027-01-13, see
[flux-lockdown.md](../operations/flux-lockdown.md)), the folder
`kubernetes/apps/ski-preview/` with the namespace, the read rights of the agent
there, `plan-gate.toml` of the router, and this section but for its first
paragraph.
