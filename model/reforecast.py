#!/usr/bin/env python3
"""Reforecasts of the example model: forecast.py's regression, for the past dates of a reforecast set.

The challenge's reforecast sets (`reforecasts` in its configuration; `challenge reforecast tasks <id>`
lists one) are past dates, *origins*, for which it publishes what a forecaster had then, already cut
so that nothing after the origin is in it:

  train             the targets known at the origin
  weather_history   the NOAA GEFS analysis (hourly) for the whole past up to the origin
  weather_forecast  the NOAA GEFS run (31 members, hourly) initialised at the origin
  eval              the observations the forecast is scored on (not used here)

For each origin this script fits forecast.py's model, a regression of water temperature on the daily
weather, to that origin's train and weather_history files only, drives it with that origin's
weather_forecast, and writes reforecasts/<set id>/water-<origin>-example_air2water.parquet, with the
origin as reference_datetime and a reforecast_id column naming the set (required by the challenge).

Training on anything else leaks the future into the past: the real-time targets, another origin's
files, the eval file, or `challenge weather history` (the analysis up to today). Use only the files of
the origin being forecast.

Then:  challenge reforecast score <set id> reforecasts/<set id>/   scores them as the challenge will;
       git add reforecasts/ && git push                           submits them: the challenge scores them
                                                                  and shows them on its Reforecasts page.

Run from the repository root:  REFORECAST_ID=vera-water-2024-v1 python model/reforecast.py
Needs requirements.txt (a challenge-tools release with `challenge reforecast`).

Environment variables
  REFORECAST_ID   the set (required)
  ORIGINS         origins to forecast, comma separated (default: every origin of the set)
  FORCE           set to 1 to replace a file that already exists
  VARIABLES       the variables to forecast, comma separated (default: Temp_C_mean_shallowest,Temp_C_mean,
                  kept to those of the set). A variable at several positions gets one series per position.
  TRAIN_DAYS      days of history for the regression (default: all of the train file, every year of
                  targets known at the origin, with the weather_history's matching days)
  MAX_STALE_DAYS  skip a position not observed for this many days before the origin (default: 30)
  WEATHER_VARIABLES  the weather to regress on, comma separated, in the names of the challenge's weather
                  files (default: air_temperature, in K): air_temperature, relative_humidity, air_pressure,
                  precipitation_flux, surface_downwelling_shortwave_flux_in_air,
                  surface_downwelling_longwave_flux_in_air, cloud_area_fraction, eastward_wind,
                  northward_wind. Each is the day's mean of the hourly values.
"""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from challenge_tools import reforecast

THEME = "water"                      # prefix of the file names (as forecast.py's)
MODEL_ID = "example_air2water"       # must match challenge-model.yaml
SERIES = ["site_id", "variable", "z", "z_ref"]   # a series: a site, a variable and a position
SET_ID = os.environ.get("REFORECAST_ID") or sys.exit("Set REFORECAST_ID to a reforecast set's id "
                                                     "(`challenge reforecast tasks <id>`).")
# Every day of the train file by default (all of the targets known at the origin); TRAIN_DAYS caps it.
TRAIN_DAYS = int(os.environ["TRAIN_DAYS"]) if os.environ.get("TRAIN_DAYS") else None
MAX_STALE_DAYS = int(os.environ.get("MAX_STALE_DAYS", "30"))
WEATHER = [v.strip() for v in os.environ.get("WEATHER_VARIABLES", "air_temperature").split(",")]

cfg = reforecast.config()
spec = reforecast.find_set(cfg, SET_ID)
wanted = [v.strip() for v in os.environ.get("VARIABLES", "Temp_C_mean_shallowest,Temp_C_mean").split(",")]
VARIABLES = [v for v in wanted if not spec.get("variables") or v in spec["variables"]]
if not VARIABLES:
    sys.exit(f"None of {', '.join(wanted)} is a variable of {SET_ID} ({', '.join(spec['variables'])}).")
skipped = sorted(set(wanted) - set(VARIABLES))
if skipped:
    print(f"Not variables of {SET_ID}, so not reforecast: {', '.join(skipped)}")
origins = ([pd.Timestamp(d.strip()).date() for d in os.environ["ORIGINS"].split(",")]
           if os.environ.get("ORIGINS") else reforecast.origins(spec))
HORIZON = int(spec.get("horizon", 34))
out = Path("reforecasts") / SET_ID
out.mkdir(parents=True, exist_ok=True)


def daily(hourly, by):
    """The day's mean (UTC days) of each weather variable, one column each."""
    hourly = hourly[hourly["variable"].isin(WEATHER)].copy()
    hourly["date"] = pd.to_datetime(hourly["datetime"], utc=True).dt.tz_localize(None).dt.normalize()
    return (hourly.groupby(by + ["date", "variable"], as_index=False)["prediction"].mean()
            .pivot_table(index=by + ["date"], columns="variable", values="prediction").reset_index())


def design(frame):
    return np.column_stack([np.ones(len(frame))] + [frame[c].to_numpy() for c in WEATHER])


not_built = []
for origin in origins:
    file = out / f"{THEME}-{origin}-{MODEL_ID}.parquet"
    if file.exists() and os.environ.get("FORCE") != "1":
        print(f"{file} exists already (FORCE=1 replaces it)")
        continue
    reference = pd.Timestamp(origin)
    # Only this origin's files.
    train = reforecast.read(SET_ID, "train", origin, cfg)
    history = reforecast.read(SET_ID, "weather_history", origin, cfg)
    future = reforecast.read(SET_ID, "weather_forecast", origin, cfg)
    if train is None or history is None or future is None:
        print(f"{origin}: the set has no train or weather files for this origin (not built yet?); skipped")
        not_built.append(origin)
        continue

    # Targets known at the origin: one series per site, variable and position.
    targets = train[train["variable"].isin(VARIABLES) & train["observation"].notna()].copy()
    targets["date"] = pd.to_datetime(targets["datetime"], utc=True).dt.tz_localize(None).dt.normalize()
    if TRAIN_DAYS:
        targets = targets[targets["date"] > reference - pd.Timedelta(days=TRAIN_DAYS)]
    for column in ("z", "z_ref"):
        if column not in targets:
            targets[column] = np.nan
    targets["z"] = pd.to_numeric(targets["z"])
    targets["z_ref"] = targets["z_ref"].astype("object").where(targets["z_ref"].notna(), None)
    newest = targets.groupby(SERIES, dropna=False)["date"].transform("max")
    targets = targets[newest >= reference - pd.Timedelta(days=MAX_STALE_DAYS)]

    # The fit: each series against the day's weather from the analysis before the origin.
    training = targets.merge(daily(history, ["site_id"]), on=["site_id", "date"]).dropna(
        subset=["observation"] + WEATHER)
    # The forecast's weather: each member of the run initialised at the origin, days after it.
    members = daily(future, ["site_id", "parameter"])
    members = members[(members["date"] > reference) &
                      (members["date"] <= reference + pd.Timedelta(days=HORIZON))]

    rng = np.random.default_rng((reference - pd.Timestamp(0)).days)   # same reforecast each time
    pieces = []
    for (site, variable, z, z_ref), d in training.groupby(SERIES, dropna=False):
        if len(d) < 30:
            continue
        X, y = design(d), d["observation"].to_numpy()
        beta = np.linalg.lstsq(X, y, rcond=None)[0]
        residuals = y - X @ beta
        sigma = np.sqrt(residuals @ residuals / (len(y) - X.shape[1]))
        piece = members[members["site_id"] == site].copy()
        piece["prediction"] = design(piece) @ beta + rng.normal(0, sigma, len(piece))
        piece["variable"], piece["z"], piece["z_ref"] = variable, z, z_ref
        pieces.append(piece)
    if not pieces:
        print(f"{origin}: no series with enough data; skipped")
        continue
    forecast = pd.concat(pieces, ignore_index=True)
    forecast = pd.DataFrame({
        "model_id": MODEL_ID,
        "reference_datetime": str(origin),
        "datetime": forecast["date"].dt.strftime("%Y-%m-%d"),
        "duration": "P1D",
        "site_id": forecast["site_id"],
        "variable": forecast["variable"],
        "z": forecast["z"],
        "z_ref": forecast["z_ref"],
        "family": "ensemble",
        "parameter": forecast["parameter"].astype(int),
        "prediction": forecast["prediction"],
        "reforecast_id": SET_ID,     # required: names the set in every row
    })
    forecast.to_parquet(file, index=False)
    print(f"{origin}: {forecast.groupby(SERIES, dropna=False).ngroups} series, {len(forecast)} rows -> {file}")

# Say so loudly when the set is not there at all: a run that skipped every origin is not a success.
if origins and len(not_built) == len(origins):
    sys.exit(f"None of the {len(origins)} origins of {SET_ID} has its files yet: the challenge has not built "
             "the set (its `reforecast` workflow), or is still building it. Try again later.")
if not_built:
    print(f"{len(not_built)} of {len(origins)} origins are not built yet; run again later for those.")
