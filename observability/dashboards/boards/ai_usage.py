"""AI Usage (L2): What do the agents use: tokens, tools, conversations and runs?

The board AI says whether the platform works; this one says what it uses. The
tokens come from the call lines of the model bridge and the series of the model
gateway, the tools from the metrics of the personal agents (docs/apps/agent-platform.md,
"Metrics"), and the conversations and the runs of the workflow agents from their
log lines in Loki.
"""

from __future__ import annotations

from ..design import NO_EVENTS
from ..model import Board, p
from ..queries import selector
from .ai import (
    BRIDGE_TOKENS,
    CALLERS,
    CALLS,
    NO_READING,
    PLAN_RESET,
    PLAN_USED,
    RUN_JOBS,
    TOKENS_IN,
    TOKENS_OUT,
    WEEK,
    by_trust_domain,
    product,
)

WORKFLOWS = 'api_key_alias="agents-workflows"'
# How the bridge served a call: matched, new or rebuilt (vector.yaml, mode_metrics).
BRIDGE_CALLS = "homelab_model_bridge_calls_total"
CACHE_WRITES = "homelab_model_bridge_cache_write_tokens_total"
REBUILT = 'mode="rebuilt"'
# The list price of each kind of token against one new input token. The plan is
# not paid by the token: this ranks what uses it, and is no share of its limit.
WEIGHTS = (("input", 1), ("cache_write", 1.25), ("cache_read", 0.1), ("output", 5))
WORKFLOW_DOMAIN = 'domain="workflows"'
WEEK_SECONDS = 7 * 24 * 3600
NO_RUN_USAGE = ("Unknown: no run in the range wrote a usage line. The workflow agents write it from the release "
                "after 0.16.0")
# Tool use by name, made in Alloy from the histogram of the tool calls.
TOOL_CALLS = "openclaw_tool_calls_total"
TOOL_TIME = "openclaw_tool_time_milliseconds_total"
TOOL_FAILED = 'openclaw_tool_failure!=""'
TOKENS_USED = "openclaw_tokens_total"
COMMANDS = "openclaw_exec_duration_ms_milliseconds_count"


def bridge_tokens(window: str, extra: str = "", name: str = BRIDGE_TOKENS) -> str:
    """The increase of a counter of the bridge in a window; its label domain is the trust domain."""
    return by_trust_domain(f"increase({selector(name, extra)}[{window}])", "domain", "(.+)")


def weighted_tokens(window: str) -> str:
    """The tokens of each trust domain, each kind by its list price against new input (WEIGHTS)."""
    return " + ".join(
        f"{weight} * sum by (k8s_cluster, trust_domain) ({bridge_tokens(window, 'token=' + chr(34) + kind + chr(34))})"
        for kind, weight in WEIGHTS)


def failed_tools(window: str, by: str) -> str:
    return product(TOOL_CALLS, window, by, TOOL_FAILED)


def conversations(field: str) -> str:
    """LogQL: the conversations with the most of a token count of the call lines of the bridge."""
    return (f'topk(15, sum by (domain, conversation) (sum_over_time({{namespace="ai",app="model-bridge"}}'
            ' |= "cache_write_tokens" | json m="message" | line_format "{{.m}}"'
            f' | json domain="domain", conversation="conversation", n="{field}" | unwrap n | __error__="" [$__range])))')


def run_usage(field: str, by: str = "agent") -> str:
    """LogQL: a number of the usage line that each run of a workflow agent writes."""
    return (f'sum by ({by}) (sum_over_time({{namespace="agents-workflows",app="workflow-run"}}'
            ' |= "workflow-run-usage: " | json m="message" | line_format "{{.m}}"'
            ' | pattern "<_>workflow-run-usage: <u>" | line_format "{{.u}}"'
            f' | json agent="agent", run="run_key", n="{field}" | unwrap n | __error__="" [$__range]))')


def board() -> Board:
    return Board("tnwks-ai-usage", "AI Usage", "ai", "l2",
              "What do the agents use: which trust domain, conversation, run and tool takes the tokens, and what fails?", {
            "Tokens": [
                p("Week on pace for",
                  f"max({selector(PLAN_USED, WEEK)}) / clamp_min(1 - (max({selector(PLAN_RESET, WEEK)}) - time()) / {WEEK_SECONDS}, 0.05)",
                  "percentunit",
                  "Where the weekly window of the plan ends if its use goes on as it did since the window started. Over "
                  "100% the calls stop before the reset (alert ModelPlanPaceHigh). In the first day it moves a lot.",
                  "stat", empty=NO_READING),
                p("Input written by rebuilds",
                  f"sum(increase({selector(CACHE_WRITES, REBUILT)}[$__range])) / (sum(increase({selector(CACHE_WRITES)}[$__range])) > 0)",
                  "percentunit",
                  "The share of the cache writes that a rebuilt conversation made. The bridge rebuilds a conversation when "
                  "the live one is gone or no longer fits the request, and then the whole context is written again.",
                  "stat", empty=NO_EVENTS),
                p("Weighted tokens by trust domain", f"sort_desc({weighted_tokens('$__range')})", "short",
                  "Which trust domain uses the plan most: each kind of token by its list price against new input (new input 1, "
                  "cache write 1.25, cache read 0.1, output 5). An estimate to rank by, not a share of the limit and not money.",
                  "table", column="Weighted tokens", empty=NO_EVENTS, role="status"),
                p("Model tokens in the range",
                  f"sum by (k8s_cluster, trust_domain, token) ({bridge_tokens('$__range')}) > 0",
                  "short",
                  "The tokens of the calls through the bridge in the selected range, by trust domain and kind: input, output, "
                  "cache_read (context read again, the cheapest kind) and cache_write (new context). A restart of the log agent "
                  "starts the count again; the increase still counts across it.",
                  "table", column="Tokens", empty=NO_EVENTS, role="status"),
                p("New context written", f"sum by (k8s_cluster, trust_domain) ({bridge_tokens('1h', 'token=~' + chr(34) + 'input|cache_write' + chr(34))})",
                  "short", "The new input tokens of the hour before each point, cache writes included, by trust domain.",
                  empty=NO_EVENTS),
                p("Context read again", f"sum by (k8s_cluster, trust_domain) ({bridge_tokens('1h', 'token=' + chr(34) + 'cache_read' + chr(34))})",
                  "short", "The tokens of the hour before each point that came from the cache, by trust domain.", empty=NO_EVENTS),
                p("Output written", f"sum by (k8s_cluster, trust_domain) ({bridge_tokens('1h', 'token=' + chr(34) + 'output' + chr(34))})",
                  "short", "The output tokens of the hour before each point, by trust domain.", empty=NO_EVENTS),
                p("Context of a model call",
                  f'sum by (k8s_cluster, api_key_alias) (increase({selector(TOKENS_IN, CALLERS)}[1h])) / (sum by (k8s_cluster, api_key_alias) (increase({selector(CALLS, CALLERS)}[1h])) > 0)',
                  "short", "The mean input tokens of one call in the hour before each point, cached ones included, by key.",
                  empty=NO_EVENTS),
                p("Calls by conversation mode",
                  f"sum by (k8s_cluster, trust_domain, mode) ({bridge_tokens('$__range', name=BRIDGE_CALLS)}) > 0", "short",
                  "How the bridge served the calls: matched went on in a live conversation, new started one, rebuilt had to send "
                  "the whole context again.", "table", column="Calls", empty=NO_EVENTS),
                p("Cache writes by conversation mode",
                  f"sum by (k8s_cluster, trust_domain, mode) ({bridge_tokens('1h', name=CACHE_WRITES)})", "short",
                  "The tokens written to the cache in the hour before each point, by trust domain and conversation mode.",
                  empty=NO_EVENTS),
                p("Tokens by agent and channel",
                  product(TOKENS_USED, "$__range", "openclaw_agent, openclaw_channel", 'openclaw_token="total"') + " > 0",
                  "short",
                  "The tokens of the personal agents by agent and the channel of the turn, as the product counts them. unknown "
                  "is a turn with no channel, such as a scheduled or a woken one.",
                  "table", column="Tokens", empty=NO_EVENTS),
            ],
            "Workflow agents": [
                p("Model calls of the workflow agents", f"sum(increase({selector(CALLS, WORKFLOWS)}[$__range]))", "short",
                  "The calls with the key of the workflow agents in the range. Most runs of the merge check make none.",
                  "stat", empty=NO_EVENTS),
                p("Tokens of the workflow agents",
                  f"sum(increase({selector(TOKENS_IN, WORKFLOWS)}[$__range])) + sum(increase({selector(TOKENS_OUT, WORKFLOWS)}[$__range]))",
                  "short", "The input and output tokens with the key of the workflow agents in the range. Over 5 million in a day "
                  "alerts (WorkflowModelUseHigh).", "stat", empty=NO_EVENTS),
                p("Workflow tokens by agent", run_usage("total_tokens"), "short",
                  "The tokens of each workflow agent in the range, from the usage line of each run.",
                  "table", column="Tokens", empty=NO_RUN_USAGE, sort="desc", logs=True, role="status"),
                p("Workflow model calls by agent", run_usage("model_calls"), "short",
                  "The model calls of each workflow agent in the range, from the usage line of each run.",
                  "table", column="Calls", empty=NO_RUN_USAGE, sort="desc", logs=True, role="status"),
                p("Runs with the most tokens", f'topk(15, {run_usage("total_tokens", "agent, run")})', "short",
                  "The 15 runs that used the most tokens in the range.",
                  "table", column="Tokens", empty=NO_RUN_USAGE, sort="desc", logs=True),
                p("Workflow tokens by kind",
                  f"sum by (k8s_cluster, token) (increase({selector(BRIDGE_TOKENS, WORKFLOW_DOMAIN)}[$__range])) > 0", "short",
                  "The tokens of the workflow agents by kind. A cache_write with no cache_read is context that is written and "
                  "never used again.", "table", column="Tokens", empty=NO_EVENTS),
                p("Workflow tokens per day", f"sum by (k8s_cluster, api_key_alias) (increase({selector(TOKENS_IN, WORKFLOWS)}[1d])) + sum by (k8s_cluster, api_key_alias) (increase({selector(TOKENS_OUT, WORKFLOWS)}[1d]))",
                  "short", "The input and output tokens of the 24 hours before each point.", empty=NO_EVENTS),
                p("Slowest kept runs",
                  f'topk(10, max by (k8s_cluster, job_name) ({selector("kube_job_status_completion_time", RUN_JOBS)} - {selector("kube_job_status_start_time", RUN_JOBS)}))',
                  "s", "The longest run Jobs that Kubernetes still keeps, from start to end.",
                  "table", column="Time", empty="None: no finished run Job is kept", sort="desc"),
            ],
            "Tool calls": [
                p("Calls by tool", product(TOOL_CALLS, "$__range", "openclaw_tool") + " > 0", "short",
                  "The tool calls of the personal agents in the range. The tools of one MCP server count as one (github, flux, "
                  "cluster), and other is a tool with no name of its own here. exec counts a Code Mode cell and the command in it.",
                  "table", column="Calls", empty=NO_EVENTS, sort="desc", role="status"),
                p("Failed calls by tool and reason", failed_tools("$__range", "openclaw_tool, openclaw_tool_failure") + " > 0", "short",
                  "The tool calls that failed in the range. tool_result_error: the tool answered with an error; tool_preparation: "
                  "the call never started; other: stopped, or refused by an approval.",
                  "table", column="Failures", empty=NO_EVENTS, sort="desc", role="status"),
                p("Tool calls over time", product(TOOL_CALLS, "1h", "openclaw_tool") + " > 0", "short",
                  "The tool calls of the hour before each point, by tool.", empty=NO_EVENTS),
                p("Share of tool calls that failed",
                  f'{failed_tools("1h", "openclaw_tool")} / ({product(TOOL_CALLS, "1h", "openclaw_tool")} > 0)', "percentunit",
                  "The failed calls of the hour before each point, as a share of the calls of each tool.", empty=NO_EVENTS),
                p("Mean time of a tool call",
                  f'{product(TOOL_TIME, "$__range", "openclaw_tool")} / ({product(TOOL_CALLS, "$__range", "openclaw_tool")} > 0)', "ms",
                  "The mean time of one call of each tool in the range. pause waits on purpose.",
                  "table", column="Mean time", empty=NO_EVENTS, sort="desc"),
                p("Sandbox commands by outcome", product(COMMANDS, "$__range", "openclaw_exec_target, openclaw_outcome") + " > 0", "short",
                  "The commands that ran in the sandbox of an agent in the range, by outcome.",
                  "table", column="Commands", empty=NO_EVENTS),
            ],
            "Conversations": [
                p("Conversations with the most new context", conversations("cache_write_tokens"), "short",
                  "The 15 conversations that wrote the most tokens to the cache in the range, from the call lines of the bridge. "
                  "The name is the id of the bridge, not of a chat. It reads logs: a range over a day is slow.",
                  "table", column="Tokens", empty=NO_EVENTS, sort="desc", logs=True),
                p("Conversations with the most output", conversations("output_tokens"), "short",
                  "The 15 conversations with the most output tokens in the range, from the call lines of the bridge. "
                  "It reads logs: a range over a day is slow.",
                  "table", column="Tokens", empty=NO_EVENTS, sort="desc", logs=True),
            ],
    }, "AI", sections=True)
