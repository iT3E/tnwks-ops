"""02 Two sites: each cluster is three Talos nodes in Docker, in a WSL2 distro, on a Windows host."""
from _style import both_ways, main_repo, view

v = view("02", "Two sites: Talos in Docker, in WSL2, on Windows",
         "The same manifests from main reach both. Each site has its own bridge, pods and apps.")

NW, NH, NG = 150, 60, 20  # Talos node cards
AH = 70  # apps band
SITE = 820  # how far site 2 sits to the right of site 1


def site(n, x, cluster, pods, bridge, apps, apps_detail, usb=False):
    """One site: the apps over three nodes, in a cluster, in a distro, on a Windows host."""
    s = f"s{n}"
    band = v.node(f"{s}-apps", apps, apps_detail, glyph="layers", align="center", at=(x, 400), w=3 * NW + 2 * NG, h=AH)
    nodes = [v.node(f"{s}-{key}", title, at=(x + i * (NW + NG), 510), w=NW, h=NH)
             for i, (key, title) in enumerate([("cp", "control plane"), ("w1", "worker 1"), ("w2", "worker 2")])]
    k8s = v.container(f"{s}-cluster", f"{cluster}  [{pods}]", around=[band, *nodes], boundary=True, glyph="si:talos")
    distro = v.container(f"{s}-distro", f"WSL2 distro  [{bridge}]", around=[k8s], role="person", glyph="si:docker")
    inside = [distro]
    if usb:
        dev = v.node(f"{s}-usb", "USB devices", "Coral TPU, Z-Wave stick", role="rule", glyph="usb",
                     at=(nodes[2].cx - 140, 690), w=280, h=NH + 10)
        v.connect(dev, nodes[2], "usbipd")
        inside.append(dev)
    return k8s, distro, inside


k1, d1, in1 = site(1, 150, "homelab-wsl", "pods 10.46/16", "bridge 10.5.0.0/24", "Home apps",
                   "Home Assistant, Frigate, Immich", usb=True)
host1 = v.container("host1", "Site 1  [Windows host]", around=in1, glyph="monitor")

k2, d2, in2 = site(2, 150 + SITE, "homelab-wsl-02", "pods 10.44/16", "bridge 10.6.0.0/24", "Platform and media",
                   "monitoring, Jellyfin, Mealie")
host2 = v.container("host2", "Site 2  [Windows host]", around=in2, glyph="monitor")

main = main_repo(v, at=(host1.right + (host2.left - host1.right) / 2 - 110, 110), w=220, h=100)
cf = v.figure("cloudflare", "cloud", "Cloudflare", "public names", role="outside", at=(395, 110), size=56)
lan = v.node("lan", "Home network", "MikroTik router, UniFi access points, VLANs", glyph="si:mikrotik", align="center",
             at=(host1.left, host1.bottom + 90), w=host2.right - host1.left, h=70)

v.connect(main, k1, "Flux pulls", exit="left", enter="top:0.85")
v.connect(main, k2, "Flux pulls", exit="right", enter="top:0.7")
v.connect(cf, k1, "tunnel", enter=f"top:{(cf.cx - k1.left) / k1.w:.3f}")
v.connect(k1, k2, "Cluster Mesh", kind="conditional", exit="right:0.35", enter="left:0.35")
v.connect(lan, host1, "LAN", enter="bottom:0.25")
v.connect(lan, host2, "LAN", enter="bottom:0.25")

v.legend(boundary="A Talos cluster: 1 control plane, 2 workers", part="Node, apps or network",
         rule="Hardware from the Windows host", outside="Outside service", conditional="Being built",
         flow="Config, traffic or a device", cols=3)
v.save()
both_ways(v, "s1-cluster", "s2-cluster")
