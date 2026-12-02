# The edit server of infra

One MCP tool, `edit_file`, that changes part of a text file on a branch of
GitHub in one commit. The writes of the code host server
(`create_or_update_file`, `push_files`) replace a whole file, so a change of
one line in a file of 30 KB means sending the whole file back, letter for
letter, through the write guard. `edit_file` takes the exact old text and
the new text of each change instead.

Code: `kubernetes/apps/ai/agents/infra/github-mcp/app/edit/server.py`, the
standard library of Python only, as the third container of the pod of the
code host server (`github-mcp`).

## The call

| Argument | |
| --- | --- |
| `owner`, `repo` | The repository, letter for letter as GitHub names it |
| `branch` | A branch that is not the default branch |
| `path` | A plain path: no leading `/`, no `.`, `..` or empty part |
| `sha` | The blob SHA of the file as the agent read it (`get_file_contents`) |
| `message` | The commit message |
| `edits` | 1 to 50 of `{old_text, new_text}` |

Each `old_text` must occur exactly once in the file at `sha`. The edits
apply to the file as read (a `new_text` is never edited again), must not
overlap, and must change the file. The file is a UTF-8 text of at most
1 MiB, before and after. Either each edit applies or nothing is written.

## The path of a call

1. The agent calls the server `github_edit`, which is the route
   `infra-github-edit` of the MCP gateway. The route names the one tool.
2. The gateway asks the write guard first (`extAuthz`, path `/edit`). The
   guard reads the file at the branch with its read token, refuses it when
   its blob SHA is not `sha`, applies the edits with the same function as
   the server (`apply_edits`, letter for letter the same in `guard.py`),
   and scans the whole file that results with the privacy terms and
   betterleaks. A term that an edit makes out of old and new text, or one
   that was in the file before, is refused like a term in the call.
   [write-guard.md](write-guard.md) has the other rules.
3. The gateway sends the call to the proxy of `github-mcp` on `/edit`. The
   proxy sets the token of the App, as on `/mcp`, and sends it to the edit
   server on `127.0.0.1:8083`.
4. The server checks the same limits again, reads the file at the branch,
   applies the edits, and writes with `sha` as the base (PUT contents). So
   GitHub refuses the write when the file changed after the guard read it,
   and the server writes nothing that the guard did not see.

## Isolation

- The server listens on the loopback of the pod only; it has no port. The
  pod takes the MCP gateway only, on the proxy (`networkpolicy.yaml`), and
  the egress of the pod (`api.github.com` on 443) is already that of the
  code host server.
- It mounts no Secret. The token of the App comes from the proxy on each
  request, in `Authorization`; the Secret `github-mcp-app-token` stays in
  the proxy container. With no token the proxy answers 503; a request with
  no bearer is refused by the server too.
- Its own user (65534), not the group of the proxy, a read-only root, no
  capability, and 128 MiB of memory.
- GitHub calls time out after 8 seconds, so the three calls of an edit fit
  in the 30 seconds of the gateway.

## Logs

One line a call, the result and the reason, never a path or a text:

```text
github-edit result=ok edits=1
github-edit result=refused reason="sha"
```

## Tests

`observability/tests/test_github_edit.py`: the two copies of `apply_edits`
are the same; each edit applies once; the guard admits a clean edit and
refuses a term or a key form anywhere in the resulting file, a file that is
not the blob, the default branch, an ask-list repository, a name in another
case, and another tool on the route; the server writes with the blob as
the base and the token of the proxy only, over HTTP; the pod and the proxy
(the `/edit` block is the `/mcp` block with the other upstream).

## The way back

Remove the route `infra-github-edit` from the gateway config and the server
`github_edit` from the agent: nothing else reaches `/edit`. Then remove the
`edit` container, the `edit-app` volume, the `github-edit` configMap and the
`/edit` location of the proxy.
