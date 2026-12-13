// stub-model: the stand-in model of the scratch test (effort 0017, task 5.0;
// scratch-test.sh). OpenAI chat completions, on 127.0.0.1 only. In a turn
// that offers the ls tool it asks for ls with no arguments (the workspace
// root) once; when the turn holds a tool result it ends the turn with "done".
// It never asks for any other tool. Each request is one JSON line in
// STUB_LOG: the tool names offered, the reply, and the tool result text.
import { appendFileSync } from "node:fs";
import { createServer } from "node:http";

const port = Number(process.env.STUB_PORT || 18790);
const logFile = process.env.STUB_LOG || "/work/stub.jsonl";
let n = 0;

const asText = (c) =>
  typeof c === "string"
    ? c
    : Array.isArray(c)
      ? c.map((p) => (typeof p === "string" ? p : (p?.text ?? JSON.stringify(p)))).join("\n")
      : c == null
        ? ""
        : JSON.stringify(c);

export function decide(body) {
  const tools = (Array.isArray(body.tools) ? body.tools : [])
    .map((t) => t?.function?.name ?? t?.name)
    .filter(Boolean);
  const messages = Array.isArray(body.messages) ? body.messages : [];
  const results = messages.filter((m) => m?.role === "tool").map((m) => asText(m.content));
  if (results.length > 0) {
    return { tools, results, reply: "done", message: { content: "done" }, finish: "stop" };
  }
  if (tools.includes("ls")) {
    const call = { id: "call_ls_" + n, type: "function", function: { name: "ls", arguments: "{}" } };
    return { tools, results, reply: "ls", message: { tool_calls: [call] }, finish: "tool_calls" };
  }
  return { tools, results, reply: "no-ls", message: { content: "no ls tool" }, finish: "stop" };
}

function send(res, stream, message, finish) {
  const id = "stub-" + n;
  const created = Math.floor(Date.now() / 1000);
  const usage = { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 };
  if (!stream) {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(
      JSON.stringify({
        id,
        object: "chat.completion",
        created,
        model: "stub-1",
        choices: [{ index: 0, message: { role: "assistant", content: message.content ?? null, ...message }, finish_reason: finish }],
        usage,
      }),
    );
    return;
  }
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  const chunk = (delta, reason, extra = {}) =>
    res.write(
      "data: " +
        JSON.stringify({ id, object: "chat.completion.chunk", created, model: "stub-1", choices: [{ index: 0, delta, finish_reason: reason }], ...extra }) +
        "\n\n",
    );
  if (message.tool_calls) {
    chunk({ role: "assistant", tool_calls: message.tool_calls.map((c, index) => ({ index, ...c })) }, null);
  } else {
    chunk({ role: "assistant", content: message.content }, null);
  }
  chunk({}, finish);
  chunk({}, null, { choices: [], usage });
  res.end("data: [DONE]\n\n");
}

createServer((req, res) => {
  if (req.method !== "POST") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(req.url.endsWith("/models") ? JSON.stringify({ object: "list", data: [{ id: "stub-1", object: "model" }] }) : "{\"ok\":true}");
    return;
  }
  let raw = "";
  req.on("data", (d) => {
    raw += d;
  });
  req.on("end", () => {
    n += 1;
    let body = {};
    try {
      body = JSON.parse(raw || "{}");
    } catch {
      body = {};
    }
    const d = decide(body);
    const line = {
      n,
      path: req.url,
      stream: body.stream === true,
      tools: d.tools,
      reply: d.reply,
      toolResult: d.results.length ? d.results.join("\n").slice(0, 4000) : null,
    };
    appendFileSync(logFile, JSON.stringify(line) + "\n");
    send(res, body.stream === true, d.message, d.finish);
  });
}).listen(port, "127.0.0.1");
