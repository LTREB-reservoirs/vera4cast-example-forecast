#!/usr/bin/env python3
"""Example forecast for the VERA Forecasting Challenge (version 2), in Python only.

Daily water temperature at the surface of Falling Creek and Beaverdam Reservoirs (the
variable Temp_C_mean_shallowest), up to 34 days ahead, as a 31-member ensemble. This is the same model as forecast.R, for people who work in Python: a
regression of water temperature on air temperature, driven by the NOAA GEFS weather
ensemble from dynamical.org.

  1. Weather. challenge_tools.weather reads daily weather at each reservoir (by default the 2 m air
     temperature, but any of GEFS's 27 variables: see WEATHER_VARIABLES below) from
     dynamical.org (https://dynamical.org), whose datasets anyone can read over HTTPS with
     no account. For the weather the reservoirs had it uses the "NOAA GEFS analysis" (the model's
     best estimate of past weather, 3-hourly since 2000); for the weather to come, the 31
     ensemble members of the "NOAA GEFS forecast, 35 day" run of the day before. Both are
     the same GEFS model, so a relationship fitted to one carries over to the other.
  2. Fit. At each reservoir, a linear regression of the observed water temperature on that
     weather (water ~ air temperature) over the past year.
  3. Forecast. Each GEFS member's weather goes through the regression, plus a random draw
     from the regression's residuals, to make one member of the water temperature forecast.
     The 31 members are submitted as an ensemble: the weather uncertainty comes from GEFS and
     the model's own uncertainty from the residuals.

No delay. The forecast is dated today (UTC) and uses yesterday's GEFS run, the newest one
that is complete by the time a run of this script happens, so it can be submitted the day it
is made. GEFS runs 35 days, so yesterday's run reaches 34 days after today: the forecast's
whole horizon (the challenge accepts up to 35); the day it shares with today is dropped. If yesterday's run is not complete yet
(the dataset is updated once a day, at about 06:45 UTC, and that update completes yesterday's
run, so run this after about 07:00 UTC) no file is made and the script exits quietly; a later run makes it.
A file that already exists is never overwritten, because the challenge ignores changes to a
file it has read.

Replace the "Forecast" section with your own model; keep the rest, which reads the targets
and the weather and writes the file in the format the challenge expects.

Run from the repository root:  python model/forecast.py
Needs the packages in requirements.txt (pip install -r requirements.txt).

Environment variables (all optional)
  REFERENCE_DATE  the day the forecast starts from, YYYY-MM-DD (default: today, UTC). The
                  weather is the GEFS run of the day before, and the file is named for this date.
  FORCE           set to 1 to replace a file that already exists (it is kept by default)
  TARGETS_URL     where to read the challenge's targets (parquet or CSV); default: the address
                  in the challenge's configuration file, named in challenge.yaml
  SITES_URL       the challenge's site list, with each reservoir's latitude and longitude (default:
                  likewise from the configuration file)
  CHALLENGE_CONFIG  the challenge's configuration file, instead of the one in challenge.yaml
  TRAIN_DAYS      days of history for the regression (default: 365)
  VARIABLES       the variables to forecast, comma separated (default:
                  Temp_C_mean_shallowest,Temp_C_mean). A variable measured at several positions
                  gets one forecast per position, with its z and z_ref.
  MAX_STALE_DAYS  skip a position not observed for this many days before the latest one (default: 30)
  WEATHER_VARIABLES  the GEFS variables to regress on, comma separated (default:
                  temperature_2m). Names come from `challenge weather list`; add :max,
                  :min, :mean or :sum to choose the daily statistic, e.g.
                  temperature_2m,downward_short_wave_radiation_flux_surface,wind_u_10m
  S3_KEY, S3_SECRET  a key that can read the challenge's bucket. Set both when the bucket is
                  private (ask the challenge for a read-only key); the targets are then
                  downloaded with the key instead of by URL (this uses boto3).
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from challenge_tools import weather as gefs
from challenge_tools import settings as challenge
from challenge_tools.s3 import read_table

PROJECT_ID = challenge.settings()["project_id"]   # the challenge's project_id (challenge.yaml)
THEME = challenge.settings()["theme"]             # prefix of the file name (challenge.yaml)
MODEL_ID = "example_air2water"       # must match challenge-model.yaml
HORIZON = 34                         # days ahead of the reference date (yesterday's run reaches 34)
# The variables to forecast, comma separated in VARIABLES. Temp_C_mean_shallowest is the daily water
# temperature within 2 m of the surface: one series per site, with no depth (z and z_ref empty).
# Temp_C_mean is measured at several positions: each has a z and a z_ref (a depth below the surface,
# `depth_m`, or a height above the sediment, `height_m`), and each is its own series.
VARIABLES = [v.strip() for v in
             os.environ.get("VARIABLES", "Temp_C_mean_shallowest,Temp_C_mean").split(",")]
# A position that has not been observed for this many days before the latest observation is skipped.
MAX_STALE_DAYS = int(os.environ.get("MAX_STALE_DAYS", "30"))
SERIES = ["site_id", "variable", "z", "z_ref"]   # a series: a site, a variable and a position

# The forecast is dated today (UTC) and uses yesterday's weather run, so it has no delay.
reference_date = pd.Timestamp(os.environ.get("REFERENCE_DATE")
                              or pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d"))
init_date = reference_date - pd.Timedelta(days=1)       # the GEFS run the forecast uses
file = Path("forecasts") / f"{THEME}-{reference_date.date()}-{MODEL_ID}.csv.gz"
if file.exists() and os.environ.get("FORCE") != "1":
    print(f"{file} exists already; not making it again (FORCE=1 replaces it).")
    sys.exit(0)
train_days = int(os.environ.get("TRAIN_DAYS", "365"))
# Where the targets and the sites are comes from challenge.yaml (or TARGETS_URL / SITES_URL).
targets_url = challenge.url("targets_url")
sites_url = challenge.url("sites_url")
# The weather variables to download and regress on: any names `challenge weather list` prints.
weather_variables = [v.strip() for v in
                     os.environ.get("WEATHER_VARIABLES", "temperature_2m").split(",")]
# The columns they come back in: "temperature_2m:max" is the column temperature_2m_max.
weather_columns = [v.replace(":", "_") for v in weather_variables]


# Targets: the observed water temperature -----------------------------------------
targets = read_table(targets_url)   # by URL, or with S3_KEY / S3_SECRET for a private bucket
targets = targets[targets["variable"].isin(VARIABLES) & targets["observation"].notna()].copy()
targets["date"] = pd.to_datetime(targets["datetime"], utc=True).dt.tz_localize(None).dt.normalize()
targets = targets[targets["date"] <= reference_date]
# A variable measured at a position has z and z_ref columns; for the others they are empty (NaN).
for column in ("z", "z_ref"):
    if column not in targets:
        targets[column] = np.nan
targets["z"] = pd.to_numeric(targets["z"])
targets["z_ref"] = targets["z_ref"].astype("object").where(targets["z_ref"].notna(), None)
targets = targets[SERIES + ["date", "observation"]].rename(columns={"observation": "water_temperature"})
last_observed = targets["date"].max()
# One series per site, variable and position (z, z_ref). Keep the ones still being observed.
# (groupby needs dropna=False so that a series with no position is kept.)
newest = targets.groupby(SERIES, dropna=False)["date"].transform("max")
targets = targets[newest >= last_observed - pd.Timedelta(days=MAX_STALE_DAYS)]
n_series = targets.groupby(SERIES, dropna=False).ngroups
print(f"Targets: {len(targets)} observations in {n_series} series (site, variable, position) at "
      f"{targets['site_id'].nunique()} sites, the latest on {last_observed.date()}")

# Weather: NOAA GEFS from dynamical.org -------------------------------------------
# The sites' coordinates come from the challenge's site list. Only the sites that have a series
# to forecast are used.
sites = pd.read_csv(sites_url)[["site_id", "latitude", "longitude"]]
sites = sites[sites["site_id"].isin(targets["site_id"].unique())]

# The weather each reservoir had over the past year (the regression's input), from the GEFS
# analysis ...
air_history = gefs.history(sites, last_observed, train_days, weather_variables)
air_history["date"] = pd.to_datetime(air_history["date"])
# ... and the weather yesterday's GEFS run forecasts: one value per variable, ensemble member
# and day. Only that run is used (max_back=0). It reaches HORIZON + 1 days after itself, the
# first of which is today, the reference date, so that day is dropped below.
try:
    air_forecast = gefs.forecast(sites, init_date, HORIZON + 1, weather_variables, max_back=0)
except gefs.RunNotReady as error:
    print(f"{error} No forecast for {reference_date.date()} was made; a later run will try again.")
    sys.exit(0)
air_forecast["date"] = pd.to_datetime(air_forecast["date"])
air_forecast = air_forecast[air_forecast["date"] > reference_date]   # strictly after the reference
print(f"Forecast for {reference_date.date()} from the GEFS run of {init_date.date()}: "
      f"{air_forecast['ensemble_member'].nunique()} members, {air_forecast['date'].nunique()} days")

# Forecast ----------------------------------------------------------------------
# One regression per series (site, variable and position): water temperature on the weather
# variables (ordinary least squares with an intercept). A position with too few days in common
# with the weather is skipped.
training = targets.merge(air_history, on=["site_id", "date"]).dropna(
    subset=["water_temperature"] + weather_columns)


def design(frame):
    return np.column_stack([np.ones(len(frame))] + [frame[c].to_numpy() for c in weather_columns])


def label(site, variable, z, z_ref):
    return f"{site} {variable}" + (f" z={z:g} {z_ref}" if pd.notna(z) else "")


rng = np.random.default_rng((reference_date - pd.Timestamp(0)).days)   # same forecast each time
pieces = []
for (site, variable, z, z_ref), d in training.groupby(SERIES, dropna=False):
    if len(d) < 30:
        print(f"{label(site, variable, z, z_ref)}: only {len(d)} days, skipped")
        continue
    X, y = design(d), d["water_temperature"].to_numpy()
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    residuals = y - X @ beta
    sigma = np.sqrt(residuals @ residuals / (len(y) - X.shape[1]))   # residual standard error
    r2 = 1 - residuals @ residuals / ((y - y.mean()) @ (y - y.mean()))
    terms = ", ".join(f"{name} = {b:.3f}" for name, b in zip(["(Intercept)"] + weather_columns, beta))
    print(f"{label(site, variable, z, z_ref)}: {terms}  (R2 {r2:.2f}, residual sd {sigma:.2f}, {len(y)} days)")
    # Each member's weather through the regression, plus a draw from the residuals.
    piece = air_forecast[air_forecast["site_id"] == site].copy()
    piece["prediction"] = design(piece) @ beta + rng.normal(0, sigma, len(piece))
    # The series' own variable and position go on every row.
    piece["variable"], piece["z"], piece["z_ref"] = variable, z, z_ref
    pieces.append(piece)
forecast = pd.concat(pieces, ignore_index=True)

# Standard format ---------------------------------------------------------------
# One row per series (site, variable, position), date and ensemble member (the member number is the
# `parameter`).
# See the challenge's "How to forecast" page for the full description of the columns.
forecast = pd.DataFrame({
    "project_id": PROJECT_ID,   # optional label: leave this column out to share the file with other challenges
    "model_id": MODEL_ID,
    "reference_datetime": reference_date.strftime("%Y-%m-%d"),
    "datetime": forecast["date"].dt.strftime("%Y-%m-%d"),
    "duration": "P1D",
    "site_id": forecast["site_id"],
    "variable": forecast["variable"],
    "z": forecast["z"],          # the depth or height of the position; empty for a variable without one
    "z_ref": forecast["z_ref"],  # what z is measured from (depth_m or height_m); empty exactly when z is
    "family": "ensemble",
    "parameter": forecast["ensemble_member"],
    "prediction": forecast["prediction"],
})

# Write the file ----------------------------------------------------------------
# <theme>-<reference date>-<model_id>.csv.gz, in the folder challenge-model.yaml names.
Path("forecasts").mkdir(exist_ok=True)
forecast.to_csv(file, index=False)                 # the .gz extension makes it gzip
print(f"Wrote {file} ({len(forecast)} rows)", file=sys.stderr)
