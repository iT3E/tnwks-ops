# Ski planner

A private page that helps a small group to choose a ski day. It has no public
name yet. Today it is a database, a router, and a test version of the page on
the home network. The code is in the public repository
`tnwks-ski-planner`.

Manifests: `kubernetes/apps/ski-planner/`. It runs on homelab-wsl-02. The
standby of its database is on homelab-wsl.

| Part | What | Where |
| --- | --- | --- |
| Namespace `ski-planner` | `restricted` Pod Security, deny by default | `namespace.yaml` |
| Database `ski-planner-pg` | CloudNativePG, 5 GiB, 1 GiB of memory at most | `ks.yaml`, `db/` |
| Router | [Valhalla](https://github.com/valhalla/valhalla), upstream image pinned by digest | `router/` |
| Test version | Two pods of one image: the page, and its collector | `app-ks.yaml`, `app/` |
| Data build | CronJob `router-data` | `router/app/scripts/build.sh` |
| Terrain check | CronJob `terrain-check`, suspended | `terrain-check/` |
| Test of the models | CronJob `ski-planner-summary-test`, suspended | `summary-test/` |

## The terrain check

The CronJob `terrain-check` runs both versions of an open terrain model on one
square of 10 km near Mt. Hood and compares them with a public map. The code, the
frozen settings and the licenses are in tnwks-ski-planner
(`tools/terrain_model`, `docs/terrain-model.md`). The app does not use the result.

It uses 8 GiB of memory and 4 cores at most, and stops after 12 hours. It is
suspended. For one run, set `schedule` to a minute of that day and `suspend` to
false in one pull request. Read the result, then remove `terrain-check/`, its policy and its line in the overlay:

```sh
kubectl -n ski-planner logs -l app.kubernetes.io/name=terrain-check --tail=-1 | grep -E 'v[23]:|RESULT'
```

## The test version

`https://ski.internal.tnwks.us` and the same name under the apex, on the home
network and the VPN only: the internal ingress of homelab-wsl-02 and a record of
the router for each name (`wsl02_ski` and `apex_apps` in `dns-sites.tf`). It has
no login. The start of a person goes to the pod for one request, and nothing
stores it. No probe watches it (`UNPROBED` in `observability/inventory.py`).

Two Deployments run the same image, and the database is between them:

- `ski-planner-collector` (command `poc`) reads the forecasts, the stations and the
  resort reports at its start and every 6 hours, and stores the results.
- `ski-planner` (command `serve`) reads the newest results from the database each
  minute and serves the page on port 8080. It keeps the last good results in its
  memory, so a new read or a lost database does not stop the page. The bare
  address opens the new page at `/next/` (a redirect in the ingress). The old page
  is still at `/index.html`. The new page lists all resorts. Only Crystal
  Mountain has a 3D map so far.

A new page starts beside the old one, and gets visitors when it has results
(`/readyz`). The two images can differ, but keep them the same unless there is a
reason. Both log in with the Secret `postgres-ski-planner`.

The browser of the infra agent may open the page too, through its fetch proxy
([browserless.md](browserless.md), "The one site inside").

The collector reaches DNS, the router, the database, `api.open-meteo.com`,
`wcc.sc.egov.usda.gov` and the reports of two resorts (`api.mtbachelor.com`,
`www.mtspokane.com`). The page reaches DNS, the router and the database only.
Both policies are in `networkpolicy.yaml`. A new source needs its host there first.

The image is `ghcr.io/it3e/tnwks-ski-planner`. The clusters hold no pull
Secret, so the package must be public. The repository, its history and its
Actions logs are public too, so all of them must stay free of personal data:
no names, no start points, no planned places. GitHub makes a new
package of a private repository private. The owner changes it one time by hand,
in the settings of the package
([github.md](../operations/github.md)). Until then `Image exists` in the CI
fails.

```bash
kubectl -n ski-planner get pod -l app.kubernetes.io/name=ski-planner
kubectl -n ski-planner logs deploy/ski-planner-collector
```

## The alerts

Three alerts of homelab-wsl-02 watch the collector
(`kubernetes/apps/monitoring/kube-prometheus-stack/addons/alerts/ski-planner.yaml`).
They read the counters of the database, because the log of the collector goes to
no Loki and the app has no metrics. So they do not need the pod or a log line.

| Alert | It fires when | What a person sees |
| --- | --- | --- |
| `SkiPlannerResultsLate` | No complete run was stored for 9 hours: the next run is 3 hours late. Also when Open-Meteo gives no forecasts, although the runs are stored, and when the counters are gone for 15 minutes | The page shows the last results. With no forecasts from Open-Meteo it shows new results without them |
| `SkiPlannerResultsTooOld` | No complete run was stored for 24 hours | The page gives no call. A run that failed at its migration, or a run with no forecasts, can still have stored the page |
| `SkiPlannerRunFails` | Database work fails again and again, for about 30 to 100 minutes. The cause is a run of the collector or statements of the page | New results can be missing or not complete. The two logs tell which part failed |

A run that can not reach the database writes nothing, so only the first two
alerts see it. A run that fails and then is stored at a later try gives no alert.
Four releases in 90 minutes give a false `SkiPlannerRunFails`. With a slow router the
tries are further apart, and the alert can take up to about 100 minutes. It never
fires when the tries are 31 minutes or more apart.

A run with no forecasts from Open-Meteo writes about 150 to 200 rows (an estimate), so
it does not count as complete. `SkiPlannerResultsLate` then fires after 9 hours.
`SkiPlannerResultsTooOld` can stay quiet, because the runs of a day can write more than
500 rows together.

A complete run writes more than 1,000 rows, and the limit is 500. PostgreSQL also
counts the rows of a transaction that it takes back, so failed tries add rows.
The limit holds for 3 rows at each try for a day, and for 9 rows at each try for
9 hours. If a later version writes much less in a run, or much more in a failed
try, change the limit.

The rules load at homelab-wsl-02 only. After a move of the app to homelab-wsl no
rule watches it. A new or restored database starts its counters again, so
`SkiPlannerResultsLate` can fire until the next complete run.

First read the log, then the state of the pod and of the database:

```bash
kubectl -n ski-planner logs deploy/ski-planner-collector | grep -E 'storage stopped|"command"'
kubectl -n ski-planner logs deploy/ski-planner --tail=100
kubectl -n ski-planner get deploy,pod
kubectl -n databases get cluster ski-planner-pg
```

## The database

It uses `components/cnpg-cluster` and `components/cnpg-standby`, as the
transcriber does: the primary on homelab-wsl-02, a replica cluster on
homelab-wsl, WAL and a daily base backup to `cnpg/ski-planner/` in the backup
bucket ([backups.md](../operations/backups.md)).

A new database has no archive, and the standby can only restore from one. So
the first start has an order:

1. homelab-wsl-02 makes an empty database and takes a base backup at once. This
   needs a patch of `ski-planner-db` in
   `kubernetes/clusters/wsl-02/apps/kustomization.yaml` that sets
   `/spec/bootstrap` to `initdb`.
2. On homelab-wsl, the Job `ski-planner-db-standby-gate` in `databases` ends
   when that backup is in the bucket. Until then its Kustomization and
   `ski-planner-db` are not ready there.
3. The standby restores and follows.

The first start is done (2026-12-30) and the patch of step 1 is removed.
Without it a lost database is restored from the archive of the standby. With
it, a new Cluster would start empty, and the plugin refuses to archive into a
folder that is not empty.

The login is the role `ski_planner` and a password that the seal makes. The Secret
`postgres-ski-planner` is in `databases` on both sites, for CloudNativePG
(`db/secret-ski-planner-role.sops.yaml`), and in `ski-planner`, for the page and the
collector (`app/secret-database.sops.yaml`). Both read `username` and `password`
from it, and `networkpolicy.yaml` lets them reach port 5432 of `ski-planner-pg`.

The table `page_results` keeps each run of the season, and nothing deletes a row.
One run is about 220 KB before PostgreSQL packs it. Four runs a day until 30 April
2027 are about 480 rows and 110 MB at most, of the 5 GiB of the volume.

The app is not in `bin/site-failover-apps.json`: its router is on one site.

## The test of the models

The app writes a short summary with fixed rules. A local model can select the facts
in their place when it passes a test. The app does not ask a model today.

The CronJob `ski-planner-summary-test` (`summary-test/`) holds that test, for the three
local models and then `claude-sonnet-bridge-infra` (Claude Sonnet on the model bridge):
ten made-up cases for each, and it changes nothing in the app. It is suspended, so it
never starts by itself. The run stops before the first question when the key lists any
other set of names.

**The condition for Sonnet.** The key lists this one hosted name only while the app has
one user. Before a second person uses the app, take the name out of `DECLARED` in
`ensure_keys.py` and out of `MODELS` in `summary-test/app/scripts/run.py`. The gateway
then takes it off the key at its next start. No other hosted name goes on this key, and
no Bedrock name.

- **The image.** The test has its own image tag, apart from the page and the collector. It
  needs release 0.24.0 or later: an older one does not take the name of Sonnet.
- **The plan.** Sonnet uses the same Claude plan as the agents. One run is 11 requests at
  most: one to warm up and one for each case. At the usage limit the first 429 ends the
  part of that model, and nothing tries again: not the test, not the gateway
  ([One attempt to the bridge](litellm.md#one-attempt-to-the-bridge)) and not the bridge.

| Part | Where |
| --- | --- |
| The value at the gateway | Alias `ski-planner`: Secret `litellm-key-ski-planner` in `ai`, data key `key` |
| The same value for the app | Secret `ski-planner-model-key` in `ski-planner`, data key `SUMMARY_MODEL_KEY` |
| The way to the gateway | The policy `ski-planner-summary-test` in `networkpolicy.yaml`, for the pod of this test only |

The seal makes the value, as the target `model-key-ski-planner` ([seal.md](seal.md)). It
has no prefix, and LiteLLM takes only a key that starts with `sk-`. So both sides put
`sk-ski-planner-` in front: `ensure_keys.py` at the gateway, and the env of the container
here. A new value restarts LiteLLM, and then the old key must be deleted by hand
([litellm.md](litellm.md)).

### One run

In git the CronJob is suspended. There are two ways to start one run:

1. **By hand**, by a person with rights on the cluster. The CronJob stays suspended. The
   API refuses a second Job with the same name while the first one is there.

   ```bash
   kubectl -n ski-planner create job summary-test-1 --from=cronjob/ski-planner-summary-test
   ```

2. **By git**, when no person is at hand. One pull request changes three values in
   `summary-test/app/cronjob.yaml`: `suspend: false`, `schedule` to one minute of that day
   in UTC (`7 14 31 1 *`), and `RUN_DAY` to the same day (`"2027-01-31"`). Choose a minute at
   least an hour after the merge. A start that is missed by more than 10 minutes does not
   happen. After the run, a second pull request sets `suspend: true` again. Without it the
   schedule comes back a year later, and `RUN_DAY` then stops the run before the first
   question. A test in CI refuses any other form of schedule.

Use one of them, not both. A failed run does not start again. It ends after 95 minutes at
the latest.

```bash
kubectl -n ski-planner logs -l app.kubernetes.io/name=ski-planner-summary-test --tail=-1
```

The log has the result of each model, then the summaries for the blind reading, and
the keys to them after that. The last line has one word for each model:

| Word | Meaning |
| --- | --- |
| `passed` | Nine of ten accepted answers or more, no missed conflict, and 30 seconds or less for each answer |
| `not-passed` | It was measured, and it did not pass |
| `limit-reached` | The gateway answered 429. It was not measured, so this says nothing about the model |
| `did-not-run` | Wrong settings or a fault of the test. The Job fails |

The Job also fails, and asks no model, when the gateway does not know the key, when the key
lists other names, and on a day that is not `RUN_DAY`. The log then ends with the reason.

After the test, take `summary-test/` and its policy out again. When no model passes, take
the key out too.

## The router

`POST http://router.ski-planner.svc.cluster.local:8002/route`
([API](https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/)).
Only a pod of the namespace with the label `ski-planner/router-client: "true"`
reaches it. The router calls nothing.

`router-data` looks each hour. It builds when there is no data, when the data
is 30 days old, or when the version of Valhalla or the list of map files
changed. A failed build runs again after 6 hours.

1. Download the map files of Washington and Oregon from
   [Geofabrik](https://download.geofabrik.de/) (596 MB on 2026-12-30) and
   check their checksums.
2. Build the borders, the time zones and the road tiles in a scratch volume of
   20 GiB at most.
3. Write a new folder under `sets/` on the volume `router-data`, and ask it for
   one route with a date.
4. Point the link `current` to it. The liveness probe of the router sees the
   change and the container restarts, in about two minutes. The set before it
   stays.

The limit of a build is 4 CPUs and 4 GiB. The build of 2026-12-30 used 3.2 GiB
at its peak. A build that needs more gets a smaller area, not a higher limit.

To go back to the set before, a revert in git is not enough, because the data
is on the volume. Fix the build, or change `MAP_FILES`, which starts a new one.

```bash
kubectl -n ski-planner get cronjob,job,pod
kubectl -n ski-planner logs job/<router-data-...>
```

The map data is © OpenStreetMap contributors, under the
[ODbL](https://www.openstreetmap.org/copyright). A page that shows a drive time
names them.
