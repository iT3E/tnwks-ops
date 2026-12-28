"""Temporary: measure the size of the GHCR images that tnwks-ops names. Never merged."""
import os, re, sys, pathlib
FULL = re.compile(r"ghcr\.io/[a-z0-9][A-Za-z0-9._/-]*(?::[A-Za-z0-9_][A-Za-z0-9._-]*)?(?:@sha256:[0-9a-f]{64})?")
def refs_of(root):
    out = set()
    for base in ("kubernetes", "talos", "infrastructure"):
        for p in pathlib.Path(root, base).rglob("*"):
            if p.suffix not in (".yaml", ".yml", ".j2", ".json") or not p.is_file(): continue
            try: L = p.read_text().split("\n")
            except (UnicodeDecodeError, OSError): continue
            for i, l in enumerate(L):
                if l.lstrip().startswith("#"): continue
                for m in FULL.findall(l):
                    if "@" in m or ":" in m: out.add(m)
                r = re.match(r"\s*(?:- )?(?:repository|image|name): *[\"']?([a-z0-9][A-Za-z0-9._/-]+)[\"']? *(?:#.*)?$", l)
                if not r or "/" not in r.group(1): continue
                near = "\n".join(L[max(0, i - 4):i + 6]); name = r.group(1)
                if not name.startswith("ghcr.io/"):
                    if not re.search(r"registry: *[\"']?ghcr\.io", near): continue
                    name = "ghcr.io/" + name
                t = re.search(r"\n\s*(?:tag|newTag|version): *[\"']?([A-Za-z0-9_][A-Za-z0-9._-]*(?:@sha256:[0-9a-f]{64})?)", near)
                g = re.search(r"\n\s*digest: *[\"']?(sha256:[0-9a-f]{64})", near)
                if t or g: out.add(name + (":" + t.group(1) if t else "") + ("@" + g.group(1) if g and not (t and "@" in t.group(1)) else ""))
    return out

import json, subprocess, tempfile, urllib.request, urllib.error
EXTRA = """
ghcr.io/cloudnative-pg/postgresql:17.12-202612070809-standard-trixie@sha256:034bc0737e924b25221dacf499905f5775f4a5bcfc97e39558180bfad345b758
ghcr.io/cloudnative-pg/cloudnative-pg:1.30.1
ghcr.io/cloudnative-pg/plugin-barman-cloud-sidecar:v0.16.0
ghcr.io/nvidia/openshell/gateway:0.1.8
ghcr.io/cloudnative-pg/postgresql:18.6-system-trixie
ghcr.io/cloudnative-pg/plugin-barman-cloud:v0.16.0
ghcr.io/toboshii/hajimari:v0.3.1
ghcr.io/weaveworks/wego-app:v0.38.0
ghcr.io/philosowaffle/peloton-to-garmin:console-v6.1.0@sha256:9cba234cac029a05439439f474c61a848b5a4f67f4f7f81b602bab88210ebd3b
ghcr.io/home-operations/kopiur-controller@sha256:7c650f21264053bb8bc3954d1d4a468eaff0752273fa6b1a9b1728830beac6b1
ghcr.io/home-operations/kopiur-webhook@sha256:6eb19d6e1c61545bb6a0ee0074a4f91a6889e82c4d53876b3fd54cbac128e6fe
ghcr.io/stakater/reloader:v1.4.24
ghcr.io/home-operations/tuppr@sha256:e24531908534c1c5c850ea08220bcfd6b6649d489cc082f13c4e9c8d3971156b
ghcr.io/actions/gha-runner-scale-set-controller:0.15.1
ghcr.io/siderolabs/talos:v1.14.6
ghcr.io/siderolabs/kubelet:v1.37.2
""".split()
ACCEPT = ", ".join(["application/vnd.oci.image.index.v1+json", "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json", "application/vnd.docker.distribution.manifest.v2+json"])
tokens = {}
def get(url, headers):
    for n in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 429): raise
        except OSError: pass
    raise OSError("no answer")
def manifest(name, ref):
    if name not in tokens: tokens[name] = get("https://ghcr.io/token?service=ghcr.io&scope=repository:%s:pull" % name, {})["token"]
    return get("https://ghcr.io/v2/%s/manifests/%s" % (name, ref), {"Authorization": "Bearer " + tokens[name], "Accept": ACCEPT})
cache = {}
def blobs(ref):
    if ref in cache: return cache[ref]
    rest = ref[len("ghcr.io/"):]; path, _, dig = rest.partition("@")
    name, tag = path, ""
    if ":" in path.rsplit("/", 1)[-1]: name, tag = path.rsplit(":", 1)
    try:
        m = manifest(name.lower(), dig or tag)
        if "manifests" in m:
            c = [x for x in m["manifests"] if x.get("platform", {}).get("architecture") == "amd64" and x["platform"].get("os") == "linux"]
            m = manifest(name.lower(), c[0]["digest"])
        cache[ref] = {b["digest"]: b["size"] for b in m["layers"] + [m["config"]]}
    except Exception as e: cache[ref] = "%s %s" % (type(e).__name__, getattr(e, "code", ""))
    return cache[ref]
def total(refs):
    u, each, bad = {}, {}, []
    for r in sorted(refs):
        b = blobs(r)
        if isinstance(b, str): bad.append((r, b)); continue
        each[r] = sum(b.values()); u.update(b)
    return u, each, bad
MB = 1e6
now = refs_of(sys.argv[1]) | set(EXTRA)
u, each, bad = total(now)
s = sorted(each.values())
print("RESULT now refs=%d ok=%d failed=%d sum_mb=%d unique_mb=%d blobs=%d mean_mb=%d median_mb=%d parts8mb=%d" % (len(now), len(each), len(bad),
      sum(s) / MB, sum(u.values()) / MB, len(u), sum(s) / len(s) / MB, s[len(s) // 2] / MB, sum(max(1, -(-x // (8 * 1024 * 1024))) for x in u.values())))
for r, v in sorted(each.items(), key=lambda x: -x[1])[:10]: print("TOP %6d MB %s" % (v / MB, r.split("@")[0]))
for r, e in bad: print("FAILED", e, r.split("@")[0])
seen = {}
for w in range(12, -1, -1):
    c = subprocess.check_output(["git", "-C", sys.argv[1], "rev-list", "-1", "--before=%d.weeks.ago" % w, "HEAD"], text=True).strip()
    if not c: print("WEEK -%d no commit" % w); continue
    with tempfile.TemporaryDirectory() as t:
        a = subprocess.Popen(["git", "-C", sys.argv[1], "archive", c, "kubernetes", "infrastructure"], stdout=subprocess.PIPE)
        subprocess.check_call(["tar", "-x", "-C", t], stdin=a.stdout); x, e2, b2 = total(refs_of(t))
    new = {k: v for k, v in x.items() if k not in seen}; seen.update(x)
    print("WEEK -%d refs=%d failed=%d unique_mb=%d new_mb=%d union_mb=%d" % (w, len(e2), len(b2), sum(x.values()) / MB, sum(new.values()) / MB, sum(seen.values()) / MB))
