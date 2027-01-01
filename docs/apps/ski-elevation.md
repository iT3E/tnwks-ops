# Ski elevation try

One try for the [ski planner](ski-planner.md): can it use the elevation data of the
USGS after a change from degrees to metres, and how far do the heights miss known
survey marks? The suspended CronJob `ski-elevation-try` is in the namespace `ski-dev` on
homelab-wsl-02 ([ski-dev.md](ski-dev.md)), never in the live one. Manifests:
`kubernetes/apps/ski-dev/app/elevation-try/`. The app uses nothing of it.

| Step | Image | What it does |
| --- | --- | --- |
| `fetch` | the app | gets one dated tile and compares its size and its ETag |
| `convert` | GDAL | changes it to UTM with cells of 10 m, and reads the heights at the marks |
| `measure` | the app | picks the marks, prints each miss, and reads the file with `elevation_file.py` |

It uses no key, no database and no volume that stays.

## What it waits for

1. **A way out.** The namespace has no egress rule, by its own rule. The job needs DNS
   and `prd-tnm.s3.amazonaws.com` on port 443, and no other host. Until that is
   decided, `fetch` fails.
2. **A release of the app with `elevation_file.py`** (tnwks-ski-planner PR 51). With an
   older one, `measure` prints the misses, then `WAITS`, and the run fails.

The quota of the namespace has room for this one pod beside the page. While the job
runs, a new version of the dev page waits.

For one run, set `schedule` to a minute of that day and `suspend` to false in one pull
request. Read the result, then set `suspend` back:

```sh
kubectl -n ski-dev logs -l app.kubernetes.io/name=ski-elevation-try --all-containers --tail=-1
```

## How the survey marks are picked

The marks are from the National Geodetic Survey. `marks.csv` has all that we found in
the square of the tile on 2027-01-01 with an adjusted position and a NAVD 88 height from
levelling or GPS. A mark with a position read from a map, or a height computed from an
older system, is not in it. The job does not ask the survey, so it needs no second host.

`measure.py` takes a mark only when:

- it is not on a building, a tower or a bridge
- its condition is good, or it was seen in 2000 or later and is not reported as lost
- the 3 x 3 cells around it all have a height, with 10 m at most between the lowest and
  the highest. This keeps out summits and steep ground, where a small error of the
  position is a large one of the height.

From these it takes 8, in turn from each quarter of the tile, in the order of their ID.
It needs 5 or more, in 3 quarters or more, with 50 m or more between the lowest and the
highest. With fewer, the answer is "not known".

The rule never looks at the height of a mark against the file.

## What happens with a miss

- Each miss is printed, with the miss of the tile itself before the change. If only the
  first one is large, the change is wrong. If both are, the tile or the mark is.
- Nobody takes out a mark because it misses, and nobody picks an other one for it.
- The job names no pass and no fail. The limit is not decided, and this try only
  measures. It also prints the smallest limit, in steps of 0.5 m, with which the app takes
  the file.
- When the app has a limit, one mark that misses by more refuses the whole file, and the
  elevation is "not known".

## Assumption: NAD 83 is the version of 2011

The tile says only "NAD 83". That name has versions, and they are not at the same place.
We take it as NAD 83 (2011), EPSG:6318, and `convert` states this instead of a guess by
the program. We have not proved it. The target is EPSG:6340, the same system in UTM zone
11, so no step moves the data to an other one. The heights stay as they are: metres in
NAVD 88.

The app reads a mark as WGS 84, and the marks are NAD 83 (2011), 1 to 2 m away. So the
limit that the app needs can differ a little from the largest miss.
