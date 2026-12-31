# Ski preview

A second site of the [ski planner](ski-planner.md) that shows work before its
release: `http://ski-preview.home.arpa`, on the home network and the VPN only. It
runs on homelab-wsl-02. Manifests: `kubernetes/apps/ski-preview/`.

Its code can be work that nobody has reviewed, so the site treats it as hostile:

- **No way out.** The namespace has no egress rule at all, DNS included. The init
  container `no-egress` tries DNS, the API server and the internet, and the page
  starts only when each one fails.
- **Nothing to take.** No Secret, no database, no service account token. The page
  shows sample results, and fixed drive times from public towns, both from
  `/app/examples` in its image. It never asks the router of the live site.
- **Small.** A quota and limits, because the live site is on the same node.
- **A name outside `tnwks.us`.** The cookie of the sign-in proxy is on
  `.tnwks.us`. A browser would send it to a preview with a name there.

The site uses plain http, because no issuer of the clusters covers the name. The
browser says "Not secure". Enter no real address.

The name does not exist on the internet: `home.arpa` is reserved for home networks
(RFC 8375), and the public DNS says that there is no such name. The record is
`wsl02_ski_preview` in `dns-sites.tf`. The public tunnel sends only names of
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
kubectl -n ski-preview get pod
kubectl -n ski-preview logs deploy/ski-preview -c no-egress
```
