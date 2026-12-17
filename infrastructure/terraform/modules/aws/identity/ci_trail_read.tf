## ---------------------------------------------------------------------------------------------------------------------
## THE CI ROLES OF BOOTSTRAP/STATE LIST THE TRAIL BUCKET
## The policy of each CI role of bootstrap/state lists only the state bucket, but the refresh
## of the trail bucket needs s3:ListBucket on it: without it the provider finds no bucket and
## the plan makes it again. A role of bootstrap/state cannot change its own policy, so this
## root grants the list. It stays after step 0, unlike the temporary role.
## ---------------------------------------------------------------------------------------------------------------------

data "aws_iam_policy_document" "ci_trail_read" {
  count = var.ci_trail_read == null ? 0 : 1

  statement {
    sid       = "ListTheTrailBucket"
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${var.ci_trail_read.trail_bucket_name}"]
  }
}

resource "aws_iam_role_policy" "ci_trail_read" {
  for_each = var.ci_trail_read == null ? toset([]) : var.ci_trail_read.role_names

  name   = "trail-read"
  role   = each.key
  policy = data.aws_iam_policy_document.ci_trail_read[0].json
}
