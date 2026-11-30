"""The Kopia repositories of the household and infra trust domains
(kubernetes/apps/kopiur-system/agents-household-repository and
agents-infra-repository; docs/operations/backups.md, "The main repository").

Each is the repository of main with its own names: its own prefix, role,
certificate, password, session and refresher, and a grant for its own trust
domain only. The ClusterRepository is listed only after the first refresh and
the password check (steps 3 and 4 of "The finance repository"), and the
Terraform entry of each prefix is in environments/prod/aws/main.tf.
"""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
KOPIUR = ROOT / "kubernetes/apps/kopiur-system"
MAIN = KOPIUR / "agents-main-repository"
DOMAINS = ("household", "infra")
PLAIN = ("ks.yaml", "app/kustomization.yaml", "app/clusterrepository.yaml", "app/cronjob.yaml", "app/rbac.yaml",
         "app/secret-sts.yaml")


def docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def renamed(text: str, domain: str) -> str:
    return (text.replace("agents-main", f"agents-{domain}").replace("AGENTS_MAIN", f"AGENTS_{domain.upper()}")
            .replace("kopiur-main/", f"kopiur-{domain}/"))


def schedules(objects: list[dict]) -> list:
    out = []
    for o in objects:
        if o["kind"] == "CronJob":
            out.append(o["spec"].pop("schedule"))
        if o["kind"] == "ClusterRepository":
            for kind in ("quick", "full"):
                out.append(o["spec"]["maintenance"]["schedule"][kind].pop("cron"))
    return out


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("name", PLAIN)
def test_each_file_is_the_one_of_main_with_the_names_of_its_domain(domain, name):
    mine = docs(KOPIUR / f"agents-{domain}-repository" / name)
    theirs = yaml.safe_load_all(renamed((MAIN / name).read_text(), domain))
    theirs = [d for d in theirs if d]
    schedules(mine), schedules(theirs)
    if name == "app/kustomization.yaml":
        # The ClusterRepository comes in its own step.
        theirs[0]["resources"].remove("./clusterrepository.yaml")
    assert mine == theirs


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_repository_has_its_own_prefix_session_password_and_grant(domain):
    (repo,) = docs(KOPIUR / f"agents-{domain}-repository/app/clusterrepository.yaml")
    assert repo["metadata"]["name"] == f"agents-{domain}"
    # Not kopiur-agents-*: the list deny of the agents repository matches that.
    assert repo["spec"]["backend"]["s3"]["prefix"] == f"kopiur-{domain}/"
    assert repo["spec"]["backend"]["s3"]["auth"]["secretRef"]["name"] == f"aws-backup-sts-agents-{domain}"
    assert repo["spec"]["encryption"]["passwordSecretRef"]["name"] == f"kopiur-repository-agents-{domain}"
    assert repo["spec"]["allowedNamespaces"]["list"] == ["kopiur-system", f"agents-{domain}"]
    (job,) = docs(KOPIUR / f"agents-{domain}-repository/app/cronjob.yaml")
    env = {e["name"]: e["value"] for e in job["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["env"]}
    assert env["PROFILE_ARN"] == f"${{RA_AGENTS_{domain.upper()}_BACKUPS_PROFILE_ARN}}"
    assert env["ROLE_ARN"] == f"${{RA_AGENTS_{domain.upper()}_BACKUPS_ROLE_ARN}}"
    assert env["SECRET_NAME"] == f"aws-backup-sts-agents-{domain}"


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("name", ["secret-certificate.sops.yaml", "secret-password.sops.yaml"])
def test_the_secrets_are_encrypted_to_kms_and_age(domain, name):
    text = (KOPIUR / f"agents-{domain}-repository/app" / name).read_text()
    (secret,) = docs(KOPIUR / f"agents-{domain}-repository/app" / name)
    assert secret["metadata"]["namespace"] == "kopiur-system"
    for value in secret["stringData"].values():
        assert value.startswith("ENC[")
    assert secret["sops"]["kms"] and secret["sops"]["age"]
    assert "pending" not in text


def test_the_schedules_are_off_the_other_repositories():
    """No two repositories share a minute of maintenance or of refresh."""
    quick, full, refresh = [], [], []
    for repo in sorted(KOPIUR.glob("agents*-repository")):
        (r,) = docs(repo / "app/clusterrepository.yaml")
        quick.append(r["spec"]["maintenance"]["schedule"]["quick"]["cron"].split()[0])
        full.append(" ".join(r["spec"]["maintenance"]["schedule"]["full"]["cron"].split()[:2]))
        (job,) = docs(repo / "app/cronjob.yaml")
        refresh += job["spec"]["schedule"].split()[0].split(",")
    (shared,) = docs(KOPIUR / "kopiur/repository/clusterrepository.yaml")
    quick.append(shared["spec"]["maintenance"]["schedule"]["quick"]["cron"].split()[0])
    full.append(" ".join(shared["spec"]["maintenance"]["schedule"]["full"]["cron"].split()[:2]))
    refresh += ["0", "30"]
    for values in (quick, full, refresh):
        assert len(values) == len(set(values)), values


def test_the_terraform_entries_name_the_same_prefixes_and_names():
    text = (ROOT / "infrastructure/terraform/environments/prod/aws/main.tf").read_text()
    for domain in DOMAINS:
        entry = re.search(rf'"agents-{domain}"\s*=\s*\{{(.*?)\}}', text, re.DOTALL)
        if entry is None:
            pytest.skip("the Terraform entries come in their own pull request")
        assert f'"homelab-wsl-agents-{domain}-backups"' in entry.group(1)
        assert f'"kopiur-{domain}/"' in entry.group(1)
