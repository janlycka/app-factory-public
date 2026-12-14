---
id: demo-008
principle: Dates are stored as ISO 8601 text and shown in the user's locale.
reason: Mixed date formats sort wrongly and confuse people abroad.
example: {project: demo, wrong: "dates stored as 12/04/26", fix: "stored as 2026-12-04"}
counter_example: null
applies_when: the app stores dates
scope: known-bugs
checkable_from: diff
check: null
priority_note: null
status: approved
source: {from: demo, date: 2026-12-04, kind: recorded}
---
A demo rule for small web tools, written for App Factory.
