"""01 GitOps: every change starts as a pull request, and main drives every layer."""
from _style import main_repo, view

v = view("01", "GitOps: every change starts as a pull request",
         "main is the source of truth. Flux, Terraform and Ansible apply it, each to its own layer.")

ROWS = [140, 300, 460]  # top of each row
H = 100
X_PR, X_CI, X_MAIN, X_APPLY, X_TARGET = 250, 540, 860, 1100, 1340

owner = v.figure("owner", "person", "The owner", "writes the change", role="person", at=(40, ROWS[0] + 10))
renovate = v.node("renovate", "Renovate", "bumps versions", role="agent", glyph="si:renovate",
                  at=(10, ROWS[2]), w=200, h=H)

pr = v.node("pr", "Pull request", "one change", glyph="git-pull-request", at=(X_PR, ROWS[1]), w=200, h=H)
ci = v.node("ci", "CI checks", "secrets, privacy, renders, plans", role="check", glyph="si:githubactions",
            at=(X_CI, ROWS[1]), w=230, h=H)
main = main_repo(v, at=(X_MAIN, ROWS[0]), h=ROWS[2] + H - ROWS[0], w=170)

flux = v.node("flux", "Flux", "reconciles", glyph="si:flux", at=(X_APPLY, ROWS[0]), w=190, h=H)
tf = v.node("terraform", "Terraform", "plan, apply", glyph="si:terraform", at=(X_APPLY, ROWS[1]), w=190, h=H)
ansible = v.node("ansible", "Ansible", "check, run", glyph="si:ansible", at=(X_APPLY, ROWS[2]), w=190, h=H)

clusters = v.node("clusters", "Two clusters", "homelab-wsl, homelab-wsl-02", role="outside", glyph="si:kubernetes",
                  at=(X_TARGET, ROWS[0]), w=250, h=H)
cloud = v.node("cloud", "Cloud and network", "Cloudflare, AWS, GitHub, MikroTik, UniFi", role="outside", glyph="cloud",
               at=(X_TARGET, ROWS[1]), w=250, h=H)
hosts = v.node("hosts", "Hosts", "Windows, WSL distros", role="outside", glyph="monitor",
               at=(X_TARGET, ROWS[2]), w=250, h=H)

v.connect(owner, pr, "opens")
v.connect(renovate, pr, "opens")
v.connect(pr, ci, "runs")
v.connect(ci, main, "merges", enter="left:0.5")
v.connect(main, flux, enter="left", exit="right:0.13")
v.connect(main, tf, enter="left", exit="right:0.5")
v.connect(main, ansible, enter="left", exit="right:0.87")
v.connect(flux, clusters)
v.connect(tf, cloud)
v.connect(ansible, hosts)

v.legend(person="The owner", agent="A bot", check="Checks that change nothing", part="The repo and its tools",
         outside="What gets changed", cols=5)
v.save()
