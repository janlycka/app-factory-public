# ADR-009 payloads (the contract the desktop builds against)

JSON the engine sends or takes for criteria, progress and guard stops. Shapes are fixed;
values are examples. Everything else in the API is unchanged.

## Spec approval: `GET /runs/{id}` while `waiting_for == "spec"`

`pending.spec` gains `criteria` (accepted proposals, ids set by code) and
`criteria_dropped` (proposals code refused, with a reason). Either may be missing in an
old run: treat as `[]`. `criteria_fixed: true` when they were fixed at run creation
(evaluation C) rather than proposed by the model; the screen shows them the same way.

```json
{
  "kind": "spec",
  "spec": {
    "title": "Shopping list",
    "text": "A one-page list ...",
    "overrides": [],
    "criteria": [
      {
        "id": "c01",
        "says": "Adding an item shows it in the list",
        "steps": [
          {"fill": "#new", "value": "milk"},
          {"press": "#new", "key": "Enter"}
        ],
        "expect": [
          {"text": "ul li", "contains": "milk"},
          {"count": "ul li", "equals": 1}
        ]
      },
      {
        "id": "c02",
        "says": "Items survive a reload",
        "steps": [
          {"fill": "#new", "value": "eggs"},
          {"click": "button.add"},
          {"reload": true}
        ],
        "expect": [{"visible": "ul li"}, {"absent": ".error"}]
      }
    ],
    "criteria_dropped": [
      {"says": "The button works", "reason": "expect.0.visible: value_error"}
    ],
    "criteria_fixed": false
  }
}
```

Plain text for one row, as the screen shows it (steps, then expectations):
`fill #new with "milk"`, `press Enter in #new`, `click button.add`, `reload the page`;
`#x is visible`, `#x is absent`, `ul li contains "milk"`, `ul li: exactly 1`.

## Spec answer: `POST /runs/{id}/answer` with kind `spec`

```json
{"decision": "approve", "answers": {}, "overrides": [], "criteria": ["c01", "c02"]}
```

`criteria` lists the ids the person keeps (checkbox checked). Required on approve when
`spec.criteria` is non-empty (else 422); only proposed ids, no duplicates (else 422). The
desktop always sends it on approve (`[]` when every box is unticked or none were
proposed). Not needed on reject.

## Events (`GET /events`, SSE; `data` as below)

```json
{"type": "build_progress", "stage": "build", "data": {"round": 0, "step": 4, "passed": 7, "total": 11}}
{"type": "guard_stop", "stage": "build", "data": {"kind": "loop:file", "detail": "index.html"}}
{"type": "done_refused", "stage": "build", "data": {"failing": ["c03"]}}
```

`kind` is one of `loop:file`, `loop:call`, `loop:check`, `stall`. A guard stop is followed
by the usual `stage_finished` and `run_stopped`; the run's `stop_reason` is fixed text,
for example `loop: a file went back to an earlier state twice` or
`stall: 6 steps with no new criterion passing`. Show it as a cap stop is shown.

## Run view: `GET /runs/{id}`

```json
{"summary": {"...": "..."}, "stages": [], "waiting_for": null, "pending": null,
 "progress": {"passed": 7, "total": 11, "round": 0, "step": 4}}
```

`progress` is null before the first probe and in old runs. The bar shows during the
`build` and `checks` stages only: "Criteria: 7 of 11".

## Result approval: `pending` while `waiting_for == "result"`

The latest checks are in `pending.checks.items` as today; criterion items are named
`criterion:<id>`:

```json
{"name": "criterion:c01", "passed": false, "detail": "expect 1 text: no match"}
```

`pending.criteria` (new) is the run's `plan.criteria`, the full records as in the spec
approval (`[]` in old runs). The result screen lists each with its `says`, passed or failed
(from the matching `criterion:<id>` item; no item: not run), and `detail`. `detail` never
holds page text.
