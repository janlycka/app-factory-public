# M9b criteria: a floor under precedents (question 88)

**Done when:** a precedent is shown only if its embedding is close enough to the query, so
an idea that fits nothing in the library gets fewer or no precedents. Contract: ADR-015,
section 2a. Every test runs offline (scripted embedder).

| # | Criterion | Test file |
| --- | --- | --- |
| F1 | `Library.search(..., min_score=x)` with a query vector drops every entry whose cosine to it is below `x` from both rankings before fusion; an entry with no vector for the model is kept (it cannot be judged); without a vector or with `min_score=None` the results are as before. `library.min_score_for(model)` is 0.45 for `openai/text-embedding-3-small` and None for any other model (a cosine floor is only meaningful for the model it was measured on). Plan and evaluation D pass the floor for the current model; offline numbers do not change. | `engine/tests/test_m9b_floor.py` |
