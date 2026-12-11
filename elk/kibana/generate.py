#!/usr/bin/env python3
"""Generate dashboards.ndjson (the dashboard as code). Run, then elk/kibana/import.sh."""

import json
from pathlib import Path

DV = "spe-all"
objs = []


def src(query):
    return json.dumps(
        {
            "query": {"query": query, "language": "kuery"},
            "filter": [],
            "indexRefName": "kibanaSavedObjectMeta.searchSourceJSON.index",
        }
    )


def ref():
    return [
        {
            "name": "kibanaSavedObjectMeta.searchSourceJSON.index",
            "type": "index-pattern",
            "id": DV,
        }
    ]


def agg(i, type_, schema, **params):
    return {"id": str(i), "enabled": True, "type": type_, "schema": schema, "params": params}


def terms(i, field, schema, size=10, order="1"):
    return agg(i, "terms", schema, field=field, size=size, order="desc", orderBy=order)


def hist(i=2):
    return agg(i, "date_histogram", "segment", field="@timestamp", interval="auto", min_doc_count=1)


def viz(id_, title, query, kind, aggs, params=None):
    state = {"title": title, "type": kind, "aggs": aggs, "params": params or {}}
    objs.append(
        {
            "id": id_,
            "type": "visualization",
            "attributes": {
                "title": title,
                "visState": json.dumps(state),
                "uiStateJSON": "{}",
                "description": "",
                "kibanaSavedObjectMeta": {"searchSourceJSON": src(query)},
            },
            "references": ref(),
        }
    )


def xy(kind, label, mode="stacked"):
    return {
        "type": kind,
        "grid": {"categoryLines": False},
        "categoryAxes": [
            {
                "id": "CategoryAxis-1",
                "type": "category",
                "position": "bottom",
                "show": True,
                "scale": {"type": "linear"},
                "labels": {"show": True, "truncate": 100},
                "title": {},
            }
        ],
        "valueAxes": [
            {
                "id": "ValueAxis-1",
                "name": "LeftAxis-1",
                "type": "value",
                "position": "left",
                "show": True,
                "scale": {"type": "linear", "mode": "normal"},
                "labels": {"show": True},
                "title": {"text": label},
            }
        ],
        "seriesParams": [
            {
                "show": True,
                "type": kind,
                "mode": mode,
                "data": {"label": label, "id": "1"},
                "valueAxis": "ValueAxis-1",
                "drawLinesBetweenPoints": True,
                "showCircles": True,
                "lineWidth": 2,
            }
        ],
        "addTooltip": True,
        "addLegend": True,
        "legendPosition": "right",
        "times": [],
        "addTimeMarker": False,
    }


def search(id_, title, query, columns, order="desc"):
    objs.append(
        {
            "id": id_,
            "type": "search",
            "attributes": {
                "title": title,
                "description": "",
                "columns": columns,
                "sort": [["@timestamp", order]],
                "kibanaSavedObjectMeta": {"searchSourceJSON": src(query)},
            },
            "references": ref(),
        }
    )


COUNT = agg(1, "count", "metric")
TABLE = {"perPage": 10, "showPartialRows": False, "showTotal": False}
APP = "event.dataset:app"
PIPE = "event.dataset:pipeline"
viz(
    "zt-app-rpm",
    "App: requests by status",
    APP,
    "histogram",
    [COUNT, hist(), terms(3, "status", "group")],
    xy("histogram", "requests"),
)
viz(
    "zt-app-p95",
    "App: p95 latency (ms)",
    APP,
    "line",
    [agg(1, "percentiles", "metric", field="latency_ms", percents=[95]), hist()],
    xy("line", "p95 ms", "normal"),
)
viz("zt-app-paths", "App: top paths", APP, "table", [COUNT, terms(2, "path", "bucket")], TABLE)
viz(
    "zt-builds",
    "Pipeline: builds by outcome",
    PIPE + " and event.type:build_result",
    "histogram",
    [COUNT, hist(), terms(3, "event.outcome", "group")],
    xy("histogram", "builds"),
)
viz(
    "zt-stages",
    "Pipeline: average stage duration (ms)",
    PIPE + " and event.type:stage_end",
    "table",
    [agg(1, "avg", "metric", field="event.duration_ms"), terms(2, "stage.name", "bucket", 15)],
    TABLE,
)
viz(
    "zt-last-build",
    "Pipeline: latest builds (SHA)",
    PIPE + " and event.type:build_result",
    "table",
    [
        agg(1, "max", "metric", field="@timestamp"),
        terms(2, "git.sha", "bucket", 5),
        terms(3, "event.outcome", "bucket", 2),
    ],
    TABLE,
)
viz(
    "zt-denials",
    "Gate: admission denials by rule",
    "event.type:admission_denied and source:kyverno-event",
    "histogram",
    [COUNT, hist(), terms(3, "kyverno.rule", "group")],
    xy("histogram", "denials"),
)
search(
    "zt-denials-recent",
    "Gate: recent denials",
    "event.type:admission_denied and source:kyverno-event",
    ["kyverno.policy", "kyverno.rule", "kubernetes.resource", "image.ref", "kyverno.reason"],
)
viz(
    "zt-posture",
    "Vulnerabilities: open HIGH CVEs in prod (rises on publication, drops after the patch)",
    "event.type:vuln_posture",
    "line",
    [agg(1, "max", "metric", field="scan.high"), hist()],
    xy("line", "open HIGH CVEs", "normal"),
)
search(
    "zt-remediation",
    "Remediation timeline",
    "event.dataset:remediation",
    [
        "event.type",
        "event.outcome",
        "remediation.id",
        "remediation.pr_number",
        "remediation.mttr_seconds",
        "message",
    ],
    "asc",
)
viz(
    "zt-mttr",
    "Latest MTTR (seconds)",
    "event.dataset:remediation and event.type:cve_resolved",
    "metric",
    [
        agg(
            1,
            "top_hits",
            "metric",
            field="remediation.mttr_seconds",
            aggregate="max",
            size=1,
            sortField="@timestamp",
            sortOrder="desc",
        )
    ],
    {
        "addTooltip": True,
        "addLegend": False,
        "type": "metric",
        "metric": {
            "percentageMode": False,
            "colorSchema": "Green to Red",
            "metricColorMode": "None",
            "colorsRange": [{"from": 0, "to": 100000}],
            "labels": {"show": True},
            "style": {"fontSize": 48, "bgColor": False, "labelColor": False, "subText": ""},
        },
    },
)
search(
    "zt-security-timeline",
    "Security timeline",
    "event.dataset:(security or remediation)"
    " and not event.type:(component_log or vuln_posture or secret_access)",
    ["event.type", "service.name", "cve.id", "cve.severity", "message"],
    "asc",
)

viz(
    "zt-vault-access",
    "Vault: secret access by role (denied = least privilege at work)",
    "event.type:secret_access",
    "table",
    [
        COUNT,
        agg(2, "terms", "bucket", field="event.outcome", size=2, order="asc", orderBy="_key"),
        terms(3, "vault.role", "bucket", 10),
        terms(4, "vault.path", "bucket", 10),
    ],
    {"perPage": 20, "showPartialRows": False, "showTotal": False},
)

viz(
    "zt-ops-errors",
    "Ops: warnings and errors in jenkins / patcher / exporter logs",
    "event.dataset:ops and ops.level:(ERROR or WARNING)",
    "histogram",
    [COUNT, hist(), terms(3, "service.name", "group", 5)],
    xy("histogram", "log lines"),
)
search(
    "zt-patcher-decisions",
    "Ops: patcher decisions",
    'event.dataset:ops and service.name:patcher and not message:"patcher step: clean"',
    ["ops.level", "ops.logger", "message"],
)

LAYOUT = [
    ("zt-app-rpm", 0, 0, 20, 11),
    ("zt-app-p95", 20, 0, 16, 11),
    ("zt-app-paths", 36, 0, 12, 11),
    ("zt-builds", 0, 11, 18, 11),
    ("zt-stages", 18, 11, 14, 11),
    ("zt-last-build", 32, 11, 16, 11),
    ("zt-denials", 0, 22, 18, 12),
    ("zt-denials-recent", 18, 22, 30, 12),
    ("zt-posture", 0, 34, 36, 12),
    ("zt-mttr", 36, 34, 12, 12),
    ("zt-remediation", 0, 46, 48, 16),
    ("zt-vault-access", 0, 62, 48, 16),
    ("zt-ops-errors", 0, 78, 20, 12),
    ("zt-patcher-decisions", 20, 78, 28, 12),
]
types = {o["id"]: o["type"] for o in objs}
panels, refs = [], []
for n, (oid, x, y, w, h) in enumerate(LAYOUT):
    i = str(n)
    panels.append(
        {
            "type": types[oid],
            "gridData": {"x": x, "y": y, "w": w, "h": h, "i": i},
            "panelIndex": i,
            "embeddableConfig": {"enhancements": {}},
            "panelRefName": f"panel_{i}",
        }
    )
    refs.append({"name": f"{i}:panel_{i}", "type": types[oid], "id": oid})
objs.append(
    {
        "id": "zt-overview",
        "type": "dashboard",
        "references": refs,
        "attributes": {
            "title": "zt-gate-heal Overview",
            "description": "",
            "panelsJSON": json.dumps(panels),
            "optionsJSON": json.dumps({"useMargins": True}),
            "timeRestore": True,
            "timeFrom": "now-3h",
            "timeTo": "now",
            "kibanaSavedObjectMeta": {
                "searchSourceJSON": json.dumps(
                    {"query": {"query": "", "language": "kuery"}, "filter": []}
                )
            },
        },
    }
)
out = Path(__file__).with_name("dashboards.ndjson")
out.write_text("".join(json.dumps(o, sort_keys=True) + "\n" for o in objs))
print(f"wrote {len(objs)} objects to {out.name}")
