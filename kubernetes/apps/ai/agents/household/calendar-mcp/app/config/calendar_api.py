"""The Calendar API backend of the calendar proxy of the household (tnwks-coe
effort 0014, option B of the owner, 2026-12-21).

A small MCP server: streamable HTTP, stateless, JSON answers, standard
library only. It serves the 5 tools of the route household-calendar with the
tool and argument names of the hosted Calendar MCP server of Google, so G-1 to
G-4, the guidance of the coordinator and the probe stay valid, and it calls
the Calendar API v3 at www.googleapis.com. The hosted server needs form
elicitation for a write to a shared calendar, and OpenClaw can not show it.

The token: the agentgateway proxy in the same pod adds the access token of
the dedicated account to each call (backendAuth gcp, the key file of the
Secret calendar-mcp-google), and this server passes it on to Google. It holds
no secret, reads no file and listens on 127.0.0.1 only: the proxy is its one
client.

Defence in depth, after the gateway and the proxy: no delete tool; an
argument that a tool does not list is refused, so no attendee or guest field
reaches Google; each write sends sendUpdates=none, and a notificationLevel
other than NONE is refused; each event tool needs calendarId (no default to
the primary calendar). It logs one JSON line per call, the tool and the
outcome, never an argument or a result.
"""

import datetime
import http.server
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zoneinfo

API = "https://www.googleapis.com/calendar/v3"
LISTEN = ("127.0.0.1", 8080)
MAX_BODY = 1 << 20
# The guest fields of Google's create_event and update_event (G-2): never
# listed here, and refused by name.
GUEST_FIELDS = ("attendeeEmails", "attendees", "addedAttendeeEmails", "addedAttendees",
                "removedAttendeeEmails", "guestPermissions")
CONTEXT = ssl.create_default_context()
CONTEXT.minimum_version = ssl.TLSVersion.TLSv1_2


class Refused(Exception):
    """A call that this server does not send to Google."""


class GoogleError(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(f"{status} {reason}")
        self.status = status


def text(description: str, **extra) -> dict:
    return {"type": "string", "description": description, **extra}


CALENDAR = text("Required. ID of the calendar: the ID of the family calendar from list_calendars.")
TIME = text("ISO 8601 local time with no UTC offset, for example 2026-04-30T10:00:00. Its zone is "
            "timeZone, else the zone of the calendar.")
ZONE = text("Optional. IANA time zone, for example Europe/Zurich. Default: the zone of the calendar.")
PAGE_SIZE = {"type": "integer", "minimum": 1, "maximum": 250, "description": "Optional. Max results per page "
             "(default 100, max 250)."}
PAGE_TOKEN = text("Optional. The nextPageToken of the previous page.")
EVENT = {
    "summary": text("Title."),
    "description": text("Optional. Description."),
    "location": text("Optional. Location."),
    "startTime": TIME,
    "endTime": text("ISO 8601 local time, the same rules as startTime. With allDay: the day after the last day."),
    "allDay": {"type": "boolean", "description": "Optional. Whole days: startTime on the first day and endTime "
               "on the day after the last day."},
    "timeZone": ZONE,
    "notificationLevel": text("Guests are never notified: NONE only.", enum=["NONE"]),
    "visibility": text("Optional. Visibility of the event.", enum=["default", "public", "private", "confidential"]),
    "colorId": text("Optional. The color ID of the event."),
    "availability": text("Optional. Whether the event blocks time.",
                         enum=["AVAILABILITY_UNSPECIFIED", "AVAILABILITY_BUSY", "AVAILABILITY_FREE"]),
}


def tool(name: str, description: str, properties: dict, required: list, read_only: bool) -> dict:
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties, "required": required,
                            "additionalProperties": False},
            "annotations": {"readOnlyHint": read_only, "destructiveHint": False, "idempotentHint": read_only,
                            "openWorldHint": False}}


TOOLS = [
    tool("create_event", "Create an event on a calendar. Guests are never added or notified.",
         {"calendarId": CALENDAR, **EVENT,
          "recurrenceData": {"type": "array", "items": {"type": "string"},
                             "description": "Optional. RRULE, RDATE or EXDATE lines (RFC 5545)."}},
         ["calendarId", "summary", "startTime", "endTime"], False),
    tool("get_event", "Get one event of a calendar by its ID.",
         {"calendarId": CALENDAR, "eventId": text("Required. Event ID, from list_events.")},
         ["calendarId", "eventId"], True),
    tool("list_calendars", "List the calendars of the account: ID, title, description and time zone.",
         {"pageSize": PAGE_SIZE, "pageToken": PAGE_TOKEN}, [], True),
    tool("list_events", "List the events of a calendar in a time range, recurring events expanded.",
         {"calendarId": CALENDAR, "pageSize": PAGE_SIZE, "pageToken": PAGE_TOKEN,
          "startTime": text("Optional. The lower bound, the rules of create_event. Default: now."),
          "endTime": text("Optional. The upper bound. Default: startTime + 7 days."),
          "timeZone": ZONE,
          "orderBy": text("Optional. The order of the events.", enum=["default", "startTime", "lastModified"]),
          "fullText": text("Optional. Free-form search in title, description and location.")},
         ["calendarId"], True),
    tool("update_event", "Change the given fields of an event; the others stay. Read the event first. "
         "Guests are never notified.",
         {"calendarId": CALENDAR, "eventId": text("Required. Event ID, from list_events."), **EVENT},
         ["calendarId", "eventId", "notificationLevel"], False),
]
BY_NAME = {t["name"]: t for t in TOOLS}
KINDS = {"string": str, "boolean": bool, "integer": int, "array": list}


def checked(name: str, arguments) -> dict:
    if not isinstance(arguments, dict):
        raise Refused("arguments must be an object")
    schema = BY_NAME[name]["inputSchema"]
    guests = sorted(set(arguments) & set(GUEST_FIELDS))
    if guests:
        raise Refused("guest fields are not served: " + ", ".join(guests))
    extra = sorted(set(arguments) - set(schema["properties"]))
    if extra:
        raise Refused(f"not an argument of {name}: " + ", ".join(extra))
    for field in schema["required"]:
        if arguments.get(field) in (None, ""):
            raise Refused(f"{field} is required")
    for field, value in arguments.items():
        rule = schema["properties"][field]
        kind = KINDS[rule["type"]]
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)) or (
                kind is list and not all(isinstance(v, str) for v in value)):
            raise Refused(f"{field} must be of type {rule['type']}")
        if "enum" in rule and value not in rule["enum"]:
            raise Refused(f"{field} must be one of " + ", ".join(rule["enum"]))
        if kind is int and not rule["minimum"] <= value <= rule["maximum"]:
            raise Refused(f"{field} must be from {rule['minimum']} to {rule['maximum']}")
    return arguments


def quoted(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def google(token: str, method: str, path: str, query: dict | None = None, body: dict | None = None) -> dict:
    url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
    data = None if body is None else json.dumps(body).encode()
    headers = {"Authorization": token, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30, context=CONTEXT) as answer:
            return json.loads(answer.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            error = json.loads(e.read()).get("error", {})
            reasons = [x.get("reason", "") for x in error.get("errors", [])]
            reason = " ".join(filter(None, [*reasons, str(error.get("message", ""))]))
        except (ValueError, AttributeError):
            reason = e.reason
        raise GoogleError(e.code, str(reason)[:300]) from None


def zone(token: str, calendar: str, arguments: dict) -> str:
    name = arguments.get("timeZone") or google(token, "GET", f"/users/me/calendarList/{quoted(calendar)}").get(
        "timeZone") or "UTC"
    try:
        zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        raise Refused(f"unknown time zone: {name}") from None
    return name


def moment(value: str) -> datetime.datetime:
    try:
        return datetime.datetime.fromisoformat(value)
    except ValueError:
        raise Refused(f"not an ISO 8601 time: {value}") from None


def day(value: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(value[:10])
    except ValueError:
        raise Refused(f"not an ISO 8601 date: {value}") from None


def event_body(token: str, calendar: str, arguments: dict) -> dict:
    body = {k: arguments[k] for k in ("summary", "description", "location", "colorId", "visibility")
            if k in arguments}
    if arguments.get("availability") in ("AVAILABILITY_BUSY", "AVAILABILITY_FREE"):
        body["transparency"] = "transparent" if arguments["availability"] == "AVAILABILITY_FREE" else "opaque"
    if "recurrenceData" in arguments:
        body["recurrence"] = arguments["recurrenceData"]
    times = [k for k in ("startTime", "endTime") if k in arguments]
    if arguments.get("allDay"):
        if len(times) != 2:
            raise Refused("allDay needs startTime and endTime")
        start, end = day(arguments["startTime"]), day(arguments["endTime"])
        end = max(end, start + datetime.timedelta(days=1))
        body["start"], body["end"] = {"date": start.isoformat()}, {"date": end.isoformat()}
    elif times:
        parsed = {k: moment(arguments[k]) for k in times}
        name = zone(token, calendar, arguments) if any(t.tzinfo is None for t in parsed.values()) else None
        for k, field in (("startTime", "start"), ("endTime", "end")):
            if k in parsed:
                at = parsed[k]
                body[field] = {"dateTime": at.isoformat(), "timeZone": name} if at.tzinfo is None else {
                    "dateTime": at.isoformat()}
    elif "timeZone" in arguments:
        raise Refused("timeZone needs startTime or endTime")
    return body


EVENT_KEYS = ("id", "status", "summary", "description", "location", "start", "end", "recurrence",
              "recurringEventId", "visibility", "transparency", "colorId", "eventType", "htmlLink", "updated")


def event(item: dict) -> dict:
    """The fields of an event, with no email address: guests are a count."""
    out = {k: item[k] for k in EVENT_KEYS if k in item}
    if item.get("attendees"):
        out["guestCount"] = len(item["attendees"])
    return out


def page(answer: dict, out: dict) -> dict:
    if answer.get("nextPageToken"):
        out["nextPageToken"] = answer["nextPageToken"]
    return out


def create_event(token: str, a: dict) -> dict:
    body = event_body(token, a["calendarId"], a)
    return event(google(token, "POST", f"/calendars/{quoted(a['calendarId'])}/events",
                        {"sendUpdates": "none"}, body))


def update_event(token: str, a: dict) -> dict:
    body = event_body(token, a["calendarId"], a)
    if not body:
        raise Refused("update_event names no field to change")
    return event(google(token, "PATCH", f"/calendars/{quoted(a['calendarId'])}/events/{quoted(a['eventId'])}",
                        {"sendUpdates": "none"}, body))


def get_event(token: str, a: dict) -> dict:
    return event(google(token, "GET", f"/calendars/{quoted(a['calendarId'])}/events/{quoted(a['eventId'])}"))


def list_events(token: str, a: dict) -> dict:
    given = {k: moment(a[k]) for k in ("startTime", "endTime") if a.get(k)}
    name = zone(token, a["calendarId"], a) if a.get("timeZone") or any(
        t.tzinfo is None for t in given.values()) else "UTC"
    tz = zoneinfo.ZoneInfo(name)
    start = given.get("startTime", datetime.datetime.now(tz))
    start = start if start.tzinfo else start.replace(tzinfo=tz)
    end = given.get("endTime", start + datetime.timedelta(days=7))
    end = end if end.tzinfo else end.replace(tzinfo=tz)
    query = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
             "maxResults": a.get("pageSize", 100), "timeZone": name}
    if a.get("pageToken"):
        query["pageToken"] = a["pageToken"]
    if a.get("fullText"):
        query["q"] = a["fullText"]
    if a.get("orderBy") in ("startTime", "lastModified"):
        query["orderBy"] = {"startTime": "startTime", "lastModified": "updated"}[a["orderBy"]]
    answer = google(token, "GET", f"/calendars/{quoted(a['calendarId'])}/events", query)
    return page(answer, {"timeZone": name, "events": [event(e) for e in answer.get("items", [])]})


def list_calendars(token: str, a: dict) -> dict:
    query = {"maxResults": a.get("pageSize", 100)}
    if a.get("pageToken"):
        query["pageToken"] = a["pageToken"]
    answer = google(token, "GET", "/users/me/calendarList", query)
    return page(answer, {"calendars": [{k: c[k] for k in ("id", "summary", "description", "timeZone") if k in c}
                                       for c in answer.get("items", [])]})


HANDLERS = {"create_event": create_event, "get_event": get_event, "list_calendars": list_calendars,
            "list_events": list_events, "update_event": update_event}
BEARER = re.compile(r"Bearer [\x21-\x7e]+")


def log(tool_name: str, outcome: str) -> None:
    print(json.dumps({"calendar-api": "call", "tool": tool_name, "outcome": outcome}), flush=True)


def tool_error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def call_tool(params: dict, authorization: str) -> dict:
    name = params.get("name")
    try:
        if not BEARER.fullmatch(authorization):
            raise Refused("no token from the proxy")
        result = HANDLERS[name](authorization, checked(name, params.get("arguments") or {}))
        outcome, out = "ok", {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
    except Refused as e:
        outcome, out = "refused", tool_error(f"calendar-api refused the call: {e}")
    except GoogleError as e:
        outcome, out = f"google {e.status}", tool_error(f"Calendar API: {e}")
    except (OSError, ValueError) as e:
        outcome, out = "unreachable", tool_error(f"Calendar API not reached: {type(e).__name__}")
    log(name, outcome)
    return out


def handle(message: dict, authorization: str) -> dict:
    rid, method, params = message.get("id"), message.get("method"), message.get("params") or {}
    if not isinstance(params, dict):
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "params must be an object"}}
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if isinstance(version, str) else "2025-06-18",
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "calendar-api", "version": "1"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call" and params.get("name") in HANDLERS:
        result = call_tool(params, authorization)
    elif method == "tools/call":
        log("unknown", "refused")
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": "Unknown tool"}}
    else:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "Method not found"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "calendar-api"

    def log_message(self, *args) -> None:
        pass

    def answer(self, code: int, obj: dict | None = None) -> None:
        body = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.answer(200, {"ok": True}) if self.path == "/healthz" else self.answer(405)

    def do_DELETE(self) -> None:
        self.answer(405)

    def do_POST(self) -> None:
        if self.path.split("?")[0] != "/mcp":
            return self.answer(404)
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                raise ValueError("too large")
            message = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            return self.answer(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        if not isinstance(message, dict):
            return self.answer(400, {"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32600, "message": "One request per post"}})
        if "id" not in message:
            return self.answer(202)
        self.answer(200, handle(message, self.headers.get("Authorization", "")))


def main() -> None:
    server = http.server.ThreadingHTTPServer(LISTEN, Handler)
    print(json.dumps({"calendar-api": "listening", "port": LISTEN[1]}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()

