# Ski elevation try

A try for the [ski planner](ski-planner.md), with one tile in each run: can it use the
elevation data of the USGS after a change from degrees to metres, and how far do the heights
miss known survey marks? Runs 1 to 3 answered that. [Run 4](#run-4-the-3d-ground-of-invented-places)
makes the 3D ground of three invented places. The CronJob `ski-elevation-try` has the namespace `ski-elevation` for
itself, on homelab-wsl-02. It is suspended but for the day of a run. Manifests: `kubernetes/apps/ski-elevation/`. Neither the live site
nor the [dev site](ski-dev.md) uses anything of it.

| Step | Image | What it does |
| --- | --- | --- |
| `fetch` | the app | gets one dated tile and compares its size and its ETag |
| `convert` | GDAL | changes it to UTM with cells of 10 m, and reads the heights at the marks |
| `spots` | the app | picks the marks, makes the ground of three invented places, prints the numbers, and then the files |

In runs 1 to 3 the last step was `measure`, with `measure.py`. Run 4 takes only its rule for the marks.

| Run | Tile | Result |
| --- | --- | --- |
| 1, 2 January 2027 | n38w120 | largest miss 3.08 m of the 8 marks taken, 4.48 m of all 19 that fit. The app takes the file from a limit of 3.5 m |
| 2, 2 January 2027, 04:20 UTC | n40w106 | OPEN, no pass, for a limit of 5 m: largest miss 2.95 m of the 8 marks taken, but 5.31 m of all 125 that fit. The app takes the file from a limit of 3 m, and with 5 m it sees a shift of 5 cells to each side |
| 3, 2 January 2027, 05:10 UTC | n38w108 | not known: the job completed, but its log was gone before anybody read it. It was to test the limit of 5 m again, with one more rule for the marks |
| 3 once more, 2 January 2027, 06:40 UTC | n38w108 | the same file and the same rules, because nobody read the log of run 3. Pass on tile 3, after one open run and one added rule: with the limit of 5 m, the largest miss is 1.37 m of the 8 marks taken and 3.57 m of all 99 that fit, and a shift of 5 cells to each side is seen. No mark was on steep ground, so this says nothing on steep ground |

| 4, 2 January 2027, 13:25 UTC | n38w108 | the 3D ground of 3 of 3 invented places: 0.18, 0.40 and 0.39 MB, 0.6 to 1.4 s and at most 45 MiB for each. The check of the file passed, with a largest miss of 1.37 m of the 8 marks taken. No trees: libraries.txt had the hashes of the metadata of the Python libraries and not of their files, so none was installed |
| 5, 2 January 2027, 16:40 UTC | n38w108 | the 3D ground of 3 of 3 invented places, and the trees of 2. Trees from photos of 2023: small 30.0% of the land in 224 s with 581 MiB, middle 26.5% in 413 s with 1,016 MiB. The large one came to the limit of 600 s for one step, so it has no trees. The library of the system was found, and all files came out of the log with the right SHA-256 |

The mark of 5.31 m in run 2 is a disk in the top of a concrete buttress of a building, 5 m above the
ground. So neither the tile nor the change was wrong, and the rule for the marks was. The result of
run 2 stays as it is.

## What it may do

- **Out:** DNS for these four names, and these hosts on port 443. The default deny of the namespace
  holds the rest, and nothing comes in.

  | Host | For |
  | --- | --- |
  | `prd-tnm.s3.amazonaws.com` | the elevation tile, from the store of the USGS |
  | `planetarycomputer.microsoft.com` | the search for the aerial photos of the USDA, and the signed address of each |
  | `naipeuwest.blob.core.windows.net` | these photos. This is a host of storage that Microsoft runs, and no host for all of its customers |
  | `files.pythonhosted.org` | 8 libraries for the trees. `libraries.txt` has the address and the SHA-256 of each, and `pip` may look for no other |

- **Nothing to take:** no Secret, no database, no token of a service account.
- **Small:** the quota has room for one pod of one CronJob, and for no Secret, Service, page
  or volume claim. The tile and the new file are on up to 2 GiB of temporary disk.

The Flux account `flux-child-ski-elevation` has the shared role `flux-child`, as each app
outside the class, and only in this namespace. That role could write a Secret or a
Deployment; the quota refuses both, and the account can not change the quota. The role could
also write a network rule, and the quota does not stop that. Rules add up, so one more rule
could open this namespace. It needs a merged pull request.

The infra agent has the same three bindings here as in each other namespace of the site. With two
of them it reads the log and the policy. The third one could restart an app or pause a Flux object
here, and there is no such app or object. It has no right to start or to change the job.

## What it waits for

A release of the app with the reader of tnwks-ski-planner PR 55, which comes after PR 51, and that
image in `cronjob.yaml`. Nobody starts the job before. With an older one, `measure` prints the
misses, then `WAITS`, and the run fails.

For one run, set `schedule` to a minute of that day and `suspend` to false in one pull
request. A test holds `suspend`, so that pull request changes the test too. Read the result, then
set both back.

The cluster deletes a finished pod, and its log, within about 20 seconds (`terminated-pod-gc-threshold`
in `talos/wsl-02/patches/controlplane.yaml`). So `stay.py` runs `spots.py` and stays for 3 hours after
its last line, which begins with END. A run that breaks in `fetch` or `convert` does not stay.

```sh
kubectl -n ski-elevation logs -l app.kubernetes.io/name=ski-elevation-try --all-containers --tail=-1
```

## Runs 4 and 5: the 3D ground of invented places

`docs/spot-ground.md` in tnwks-ski-planner has the steps that make the files of the 3D view for a place.
No step had run with a real elevation file. This run does all of them one time and prints the
numbers: the size, the time, the most memory, and if the check of the elevation file passed. That
check is the one of the app, with its limit of 5 m. With a miss over it the command gives no files,
and the log says why.

**The places, the lines and the names are invented** (`places.json`). The ground is real, and the tile
is the one of run 3. This repository is public, so no real place of the planner goes in here.

- **The list of the app takes points in its own area only**, and the tile is outside it. So `spots.py`
  sets an other area in its own process. Nothing in the app changes. **So a pass does not show that the
  command takes this tile without that.** It shows the steps, the numbers and the files.
- **The code is no release.** Each pull request of tnwks-ski-planner from an `agent/*` branch gets an
  image `preview-` with the full commit. The job takes the one of the commit in the test, by its digest. The
  tool for the trees is in no image, so `tree_cover.py` is a copy of it, and the test holds that it is
  the file of that commit. We found nothing that deletes the image of a merged or closed pull request, and the
  one of an older merged one is still there. Look again before a run. For a later commit change four things: the tag with its digest, the copy,
  and the two numbers in the test.
- **The trees can fail alone.** The ground is made before them, and a place whose trees are broken
  comes out with none. Each step has a limit of its own for memory and time, so that a step that needs
  too much does not end the container with its log. If many steps come to their 10 minutes, the log stays less
  than 3 hours.
- **A step that fails says why, with no address:** for the libraries `wrong hash`, `not found`, `no connection`
  and some more, with the name of the library.
- **One library of the system comes from an other image.** rasterio needs `libexpat.so.1`, and the image of the
  app does not have it: it is no fault of the app, which does not use rasterio. The step `system` copies it out of an
  image of the same Debian release, pinned by its digest. Only the steps for the trees see it. The image of
  the app stays as it is for a job that runs one time.
- **The libraries are tried before the first photo.** The log names all that the system does not have, and then
  the one that stopped the import. Such a fault costs the trees and not the ground.
- **2 GiB of memory** are for the trees. About 1 GiB is computed from the size of the photo, and not
  measured.

**The files come out through the log.** The last lines before END are `EXPORT` with a SHA-256, and then
numbered lines: `PART`, number, CRC-32, and 1,800 characters or less. Our log reader shows the first 2,000
characters of what it is asked for, so it shows each of these lines whole. END is the last line, so part
i of n is the first line with `--tail` at n - i + 2. One call gives one part: about 230 for the ground alone, and 520 at
most. In run 4 a part had 3,000 characters, and nobody could read them whole. The reader takes no log over
1,048,576 bytes. All parts together are base64 of a `tar.xz`. The whole log stays
under 1 MB. A place that does not fit comes out with no trees, and if that is still too much, not at all.
`RESULT` counts what is in the files, and says for each place what is missing and why. Save each
answer of the reader in a file of its own, the one with the line EXPORT too, or the whole log in one file:

```sh
python3 kubernetes/apps/ski-elevation/read_log.py NEW-FOLDER READ...
```

It counts a line only when its CRC-32 is right, so a piece that the reader cut does no harm. It names each
part that is missing or changed, checks the SHA-256 of all, and only then writes the files.

**What the run does not show:** that the picture is right at a place (the check looks at 8 marks of the
whole tile), and how the page looks with it. The ground is no avalanche rating.

**Start and end.** One pull request sets `schedule` and `suspend`, and a second one sets `suspend` back to true, as for the other
runs. That one can go in as soon as the END line and all parts are read: a suspended CronJob leaves a pod
that runs alone, and the pod ends after its 3 hours.

## How the survey marks are picked

The marks are from the National Geodetic Survey. `marks.csv` has all that we found in
the square of the tile on 2027-01-02 with an adjusted position and a NAVD 88 height from
levelling or GPS: 114 marks. Each answer of the survey was whole. A mark with a position read from a map, or a height computed from an
older system, is not in it. The job does not ask the survey, so it needs no second host.

`measure.py` takes a mark only when:

- its position is in NAD 83 (2011), as the tile by our assumption. The app refuses another version
- it is set in the ground or in natural rock, by the setting code of the survey: 4, 7, 9, 15, 17, 49,
  59, 60, 65, 66 or 80. A mark in a wall, a concrete ledge, a bridge, a pavement or an other built
  thing can stand above the ground, so its height is not the one of the ground. Each other code is
  out, and so is a mark with none. This rule is from after run 2 and from before any look at the
  tile of run 3. We also read the line "specific setting" in the data sheets, and no mark had one
- its condition is good, or it was seen in 2000 or later and is not reported as lost
- the 3 x 3 cells around it all have a height, with 10 m at most between the lowest and
  the highest. With cells of 10 m this takes slopes up to 27 degrees, so steep ground can be
  among the marks. There, a small error of the position is a large one of the height. The 10 m
  were decided before any miss was known, and they stay.

From these it takes 8, in turn from each quarter of the tile, in the order of their ID.
It needs 5 or more, in 3 quarters or more, with 50 m or more between the lowest and the
highest. With fewer, the answer is "not known". The 50 m are our own number for this try, with
no source.

99 of the 114 meet all points but the last. The job decides that one on its own cells.

The rule never looks at the height of a mark against the file.

## Runs 2 and 3: does a limit of 5 m hold?

The 5 m were decided after the first run, before anything of the second tile was looked at. So was
this rule, and it is the same for run 3. The tile had to be mountain ground in an other survey project, with 16 marks or more; it
is the first of a list that met this.

- **PASS:** each mark that fits the rule above misses by 5.00 m or less, taken or not. The app
  takes the file with a limit of 5 m. And it refuses the same file with the marks moved by 5 cells
  (50 m) to the north, south, east and west, as it would be with a shifted file.
- **FAIL:** a taken mark misses by more, or the app says `known_point_missed`.
- **OPEN, which is no pass:** all else. For example a mark that fits and is not taken misses by
  more, the app says `known_points_prove_nothing`, a shift is not seen, or a step breaks.

After a FAIL or an OPEN we look for the cause, and the limit is not raised. Run 3 is a new run with
the one more rule, and it is the last one of this kind. A pass is written down as "pass on tile 3,
after one open run and one added rule".

Marks that are out only for steep ground are printed with "steep", and those that are out only for
their setting with "not on the ground". Both are to read and not for the answer. The limit goes into
the app in a change of its own, after a pass.

`convert` also prints what the tile says about its system, the most memory of `gdalwarp` alone,
the file cache beside the peak of the kernel, and the disk. Its first run came to its 512 MiB, so
the limit was 1 GiB for runs 2 and 3. From run 4 on `gdalwarp` has the line of the docs of the app.

## What happens with a miss

- Each miss is printed, with the miss of the tile itself before the change. If only the
  first one is large, the change is wrong. If both are, the tile or the mark is. Beside them is
  the relief, from the lowest to the highest of the 3 x 3 cells, so that a miss on steep ground
  can be seen as one.
- The marks that fit the rule and are not among the 8 are printed too, each with "not taken".
  They are only to read: the largest miss and the last line use the taken marks alone.
- Nobody takes out a mark because it misses, and nobody picks an other one for it.
- The job also prints the smallest limit, in steps of 0.5 m, with which the app takes
  the file. This is the largest miss, rounded up, and no proposal for the limit. The app has no limit (`LIMIT_M` is `None`), so the script sets that constant in its own
  process, as the tests of the app do. Nothing in the app changes.
- The app can also say `known_points_prove_nothing`: the marks do not see a shift of 5 cells, or a
  wrong unit, with that limit. Then no wider limit helps, and the marks are not good enough.
- When the app has a limit, one mark that misses by more refuses the whole file, and the
  elevation is "not known".

## Assumption: NAD 83 is the version of 2011

The tile says only "NAD 83". That name has versions, and they are not at the same place.
We take it as NAD 83 (2011), EPSG:6318, and `convert` states this instead of a guess by
the program. We have not proved it. The target is EPSG:6342, the same system in UTM zone
13, so no step moves the data to an other one. The heights stay as they are: metres in
NAVD 88.

## The marks as WGS 84

The app compares in WGS 84. Each mark goes in with its datum, NAD 83 (2011), and the app moves it
with the code that moves the grid: 1.3 m to the west and 0.4 m to the north at the marks, with no
change of the height. There is no second conversion here. GDAL compares the marks before that, in
NAD 83 (2011), as the tile.

The size and the sign of the move were checked with positions that NOAA publishes in both
systems, for three stations of its network. The app gives the same to 1 mm. It was not checked with
GDAL.

## Remove it after the try

1. Write down the result: the log goes with the namespace.
2. In one pull request, remove `kubernetes/apps/ski-elevation/`, its three lines in
   `kubernetes/clusters/wsl-02/apps/kustomization.yaml`, its name in `.sops.yaml`, its three bindings in
   `kubernetes/apps/ai/agents/infra/site2/read-access/app/`, the test
   `observability/tests/test_ski_elevation_try.py`, this page and its
   line in `docs/README.md`. Then write the lists and the account again, and commit what changes:

   ```sh
   python3 kubernetes/apps/flux-system/admission/classlist.py write
   python3 kubernetes/apps/flux-system/lockdown/accounts.py write
   ```

3. The namespace has no prune label, so Flux deletes it after the merge, with all that is in
   it. Look: `kubectl get namespace ski-elevation` must find nothing, and
   `kubectl -n flux-system get kustomization,serviceaccount | grep ski-elevation` too.
