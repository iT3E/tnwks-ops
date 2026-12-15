## ---------------------------------------------------------------------------------------------------------------------
## CLOUDTRAIL: THE TRAIL OF THE STATE BUCKET
## Data events only: each object read and write of the state bucket leaves a record (threat 4
## of the Design Doc of effort 0018). The organization trail of prod/aws keeps the management
## events, so this trail logs none. The bucket is in one region, so the trail is too.
## ---------------------------------------------------------------------------------------------------------------------

resource "aws_cloudtrail" "state" {
  name           = var.trail_name
  s3_bucket_name = aws_s3_bucket.trail.id

  is_multi_region_trail         = false
  include_global_service_events = false
  enable_log_file_validation    = true

  advanced_event_selector {
    name = "Object reads and writes of the state bucket"

    field_selector {
      field  = "eventCategory"
      equals = ["Data"]
    }

    field_selector {
      field  = "resources.type"
      equals = ["AWS::S3::Object"]
    }

    field_selector {
      field       = "resources.ARN"
      starts_with = ["${aws_s3_bucket.state.arn}/"]
    }
  }

  depends_on = [aws_s3_bucket_policy.trail]
}
