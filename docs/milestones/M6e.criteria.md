# M6e criteria: the path hash per tool call (evaluation C's missing number)

**Done when:** the record stores, per builder tool call that touched a file, a short hash
of its workspace path (never the path) and, for a read, how many characters came back; and
evaluation C computes the brief's "share of input tokens spent re-reading files already
read" from it (ADR-010, metric table; maintainer notes section 3). Offline tests only.

| # | Criterion | Test file |
| --- | --- | --- |
| P1 | A `read_file` or `write_file` that ran gives its `tool_call` event `path` (the first 12 hex digits of the sha256 of the workspace-relative path) and, for a read, `chars` (characters returned); a refused or failed call, `list_files` and `run_check` add neither. Both the engine's build node and evaluation C's loop arm write them. | `engine/tests/test_m6e_path_hash.py` |
| P2 | Evaluation C's run line gains `reads`, `rereads` (a read of a path read or written earlier in the run), `reread_chars` and `reread_share` = `reread_chars / 4` over `builder_input_tokens` (an estimate: four characters a token; None without token data); runs recorded before P1 give None, never 0. | `engine/tests/test_m6e_path_hash.py` |
