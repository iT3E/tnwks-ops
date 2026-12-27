#!/bin/sh
# Does a new and a compacted session of this OpenClaw get the HTTP 400 of
# openclaw issue 228360? One private gateway on loopback, no sandbox, a state
# of its own. Each step logs one line, "OC400 version=<v> step=<s> result=...".
set -u
V="$1"
say() { echo "OC400 version=$V $*"; }
oc() { node /app/openclaw.mjs "$@"; }
mkdir -p /tmp/c /tmp/cfg
export OPENCLAW_STATE_DIR=/home/node/data/state XDG_CACHE_HOME=/home/node/data/state/.cache
export OPENCLAW_CONFIG_PATH=/tmp/cfg/openclaw.json OPENCLAW_NO_AUTO_UPDATE=1 DO_NOT_TRACK=1 OPENCLAW_OFFLINE=1
mkdir -p "$OPENCLAW_STATE_DIR/workspace-lab" "$XDG_CACHE_HOME"
[ -f /home/node/config/AGENTS.md ] && cp /home/node/config/AGENTS.md "$OPENCLAW_STATE_DIR/workspace-lab/AGENTS.md"
OPENCLAW_GATEWAY_TOKEN="$(node -p 'require("crypto").randomBytes(24).toString("hex")')"
export OPENCLAW_GATEWAY_TOKEN
say "step=start build=$(node -p 'require("/app/package.json").version')"

# wait_port <host> <port> <seconds>: 0 when the port accepts a connection.
wait_port() {
  node -e '
    const [host, port, sec] = process.argv.slice(1);
    const end = Date.now() + sec * 1000;
    const again = () => (Date.now() > end ? process.exit(1) : setTimeout(go, 2000));
    const go = () => {
      const s = require("net").connect(+port, host);
      s.setTimeout(3000, () => { s.destroy(); again(); });
      s.on("connect", () => process.exit(0));
      s.on("error", () => { s.destroy(); again(); });
    };
    go();
  ' "$1" "$2" "$3"
}
MH="$(node -p 'new URL(process.env.LITELLM_BASE_URL).hostname')"
MP="$(node -p 'new URL(process.env.LITELLM_BASE_URL).port || 80')"
if ! wait_port "$MH" "$MP" 120; then say "step=network result=error"; exit 0; fi
say "step=network result=ok"

node -e '
  const fs = require("fs");
  const c = JSON.parse(fs.readFileSync("/home/node/config/openclaw.json", "utf8"));
  c.gateway = { mode: "local", bind: "loopback", port: 18789, auth: { mode: "token" }, controlUi: { enabled: false } };
  delete c.talk;
  c.agents.defaults.sandbox = { mode: "off" };
  c.agents.defaults.compaction = { keepRecentTokens: 500 };
  c.plugins.allow = c.plugins.allow.filter(x => x !== "openshell");
  delete c.plugins.load;
  delete c.plugins.entries.openshell;
  fs.writeFileSync("/tmp/cfg/openclaw.json", JSON.stringify(c, null, 2));
' || { say "step=config result=error"; exit 0; }
if install-official-plugins > /tmp/c/plugins.log 2>&1; then say "step=plugins result=ok"
else say "step=plugins result=error $(tail -n 2 /tmp/c/plugins.log | tr '\n' ' ' | cut -c1-400)"; fi
if oc doctor --fix --non-interactive > /tmp/c/doctor.log 2>&1; then say "step=doctor result=ok"
else say "step=doctor result=error $(tail -n 3 /tmp/c/doctor.log | tr '\n' ' ' | cut -c1-400)"; fi

# The key of the model gateway into the auth profile, as the lab agent does.
if printf %s "$LITELLM_API_KEY" | oc models auth paste-api-key --provider litellm --agent lab --profile-id litellm:lab > /tmp/c/key.log 2>&1; then say "step=key result=ok"
else say "step=key result=error $(tail -n 3 /tmp/c/key.log | tr '\n' ' ' | sed 's/sk-[A-Za-z0-9_-]*/sk-***/g' | cut -c1-400)"; fi
oc models auth order set --provider litellm --agent lab litellm:lab > /dev/null 2>&1 || true

oc gateway run > /tmp/c/gw.log 2>&1 &
GW=$!
if ! wait_port 127.0.0.1 18789 180 || ! node -e '
  const end = Date.now() + 120000;
  const again = () => (Date.now() > end ? process.exit(1) : setTimeout(go, 2000));
  const go = () => require("http").get("http://127.0.0.1:18789/readyz", r => { r.resume(); r.statusCode < 400 ? process.exit(0) : again(); }).on("error", again);
  go();
'; then
  say "step=gateway result=error $(tail -n 6 /tmp/c/gw.log | tr '\n' ' ' | cut -c1-900)"
  exit 0
fi
say "step=gateway result=ok"

BAD=0
OTHER=0
# run <step> <command...>: one line with the verdict, from the answer and from
# what the gateway logged meanwhile.
run() {
  s="$1"
  shift
  from=$(wc -l < /tmp/c/gw.log)
  t=$(date -u +%H:%M:%S)
  timeout 300 node /app/openclaw.mjs "$@" > /tmp/c/out 2> /tmp/c/err
  rc=$?
  tail -n "+$((from + 1))" /tmp/c/gw.log > /tmp/c/new
  r=$(RC=$rc node -e '
    const fs = require("fs");
    const rd = f => fs.readFileSync(f, "utf8");
    const out = rd("/tmp/c/out"), all = out + rd("/tmp/c/err") + rd("/tmp/c/new");
    const one = x => x.replace(/\s+/g, " ").replace(/sk-[\w-]+/g, "sk-***").trim();
    let j = null, texts = [], compacted;
    try { j = JSON.parse(out.slice(out.indexOf("{"))); } catch {}
    const walk = x => { if (x && typeof x === "object") { if (Array.isArray(x.payloads)) for (const p of x.payloads) if (p && p.text) texts.push(p.text);
      if (typeof x.compacted === "boolean" && compacted === undefined) compacted = x.compacted; for (const k in x) walk(x[k]); } };
    walk(j);
    const hit = all.match(/.{0,80}(extra usage|third-party apps).{0,120}/i);
    const reply = one(texts.join(" "));
    if (hit) console.log("result=400 " + one(hit[0]));
    else if (process.env.RC !== "0") console.log("result=error rc=" + process.env.RC + " " + one(out + rd("/tmp/c/err")).slice(0, 400) + " ... " + one(all).slice(-400));
    else if (compacted !== undefined) console.log(compacted ? "result=ok compacted=true" : "result=error compacted=false " + one(out).slice(0, 300));
    else if (reply) console.log("result=ok reply=" + reply.slice(0, 80));
    else console.log("result=error no-reply " + one(all).slice(-500));
  ')
  case "$r" in result=ok*) ;; result=400*) BAD=$((BAD + 1)) ;; *) OTHER=$((OTHER + 1)) ;; esac
  say "step=$s at=$t $r"
}
K=agent:lab:oc400
LONG="Here is a list to keep in mind. $(seq -s ' ' -f 'item-%g' 1 700) Reply with the word ok only."
run new-session agent --agent lab --session-key "$K" --message "hi" --json --timeout 240
run second-turn agent --agent lab --session-key "$K" --message "$LONG" --json --timeout 240
run third-turn agent --agent lab --session-key "$K" --message "Name one colour, one word." --json --timeout 240
run compact sessions compact "$K" --agent lab --json
run after-compact agent --agent lab --session-key "$K" --message "hi again" --json --timeout 240
run new-session-2 agent --agent lab --session-key "$K-b" --message "hi" --json --timeout 240
if [ "$BAD" -gt 0 ]; then say "verdict=400 steps_with_400=$BAD other_errors=$OTHER"
elif [ "$OTHER" -gt 0 ]; then say "verdict=INCONCLUSIVE other_errors=$OTHER"
else say "verdict=NO_400"; fi
kill "$GW" 2> /dev/null
wait "$GW" 2> /dev/null
exit 0
