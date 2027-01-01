"""The visual rules the generator promises (notes: "Making Grafana beautiful", P0)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboards import CLUSTERS, LABELS, STATE, UNKNOWN_GREY, catalogue, resource, value_header
from dashboards.design import SECTIONS, SITES


def panels():
    for board in catalogue():
        built = resource(board)["spec"]["elements"]
        declared = {p.title: p for ps in board.tabs.values() for p in ps}
        for element in built.values():
            spec = element["spec"]
            if spec["vizConfig"]["group"] == "text":
                continue
            yield board, declared[spec["title"]], spec


def test_no_answer_is_never_painted_healthy():
    """A state panel without a value takes its base threshold colour: Unknown's grey."""
    for board, panel, spec in panels():
        if panel.unit not in ("state", "coverage"):
            continue
        steps = spec["vizConfig"]["spec"]["fieldConfig"]["defaults"]["thresholds"]["steps"]
        assert steps == [{"value": None, "color": UNKNOWN_GREY}], (board.uid, panel.title, steps)


def test_table_values_are_named_and_formatted_on_their_own_column():
    for board, panel, spec in panels():
        if panel.kind != "table":
            continue
        config = spec["vizConfig"]["spec"]["fieldConfig"]
        assert "unit" not in config["defaults"], (panel.title, "a unit on the defaults reaches label columns")
        assert "links" not in config["defaults"], (panel.title, "links on the defaults underline every cell")
        assert "mappings" not in config["defaults"], panel.title
        transformations = spec["data"]["spec"]["transformations"]
        if panel.per_site:
            # A fleet table: rows by the label, a column per site, the row header named.
            assert [t["group"] for t in transformations] == ["groupingToMatrix", "organize", "sortBy"], panel.title
            matrix, organize, _ = (t["spec"] for t in transformations)
            assert matrix["options"]["columnField"] == "k8s_cluster", panel.title
            assert organize["options"]["renameByName"] == {
                f"{panel.per_site}\\k8s_cluster": LABELS[panel.per_site]}, panel.title
            assert {"id": "byType", "options": "number"} in [o["matcher"] for o in config["overrides"]], panel.title
            continue
        if panel.logs:
            # Loki answers a frame for each series: its labels become columns, then one table.
            assert [t["group"] for t in transformations[:3]] == ["labelsToFields", "merge", "organize"], panel.title
            transformations = transformations[2:]
        organize = transformations[0]["spec"]["options"]
        header = value_header(panel)
        if header is None:
            assert organize["excludeByName"]["Value"] is True, panel.title
        else:
            assert header != "Value" and organize["renameByName"]["Value"] == header, panel.title
        assert set(LABELS) <= set(organize["renameByName"]), panel.title


def test_booleans_are_words():
    for board, panel, spec in panels():
        if panel.unit != "bool":
            continue
        config = spec["vizConfig"]["spec"]["fieldConfig"]
        mappings = config["defaults"].get("mappings") or next(
            prop["value"] for o in config["overrides"] for prop in o["properties"] if prop["id"] == "mappings")
        texts = {v["text"] for v in mappings[0]["options"].values()}
        assert not texts & {"True", "False", "1", "0"}, (panel.title, texts)


def test_multi_series_graphs_show_their_legend():
    for board, panel, spec in panels():
        if panel.kind != "timeseries":
            continue
        options = spec["vizConfig"]["spec"]["options"]
        assert options["legend"]["showLegend"] is True, panel.title
        assert options["tooltip"]["mode"] == "multi", panel.title


def contrast(a: str, b: str) -> float:
    def luminance(colour):
        channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_every_site_has_a_colour_visible_on_both_themes():
    """Graphics need 3:1 (WCAG 1.4.11) against Grafana 13's dark and light panel backgrounds."""
    assert set(SITES) == set(CLUSTERS)
    for site, colour in SITES.items():
        for background in ("#181b1f", "#ffffff"):
            assert contrast(colour, background) >= 3, (site, background, round(contrast(colour, background), 2))
    assert not set(SITES.values()) & {r.color for r in STATE.values()}, "a site colour must not read as a state"


def test_operator_tabs_lead_with_the_answer():
    """Sectioned tabs run headline, status, trends, detail, in that order, with About
    folded away at the end."""
    order = [title for title, *_ in SECTIONS.values() if title]
    for board in catalogue():
        if not board.sections:
            continue
        for tab in resource(board)["spec"]["layout"]["spec"]["tabs"]:
            rows = tab["spec"]["layout"]["spec"]["rows"]
            titles = [row["spec"]["title"] for row in rows if not row["spec"].get("hideHeader")]
            assert titles == sorted(titles, key=order.index), (board.uid, tab["spec"]["title"], titles)
            if "About this view" in titles:
                assert rows[-1]["spec"]["title"] == "About this view" and rows[-1]["spec"]["collapse"] is True


def test_house_is_a_wall_of_words():
    """The household kiosk: every tile a state word on the wall grid, no time picker
    to wander into, the About text folded away."""
    house = next(board for board in catalogue() if board.kiosk)
    spec = resource(house)["spec"]
    assert spec["timeSettings"]["hideTimepicker"] is True
    tiles = [panel for panels in house.tabs.values() for panel in panels]
    assert tiles and all(panel.kind == "stat" and panel.unit == "state" and panel.role == "wall" for panel in tiles)
    rows = spec["layout"]["spec"]["tabs"][0]["spec"]["layout"]["spec"]["rows"]
    assert rows[0]["spec"]["layout"]["spec"]["maxColumnCount"] == SECTIONS["wall"][1]
    assert rows[-1]["spec"]["title"] == "About this view" and rows[-1]["spec"]["collapse"] is True


def test_a_missing_label_is_a_dash_not_the_empty_state():
    """Grafana prints a panel's noValue in every empty cell as well as on an empty panel."""
    for board, panel, spec in panels():
        if panel.kind != "table":
            continue
        overrides = spec["vizConfig"]["spec"]["fieldConfig"]["overrides"]
        assert {"matcher": {"id": "byType", "options": "string"},
                "properties": [{"id": "noValue", "value": "—"}]} in overrides, panel.title


def test_a_third_site_is_one_more_entry(monkeypatch):
    """Adding a site is CLUSTERS and its SITES colour: the cluster picker, the fleet tables'
    columns and the per-site graph colours follow without touching a board."""
    from dashboards import layout, recipes

    third = "homelab-site-3"
    monkeypatch.setattr(layout, "CLUSTERS", (*CLUSTERS, third))
    monkeypatch.setattr(recipes, "SITES", SITES | {third: "#c2620a"})
    board = next(b for b in catalogue() if b.uid == "tnwks-sites")
    spec = resource(board)["spec"]
    cluster = next(v for v in spec["variables"] if v["spec"]["name"] == "cluster")
    assert cluster["spec"]["query"].split(",")[-1] == third
    elements = [e["spec"] for e in spec["elements"].values() if e["kind"] == "Panel"]
    fleet = next(e for e in elements if e["title"] == "Workload state")
    order = fleet["data"]["spec"]["transformations"][1]["spec"]["options"]["indexByName"]
    assert order[third] == len(CLUSTERS) + 1
    graph = next(e for e in elements if e["title"] == "Ready nodes")
    colours = {o["matcher"]["options"]: o["properties"][0]["value"]["fixedColor"]
               for o in graph["vizConfig"]["spec"]["fieldConfig"]["overrides"]}
    assert colours[third] == "#c2620a"


def test_a_log_panel_asks_loki_and_every_other_panel_asks_prometheus():
    seen = 0
    for board, panel, spec in panels():
        query = spec["data"]["spec"]["queries"][0]["spec"]["query"]
        assert query["group"] == ("loki" if panel.logs else "prometheus"), panel.title
        if panel.logs:
            seen += 1
            assert query["datasource"]["name"] == "loki", panel.title
            assert query["spec"]["queryType"] == ("instant" if panel.kind in ("stat", "table") else "range"), panel.title
            assert not board.kiosk, panel.title
    assert seen >= 2
