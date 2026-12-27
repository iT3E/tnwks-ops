// One diagnostic run of "policy check" of OpenClaw 2026.12.21 on the config of
// the household pod. The step policy-check failed there with error/cli_error
// and passes in CI (tnwks-ops 3362 and 3364). policy-check.sh never prints the
// text of an error, so this script prints it masked. It always exits 0, so a
// result raises no alert. The first run (3365) passed on three variants, but it
// kept an empty memory-core entry and did not have the network rules, the shared
// process namespace and the 64Mi /tmp of the pod. This run has them.
import { spawnSync } from "node:child_process";
import fs from "node:fs";

const SRC = process.env.DIAG_CONFIG_DIR || "/home/node/config";
const TMP = process.env.DIAG_TMP || "/tmp";
const APP = process.env.DIAG_APP || "/app/openclaw.mjs";
const PORT = "openclaw-port.json";
const SCOPES = "identity-scopes.json";

// The names in the scopes file are private: each is masked word for word,
// beside addresses, URLs with a login, long ids and long numbers.
const names = new Set();
const collect = (o) => {
  if (o && typeof o === "object") {
    for (const [k, v] of Object.entries(o)) {
      if (!Array.isArray(o)) names.add(k);
      collect(v);
    }
  }
};
try { collect(JSON.parse(fs.readFileSync(SRC + "/" + SCOPES, "utf8"))); } catch { /* reported by the run */ }

export function mask(text) {
  let t = String(text);
  for (const n of [...names].sort((a, b) => b.length - a.length)) if (n.length > 2) t = t.replaceAll(n, "<name>");
  return t
    .replace(/[a-z][a-z0-9+.-]*:\/\/[^\s\/@]*@[^\s"']*/gi, "<url>")
    .replace(/[^\s@"'<>]+@[^\s@"'<>]+/g, "<address>")
    .replace(/[A-Za-z0-9_-]{32,}/g, "<id>")
    .replace(/\d{5,}/g, "<number>");
}

const HOLD_MS = Number(process.env.DIAG_HOLD_MS ?? 2 * 60 * 60 * 1000);
const HOME = TMP + "/home";
const STATE = TMP + "/state";
const COPY = TMP + "/config";

const wipe = () => { for (const d of [HOME, STATE, COPY]) fs.rmSync(d, { recursive: true, force: true }); };
const copy = (change) => {
  fs.mkdirSync(COPY, { recursive: true });
  for (const f of [PORT, SCOPES]) fs.copyFileSync(SRC + "/" + f, COPY + "/" + f);
  const c = JSON.parse(fs.readFileSync(COPY + "/" + PORT, "utf8"));
  change(c.plugins.entries);
  fs.writeFileSync(COPY + "/" + PORT, JSON.stringify(c));
  return COPY;
};
// The config of 3362, which failed: no memory-core entry at all.
const failed = () => copy((e) => { delete e["memory-core"]; });
// A connection to nowhere: it only shows if the check wants the variable set.
const nowhere = { OPENCLAW_DATABASE_DSN: ["postgresql:", "", "127.0.0.1:9", "none"].join("/") };

// Each variant starts with an empty home and state, but "again" keeps both, as
// the second try of policy-check.sh does.
const variants = [
  ["failed-config", failed, {}],
  ["failed-config-again", failed, {}],
  ["failed-config-connection-set", failed, nowhere],
  ["failed-config-stand-in-scopes", () => {
    const dir = failed();
    fs.writeFileSync(dir + "/" + SCOPES, JSON.stringify({ ["adult1" + "@" + "example.invalid"]: ["operator.admin"] }));
    return dir;
  }, {}],
  ["empty-memory-core", () => copy((e) => { e["memory-core"] = { config: {} }; }), {}],
  ["mounted", () => SRC, {}],
];

for (const [name, config, extra] of variants) {
  const line = { diag: "policy-check", variant: name };
  try {
    if (!name.endsWith("-again")) wipe();
    const dir = config();
    const started = Date.now();
    const r = spawnSync("timeout", ["120", process.execPath, APP, "policy", "check", "--agent", "coordinator", "--json"], {
      encoding: "utf8",
      env: { ...process.env, ...extra, HOME, OPENCLAW_STATE_DIR: STATE, OPENCLAW_CONFIG_PATH: dir + "/" + PORT },
    });
    line.exit = r.status;
    line.signal = r.signal;
    line.ms = Date.now() - started;
    try {
      const o = JSON.parse(r.stdout);
      line.ok = o.ok;
      line.findings = [...new Set((o.findings || []).map((f) => f.checkId))];
      if (o.error) line.error = { type: o.error.type, message: mask(o.error.message).slice(0, 1200) };
    } catch { line.stdout = mask(r.stdout).slice(-600); }
    if (r.status !== 0) line.stderr = mask(r.stderr).slice(-1500);
  } catch (e) { line.failed = mask(e.message).slice(0, 400); }
  console.log(JSON.stringify(line));
}
wipe();
console.log(JSON.stringify({ diag: "policy-check", done: true }));
// The log goes with the pod, so the pod stays for a while.
if (HOLD_MS > 0) setTimeout(() => {}, HOLD_MS);
