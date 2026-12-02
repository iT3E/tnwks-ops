"""00 Banner: the README's header image, hand-drawn like the views below it."""
from coe_draw import measure, tokens as T

from _style import view

v = view("00", "Banner")
v.layers["front"] = [e for e in v.layers["front"] if "heading" not in e["groupIds"]]  # a banner has no view heading

W = 1200
TOOLS = [("si:talos", "Talos"), ("si:kubernetes", "Kubernetes"), ("si:cilium", "Cilium"), ("si:flux", "Flux"),
         ("si:renovate", "Renovate"), ("si:terraform", "Terraform"), ("si:ansible", "Ansible"),
         ("si:cloudflare", "Cloudflare"), ("si:githubactions", "Actions"), ("si:mikrotik", "MikroTik")]

with v.scope("nodes", "banner", part="note"):
    v.text(W / 2, 20, "tnwks-ops", size=64, color=T.INK, align="center")
    tw = measure("tnwks-ops", 64, v.font)
    x0, y0 = W / 2 - tw / 2, 106
    v.polyline([(x0 + i * tw / 12, y0 + (4 if i % 2 else -2)) for i in range(13)], stroke=T.ACCENT, sw=3)
    v.text(W / 2, 128, "home operations, as code", size=24, color=T.MUTED, align="center")

    step = 116
    left = W / 2 - step * len(TOOLS) / 2 + (step - 72) / 2
    for i, (icon, name) in enumerate(TOOLS):
        x = left + i * step
        v.rect(x, 196, 72, 72, fill=T.PANEL, stroke=T.LINE, sw=2)
        v.icon(icon, x + 16, 212, 40, T.INK)
        v.text(x + 36, 278, name, size=14, color=T.BODY, align="center")

v.save()
