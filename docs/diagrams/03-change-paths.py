"""03 Change paths: what checks each kind of change on the PR, and what applies it on merge."""
from _style import view

v = view("03", "Change paths: checked on the PR, applied on merge",
         "No central deploy step. The system that owns each layer checks it and applies it.")

H = 84
X = [280, 740, 1220]  # the check, what applies it, where it lands
W = [300, 320, 300]

lanes = v.lanes([
    ("k8s", "Kubernetes", "kubernetes/", "part"),
    ("tf", "Terraform", "infrastructure/terraform/", "part"),
    ("ans", "Ansible", "infrastructure/ansible/", "part"),
    ("talos", "Talos", "talos/", "part"),
], w=1560, h=110, gap=16, head=220)

ROWS = [
    ("Render and diff", "both clusters; images exist", "Flux", "reconciles both clusters", "si:flux",
     "Both clusters", "homelab-wsl, homelab-wsl-02", "si:kubernetes", "flow"),
    ("terraform plan", "each root, posted to the PR", "CI apply", "Terraform Cloud or a site runner", "si:terraform",
     "Cloud and network", "AWS, Cloudflare, MikroTik, UniFi", "cloud", "flow"),
    ("check --diff", "against each host", "Site runner", "applies; nightly drift check", "si:ansible",
     "Hosts", "Windows hosts, WSL distros", "monitor", "flow"),
    ("Patch tests", "the config Ansible reads", "talosctl", "apply-config, by hand", "si:talos",
     "Talos nodes", "machine config", "server", "conditional"),
]

for lane, (c_t, c_d, a_t, a_d, a_g, t_t, t_d, t_g, kind) in zip(lanes, ROWS):
    i = lane.id
    check = v.node(f"{i}-check", c_t, c_d, role="check", glyph="shield-check", at=lane.at(X[0], H), w=W[0], h=H)
    apply = v.node(f"{i}-apply", a_t, a_d, glyph=a_g, dashed=kind == "conditional", at=lane.at(X[1], H), w=W[1], h=H)
    target = v.node(f"{i}-target", t_t, t_d, role="outside", glyph=t_g, at=lane.at(X[2], H), w=W[2], h=H)
    v.connect(check, apply, "on merge", kind=kind)
    v.connect(apply, target)

v.legend(check="Checks on the PR, change nothing", part="What applies it", outside="What gets changed",
         conditional="By hand: merging does not reach a node", dashed="Run by hand",
         flow="Runs next", cols=3)
v.save()
