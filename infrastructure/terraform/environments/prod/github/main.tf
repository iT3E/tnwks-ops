## ---------------------------------------------------------------------------------------------------------------------
## MAIN
## Thin root module: modules/github holds the resources, this file the values,
## and secrets.sops.yaml the token.
##
## The repositories of the iT3E account, as they were when this root was
## added: every value below was read from the API and imported as is. An
## entry lists only what differs from a new repository's defaults
## (modules/github/variables.tf). Private repositories have no
## security_and_analysis or rulesets: the account's plan doesn't offer them.
##
## Anything added here that already exists on GitHub needs an import block
## in this root first (in an imports.tf, removed once applied), or the apply
## fails on "already exists". The import ID of a repository is its name; for
## one held in SOPS, wrap the name in nonsensitive(), since an import ID
## can't be sensitive (docs/operations/github.md).
##
## This root manages the ruleset and the prod environment that gate its own
## apply. A change that locks CI out is undone with `task github:apply`
## (docs/operations/github.md).
## ---------------------------------------------------------------------------------------------------------------------

locals {
  # GitHub user ID of the account owner, the reviewer of external-contributions.
  owner_user_id = 26583558

  # GitHub App ID of GitHub Actions: required checks must come from it.
  github_actions_app_id = 15368

  # GitHub App ID of tnwks-required-checks. Only jobs of main hold its key
  # (local.required_checks_environment), so no workflow of another branch
  # can post its checks (tnwks-ops issue 3116, fix 3). The rulesets switch
  # their required checks to it once its checks were right in shadow mode.
  checks_app_id = 6261415

  # GitHub App that may push to main past the ruleset (a bypass actor of the
  # live ruleset).
  bypass_app_id = 5472969

  # GitHub App ID of Renovate (the Mend App, slug renovate). It may merge past
  # the review ruleset of a repository (design 0011 v1.3), so its automerge
  # works as before. The checks of the main ruleset still bind it.
  renovate_app_id = 2740

  # GitHub App ID of tnwks-infra-agent, the App of the infra agent
  # (docs/apps/github-token.md). It pushes the agent/* branches.
  infra_agent_app_id = 6002650

  # Design 0011 v1.3 (tnwks-coe, section 4.5), the review ruleset of a public
  # repository: a pull request to main needs one approving review on its last
  # push, and a change of an owner-only path (.github/CODEOWNERS, the hard
  # tier of the merge check) needs the review of the owner. The reviewer App
  # approves an agent head on a model yes. A push dismisses the approvals.
  # Admins and the release App bypass it as they bypass main. Renovate
  # bypasses this ruleset only, so the checks of main still bind its
  # automerge. tnwks-agent-image ran the pilot.
  review_ruleset = {
    include = ["~DEFAULT_BRANCH"]
    bypass_actors = [
      { actor_type = "RepositoryRole", actor_id = 5 },
      { actor_type = "Integration", actor_id = local.bypass_app_id },
      { actor_type = "Integration", actor_id = local.renovate_app_id, bypass_mode = "pull_request" },
    ]
    pull_request = {
      allowed_merge_methods           = ["squash"]
      required_approving_review_count = 1
      dismiss_stale_reviews_on_push   = true
      require_code_owner_review       = true
      require_last_push_approval      = true
    }
  }

  # The ruleset of a public repository with no checks of its own: a pull
  # request for each change of the default branch. The owner, as admin
  # (repository role 5), may still push past it. No check is required: these
  # repositories run none that every pull request has.
  pr_required_ruleset = {
    include = ["~DEFAULT_BRANCH"]
    bypass_actors = [
      { actor_type = "RepositoryRole", actor_id = 5 },
    ]
    pull_request = {}
  }

  # The pull request ruleset of a public repository whose release job pushes
  # to main with the release GitHub App (release_app_variables and the secret
  # RELEASE_APP_PRIVATE_KEY): the App bypasses it as well, as on tnwks-ops.
  # GITHUB_TOKEN can't bypass a ruleset, so a repository whose release still
  # pushes with it can't have this yet.
  release_app_ruleset = merge(local.pr_required_ruleset, {
    bypass_actors = [
      { actor_type = "RepositoryRole", actor_id = 5 },
      { actor_type = "Integration", actor_id = local.bypass_app_id },
    ]
  })

  # The release App ruleset of a public repository with the privacy standard
  # (privacy_environment, or the environment privacy of github-workflows),
  # which also requires the commit status privacy / pr from GitHub Actions on
  # a PR head. privacy-pr.yaml (self-privacy-pr.yaml on github-workflows)
  # posts it from main (workflow_run) with GITHUB_TOKEN and the environment
  # privacy, after it checks the PR with the list. On a PR, privacy / privacy
  # passes without the list, so only this status checks it (design 0010 in
  # tnwks-coe, OQ-003). A repository gets it once privacy-pr.yaml is on
  # main: workflow_run runs the file of main, so no PR could get it before.
  privacy_pr_ruleset = merge(local.release_app_ruleset, {
    required_status_checks = {
      checks = { "privacy / pr" = local.github_actions_app_id }
    }
  })

  # Secret scanning and push protection, on every public repository: GitHub
  # refuses a push that holds a known secret pattern, from any client, the
  # agents included (design 0010 in tnwks-coe).
  scanning_on = {
    secret_scanning                 = "enabled"
    secret_scanning_push_protection = "enabled"
  }

  # The variables of a public repository whose release job pushes with the
  # release GitHub App. release.yaml passes RELEASE_APP_CLIENT_ID as
  # app-client-id (with the secret RELEASE_APP_PRIVATE_KEY, set by hand),
  # so the App, not GITHUB_TOKEN, pushes the release commit and tag.
  release_app_variables = {
    # The client ID of the release GitHub App, the same App as tnwks-ops
    # (public by design).
    RELEASE_APP_CLIENT_ID = "Iv23li4tvKlTdMwPMmJR"
  }

  repositories = {
    #####################################
    ##             public              ##
    #####################################

    tnwks-ops = {
      visibility            = "public"
      description           = "A mono repository for my home infrastructure and Kubernetes cluster which adheres to Infrastructure as Code (IaC) and GitOps practices where possible"
      homepage_url          = "https://iT3E.github.io/tnwks-ops"
      security_and_analysis = local.scanning_on

      vulnerability_alerts = true
      actions = {
        enabled         = true
        allowed_actions = "all"
      }
      workflow_permissions = {
        default_workflow_permissions     = "read"
        can_approve_pull_request_reviews = false
      }
      variables = {
        # The release GitHub App's client ID (public by design).
        RELEASE_APP_CLIENT_ID = "Iv23li4tvKlTdMwPMmJR"
        # Turns on the UniFi root in terraform.yaml (docs/network/unifi.md).
        UNIFI_TERRAFORM_ENABLED = "true"
        # Where renovate-review.yaml sends a review: "host" (the hook of the
        # gateway on the host) or "platform" (the run receiver of the
        # workflow agents). Any value but "platform" is the host. A change of
        # this line, merged by the owner, is the move and its way back
        # (docs/operations/renovate.md, "The route of a review").
        RENOVATE_REVIEW_ROUTE = "platform"
      }

      environments = {
        # Approval gate for Terraform plans on other people's PRs
        # (terraform.yaml, plan-approval).
        external-contributions = {
          reviewer_users = [local.owner_user_id]
        }
        # The admin apply of the state move (state-move.yaml, steps with
        # state-admin): the owner approves, admins cannot bypass, main only.
        # The environment check of the workflow stops a run without these.
        state-admin = {
          deployment_branch_policy = {
            protected_branches     = false
            custom_branch_policies = true
          }
          branch_patterns   = ["main"]
          reviewer_users    = [local.owner_user_id]
          can_admins_bypass = false
        }
        # Deployments from main only. Its variables' values come from SOPS
        # (local.openclaw_hooks_variables).
        openclaw-hooks = {
          deployment_branch_policy = {
            protected_branches     = false
            custom_branch_policies = true
          }
          branch_patterns = ["main"]
          variables       = local.openclaw_hooks_variables
        }
        # The review job of the platform route (renovate-review.yaml). Its
        # secret RUN_RECEIVER_TOKEN stays by hand. Deployments from main
        # only, so a job of another branch can not read it.
        run-receiver = {
          deployment_branch_policy = {
            protected_branches     = false
            custom_branch_policies = true
          }
          branch_patterns = ["main"]
        }
        # Terraform applies (terraform.yaml, apply): protected branches only.
        prod = {
          deployment_branch_policy = {
            protected_branches     = true
            custom_branch_policies = false
          }
        }
        # The owner's approval of each patch window of a Windows host, by its
        # neutral key (.github/workflows/windows-patch.yaml,
        # docs/operations/windows-patching.md).
        patch-site1 = local.patch_environment
        patch-site2 = local.patch_environment
        # The key of the release job (local.release_environment).
        release = local.release_environment
        # The jobs check, discard and handoff of state-move.yaml: TF_API_TOKEN
        # and RELEASE_APP_PRIVATE_KEY, set by hand, from main only.
        state-move = local.release_environment
        # The key of tnwks-required-checks (local.required_checks_environment).
        required-checks = local.required_checks_environment
      }

      # Flux's notification receiver: a push reconciles the clusters without
      # waiting for the interval. Its URL is under SECRET_DOMAIN, so it comes
      # from tnwks-ops.sops.yaml. Its secret belongs to the receiver and is
      # never in this root (modules/github/webhooks.tf).
      webhooks = {
        flux = {
          url    = data.sops_file.tnwks_ops.data["webhooks.flux.url"]
          events = ["push"]
        }
      }

      rulesets = {
        # The required checks and squash-only merges of AGENTS.md. Admins
        # (repository role 5) and one GitHub App bypass it. Its pull_request
        # rule also has require_extra_approval_for_unattributed_changes =
        # true, which the provider can't express (modules/github/rulesets.tf).
        main = {
          include = ["~DEFAULT_BRANCH"]
          bypass_actors = [
            { actor_type = "RepositoryRole", actor_id = 5 },
            { actor_type = "Integration", actor_id = local.bypass_app_id },
          ]
          deletion         = true
          non_fast_forward = true
          pull_request = {
            allowed_merge_methods = ["squash"]
          }
          required_status_checks = {
            checks = {
              "Build Success"             = local.github_actions_app_id
              "betterleaks / betterleaks" = local.github_actions_app_id
              "privacy / privacy"         = local.github_actions_app_id
              # Only the owner's label passes it (docs/operations/renovate.md).
              "Owner label" = local.github_actions_app_id
            }
          }
        }

        # Only the App of the infra agent, the release App (the branches
        # agent/handoff-* of state-move.yaml) and admins create or update an
        # agent/ branch. Deletion stays open, so a merge still removes its
        # branch. **/* matches at each depth: GitHub reads a last ** as *.
        agent-branches = {
          include = ["refs/heads/agent/**/*"]
          bypass_actors = [
            { actor_type = "RepositoryRole", actor_id = 5 },
            { actor_type = "Integration", actor_id = local.bypass_app_id },
            { actor_type = "Integration", actor_id = local.infra_agent_app_id },
          ]
          creation = true
          update   = true
        }
      }
    }

    github-workflows = {
      visibility            = "public"
      description           = "Reusable GitHub Actions workflows and Renovate presets for app repos"
      topics                = ["github-actions", "renovate-config", "reusable-workflows"]
      has_wiki              = false
      has_projects          = false
      allow_merge_commit    = false
      allow_rebase_merge    = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The PRIVACY_TERMS secret of its own privacy checks (self-privacy.yaml
      # on push to main, self-privacy-pr.yaml on workflow_run, which runs
      # from main): only a job of main can read it (design 0010 in
      # tnwks-coe, OQ-003). A run created the environment with no policy, so
      # a workflow of any branch could take the secret until this. No v*
      # pattern: no workflow of this repository takes the environment on a
      # tag. Its value is set by task privacy:sync, never here.
      environments = {
        privacy = {
          deployment_branch_policy = {
            protected_branches     = false
            custom_branch_policies = true
          }
          branch_patterns = ["main"]
        }
        # The key of the release job (local.release_environment).
        release = local.release_environment
      }
    }

    app-repo-template = {
      visibility            = "public"
      description           = "Copier template for app repos; their CI runs from iT3E/github-workflows"
      topics                = ["copier-template", "github-actions"]
      has_wiki              = false
      is_template           = true
      allow_merge_commit    = false
      allow_rebase_merge    = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
    }

    tnwks-model-bridge = {
      visibility            = "public"
      description           = "The model bridge of the tnwks agent platform: the model gateway reaches the Claude plan through the Claude Agent SDK"
      has_wiki              = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy. Its tag ruleset (privacy_release_tags) waits for the release
      # App on this repository: without it the apply fails (422).
      privacy_environment = true
    }

    tnwks-workflow-agents = {
      visibility            = "public"
      description           = "The workflow agents of the tnwks agent platform, with the run receiver and the run job"
      has_wiki              = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy. Its tag ruleset (privacy_release_tags) waits for the release
      # App on this repository: without it the apply fails (422).
      privacy_environment = true
    }

    tnwks-agent-image = {
      visibility            = "public"
      description           = "The derived image of the personal agents on the tnwks agent platform"
      has_wiki              = false
      security_and_analysis = local.scanning_on

      variables = {
        # The client ID of the release GitHub App, the same App as tnwks-ops
        # (public by design). release.yaml passes it as app-client-id, so
        # the App pushes the release commit and tag.
        RELEASE_APP_CLIENT_ID = "Iv23li4tvKlTdMwPMmJR"
      }

      rulesets = {
        # The main ruleset of tnwks-ops, with this repository's checks: the
        # two scans and the two jobs of Build, which run on every pull
        # request. Admins (repository role 5) and the release GitHub App
        # bypass it; GITHUB_TOKEN can't, so releases need the App.
        main = {
          include = ["~DEFAULT_BRANCH"]
          bypass_actors = [
            { actor_type = "RepositoryRole", actor_id = 5 },
            { actor_type = "Integration", actor_id = local.bypass_app_id },
          ]
          deletion         = true
          non_fast_forward = true
          pull_request = {
            allowed_merge_methods = ["squash"]
          }
          required_status_checks = {
            checks = {
              "betterleaks / betterleaks" = local.github_actions_app_id
              "privacy / privacy"         = local.github_actions_app_id
              "python / check"            = local.github_actions_app_id
              "image / image"             = local.github_actions_app_id
              # The commit status of privacy-pr.yaml (local.privacy_pr_ruleset).
              "privacy / pr" = local.github_actions_app_id
            }
          }
        }
        # Design 0011 v1.3, the pilot: a pull request to main needs one
        # approving review on its last push, and a change of an owner-only
        # path (.github/CODEOWNERS, the hard tier of the merge check) needs
        # the review of the owner. The reviewer App approves an agent head on
        # a model yes. A push dismisses the approvals. Admins and the release
        # App bypass it as they bypass main. Renovate bypasses this ruleset
        # only, so the checks of main still bind its automerge.
        review = local.review_ruleset
      }
      # The environment release holds the key of the release job
      # (local.release_environment), required-checks the key of
      # tnwks-required-checks (local.required_checks_environment).
      environments = {
        release         = local.release_environment
        required-checks = local.required_checks_environment
      }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy. Its tag ruleset (privacy_release_tags) waits for the release
      # App on this repository: without it the apply fails (422).
      privacy_environment = true
    }

    # Imported (imports.tf): public, with releases of their own.
    tnwks-host-mcp = {
      visibility            = "public"
      description           = "The image of the host MCP server (a pinned ssh-mcp build) with its checks"
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    tnwks-vault-mcp = {
      visibility            = "public"
      description           = "The reference MCP file server for one directory, over Streamable HTTP"
      has_wiki              = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The diagram server of the agents: Excalidraw's own exporter in headless
    # Chromium, behind the MCP gateway, so an agent renders the views of the
    # coe-diagram kit of tnwks-coe with no egress (tnwks-coe effort 0011).
    tnwks-diagram-mcp = {
      visibility            = "public"
      description           = "Renders Excalidraw scenes to SVG and PNG with Excalidraw's own exporter, over MCP Streamable HTTP"
      has_wiki              = false
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The calendar server of the household: google-calendar-mcp from its
    # upstream release, built as an image for the gateway route
    # household-calendar (tnwks-coe effort 0014, ADR-062). auto_init gave it
    # a main branch for its first files. Its ruleset came after the owner
    # installed the release App on it: GitHub refuses a bypass actor that
    # is not installed (422, as on tnwks-diagram-mcp).
    tnwks-calendar-mcp = {
      visibility            = "public"
      description           = "google-calendar-mcp built as an image for the household agent, over MCP Streamable HTTP"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The recipe server of the household: daften/mealie-mcp built from its
    # release commit (v1.1.0, d6c1400) as an image for the gateway route of
    # Mealie (tnwks-coe effort 0021, ADR-093). auto_init gave it a main
    # branch for its first files. Its ruleset came after the owner installed
    # the release App on it: GitHub refuses a bypass actor that is not
    # installed (422, as on tnwks-diagram-mcp).
    tnwks-mealie-mcp = {
      visibility            = "public"
      description           = "daften/mealie-mcp built from its release commit as an image for the household agent"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The sandbox image of the agents: python slim, the image the sandboxes
    # run today, with git and the test tools of the repositories, so an
    # agent runs a repository's own checks before it pushes (tnwks-coe
    # effort 0010, OQ-012). auto_init gave it a main branch for its first
    # files. Its ruleset came after the owner installed the release App on it:
    # GitHub refuses a bypass actor that is not installed (422, as on
    # tnwks-diagram-mcp).
    tnwks-sandbox-image = {
      visibility            = "public"
      description           = "The sandbox image of the tnwks agents: python slim with git and the test tools of the repositories"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets = {
        # The pull request ruleset, and the commit status privacy / pr from
        # GitHub Actions on a PR head: privacy-pr.yaml of github-workflows
        # posts it from main (workflow_run), with the environment privacy,
        # after it checks the PR with the list. On a PR, privacy / privacy
        # passes without the list, so only this status checks it (design
        # 0010 in tnwks-coe, OQ-003).
        main = merge(local.release_app_ruleset, {
          required_status_checks = {
            checks = { "privacy / pr" = local.github_actions_app_id }
          }
        })
        review = local.review_ruleset
      }
      # The environment release holds the key of the release job
      # (local.release_environment), required-checks the key of
      # tnwks-required-checks (local.required_checks_environment).
      environments = {
        release         = local.release_environment
        required-checks = local.required_checks_environment
      }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The git gate of the agents: stock git http-backend with a pre-receive
    # hook, so a sandbox clones and pushes with plain git and holds no GitHub
    # credential. The gate holds the token, lets only agent/* branches
    # through, refuses workflow changes and denylist terms, and forwards the
    # push to GitHub (tnwks-coe effort 0010). auto_init gave it a main branch
    # for its first files. Its ruleset came after the owner installed the
    # release App on it: GitHub refuses a bypass actor that is not installed
    # (422, as on tnwks-diagram-mcp).
    tnwks-git-gate = {
      visibility            = "public"
      description           = "The git gate of the tnwks agents: git http-backend with a pre-receive hook that checks each push before it reaches GitHub"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      rulesets              = { main = local.privacy_pr_ruleset, review = local.review_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    vyos-config = {
      visibility            = "public"
      security_and_analysis = local.scanning_on
      rulesets              = { main = local.pr_required_ruleset }
    }

    nixos-dotfiles = {
      visibility            = "public"
      description           = "NixOS Dotfiles"
      security_and_analysis = local.scanning_on
      rulesets              = { main = local.pr_required_ruleset }
    }

    mac-dotfiles = {
      visibility            = "public"
      security_and_analysis = local.scanning_on
      rulesets              = { main = local.pr_required_ruleset }
    }

    dotfiles = {
      visibility            = "public"
      security_and_analysis = local.scanning_on
      rulesets              = { main = local.pr_required_ruleset }
    }

    # The account's default community health files: GitHub uses its
    # pull_request_template.md for every repository of the account, private
    # ones too, that has none of its own (docs/operations/github.md). GitHub
    # reads it only from a public repository named .github. auto_init gives
    # it a first commit, so main exists for the ruleset and the template.
    # Terraform owns the template (files): change it here; an edit made in
    # iT3E/.github is drift, and the next apply reverts it.
    ".github" = {
      visibility            = "public"
      description           = "Default community health files of the iT3E account: the pull request template every repository starts from"
      has_wiki              = false
      has_projects          = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      rulesets              = { main = local.pr_required_ruleset }

      # A quoted string, not a file: each "- " keeps its trailing space,
      # which .editorconfig would trim from a file.
      files = {
        "pull_request_template.md" = "# What\n- \n\n# Why\n- \n\n# Notes\n- \n"
      }
    }

    #####################################
    ##            private              ##
    #####################################
    # Those already named elsewhere in this repo, outside the paths
    # .github/privacy-allow exempts. The rest are sops_repositories below.

    # Public before, then made private by the owner (found 2026-12-04, owner
    # decision to keep them private). Their names were already in this file. The rulesets of these five left the state by
    # hand (terraform state rm): GitHub refuses to read a ruleset of a private
    # repository on this plan, so a refresh of them fails with 403.

    angular-sandbox = {
      visibility = "private"
    }

    bookbot = {
      visibility = "private"
    }

    bootdev-astroids = {
      visibility = "private"
    }

    flask-blog = {
      visibility = "private"
    }

    hass-config = {
      visibility = "private"
    }

    tnwks-coe = {
      visibility = "private"
      has_wiki   = false
    }

    # Public since 2026-12-31.
    tnwks-finance-sync = {
      visibility            = "public"
      description           = "Simplifi to Firefly III sync and Amazon order enrichment jobs (container image)"
      has_wiki              = false
      security_and_analysis = local.scanning_on
    }

    # Public since 2026-12-31.
    tnwks-packing-api = {
      visibility            = "public"
      description           = "Tiny Go API backing the editable, synced Van Trip packing list (sites.tnwks.us)"
      has_wiki              = false
      security_and_analysis = local.scanning_on
    }

    tnwks-sites = {
      visibility = "private"
      has_wiki   = false
    }

    # Public since 2026-12-31.
    tnwks-ski-planner = {
      visibility            = "public"
      description           = "Ski day planner for a small group (container image)"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
      variables             = local.release_app_variables
      # No review ruleset: the merge of an agent needs a green Merge gate
      # (docs/apps/write-guard.md, the gate list).
      rulesets = { main = local.privacy_pr_ruleset }
      # The environment release holds the key of the release job
      # (local.release_environment).
      environments = { release = local.release_environment }
      # The privacy standard (modules/github/variables.tf): the environment
      # privacy and the tag ruleset release-tags.
      privacy_environment  = true
      privacy_release_tags = true
    }

    # The storefront backend, in a new repository with one start commit.
    # auto_init gives it a main branch for its first files.
    tnwks-things-api = {
      visibility            = "public"
      description           = "Small Go storefront API (container image)"
      has_wiki              = false
      auto_init             = true
      security_and_analysis = local.scanning_on
    }

    # Public since 2026-12-31.
    tnwks-transcriber = {
      visibility            = "public"
      description           = "Frigate speech to diarized transcripts (WhisperX on CPU) in Postgres"
      has_wiki              = false
      security_and_analysis = local.scanning_on
    }

    # Public since 2026-12-31.
    tnwks-transcriber-web = {
      visibility            = "public"
      description           = "Frontend for tnwks-transcriber: transcripts, audio, speaker labeling and summaries"
      has_wiki              = false
      security_and_analysis = local.scanning_on
    }
  }

  # Private repositories whose names stay out of this public repo. Each has a
  # neutral key here and its name (and description, where it has one) under
  # the same key in repositories.sops.yaml. Keys are state addresses and show
  # in CI output: never rename or reuse one, and add new ones as the next
  # number (docs/operations/github.md).
  sops_repositories = {
    private1 = {
      visibility = "private"
      has_wiki   = false
    }
    private2 = {
      visibility = "private"
      has_wiki   = false
    }
    private3 = {
      visibility = "private"
      has_wiki   = false
    }
    private4 = {
      visibility = "private"
      has_wiki   = false
    }
    private5 = {
      visibility = "private"
      has_wiki   = false
    }
  }

  # The environment release of each repository whose release job pushes with
  # the release GitHub App (local.release_app_variables, and tnwks-ops and
  # tnwks-agent-image with their own variables): it holds the secret
  # RELEASE_APP_PRIVATE_KEY, set by hand. A repository secret reaches a
  # workflow that an agent pushes to any branch; an environment that deploys
  # from main only does not (tnwks-ops issue 3116). The release job runs on
  # main (push and workflow_dispatch) and never on a tag, so no v* pattern.
  # tnwks-ops gives the same policy to state-move, which holds TF_API_TOKEN
  # and the release key for the jobs of state-move.yaml with no environment
  # of their own.
  release_environment = {
    deployment_branch_policy = {
      protected_branches     = false
      custom_branch_policies = true
    }
    branch_patterns = ["main"]
  }

  # The environment required-checks of each repository whose required checks
  # come from tnwks-required-checks (local.checks_app_id): it holds the App's
  # key, the secret CHECKS_APP_PRIVATE_KEY, set by hand, and deploys from
  # main only, so only a job of main (github-workflows' required-checks.yaml
  # and privacy-pr.yaml, on workflow_run) can post as the App. Its variable is
  # the App's client ID (public).
  required_checks_environment = {
    deployment_branch_policy = {
      protected_branches     = false
      custom_branch_policies = true
    }
    branch_patterns = ["main"]
    variables = {
      CHECKS_APP_CLIENT_ID = "Iv23liLFAZ9FyuAZ0sj4"
    }
  }

  # The environment of the patch windows of each Windows host (Design Doc
  # 0008 of the CoE, Appendix F). The owner is the one reviewer: required
  # reviewers work on a public repository on this plan. He starts each run and
  # approves it, so prevent_self_review stays false: true would stop the user
  # who started a run from approving it. can_admins_bypass is false, so no
  # run skips the approval (the module default is true). Only protected
  # branches deploy, so only main arms a window. The workflow checks these
  # values before its gate.
  patch_environment = {
    reviewer_users      = [local.owner_user_id]
    prevent_self_review = false
    can_admins_bypass   = false
    deployment_branch_policy = {
      protected_branches     = true
      custom_branch_policies = false
    }
  }

  # The openclaw-hooks environment's variables: names here, values in SOPS
  # (they may identify a person). tnwks-ops.sops.yaml is masked in CI's log;
  # OPENCLAW_NOTIFY_ACCOUNT is too short to mask (sops-mask.py refuses it),
  # so it is in unmasked.sops.yaml. nonsensitive(), as for the repository
  # names below: GitHub returns variable values unmarked, so marked values
  # plan as an in-place update of each variable (sensitivity only, same
  # value). What keeps them out of public CI logs is the action printing no
  # plan body, and the mask for the masked file (docs/operations/github.md).
  openclaw_hooks_variables = merge(
    {
      for name in ["OPENCLAW_NOTIFY_CHANNEL", "OPENCLAW_NOTIFY_TO"] :
      name => nonsensitive(data.sops_file.tnwks_ops.data["environments.openclaw-hooks.variables.${name}"])
    },
    {
      for name in ["OPENCLAW_NOTIFY_ACCOUNT"] :
      name => nonsensitive(data.sops_file.unmasked.data["environments.openclaw-hooks.variables.${name}"])
    },
  )
}

module "github" {
  source = "../../../modules/github"

  # nonsensitive(): GitHub returns name and description unmarked, so marked
  # values here plan as an in-place update of each repository (sensitivity
  # only, same values) and the apply would rewrite it. The mark would hide
  # nothing anyway: the provider's id, full_name and URL attributes carry
  # the name unmarked. What keeps the names out of public CI logs is the
  # action printing no plan body (docs/operations/github.md, Public logs).
  # sops leaves an empty string unencrypted, so an empty description is left
  # out of the file and defaults to "" here.
  repositories = merge(local.repositories, {
    for key, repo in local.sops_repositories : key => merge(repo, {
      name        = nonsensitive(data.sops_file.repositories.data["${key}.name"])
      description = nonsensitive(lookup(data.sops_file.repositories.data, "${key}.description", ""))
    })
  })

  # The release GitHub App: the one actor that creates, moves or deletes a
  # v* tag of an entry with privacy_release_tags.
  release_app_id = local.bypass_app_id
}
