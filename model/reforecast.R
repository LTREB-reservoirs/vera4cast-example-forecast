# Reforecasts of the example model: forecast.R's regression, for the past dates of a reforecast set.
# The same as reforecast.py, for people who work in R.
#
# The challenge's reforecast sets (`reforecasts` in its configuration) are past dates, *origins*,
# for which it publishes what a forecaster had then, already cut so that nothing after the origin is
# in it: `train` (the targets known at the origin), `weather_history` (the NOAA GEFS analysis, hourly,
# for the whole past up to the origin), `weather_forecast` (the GEFS run initialised at the origin, 31 members, hourly)
# and `eval` (the observations the forecast is scored on, not used here).
#
# For each origin this fits forecast.R's model, water temperature against the day's weather, to that
# origin's train and weather_history only, drives it with that origin's weather_forecast, and writes
# reforecasts/<set id>/water-<origin>-example_air2water.csv.gz with the origin as reference_datetime
# and a `reforecast_id` column naming the set (required by the challenge). Training on anything else
# (the real-time targets, another origin's files, the eval file, weather_history() up to today)
# leaks the future into the past.
#
# Then:  challenge reforecast score <set id> reforecasts/<set id>/   (or challengetools::reforecast_score())
#        git add reforecasts/ && git push                           to submit them.
#
# Run from the repository root:  REFORECAST_ID=vera-water-2024-v1 Rscript model/reforecast.R
# Needs readr, dplyr, yaml, nanoparquet and challengetools, and the Python of requirements.txt (a
# challenge-tools release with `challenge reforecast`).
#
# Environment variables: REFORECAST_ID (required), ORIGINS (comma separated; default all of the set's),
# FORCE, VARIABLES (default Temp_C_mean_shallowest,Temp_C_mean, kept to the set's), TRAIN_DAYS (default:
# every day of the train file),
# MAX_STALE_DAYS (30), WEATHER_VARIABLES (default air_temperature; the names of the challenge's
# weather files: air_temperature, relative_humidity, air_pressure, precipitation_flux,
# surface_downwelling_shortwave_flux_in_air, surface_downwelling_longwave_flux_in_air,
# cloud_area_fraction, eastward_wind, northward_wind), PYTHON.

library(readr)
library(dplyr)
library(challengetools)

theme <- "water"                      # prefix of the file names (as forecast.R's)
model_id <- "example_air2water"       # must match challenge-model.yaml
set_id <- Sys.getenv("REFORECAST_ID")
if (!nzchar(set_id)) stop("Set REFORECAST_ID to a reforecast set's id.")
# Every day of the train file by default (all of the targets known at the origin); TRAIN_DAYS caps it.
train_days <- if (nzchar(Sys.getenv("TRAIN_DAYS"))) as.integer(Sys.getenv("TRAIN_DAYS")) else Inf
max_stale_days <- as.integer(Sys.getenv("MAX_STALE_DAYS", "30"))
weather <- trimws(strsplit(Sys.getenv("WEATHER_VARIABLES", "air_temperature"), ",")[[1]])
python <- tools_python()
series_keys <- c("site_id", "variable", "z", "z_ref")

# The set, from the challenge's configuration (named in challenge.yaml).
config_source <- challenge_settings()$config
config <- yaml::yaml.load(paste(readLines(config_source, warn = FALSE), collapse = "\n"))
spec <- Filter(function(e) identical(e$id, set_id), config$reforecasts)
if (length(spec) == 0) stop("The challenge has no reforecast set '", set_id, "'.")
spec <- spec[[1]]
origins_of <- function(dates) {
  if (is.list(dates) && !is.null(dates$from)) {
    step <- as.integer(sub("^P([0-9]+)D$", "\\1", sub("^P([0-9]+)W$", "\\1", dates$every)))
    if (grepl("W$", dates$every)) step <- step * 7
    return(seq(as.Date(dates$from), as.Date(dates$to), by = step))
  }
  sort(as.Date(as.character(unlist(dates))))
}
origins <- if (nzchar(Sys.getenv("ORIGINS"))) {
  as.Date(trimws(strsplit(Sys.getenv("ORIGINS"), ",")[[1]]))
} else {
  origins_of(spec$reference_dates)
}
wanted <- trimws(strsplit(Sys.getenv("VARIABLES", "Temp_C_mean_shallowest,Temp_C_mean"), ",")[[1]])
variables <- if (is.null(spec$variables)) wanted else intersect(wanted, unlist(spec$variables))
if (length(variables) == 0) stop("None of ", toString(wanted), " is a variable of ", set_id, ".")
if (length(setdiff(wanted, variables)) > 0) {
  message("Not variables of ", set_id, ", so not reforecast: ", toString(setdiff(wanted, variables)))
}
horizon <- spec$horizon %||% 34
dir.create(file.path("reforecasts", set_id), recursive = TRUE, showWarnings = FALSE)

# The day's mean (UTC) of each weather variable, one column each.
daily <- function(hourly, by) {
  hourly <- filter(hourly, variable %in% weather) |>
    mutate(date = as.Date(datetime, tz = "UTC"))
  out <- NULL
  for (v in weather) {
    one <- hourly |>
      filter(variable == v) |>
      summarise(!!v := mean(prediction), .by = all_of(c(by, "date")))
    out <- if (is.null(out)) one else inner_join(out, one, by = c(by, "date"))
  }
  out
}

not_built <- 0L
for (origin in as.list(origins)) {
  origin <- as.Date(origin)
  file <- file.path("reforecasts", set_id, paste0(theme, "-", origin, "-", model_id, ".csv.gz"))
  if (file.exists(file) && Sys.getenv("FORCE") != "1") {
    message(file, " exists already (FORCE=1 replaces it)")
    next
  }
  # Only this origin's files.
  files <- reforecast_get(set_id, origin, out = tempfile("reforecast"), python = python)
  if (is.null(files$train) || is.null(files$weather_history) || is.null(files$weather_forecast)) {
    message(origin, ": the set has no train or weather files for this origin (not built yet?); skipped")
    not_built <- not_built + 1L
    next
  }
  targets <- files$train
  for (column in c("z", "z_ref")) if (!column %in% names(targets)) targets[[column]] <- NA
  targets <- targets |>
    filter(variable %in% variables, !is.na(observation)) |>
    mutate(date = as.Date(datetime, tz = "UTC"), z = as.numeric(z), z_ref = as.character(z_ref)) |>
    filter(date > origin - train_days)
  active <- targets |>
    summarise(last = max(date), .by = all_of(series_keys)) |>
    filter(last >= origin - max_stale_days) |>
    select(all_of(series_keys))
  targets <- inner_join(targets, active, by = series_keys)

  training <- inner_join(targets, daily(files$weather_history, "site_id"), by = c("site_id", "date"))
  members <- daily(files$weather_forecast, c("site_id", "parameter")) |>
    filter(date > origin, date <= origin + horizon)

  set.seed(as.integer(origin))   # the same reforecast every time
  pieces <- training |>
    group_by(across(all_of(series_keys))) |>
    group_map(function(d, key) {
      if (nrow(d) < 30) return(NULL)
      fit <- lm(reformulate(weather, response = "observation"), data = d)
      m <- filter(members, site_id == key$site_id)
      m$prediction <- predict(fit, newdata = m) + rnorm(nrow(m), 0, sigma(fit))
      m$variable <- key$variable
      m$z <- key$z
      m$z_ref <- key$z_ref
      m
    }) |>
    Filter(f = Negate(is.null))
  if (length(pieces) == 0) {
    message(origin, ": no series with enough data; skipped")
    next
  }
  forecast <- bind_rows(pieces) |>
    transmute(model_id = model_id, reference_datetime = origin, datetime = date, duration = "P1D",
              site_id, variable, z, z_ref, family = "ensemble", parameter = as.integer(parameter),
              prediction,
              reforecast_id = set_id)   # required: names the set in every row
  write_csv(forecast, file, na = "")
  message(origin, ": ", length(pieces), " series, ", nrow(forecast), " rows -> ", file)
}

# Say so loudly when the set is not there at all: a run that skipped every origin is not a success.
if (length(origins) > 0 && not_built == length(origins)) {
  stop("None of the ", length(origins), " origins of ", set_id, " has its files yet: the challenge has not ",
       "built the set (its `reforecast` workflow), or is still building it. Try again later.")
}
if (not_built > 0) message(not_built, " of ", length(origins), " origins are not built yet; run again later for those.")
