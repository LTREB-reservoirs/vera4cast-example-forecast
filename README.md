# Example forecast for the VERA Forecasting Challenge

A complete, working example of submitting forecasts to the
[VERA Forecasting Challenge](https://github.com/LTREB-reservoirs/vera4cast-challenge) (version 2)
**from a GitHub repository**. It forecasts daily water temperature up to 34 days ahead with a
regression on weather forecasts, for two kinds of series: `Temp_C_mean_shallowest` (the surface
temperature, one series at each reservoir, no depth to give) and `Temp_C_mean` at **every depth or
height it is measured**, so the file shows how to forecast with `z` and `z_ref`. Copy it as the
starting point for your own model, for these variables or any other of the challenge.

There is nothing to upload and no key to ask for. The challenge reads new files
from this repository, which only has to be **public**.

```
challenge-model.yaml   which model this repository submits, and its metadata (must be at the top)
challenge.yaml         which challenge this submits to: its project_id, target group and configuration file
forecasts/             the forecast files (this example names them water-<reference date>-<model_id>.csv.gz; any name works)
model/                 the example model: what you replace with your own
  forecast.R             makes a forecast and writes the file (R)
  forecast.py            the same forecast, in Python only
  reforecast.R, reforecast.py   the same model for the past dates of a reforecast set (see "Reforecasts")
reforecasts/           reforecast files, one folder per set (reforecasts/<set id>/)
docs/MODEL_DESCRIPTION.md   how to answer the model description questions
AGENTS.md              guidance for an AI assistant writing and submitting forecasts here
requirements.txt       the Python packages it needs, including challenge-tools
.github/workflows/     optional: run the forecast every day and commit the file; check each push;
                       clean up forecasts the challenge has already read; make reforecasts (by hand)
```

The checks and the clean-up are not in this repository: they are the `challenge` command of the
**challenge-tools** package (installed by `requirements.txt`), the same for every submitting repository and
every challenge. `challenge check-forecast FILE` checks a forecast file, `challenge check-model` the model
description, `challenge cleanup` deletes forecast files the challenge has processed, and `challenge settings`
prints the addresses found from `challenge.yaml`. Run them from this folder; `challenge --help` lists them.

`forecast.R` uses the R package **challengetools**, the R counterpart (`remotes::install_github("rqthomas/challenge-ci",
subdir = "tools/r")`): `read_targets()` reads the challenge's targets, `weather_history()` and `weather_forecast()` the
weather, and `check_forecast()`, `check_model()` and `cleanup_forecasts()` run the same checks from R.

## Describing your model

`challenge-model.yaml` names your model and answers a short list of questions about it: its type,
whether it has parameters, drivers or data assimilation, and which sources of uncertainty the forecast
includes. The answers are read by the challenge, so they must be written in a particular way.
The questions and their valid answers are listed on the challenge's Instructions page.
**[docs/MODEL_DESCRIPTION.md](docs/MODEL_DESCRIPTION.md) says how to choose, and gives the answers for this
example.** Check yours before you push:

```sh
challenge check-model     # errors: an answer the challenge would refuse; warnings: a likely mistake
challenge check-model --questions    # the challenge's questions and their valid answers
```

`challenge check-model` reads the challenge's own questions from its dashboard, so it checks what the
challenge will check. The same check runs on GitHub when `challenge-model.yaml` changes
(`.github/workflows/check-model.yml`).

## Which challenge: `challenge.yaml`

No address is written into the code. `challenge.yaml` names the challenge (its `project_id`, the
target `group` whose targets are read, here `Water`) and its **configuration file**, a path or the raw
address of `challenge_configuration.yaml` on any git host. The scripts read from that file
where the targets are (the group's `targets_parquet_file`, or its `targets_file`), where the
site list is, and where the challenge publishes the results for each file, so the challenge's
data can be on any S3-compatible store or web server. To submit to another challenge, change
those lines; to point at one address directly, set `targets_url`, `sites_url` or
`results_url` in the same file, or the environment variables `TARGETS_URL`, `SITES_URL`,
`RESULTS_URL` and `CHALLENGE_CONFIG` (the environment wins). `challenge settings`
prints what the scripts will use. The targets are read as parquet or CSV, told by the file name.

## The model

A regression of water temperature on air temperature, driven by an ensemble weather
forecast, so the forecast is an **ensemble** of 31 members:

1. **Weather from dynamical.org.** `challenge weather` (the challenge-tools package) reads daily weather at each reservoir (by
   default the 2 m air temperature; see *Choosing weather variables* for the other 26) from
   two [dynamical.org](https://dynamical.org) datasets of the NCEP Global Ensemble Forecast
   System (GEFS):
   - the weather the reservoirs had over the past year, to fit the model, from the
     [**NOAA GEFS analysis**](https://dynamical.org/catalog/noaa-gefs-analysis/): the model's
     best estimate of past weather, one 3-hourly time series since 2000;
   - each member's forecast of the weather to come, from the
     [**NOAA GEFS forecast, 35 day**](https://dynamical.org/catalog/noaa-gefs-forecast-35-day/):
     31 members (a control and 30 perturbed), run every day at 00 UTC out to 35 days. The
     example uses **yesterday's** run, the newest that is complete, so its forecast is dated
     today and has no delay.

   Both are the same model, so a relationship fitted to the analysis carries over to the forecast.
2. **Fit.** For each series (a site, a variable and a position), `lm(water temperature ~ air
   temperature)` over the past year. A series is skipped if it has not been observed for 30 days
   or has fewer than 30 days in common with the weather.
3. **Forecast.** Each GEFS member's air temperature goes through the regression, plus a
   random draw from the regression's residuals, to make one member of the water temperature
   forecast (`family = ensemble`, the member number is the `parameter`). The weather
   uncertainty comes from the 31 GEFS members and the model's own from the residuals.

```sh
pip install -r requirements.txt     # Python: icechunk, xarray, zarr, pystac, numpy, pandas, boto3, pyarrow
Rscript model/forecast.R                  # R: readr, dplyr and challengetools (see below)
python model/forecast.py                  # or the same model in Python only
```

It writes `forecasts/water-<today, UTC>-example_air2water.csv.gz` (about 22,000 rows: 21 series,
34 days and 31 members each): dated today, made from
yesterday's GEFS run. GEFS runs 35 days, so yesterday's run reaches 34 days after today, enough
for the 34-day forecast, nearly the challenge's 35 (the one day it shares with today is dropped). If yesterday's run is not complete yet (the
dataset's daily update, at about 06:45 UTC, has not happened) it makes no file and stops quietly, and a later run makes it; a
file that already exists is never replaced (`FORCE=1` does), because the challenge ignores
changes to a file it has read. The model is a simple one on purpose: replace the
"Forecast" section of `forecast.R` with your own (other GEFS variables, a better regression, a
process model) and keep the rest.

### Python only

`forecast.py` is the same model written in Python, for people who do not use R. It uses
the weather reader directly (`from challenge_tools import weather`), fits the regressions with NumPy, and
writes the same file, with the same environment variables (`REFERENCE_DATE`, `TARGETS_URL`,
`SITES_URL`, `TRAIN_DAYS`, `WEATHER_VARIABLES`, `VARIABLES`, `MAX_STALE_DAYS`, `FORCE`, `S3_KEY` and
`S3_SECRET`). With a private
bucket it reads the targets through `boto3` with the key, so it needs no extra program. The
targets are read as a parquet file (the challenge's native format, with `pyarrow`; a CSV copy of
the same rows is in the `targets-csv` folder of the bucket if you prefer it). The
two versions give the same regressions; the 31 members differ only in their random draws.
They write the same file name, so use one of them for a given model. To run the Python one
every day use `.github/workflows/forecast-python.yml` instead of `forecast.yml`; it needs
no container and no R.

### Choosing weather variables

GEFS has 27 variables (air temperature at 2 m and 80 m, humidity, wind components at 10, 80
and 100 m and gusts, pressure, precipitation rate, cloud cover, precipitable water, short-
and long-wave radiation, categorical rain/snow/ice, and more), the same in the analysis and
the forecast. Name the ones you want and both the Python script and `forecast.R` follow:

```sh
challenge weather list                      # every variable: name, units, how a step is defined

# R: the regression uses whatever you list (comma separated, one coefficient each)
WEATHER_VARIABLES=temperature_2m,downward_short_wave_radiation_flux_surface,wind_u_10m \
  Rscript model/forecast.R

# Python, by hand: the weather the reservoirs had, and each ensemble member's forecast
challenge weather history  sites.csv history.csv  --date 2026-10-31 --days 365 \
  --variables temperature_2m relative_humidity_2m
challenge weather forecast sites.csv forecast.csv --date 2026-12-02 --horizon 30 \
  --variables temperature_2m relative_humidity_2m
```

`sites.csv` needs `site_id`, `latitude` and `longitude` columns (the VERA challenge's
`sites.csv` works). Each variable comes back as a column of daily values: the 3- or 6-hourly
steps of each UTC day are averaged, except `maximum_temperature_2m` and
`minimum_temperature_2m`, which take the day's max and min. Add `:max`, `:min`, `:mean` or
`:sum` to a name to choose, e.g. `temperature_2m:max`, which comes back as the column
`temperature_2m_max`. Values keep the dataset's units: for example `precipitation_surface` is
a rate in kg m-2 s-1 (mm per second), so multiply its daily mean by 86400 for mm per day.
A name that is not a GEFS variable stops with a list of close matches. Only the grid cells at
your sites are downloaded, so more variables add a second or two each.

### Reading weather forecasts from dynamical.org

dynamical.org publishes weather datasets as cloud-optimized
[Zarr](https://zarr.dev) in an [Icechunk](https://icechunk.io) repository on public storage.
There is no account or key, and you only download the part you ask for. The dataset's
[STAC](https://stac.dynamical.org/noaa-gefs-forecast-35-day/collection.json) record gives
the address, and `xarray` opens it lazily:

```python
import icechunk, pystac, xarray as xr

catalog = pystac.Catalog.from_file("https://stac.dynamical.org/catalog.json")

def open_dataset(name):
    asset = catalog.get_child(name).assets["icechunk-https"]
    repo = icechunk.Repository.open(icechunk.http_storage(asset.href))
    return xr.open_zarr(repo.readonly_session("main").store, chunks=None)

# Air temperature (deg C) at the cell nearest Falling Creek Reservoir.
forecast = open_dataset("noaa-gefs-forecast-35-day")   # init_time x ensemble_member x lead_time x lat x lon
forecast["temperature_2m"].sel(latitude=37.30, longitude=-79.84, method="nearest")

analysis = open_dataset("noaa-gefs-analysis")           # time x lat x lon
analysis["temperature_2m"].sel(latitude=37.30, longitude=-79.84, method="nearest").sel(time="2026-10")
```

In the forecast, `init_time` is the day of the run, `ensemble_member` runs 0-30, `lead_time` is
3-hourly out to 10 days and 6-hourly after, and the grid is 0.25 degrees. The analysis is
3-hourly on the same grid; a year at one reservoir takes a second or two. The dataset also has other
variables (wind, humidity, radiation, precipitation, ...): print `ds` to see them. R
has no Icechunk reader, so `forecast.R` calls challengetools' `weather_history()` and `weather_forecast()`, which
run the Python reader and read the CSV it writes. The dataset is updated once a day, at about 06:45 UTC: that update completes
yesterday's run (and adds the first part of today's). The example uses yesterday's run, so run
it after about 07:00 UTC; before that the run is not complete and the script makes no file.

Weather data: NOAA NWS NCEP GEFS (forecast and analysis), processed by dynamical.org
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## Forecasting with `z` and `z_ref`, and other variables

The challenge has about a hundred daily variables (temperature, oxygen, chlorophyll, nutrients,
greenhouse gases, water level, meteorology, ...); the Instructions and Targets pages of the challenge
list them. Some are measured at one place per site, others at several depths. This example
forecasts one of each, and the script does it with `VARIABLES` (comma separated; the default is
`Temp_C_mean_shallowest,Temp_C_mean`):

| Series in the file | `z` | `z_ref` | What it is |
|---|---|---|---|
| `Temp_C_mean_shallowest`, `fcre` and `bvre` | empty | empty | the sample within 2 m of the surface, as the water level moves |
| `Temp_C_mean`, `fcre`, `z = 1.6` | 1.6 | `depth_m` | the sonde, 1.6 m below the surface |
| `Temp_C_mean`, `fcre`, `z = 9.4` | 9.4 | `height_m` | a thermistor 9.4 m above the sediment |
| `Temp_C_mean`, `tubr` | empty | empty | the stream, which has no depths |

The first rows of the file show it (empty cells for a series with no position):

```
project_id,model_id,reference_datetime,datetime,duration,site_id,variable,z,z_ref,family,parameter,prediction
vera4cast,example_air2water,2026-12-02,2026-12-03,P1D,fcre,Temp_C_mean_shallowest,,,ensemble,0,10.61
vera4cast,example_air2water,2026-12-02,2026-12-03,P1D,bvre,Temp_C_mean,0.5,height_m,ensemble,0,7.83
vera4cast,example_air2water,2026-12-02,2026-12-03,P1D,fcre,Temp_C_mean,1.6,depth_m,ensemble,0,9.62
vera4cast,example_air2water,2026-12-02,2026-12-03,P1D,tubr,Temp_C_mean,,,ensemble,0,6.96
```

The rules, and how the example follows them:

- **A position is `z` and `z_ref` together.** `z` is a distance in metres and `z_ref` says what it is
  measured from: `depth_m` (below the surface) or `height_m` (above the sediment). Give both or
  neither: a `z_ref` with no `z` is refused, and a file with a `depth_m` column is refused with a
  message. A position is exact: the challenge matches `z` and `z_ref` to the targets'
  after rounding, so copy them from the targets.
- **The targets list the positions that exist.** Each row of the targets has the `z` and `z_ref` of its
  observation; the same site, variable, `z` and `z_ref` is one series. The script groups the targets by those
  four columns, fits one regression per series, and puts the series' `z` and `z_ref` on every row it
  makes. A position that has not been observed recently (here for 30 days: `MAX_STALE_DAYS`) is skipped,
  because the challenge cannot score it.
- **Empty means no position.** A variable such as `Temp_C_mean_shallowest`, or any variable at `tubr`, has no
  `z` and no `z_ref`. In R `write_csv(..., na = "")` writes them as empty cells (the default writes the
  text `NA`); in Python an empty value is written empty.
- **`_shallowest` and `_deepest`.** `Temp_C_mean_shallowest` and `Temp_C_mean_deepest` are the samples within 2 m of
  the surface and of the sediments as the water level moves, so each is one series per site with no
  position. Use them when you do not care which depth.
- **Sites.** `fcre` and `bvre` are the reservoirs; `tubr` is a stream whose variables are the inflow's.
  The Water group's targets (all of these) are in `water-targets.parquet`; the meteorology at the `fcre` met station
  is a second group (`group: Meteorology` in `challenge.yaml`).
- **Several variables in one file.** One file can hold many variables, but not one variable split over
  several files: only the first forecast received for a model, reference date, variable and
  duration is kept (see *Things to know*). If a file would be too large, split it by variable.

To forecast something else, set `VARIABLES` (for example `VARIABLES=DO_mgL_mean python model/forecast.py`),
and replace the regression with a model that suits the variable.

## What the challenge needs from you

1. **Forecast files** (`.csv`, `.csv.gz` or `.parquet`) in the folder named in `challenge-model.yaml`
   (`forecasts/`). **The file name does not matter**: the challenge identifies a
   forecast by its `model_id` and `reference_datetime` columns, and the model id must
   be one listed in `challenge-model.yaml`. A file can hold several variables and
   several reference dates, and the same file can go to every challenge in
   `challenge-model.yaml` (each keeps only the rows with its own variables, durations
   and sites). Columns: `model_id`, `reference_datetime`, `datetime`, `duration`,
   `site_id`, `variable`, `family`, `parameter` and `prediction`, plus `z` and `z_ref` for a
   variable measured at a depth (see *Other variables of the challenge*); `project_id` is an
   optional label for the challenge a row is for (leave it out for rows meant for
   every challenge). If a forecast for the same model, reference date, variable and
   duration is already stored, the first is kept. A `normal`
   forecast has a `mu` and a `sigma` row for every site and date; an ensemble
   (as here) uses `family = ensemble` or `sample` with the member number as `parameter`.
2. **`challenge-model.yaml`** at the top of the repository. It names the
   challenge (`vera4cast`) and each model, and answers the questions of the
   model registration form; the challenge builds the model's catalog entry from
   it, and re-reads it when it changes. Leave out any question you do not want to
   answer.
3. **Registration.** The form is on the challenge's repository, not in this one. For this example, open
   [the registration form with this repository filled in](https://github.com/LTREB-reservoirs/vera4cast-challenge/issues/new?template=register-forecast-repo.yml&repository=LTREB-reservoirs/vera4cast-example-forecast)
   and submit it. For your own repository, open **Register a model repository** from the challenge's
   [new issue page](https://github.com/LTREB-reservoirs/vera4cast-challenge/issues/new/choose) (or
   change the `repository=` part of that link) and give your repository's address (it can be on GitHub,
   GitLab, Bitbucket, Codeberg or Hugging Face). The form has no other question: the challenge reads
   the model's description from `challenge-model.yaml`. A bot checks the repository, adds it to the list
   the challenge reads, and closes the issue.

After that, every new file is checked the next time the challenge processes
submissions. What happened to each file, with the reason for any rejection, is
published at
`<forecasts bucket>/submission_results/example_air2water.csv` (the challenge's
"How to forecast" page gives the address).

## Reforecasts: try a model on past dates before forecasting in real time

The challenge has reforecast sets: past dates, *origins*, for which it publishes what a forecaster
had then. `vera-water-2024-v1` has a weekly origin through 2024 for `Temp_C_mean`, `DO_mgL_mean` and
`Chla_ugL_mean` at both reservoirs, up to 35 days ahead. For each origin there are four files, already
cut so that nothing after the origin is in them:

| File | What |
|---|---|
| `train` | the targets known at the origin (what a forecaster had then) |
| `weather_history` | the NOAA GEFS analysis, hourly, for the whole past up to the origin |
| `weather_forecast` | the GEFS run initialised at the origin: 31 members, hourly, 35 days |
| `eval` | the observations a forecast from the origin is scored on |

```sh
challenge reforecast tasks vera-water-2024-v1                        # the origins and their files
challenge reforecast get vera-water-2024-v1 --origin 2024-07-07      # one origin's files, to look at
REFORECAST_ID=vera-water-2024-v1 python model/reforecast.py           # or: Rscript model/reforecast.R
challenge reforecast score vera-water-2024-v1 reforecasts/vera-water-2024-v1/   # scored as the challenge will
challenge reforecast check reforecasts/vera-water-2024-v1/*          # what the check workflow runs
```

`reforecast.py` and `reforecast.R` are the forecast scripts' model: for each origin, the regression is
fitted to that origin's `train` and `weather_history` only and driven by its `weather_forecast`. The
files go in `reforecasts/vera-water-2024-v1/`, never in `forecasts/`, and every row has a
`reforecast_id` column naming the set (the challenge refuses a reforecast without one). Push them and
the challenge scores them on the `eval` files and shows them on its Reforecasts page. The weather in
the reforecast files has the challenge's names and units (`air_temperature` in kelvin, and so on: see
the scripts' headers), not dynamical.org's.

**Use only the files of the origin you are forecasting.** The real-time targets, another origin's
files, the `eval` file or `challenge weather history` (which reaches today) contain the future, and a
model trained on them looks better on past dates than it can be. Reforecast scores are self-reported
for that reason; the challenge compares each model's real-time skill with the skill of the
reforecasts it submitted before it started forecasting in real time, and flags a large drop.
`ORIGINS` limits a run to some origins; a file that exists is kept unless `FORCE=1`, and a new push for
an origin replaces the old one in the challenge's summary.

On GitHub, the **reforecast** workflow (`.github/workflows/reforecast.yml`, run by hand from the
Actions tab) does the same: it runs `model/reforecast.py` for the set (all origins, or those you list),
checks and scores the new files, and commits them to `reforecasts/<set id>/`. Turn `commit` off for a
trial run that only makes, checks and scores them. A file that exists is kept unless you tick `force`.

These need a challenge-tools release that has `challenge reforecast` (newer than the version pinned in
`requirements.txt` and the workflows).

## Submitting from Hugging Face (or GitLab, Bitbucket, Codeberg)

The challenge reads any public git repository, so the repository can be on another host.
On Hugging Face, make a dataset or model repository, put `challenge-model.yaml` at its top
and the forecast files in `forecasts/`, and register its address
(`https://huggingface.co/datasets/<you>/<name>`). Hugging Face stores `.gz`, `.parquet` and
files over 10 MB with Git LFS; the challenge follows those pointers, so a `.csv.gz` works.
Run the forecast wherever you like (a scheduled Space or job, or a GitHub Action that
pushes to the Hub) and commit the new file; `challenge cleanup` also handles LFS files.

## Submitting from your own computer

You do not need GitHub Actions to submit. If you make the forecast on your laptop, a
server or a cluster, a submission is a new file in `forecasts/` that you **push** to this
repository's default branch (`main`). The challenge reads the repository, not your
computer, so nothing else is uploaded. Do the registration steps above once; after that,
for each forecast:

```sh
# once: get the repository and what the scripts need
git clone https://github.com/<you>/<this-repository>.git
cd <this-repository>
pip install -r requirements.txt

# each time: bring your copy up to date, make the forecast, and push it
git pull --rebase                      # picks up anything pushed from elsewhere
python model/forecast.py                     # or: Rscript model/forecast.R, or any tool you like
git status                             # one new file in forecasts/
challenge check-forecast forecasts/water-2026-12-02-example_air2water.csv.gz   # exit status 0 = fine
# (checks the rows against the challenge in challenge.yaml; --challenge CONFIG adds others)
git add forecasts/water-2026-12-02-example_air2water.csv.gz   # the file it wrote
git commit -m "Forecast for 2026-12-02"
git push
```

- **Any tool will do.** The only requirement is a `.csv`, `.csv.gz` or `.parquet` file in `forecasts/`, in
  the format described above. If a model of your own makes it, save it there and `git add` it.
- **Add new files; never edit one the challenge has read.** A file is read the first time
  it is seen, and later changes to it are ignored, so a corrected forecast needs a new
  reference date (a new file). Do not force-push or rewrite history over files you
  have already pushed.
- **Check the file before you push.** `challenge check-forecast FILE --challenge <config>` (give the
  address of each challenge's `challenge_configuration.yaml`) says how many rows each
  challenge would keep and why it drops the rest. The model id must be the one in
  `challenge-model.yaml`, and the folder must be the `path` given there. A file the
  challenge cannot use is skipped or rejected, and the reason is published.
- **Signing in to GitHub.** `git push` needs your credentials: sign in with the GitHub CLI
  (`gh auth login`), use an SSH key, or give a personal access token when asked for a
  password. The repository itself must stay **public**, because the challenge reads it
  without a key.
- **If a push is rejected** ("fetch first"), something else added a commit, such as a
  scheduled workflow or another machine. Run `git pull --rebase` and push again.

The challenge picks the file up the next time it processes submissions, which it does once a day
(see *Timing and the deadline* below). To see what happened to a
file, read the list the challenge publishes for your model (the same one
`challenge cleanup` uses). It has one row per file with a `status`, and a `reason` when
a file was rejected:

```sh
python -c "from challenge_tools import settings as c; from challenge_tools.s3 import read_csv; print(read_csv(c.url('results_url') + '/example_air2water.csv').tail())"
```

For a private bucket, set `S3_KEY` and `S3_SECRET` (a read-only key) first. A status of
`processed` means the forecast is in the challenge, and `invalid` explains what to fix
(then submit a new file). Once a file is processed you can delete it from your computer and
the repository (see *Cleaning up forecasts the challenge already has*).

To make forecasts on a schedule from your own machine, run the same commands from `cron`
(or any scheduler), for example at 07:47 UTC and again at 11:47 (see *Timing and the deadline*):

```sh
0 18 * * *  cd /path/to/this-repository && git pull --rebase && python model/forecast.py && git add forecasts && git commit -m "Forecast" && git push
```

(The `&&` chain stops at the first failure, so a failed forecast pushes nothing.) If you
also use the workflows, they and your computer then both add files, which is fine as long
as each reference date is made in only one place.

## Things to know

- A file is read when it is new and again when its contents change, but the **first** forecast
  stored for each model, reference date, variable and duration is kept: an edit adds only what
  is new, it does not replace what was stored. A new reference date can go in a new file or
  be added to an existing one.
- Only the repository registered for a `model_id` can submit as it, and a model id
  belongs to the first repository that registered it.
- A model id containing `example` is a test model: it is processed like any
  other but kept out of the challenge's catalog and analyses. This
  example uses one so that it can be tried safely. Pick your own id to be
  included.
- `challenge-model.yaml`'s `code_url` still says `YOUR-ACCOUNT`; set it to this
  repository's address when you publish it.

## If the challenge's bucket is private

By default `forecast.R` reads the targets (`challengetools::read_targets()`: a parquet file, with the small `nanoparquet`
package; `install.packages("nanoparquet")`) by their public URL. If the challenge keeps
its bucket private, ask its organizers for a **read-only key**, then set two
environment variables and nothing else changes:

```sh
export S3_KEY=<key id> S3_SECRET=<application key>
Rscript model/forecast.R        # also needs the paws.storage package (and nanoparquet, always)
```

The script then reads the same address through the S3 API with the key: it downloads
the targets file to a temporary folder and reads that. The S3 client is the R package
`paws.storage`, so there is no program to install. In GitHub Actions add the
two values as repository secrets named `S3_KEY` and `S3_SECRET` (Settings → Secrets and
variables → Actions → New repository secret); the workflow passes them on. Never commit
a key. The workflow commits each new forecast with the repository's built-in token, so
it needs no other secret; if the push is refused, set **Settings → Actions → General →
Workflow permissions** to *Read and write permissions*.

## Cleaning up forecasts the challenge already has

A daily forecast adds a file to `forecasts/` every day. Once the challenge has read a file
it keeps its own copy, so the one here can go. `challenge cleanup` deletes the files the
challenge has processed and keeps the rest:

```sh
challenge cleanup --dry-run    # say what would be deleted
challenge cleanup              # delete it
challenge cleanup --keep 3     # but keep the newest 3 forecasts the challenge has
challenge cleanup --keep-days 7   # but keep everything from the last 7 days
```

It does not look for the forecast data themselves on the S3 storage; it reads the list the
challenge publishes of every file it has handled, one per model at
`<bucket>/submission_results/<model_id>.csv`. That list gives each file's path, its git
blob SHA (a fingerprint of its contents, which the script works out for the file here) and a
status. A file is deleted only if the list has **the same path with the same SHA and the
status `processed`**. These are kept, with the reason printed:

- a file the challenge has not processed yet (or has not seen);
- a file it rejected (status `invalid`; fix the forecast and submit a new file);
- a file that was edited after the challenge processed it (the challenge ignores such
  edits, so what is here is no longer what it has).

`--keep-days D` keeps every forecast from the last `D` days whether or not the challenge
has it, which gives you a window of recent forecasts to look at (or to resubmit from if
something went wrong). A forecast's age is today (UTC) minus its reference date,
so with `--keep-days 7` the files with a reference date 7 days ago or later stay. `--keep N` and
`--keep-days D` are independent: a forecast stays if it is among the newest `N` the
challenge has *or* is from the last `D` days. The workflow has an input for each.

If the list cannot be read (wrong address, a private bucket without a key, no network),
nothing is deleted and the script stops with an error. Files for other models, and other
files, are never touched. The challenge is the one in `challenge.yaml` (`RESULTS_URL` or
`CHALLENGE_CONFIG` name another, and `--challenge NAME=<configuration or results folder>` adds
each further challenge a model submits to). Set `S3_KEY` and `S3_SECRET` (a read-only key) if the bucket is private.

`.github/workflows/cleanup-forecasts.yml` runs it from the Actions tab (tick *Dry run*
first) and commits the deletions; the weekly schedule in it is commented out. The
workflows that change `forecasts/` share one concurrency group, so a clean-up never races a
new forecast's commit. Deleting a file only removes it from the current files: it stays in
the repository's git history.

## Timing and the deadline

The challenge reads new files, builds its dashboard and scores forecasts in one daily run, which
GitHub's free scheduler starts at an hour that varies (4 to 12 hours late is common, and some runs
never happen). So the deadline for a forecast is a **date**, not a time of day: a forecast for
reference date D is shown as the "latest forecast" at the challenge's update on day
D + `settle_days` (its *Participate* page gives the number; the VERA challenge uses 2), so
commit it by the **end of day D + `settle_days` − 1 (UTC)**. A later forecast is still read and
scored; it just is not the one on those views.

This example has no delay of its own: its forecast is dated the day it is made and uses
yesterday's weather run. What can hold it up is that run: the dataset is updated once a day, at
about 06:45 UTC (06:39 to 06:47 over a week of checks), and that update completes yesterday's run.
Until then the script makes nothing and ends quietly. So schedule it **after that update, at a
minute that is not 0, twice a day** (the workflow does: 07:47 and 11:47 UTC). GitHub starts a
run late, never early, so the first is never too early; a run that starts hours late still commits
the same day, and the second covers a run GitHub dropped or an update that was late. A repeat is harmless: a file that exists is never
replaced, and nothing is committed when nothing changed. A forecast made on a day the run was never
ready in time is simply missing that day.

## Making a forecast every day

`.github/workflows/forecast.yml` (or `forecast-python.yml`, for `forecast.py`) installs Python and the packages in `requirements.txt`, runs
`forecast.R` and commits the new file. Its
schedule is commented out: switch it on once the repository is registered and
the challenge's targets are published, since the forecast needs them. (Without
the schedule you can run it from the Actions tab.) Anything else that puts a
new file in `forecasts/` works as well: a cron job, a pipeline, a commit by hand.
