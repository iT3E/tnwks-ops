// One diagnostic run of "policy check" of OpenClaw 2026.12.21 on the config of
// the household pod. The step policy-check failed there with error/cli_error
// and passes in CI (tnwks-ops 3362 and 3364). policy-check.sh never prints the
// text of an error, so this script prints it masked. It always exits 0, so a
// result raises no alert.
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

const edit = (dir, change) => {
  fs.mkdirSync(dir, { recursive: true });
  for (const f of [PORT, SCOPES]) fs.copyFileSync(SRC + "/" + f, dir + "/" + f);
  const c = JSON.parse(fs.readFileSync(dir + "/" + PORT, "utf8"));
  delete c.plugins?.entries?.["memory-core"]?.config?.dreaming;
  change(c, dir);
  fs.writeFileSync(dir + "/" + PORT, JSON.stringify(c));
  return dir;
};
const nothing = () => {};
// A connection to nowhere: it only shows if the check wants the variable set.
const nowhere = { OPENCLAW_DATABASE_DSN: ["postgresql:", "", "127.0.0.1:9", "none"].join("/") };

const variants = [
  // As the pod runs it, with the config of today.
  ["mounted", () => SRC, {}],
  // The config that failed: no Dreaming.
  ["no-dreaming", (d) => edit(d, nothing), {}],
  ["no-dreaming-connection-set", (d) => edit(d, nothing), nowhere],
  ["no-dreaming-no-database", (d) => edit(d, (c) => { delete c.database; }), {}],
  ["no-dreaming-stand-in-scopes",
    (d) => edit(d, (c, dir) => fs.writeFileSync(dir + "/" + SCOPES,
      JSON.stringify({ ["adult1" + "@" + "example.invalid"]: ["operator.admin"] }))), {}],
];

for (const [name, config, extra] of variants) {
  const base = TMP + "/" + name;
  const line = { diag: "policy-check", variant: name };
  try {
    fs.mkdirSync(base, { recursive: true });
    const dir = config(base + "/config");
    const started = Date.now();
    const r = spawnSync(process.execPath, [APP, "policy", "check", "--agent", "coordinator", "--json"], {
      encoding: "utf8", timeout: 120000,
      env: { ...process.env, ...extra, HOME: base + "/home", OPENCLAW_STATE_DIR: base + "/state",
        OPENCLAW_CONFIG_PATH: dir + "/" + PORT },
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
console.log(JSON.stringify({ diag: "policy-check", done: true }));
