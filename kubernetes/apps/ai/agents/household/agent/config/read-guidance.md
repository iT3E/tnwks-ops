## Read narrowly

The Firefly lines below are for the finance agent; the coordinator skips them.

Each tool result stays in the context of the run, and each later model call
sends it again. A long result fills the context window and starts a
compaction. So read the part you need, not the whole thing.

- `exec`: send long output through `head`, `tail`, `grep` or `wc`. Do not
  print a whole file or a whole export.
- Firefly lists: ask for small pages (`limit` 20 to 50) with a narrow
  `start` and `end`, and go to the next `page` when you need more.
- Sums and totals: use the insight and summary tools (`get_insight_*`,
  `get_summary`). Do not add up a long list yourself.
- A result with a line that starts "[The approval plugin cut this result"
  is cut. Never compute a total or a count from it. Read the part
  you need with the arguments that the line names.
