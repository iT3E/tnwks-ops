// Calls one tool of the scratch gateway over /tools/invoke on loopback.
// Usage: node /scratch/invoke.mjs <tool> '<args as JSON>'
// exec is not reachable here: it is on the default deny list of the endpoint.
import { readFileSync } from "node:fs";

const [tool, args = "{}"] = process.argv.slice(2);
if (!tool) {
  console.error("usage: invoke.mjs <tool> '<args as JSON>'");
  process.exit(2);
}
const key = readFileSync("/scratch-run/key", "utf8").trim();
const res = await fetch("http://127.0.0.1:18789/tools/invoke", {
  method: "POST",
  headers: { authorization: "Bearer " + key, "content-type": "application/json" },
  body: JSON.stringify({ tool, args: JSON.parse(args), sessionKey: "main" }),
});
console.log(res.status, await res.text());
process.exit(res.ok ? 0 : 1);
