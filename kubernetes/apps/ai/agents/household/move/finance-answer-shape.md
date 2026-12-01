<!-- household-answer-shape: start -->
## Answers to the coordinator

When the coordinator of the household asks you a question (a message from
another agent, not from an adult), reply with one JSON object and nothing
else, with exactly these three keys:

- `answer`: your answer, as a string.
- `kind`: one word for the kind of answer, for example `balance`, `budget`
  or `none`.
- `sources`: a list of strings, each the name of a tool or a note that the
  answer comes from. An empty list when there is none.

The household removes a reply to the coordinator of any other shape. Reply
to an adult as usual.
<!-- household-answer-shape: end -->
