# The bucket for copies of outside sources

Called by `environments/prod/source-copies`, which CI plans and only the owner
applies (effort 0023, issue #3397). The steps of the owner and the way back are
in [`docs/operations/source-copies.md`](../../../../../docs/operations/source-copies.md).

| What | Value |
| --- | --- |
| Name | `tnwks-source-copies-<prod account ID>` |
| Versions, Object Lock | On from the creation of the bucket |
| Default retention | `default_retention_days`, in compliance mode |
| Lifecycle | A copy goes after `expiration_days`, an older version when its lock ends, then the delete marker. An unfinished upload goes after 7 days |
| Encryption, access | SSE-S3, no public access, `BucketOwnerEnforced`, TLS only |

## Who may do what

The bucket policy grants nothing, and it refuses the rest to each principal:

| Principal | Settings | Objects |
| --- | --- | --- |
| The SSO admin role and the root user of the prod account | Read and change | Read, add, delete. A locked version stays |
| `tnwks-org-init-role`, in a CI plan | Read | List the keys. No read, no add, no delete |
| The role of the copy job (`job_role_name`) | None | Add and list |
| Each other principal | Read, if its own policy lets it | List, if its own policy lets it |

A lock of more than `lock_cap_days` days is refused to each principal.

Key names are visible to CI. The copy job must not put the name of a private repo
in a key.

## What the plan proves

The name of the SSO admin role ends in a random suffix. The policy holds a
pattern, not the name, so a new suffix still matches. The plan reads the real
values and stops if one of these is false:

1. The account has exactly one SSO admin role, and its ARN matches the policy.
2. The login of the run matches the policy. A CI plan leaves this one out,
   because its login must not match.
3. `tnwks-org-init-role` does not match.

The provider takes one account ID only, so a login in another account stops too.

## A change of the retention

`default_retention_days` updates the bucket in place. It holds for new versions
only: a version keeps the lock that it got.
