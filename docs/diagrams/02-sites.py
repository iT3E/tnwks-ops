"""02 Two sites: peer Talos clusters, one on each WSL2 host, fed from one main."""
from _style import main_repo, view

v = view("02", "Two sites: a Talos cluster on each WSL2 host",
         "Both take the same manifests from main. Each picks its apps and its addresses.")

H = 100
Y_TOP, Y_CLUSTER, Y_APPS = 130, 330, 510
X1, X2 = 110, 920  # left edge of each site's first column
W = 290

main = main_repo(v, at=(690, Y_TOP), h=H, w=220)
cf = v.figure("cloudflare", "cloud", "Cloudflare", "public names, the tunnel", role="outside", at=(130, Y_TOP - 10),
              size=60)

c1 = v.node("wsl", "homelab-wsl", "1 control plane, 2 workers", kind="Talos in Docker", glyph="si:talos",
            at=(X1, Y_CLUSTER), w=W, h=H)
a1 = v.node("apps1", "Home apps", "Home Assistant, Frigate, Immich", kind="primary", glyph="house",
            at=(X1, Y_APPS), w=W, h=H)
usb = v.node("usb", "USB devices", "Coral TPU, Z-Wave stick", role="rule", glyph="usb", at=(X1 + W + 130, Y_APPS),
             w=250, h=H)
site1 = v.container("site1", "Site 1  [WSL2 host]", around=[c1, a1, usb], glyph="monitor")

c2 = v.node("wsl02", "homelab-wsl-02", "1 control plane, 2 workers", kind="Talos in Docker", glyph="si:talos",
            at=(X2, Y_CLUSTER), w=W, h=H)
a2 = v.node("apps2", "Platform and media", "monitoring, Jellyfin, Mealie", kind="primary", glyph="layers",
            at=(X2, Y_APPS), w=W, h=H)
standby = v.node("standby", "Standby", "for site 1's key apps", dashed=True, glyph="refresh-cw",
                 at=(X2 + W + 130, Y_APPS), w=250, h=H)
site2 = v.container("site2", "Site 2  [WSL2 host]", around=[c2, a2, standby], glyph="monitor")

lan = v.node("lan", "Home network", "MikroTik router, UniFi access points, VLANs", glyph="si:mikrotik", align="center",
             at=(site1.left, 720), w=site2.right - site1.left, h=80)

v.connect(main, c1, "Flux pulls", exit="left", enter="top:0.8")
v.connect(main, c2, "Flux pulls", exit="right", enter="top:0.3")
v.connect(cf, c1, "tunnel", enter="top:0.25")
v.connect(c1, c2, "Cilium Cluster Mesh", kind="conditional")
v.connect(c1, a1, "runs")
v.connect(c2, a2, "runs")
v.connect(usb, a1, "usbipd")
v.connect(lan, site1, "LAN", enter="bottom:0.3")
v.connect(lan, site2, "LAN", enter="bottom:0.3")

v.legend(part="Cluster, app or repo", rule="Hardware passed through", outside="Outside service",
         conditional="Being built", dashed="Not live yet",
         flow="Config, traffic or a device", cols=3)
v.save()
