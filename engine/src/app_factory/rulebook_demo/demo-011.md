---
id: demo-011
principle: "Nothing overflows the screen: long content scrolls."
reason: Content cut off at the edge is lost, and a debug build paints overflow as yellow and black stripes.
example: {project: demo, wrong: "a list in a Column overflowed on a small phone", fix: "the list in a ListView"}
counter_example: null
applies_when: the app runs on a phone
targets: [flutter-android]
scope: layout
checkable_from: both
check: null
priority_note: null
status: approved
source: {from: demo, date: 2026-12-07, kind: recorded}
---
A demo rule for phone apps, written for App Factory.
