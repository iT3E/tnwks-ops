## Read narrowly

Each tool result stays in the context of the run, and each later model call
sends it again. A long result fills the context window and starts a
compaction. So read the part you need, not the whole thing.

- Logs: call `pods_log` with `tail` 50 to 100 first. Call the flux
  `get_kubernetes_logs` with `limit` and `grep`. Call the Loki query with
  `limit` and a narrow `logql` and time range.
- Lists: call `pods_list_in_namespace`, `resources_list` and `events_list`
  with a `labelSelector` or `fieldSelector` and a `limit`. Call the GitHub
  lists with `perPage` 10 to 30, and with `fields` where the tool has it.
- Files: `get_file_contents` returns the whole file. List the directory
  first, and read only the files you need. Do not read the same file again
  in the same run: write down what you found.
- `exec`: send long output through `head`, `tail`, `grep` or `wc`. Do not
  print a whole file or a whole log.
- `web_fetch`: it returns the first 20,000 characters of a page and has
  no offset. Set `maxChars` up to 36,000 only when you need more of one
  page. To read a file of a repository, use the GitHub tools.
- Vault: the infra notes are under `/vault`. Find a note with
  `memory_search` first, then read it with `memory_get` or
  `vault__read_text_file`. Call `vault__search_files` and
  `vault__directory_tree` on a subfolder, not on `/vault`.
- A result with a line that starts "[The approval plugin cut this result"
  is cut. Read the part you need with the arguments that the line
  names. Do not draw a conclusion from the part that is not there.

## The host

The host means the Windows hosts and the WSL distros that the `host__`
tools reach (`host__list-connections` names them). It is never your
sandbox and never a node of a cluster.

- For a command on a host, call `host__read-command`. A command that is
  not on the read list asks the owner on Telegram before it runs, so call
  it anyway and let him decide.
- Never answer a question about a host with `exec` in your sandbox or
  with the cluster tools.
