# aws-state

The state bucket of each Terraform root, its policy, the plan and apply role
of each CI root, their permissions boundary, and a trail of the object reads and writes of the bucket.
Called by environments/bootstrap/state, which CI applies (step 0 of effort
0018). Its
README has the steps, the contracts with the other roots (C1, C2) and the way
back.

The module sits outside modules/aws/ on purpose: the CI group of prod/aws
plans on each change under modules/aws/, and this module is not part of
prod/aws.
