"""The backend of the calendar proxy of the household (calendar_api.py,
tnwks-coe effort 0014, option B of the owner, 2026-12-21): the 5 tools with
the tool and argument names of the hosted Calendar MCP server of Google, the
calls of the Calendar API v3 that each makes, and the refusals. No Docker:
the server runs in a thread here, in front of a stand-in for Google."""

import http.server
import importlib.util
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import yaml
from test_calendar_mcp import (
    APP,
    BACKEND,
    GUEST_FIELDS,
    TOOLS,
    allowed,
    gateway_route,
    kind,
    proxy_route,
)

SCRIPT = APP / "app/config/calendar_api.py"
BASE = "/calendar/v3"
TOKEN = "Bearer test-token"
# The argument names of each tool of the hosted Calendar MCP server of Google
# (its reference, 2026-12-21): the backend uses no other name.
GOOGLE_ARGUMENTS = {
    "create_event": {"summary", "startTime", "endTime", "attendeeEmails", "attendees", "recurrenceData",
                     "overrideReminders", "attachments", "calendarId", "description", "location", "allDay",
                     "timeZone", "notificationLevel", "addGoogleMeetUrl", "visibility", "colorId", "googleMeetUrl",
                     "guestPermissions", "availability", "eventType", "workingLocationProperties",
                     "useDefaultReminders"},
    "get_event": {"eventId", "calendarId"},
    "list_calendars": {"pageSize", "pageToken"},
    "list_events": {"eventTypeFilter", "calendarId", "pageSize", "pageToken", "startTime", "endTime", "timeZone",
                    "orderBy", "fullText"},
    "update_event": {"eventId", "addedAttendeeEmails", "addedAttendees", "removedAttendeeEmails",
                     "overrideReminders", "addedAttachments", "removedAttachmentFileUrls", "calendarId", "summary",
                     "description", "location", "startTime", "endTime", "allDay", "timeZone", "notificationLevel",
                     "addGoogleMeetUrl", "visibility", "colorId", "googleMeetUrl", "guestPermissions",
                     "availability", "useDefaultReminders"},
}
EVENT = {"id": "e1", "summary": "Swim", "start": {"dateTime": "2026-04-30T10:00:00+02:00"},
         "end": {"dateTime": "2026-04-30T11:00:00+02:00"}, "attendees": [{"email": "guest@example.invalid"}],
         "organizer": {"email": "owner@example.invalid"}, "creator": {"email": "owner@example.invalid"}}


def load():
    spec = importlib.util.spec_from_file_location("calendar_api", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def answer(method: str, path: str, body):
    if "missing" in path:
        return 404, {"error": {"code": 404, "message": "Not Found", "errors": [{"reason": "notFound"}]}}
    if path == f"{BASE}/users/me/calendarList":
        return 200, {"items": [{"id": "cal-family", "summary": "Family", "description": "d",
                                "timeZone": "Europe/Zurich", "accessRole": "writer", "backgroundColor": "#ffffff"}],
                     "nextPageToken": "p2"}
    if path.startswith(f"{BASE}/users/me/calendarList/"):
        return 200, {"id": "cal-family", "timeZone": "Europe/Zurich"}
    if method in ("POST", "PATCH"):
        return 200, {"id": "e1", **body}
    if path.endswith("/events"):
        return 200, {"items": [EVENT]}
    return 200, EVENT


class Google(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(size)) if size else None
        path, _, query = self.path.partition("?")
        self.server.calls.append({"method": self.command, "path": path, "query": dict(urllib.parse.parse_qsl(query)),
                                  "body": body, "auth": self.headers.get("Authorization")})
        status, obj = answer(self.command, path, body)
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PATCH = reply


@pytest.fixture(scope="module")
def api():
    module = load()
    google = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Google)
    google.calls = []
    threading.Thread(target=google.serve_forever, daemon=True).start()
    module.API = f"http://127.0.0.1:{google.server_address[1]}{BASE}"
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"module": module, "url": f"http://127.0.0.1:{server.server_address[1]}", "calls": google.calls}
    server.shutdown()
    google.shutdown()


def post(api, body, token=TOKEN, path="/mcp"):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = token
    request = urllib.request.Request(api["url"] + path, data=json.dumps(body).encode(), headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def call(api, name, arguments, token=TOKEN):
    del api["calls"][:]
    status, body = post(api, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": name, "arguments": arguments}}, token)
    assert status == 200, status
    return body, list(api["calls"])


def ok(body) -> dict:
    result = body["result"]
    assert not result.get("isError"), result
    return json.loads(result["content"][0]["text"])


def test_the_backend_serves_the_5_tools_with_the_argument_names_of_google():
    tools = {t["name"]: t["inputSchema"] for t in load().TOOLS}
    assert sorted(tools) == TOOLS == allowed(proxy_route())
    for name, schema in tools.items():
        assert set(schema["properties"]) <= GOOGLE_ARGUMENTS[name], name
        assert schema["additionalProperties"] is False, name
        assert not set(schema["properties"]) & {f for fields in GUEST_FIELDS.values() for f in fields}, name
        if name != "list_calendars":
            assert "calendarId" in schema["required"], name
    assert tools["update_event"]["properties"]["notificationLevel"]["enum"] == ["NONE"]
    assert "notificationLevel" in tools["update_event"]["required"]
    assert "delete" not in json.dumps(load().TOOLS).replace("not deleted", "")


def test_the_protocol_stateless_with_json_answers(api):
    status, body = post(api, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"protocolVersion": "2025-06-18", "capabilities": {}}})
    assert status == 200 and body["result"]["protocolVersion"] == "2025-06-18"
    assert body["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert post(api, {"jsonrpc": "2.0", "method": "notifications/initialized"})[0] == 202
    status, body = post(api, {"jsonrpc": "2.0", "id": 2, "method": "server/discover", "params": {}})
    assert body["error"]["code"] == -32601
    status, body = post(api, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert [t["name"] for t in body["result"]["tools"]] == TOOLS
    request = urllib.request.Request(api["url"] + "/mcp", method="GET")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(request, timeout=10)
    assert e.value.code == 405


def test_create_event_inserts_in_the_zone_of_the_calendar_and_notifies_nobody(api):
    body, calls = call(api, "create_event", {"calendarId": "cal/family#1", "summary": "Swim",
                                             "startTime": "2026-04-30T10:00:00", "endTime": "2026-04-30T11:00:00",
                                             "notificationLevel": "NONE", "availability": "AVAILABILITY_FREE"})
    assert ok(body)["id"] == "e1"
    lookup, insert = calls
    assert lookup["path"] == f"{BASE}/users/me/calendarList/cal%2Ffamily%231"
    assert insert["method"] == "POST" and insert["path"] == f"{BASE}/calendars/cal%2Ffamily%231/events"
    assert insert["query"] == {"sendUpdates": "none"}
    assert insert["body"] == {"summary": "Swim", "transparency": "transparent",
                              "start": {"dateTime": "2026-04-30T10:00:00", "timeZone": "Europe/Zurich"},
                              "end": {"dateTime": "2026-04-30T11:00:00", "timeZone": "Europe/Zurich"}}
    assert {c["auth"] for c in calls} == {TOKEN}


def test_create_event_takes_a_zone_and_whole_days(api):
    _, calls = call(api, "create_event", {"calendarId": "cal-family", "summary": "Trip", "allDay": True,
                                             "startTime": "2026-05-01", "endTime": "2026-05-01",
                                             "recurrenceData": ["RRULE:FREQ=YEARLY"]})
    (insert,) = calls
    assert insert["body"] == {"summary": "Trip", "recurrence": ["RRULE:FREQ=YEARLY"],
                              "start": {"date": "2026-05-01"}, "end": {"date": "2026-05-02"}}
    _body, calls = call(api, "create_event", {"calendarId": "cal-family", "summary": "Call", "timeZone": "UTC",
                                             "startTime": "2026-05-01T08:00:00", "endTime": "2026-05-01T09:00:00"})
    (insert,) = calls
    assert insert["body"]["start"] == {"dateTime": "2026-05-01T08:00:00", "timeZone": "UTC"}


def test_update_event_patches_the_given_fields_only(api):
    _body, calls = call(api, "update_event", {"calendarId": "cal-family", "eventId": "e1", "summary": "Swim 2",
                                             "notificationLevel": "NONE"})
    (patch,) = calls
    assert patch["method"] == "PATCH" and patch["path"] == f"{BASE}/calendars/cal-family/events/e1"
    assert patch["query"] == {"sendUpdates": "none"}
    assert patch["body"] == {"summary": "Swim 2"}


def test_get_and_list_return_no_email_address(api):
    body, calls = call(api, "get_event", {"calendarId": "cal-family", "eventId": "e1"})
    assert calls[0]["path"] == f"{BASE}/calendars/cal-family/events/e1"
    got = ok(body)
    assert got["guestCount"] == 1 and "@" not in json.dumps(got)
    body, calls = call(api, "list_events", {"calendarId": "cal-family", "startTime": "2026-04-30T00:00:00",
                                            "timeZone": "Europe/Zurich", "pageSize": 10, "pageToken": "p1",
                                            "fullText": "swim", "orderBy": "startTime"})
    (listing,) = calls
    assert listing["query"] == {"timeMin": "2026-04-30T00:00:00+02:00", "timeMax": "2026-05-07T00:00:00+02:00",
                                "singleEvents": "true", "maxResults": "10", "timeZone": "Europe/Zurich",
                                "pageToken": "p1", "q": "swim", "orderBy": "startTime"}
    got = ok(body)
    assert [e["id"] for e in got["events"]] == ["e1"] and "@" not in json.dumps(got)
    body, calls = call(api, "list_calendars", {})
    assert calls[0]["path"] == f"{BASE}/users/me/calendarList" and calls[0]["query"] == {"maxResults": "100"}
    assert ok(body) == {"calendars": [{"id": "cal-family", "summary": "Family", "description": "d",
                                       "timeZone": "Europe/Zurich"}], "nextPageToken": "p2"}


REFUSED = [
    *[("create_event", {"calendarId": "cal-family", "summary": "s", "startTime": "2026-04-30T10:00:00",
                        "endTime": "2026-04-30T11:00:00", field: []}) for field in GUEST_FIELDS["create_event"]],
    *[("update_event", {"calendarId": "cal-family", "eventId": "e1", "notificationLevel": "NONE", field: []})
      for field in GUEST_FIELDS["update_event"]],
    ("update_event", {"calendarId": "cal-family", "eventId": "e1", "summary": "s", "notificationLevel": "ALL"}),
    ("update_event", {"calendarId": "cal-family", "eventId": "e1", "summary": "s"}),
    ("update_event", {"calendarId": "cal-family", "eventId": "e1", "notificationLevel": "NONE"}),
    ("create_event", {"calendarId": "cal-family", "summary": "s", "startTime": "2026-04-30T10:00:00",
                      "endTime": "2026-04-30T11:00:00", "sendUpdates": "all"}),
    ("create_event", {"summary": "s", "startTime": "2026-04-30T10:00:00", "endTime": "2026-04-30T11:00:00"}),
    ("list_events", {}),
    ("get_event", {"calendarId": "cal-family"}),
    ("list_calendars", {"pageSize": 0}),
    ("list_calendars", {"pageSize": True}),
    ("list_events", {"calendarId": "cal-family", "startTime": "tomorrow"}),
]


@pytest.mark.parametrize("name,arguments", REFUSED, ids=[f"{n}-{i}" for i, (n, _) in enumerate(REFUSED)])
def test_the_backend_refuses_before_google(api, name, arguments):
    body, calls = call(api, name, arguments)
    assert body["result"]["isError"] is True
    assert body["result"]["content"][0]["text"].startswith("calendar-api refused the call: ")
    assert calls == []


def test_no_delete_tool_and_no_call_without_the_token_of_the_proxy(api):
    body, calls = call(api, "delete_event", {"calendarId": "cal-family", "eventId": "e1"})
    assert body["error"]["code"] == -32602 and calls == []
    body, calls = call(api, "get_event", {"calendarId": "cal-family", "eventId": "e1"}, token=None)
    assert "no token from the proxy" in body["result"]["content"][0]["text"] and calls == []


def test_an_error_of_google_reaches_the_coordinator_as_a_tool_error(api, capsys):
    body, _calls = call(api, "get_event", {"calendarId": "cal-family", "eventId": "missing"})
    assert body["result"] == {"content": [{"type": "text", "text": "Calendar API: 404 notFound Not Found"}],
                              "isError": True}
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[-1] == {"calendar-api": "call", "tool": "get_event", "outcome": "google 404"}
    assert "missing" not in json.dumps(lines)


def test_the_pod_runs_the_backend_next_to_the_proxy_with_no_key():
    module = load()
    assert module.API == "https://www.googleapis.com/calendar/v3"
    assert module.LISTEN == ("127.0.0.1", 8080)
    assert module.CONTEXT.minimum_version.name == "TLSv1_2"
    (target,) = proxy_route()["backends"][0]["mcp"]["targets"]
    assert target["mcp"]["host"] == BACKEND == f"http://{module.LISTEN[0]}:{module.LISTEN[1]}/mcp"
    assert "gcp" in target["policies"]["backendAuth"]
    assert "calendar-api" not in json.dumps(gateway_route())
    spec = kind(APP / "app/deployment.yaml", "Deployment")["spec"]["template"]["spec"]
    (render,) = [c for c in spec["initContainers"] if c["name"] == "render"]
    (backend,) = [c for c in spec["containers"] if c["name"] == "calendar-api"]
    assert backend["image"] == render["image"]
    assert backend["command"] == ["python3", "-I", "/server/calendar_api.py"]
    assert backend["volumeMounts"] == [{"name": "api", "mountPath": "/server", "readOnly": True}]
    assert "env" not in backend and "ports" not in backend
    assert backend["securityContext"]["readOnlyRootFilesystem"] is True
    (volume,) = [v for v in spec["volumes"] if v["name"] == "api"]
    assert volume == {"name": "api", "configMap": {"name": "calendar-mcp-api"}}
    kustomization = yaml.safe_load((APP / "app/kustomization.yaml").read_text())
    (generator,) = [g for g in kustomization["configMapGenerator"] if g["name"] == "calendar-mcp-api"]
    assert generator["files"] == ["calendar_api.py=./config/calendar_api.py"]
    assert "googleapis.com/calendar/v3" in Path(SCRIPT).read_text()

