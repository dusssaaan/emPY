#!/usr/bin/env python3
"""Prepare land-averaged CAMS temporal inputs for emPY.

The script creates the three files used by the existing emPY time-variation
interface:

* ``tv_map_em_CAMS.csv``: default ``tv_map_em.csv`` rows (profiles 1--11) plus
  CAMS mapping rows for categories A--K; no duplicate ``time_profile`` keys;
* ``tv_values_CAMS.csv``: default ``tv_values.csv`` rows plus CAMS monthly
  (C, K), weekly and hourly factors; no duplicate ``tv_id``/``period`` keys;
* ``tv_series_CAMS.csv``: dated UTC factors for category F only (plus any
  unrelated default series such as profile 222).

CAMS factors are averaged only over CAMS grid-cell centres located inside
Natural Earth country polygons. Sea and ocean grid cells are excluded. When a
CAMS temporal component is unavailable, the corresponding factor from the
configured default ``tv_values.csv`` file is used.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import geopandas as gpd
import netCDF4
import numpy as np
import pandas as pd
import shapely


# =============================================================================
# USER SETTINGS
# =============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CAMS_PROFILE_YEAR = 2020
CAMS_FILE = Path(
    "/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-TEMPO_v8.1/"
    "CAMS-REG-TEMPO_EUR_0.1x0.1_tmp_weights_v3.1_daily/"
    f"CAMS-REG-TEMPO_EUR_0.1x0.1_tmp_weights_v3.1_daily_{CAMS_PROFILE_YEAR}.nc"
)

LAND_BOUNDARY_FILE = (
    PROJECT_ROOT / "data/boundaries/natural_earth/ne_50m_admin_0_countries.zip"
)
DEFAULT_TV_VALUES_FILE = PROJECT_ROOT / "configurations_oper/tv_values.csv"
DEFAULT_TV_SERIES_FILE = PROJECT_ROOT / "configurations_oper/tv_series.csv"
DEFAULT_TV_MAP_FILE = PROJECT_ROOT / "configurations_oper/tv_map_em.csv"

OUTPUT_MAPPING_FILE = PROJECT_ROOT / "post_proc_CAMS/data/timefac/tv_map_em_CAMS.csv"
OUTPUT_VALUES_FILE = PROJECT_ROOT / "post_proc_CAMS/data/timefac/tv_values_CAMS.csv"
OUTPUT_SERIES_FILE = PROJECT_ROOT / "post_proc_CAMS/data/timefac/tv_series_CAMS.csv"

SERIES_START_UTC = "2025-01-01 00:00:00"
SERIES_END_UTC = "2035-12-31 23:00:00"

# Only these categories get dated tv_series rows. All other CAMS categories are
# represented through tv_values (monthly, weekly, hourly) and tv_map.
SERIES_PROFILES = ("F",)

# CAMS hourly profiles use local standard time. For the current emPY domain,
# local standard time is CET = UTC+1 throughout the year (no daylight saving).
LOCAL_STANDARD_UTC_OFFSET_HOURS = 1

# If None, a missing CAMS component uses the mapped default factors of the same
# category. Set, for example, to "A" to use A's mapped default factors for all
# missing CAMS components.
FALLBACK_TIME_PROFILE: str | None = None

# Keep unrelated dated profiles (for example profile 222) from tv_series.csv.
# False: the output tv_series contains only the generated series (F).
# Can be overridden on the command line with --preserve-default-series.
PRESERVE_DEFAULT_SERIES = False

# Existing outputs are protected unless this is set to True or --overwrite is
# supplied on the command line.
OVERWRITE_OUTPUTS = False

# GNFR-to-SNAP defaults: B uses SNAP 3 as an industry approximation; K uses
# broad SNAP 10 agriculture defaults. Separate H/I IDs prevent aviation
# updates from affecting shipping/off-road (all use SNAP 8 defaults).
# CAMS-modified compact factors use independent aliases (10000 + SNAP ID)
# so original SNAP factors remain unchanged. H already has independent IDs.
# The misspelled
# column name "mounth_factor" is retained for compatibility with emPY.
TIME_PROFILE_MAPPING = (
    ("A", 100, 10110, 10111),
    ("B", 300, 310, 311),
    ("C", 10200, 210, 10211),
    ("D", 500, 510, 511),
    ("E", 600, 610, 611),
    ("F", 700, 10710, 711),
    ("G", 800, 810, 811),
    ("H", 1800, 1810, 1811),
    ("I", 2800, 2810, 2811),
    ("J", 900, 910, 911),
    ("K", 11000, 1010, 1011),
    ("L", 11100, 1010, 1011),
)

# Copy original defaults to independent output IDs unless explicitly supplied.
DEFAULT_FACTOR_ALIASES = {
    10110: 110, 10111: 111,
    10211: 211,
    10710: 710,
    10200: 200, 11000: 1000, 11100: 1000,
    1800: 800, 1810: 810, 1811: 811,
    2800: 800, 2810: 810, 2811: 811,
}


def expand_default_aliases(values: pd.DataFrame) -> pd.DataFrame:
    result = values.copy()
    for target, source in DEFAULT_FACTOR_ALIASES.items():
        if (result["tv_id"] == target).any():
            continue
        copied = values.loc[values["tv_id"] == source].copy()
        if copied.empty:
            raise ValueError(f"Missing default factor {source} for alias {target}")
        copied["tv_id"] = target
        result = pd.concat([result, copied], ignore_index=True)
    return result

# Number of temporal slices read together. This keeps memory use conservative
# on a login node while processing daily CAMS fields.
READ_CHUNK_SIZE = 8


MAPPING_COLUMNS = (
    "time_profile",
    "mounth_factor",
    "day_factor",
    "hour_factor",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create land-only CAMS tv_map, tv_values and dated tv_series files "
            "for the existing emPY time-variation interface."
        )
    )
    parser.add_argument("--cams-file", type=Path, default=CAMS_FILE)
    parser.add_argument("--land-boundaries", type=Path, default=LAND_BOUNDARY_FILE)
    parser.add_argument("--default-values", type=Path, default=DEFAULT_TV_VALUES_FILE)
    parser.add_argument("--default-series", type=Path, default=DEFAULT_TV_SERIES_FILE)
    parser.add_argument("--default-map", type=Path, default=DEFAULT_TV_MAP_FILE)
    parser.add_argument("--start-utc", default=SERIES_START_UTC)
    parser.add_argument("--end-utc", default=SERIES_END_UTC)
    parser.add_argument("--output-mapping", type=Path, default=OUTPUT_MAPPING_FILE)
    parser.add_argument("--output-values", type=Path, default=OUTPUT_VALUES_FILE)
    parser.add_argument("--output-series", type=Path, default=OUTPUT_SERIES_FILE)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        default=OVERWRITE_OUTPUTS,
        help="Allow replacement of existing output files.",
    )
    series_group = parser.add_mutually_exclusive_group()
    series_group.add_argument(
        "--preserve-default-series",
        dest="preserve_default_series",
        action="store_true",
        help="Copy unrelated profiles (e.g. 222) from the default tv_series file.",
    )
    series_group.add_argument(
        "--no-preserve-default-series",
        dest="preserve_default_series",
        action="store_false",
        help="Write only the generated series (default).",
    )
    parser.set_defaults(preserve_default_series=PRESERVE_DEFAULT_SERIES)
    return parser.parse_args()


def mapping_frame() -> pd.DataFrame:
    frame = pd.DataFrame(TIME_PROFILE_MAPPING, columns=MAPPING_COLUMNS)
    if frame["time_profile"].duplicated().any():
        raise ValueError("TIME_PROFILE_MAPPING contains duplicate time profiles")
    factor_columns = ["mounth_factor", "day_factor", "hour_factor"]
    if frame[factor_columns].duplicated().any().any():
        raise ValueError("TIME_PROFILE_MAPPING contains duplicate factor IDs")
    return frame


def validate_input_file(path: Path, label: str) -> Path:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Missing {label}: {path}")
    return path


def validate_output_paths(paths: list[Path], overwrite: bool) -> None:
    resolved = [path.expanduser().resolve() for path in paths]
    if len(set(resolved)) != len(resolved):
        raise ValueError("Output mapping, values and series paths must be different")
    invalid = [path for path in resolved if path.exists() and not path.is_file()]
    if invalid:
        raise ValueError(f"Output targets exist but are not files: {invalid}")
    existing = [path for path in resolved if path.is_file()]
    if existing and not overwrite:
        formatted = ", ".join(map(str, existing))
        raise FileExistsError(
            f"Outputs already exist: {formatted}; use --overwrite or set "
            "OVERWRITE_OUTPUTS=True"
        )


def read_default_values(path: Path) -> pd.DataFrame:
    values = pd.read_csv(path)
    required = {"tv_id", "period", "tv_factor"}
    missing = sorted(required - set(values.columns))
    if missing:
        raise ValueError(f"Default tv_values file is missing columns: {missing}")
    values = values.loc[:, ["tv_id", "period", "tv_factor"]].copy()
    for column in ("tv_id", "period", "tv_factor"):
        values[column] = pd.to_numeric(values[column], errors="raise")
    if values.duplicated(["tv_id", "period"]).any():
        raise ValueError("Default tv_values contains duplicate tv_id/period rows")
    if not np.isfinite(values["tv_factor"]).all():
        raise ValueError("Default tv_values contains non-finite factors")
    return values


def default_lookup(values: pd.DataFrame) -> dict[tuple[int, int], float]:
    return {
        (int(row.tv_id), int(row.period)): float(row.tv_factor)
        for row in values.itertuples(index=False)
    }


def read_land_mask(
    boundary_file: Path, longitudes: np.ndarray, latitudes: np.ndarray
) -> np.ndarray:
    boundary_file = validate_input_file(boundary_file, "land boundary archive")
    countries = gpd.read_file(f"zip://{boundary_file}")
    if countries.empty:
        raise ValueError(f"No country polygons found in {boundary_file}")
    if countries.crs is None:
        raise ValueError(f"Land boundaries have no CRS: {boundary_file}")
    land = countries.to_crs(4326).geometry.union_all()
    if land.is_empty:
        raise ValueError(f"Land geometry is empty: {boundary_file}")

    longitude_grid, latitude_grid = np.meshgrid(longitudes, latitudes)
    # Grid-cell centres exactly on a polygon boundary are extremely rare; the
    # vectorized contains_xy predicate is fast and keeps memory use small.
    mask = shapely.contains_xy(land, longitude_grid, latitude_grid)
    if not mask.any():
        raise ValueError("Natural Earth land polygons do not overlap the CAMS grid")
    return np.asarray(mask, dtype=bool)


def normalize_profile(values: np.ndarray, label: str) -> np.ndarray:
    values = np.asarray(values, dtype=np.float64)
    if values.ndim != 1 or values.size == 0:
        raise ValueError(f"{label} must be a non-empty one-dimensional profile")
    if not np.isfinite(values).all() or np.any(values < 0.0):
        raise ValueError(f"{label} contains invalid factors")
    mean = float(values.mean())
    if mean <= 0.0:
        raise ValueError(f"{label} has a non-positive mean")
    return values / mean


def land_mean_profile(
    variable: netCDF4.Variable,
    land_mask: np.ndarray,
    latitude_name: str,
    longitude_name: str,
) -> np.ndarray:
    if variable.ndim != 3:
        raise ValueError(
            f"CAMS variable {variable.name} must have three dimensions; "
            f"found {variable.dimensions}"
        )
    if variable.dimensions[-2:] != (latitude_name, longitude_name):
        raise ValueError(
            f"CAMS variable {variable.name} must end in "
            f"({latitude_name}, {longitude_name}); found {variable.dimensions}"
        )
    if variable.shape[-2:] != land_mask.shape:
        raise ValueError(
            f"CAMS variable {variable.name} grid {variable.shape[-2:]} does not "
            f"match land mask {land_mask.shape}"
        )

    result = np.empty(variable.shape[0], dtype=np.float64)
    for start in range(0, variable.shape[0], READ_CHUNK_SIZE):
        stop = min(start + READ_CHUNK_SIZE, variable.shape[0])
        data = variable[start:stop, :, :]
        if np.ma.isMaskedArray(data):
            data = data.filled(np.nan)
        data = np.asarray(data, dtype=np.float64)
        selected = data[:, land_mask]
        valid_counts = np.isfinite(selected).sum(axis=1)
        if np.any(valid_counts == 0):
            bad = (np.flatnonzero(valid_counts == 0) + start).tolist()
            raise ValueError(
                f"CAMS variable {variable.name} has no finite land values at "
                f"indices {bad}"
            )
        result[start:stop] = np.nanmean(selected, axis=1)
    return normalize_profile(result, variable.name)


def average_profiles(profiles: list[np.ndarray], label: str) -> np.ndarray | None:
    if not profiles:
        return None
    lengths = {profile.size for profile in profiles}
    if len(lengths) != 1:
        raise ValueError(f"Cannot average different-length CAMS profiles for {label}")
    return normalize_profile(np.mean(np.vstack(profiles), axis=0), label)


def discover_cams_components(
    dataset: netCDF4.Dataset, land_mask: np.ndarray
) -> tuple[dict[str, dict[str, object]], list[tuple[int, int]]]:
    latitude_name = "latitude"
    longitude_name = "longitude"
    variable_names = list(dataset.variables)
    mapping = mapping_frame()
    components: dict[str, dict[str, object]] = {}

    time_variable = dataset.variables.get("time")
    if time_variable is None:
        raise ValueError("CAMS file has no time coordinate")
    source_dates = netCDF4.num2date(
        time_variable[:],
        units=time_variable.units,
        calendar=getattr(time_variable, "calendar", "standard"),
        only_use_cftime_datetimes=False,
    )
    source_month_days = [(int(date.month), int(date.day)) for date in source_dates]
    if len(set(source_month_days)) != len(source_month_days):
        raise ValueError("CAMS daily time coordinate contains duplicate month/day values")

    for category in mapping["time_profile"]:
        category_components: dict[str, object] = {}
        daily_names = sorted(
            name for name in variable_names if name.startswith(f"FD_{category}")
        )
        weekly_names = sorted(
            name for name in variable_names if name.startswith(f"FW_{category}")
        )
        hourly_names = sorted(
            name for name in variable_names if name.startswith(f"FH_{category}")
        )

        daily = average_profiles(
            [
                land_mean_profile(
                    dataset.variables[name], land_mask, latitude_name, longitude_name
                )
                for name in daily_names
            ],
            f"FD_{category}",
        )
        weekly = average_profiles(
            [
                land_mean_profile(
                    dataset.variables[name], land_mask, latitude_name, longitude_name
                )
                for name in weekly_names
            ],
            f"FW_{category}",
        )

        if category == "F":
            expected = {
                "weekday": "FH_weekday_F",
                "saturday": "FH_saturday_F",
                "sunday": "FH_sunday_F",
            }
            present = {key: name for key, name in expected.items() if name in dataset.variables}
            if present and set(present) != set(expected):
                raise ValueError(
                    "CAMS category F must provide weekday, Saturday and Sunday "
                    f"hourly profiles together; found {sorted(present)}"
                )
            if present:
                category_components["hourly_day_type"] = {
                    key: land_mean_profile(
                        dataset.variables[name],
                        land_mask,
                        latitude_name,
                        longitude_name,
                    )
                    for key, name in expected.items()
                }
            hourly = None
        else:
            hourly = average_profiles(
                [
                    land_mean_profile(
                        dataset.variables[name],
                        land_mask,
                        latitude_name,
                        longitude_name,
                    )
                    for name in hourly_names
                ],
                f"FH_{category}",
            )

        if daily is not None:
            if daily.size != len(source_month_days):
                raise ValueError(
                    f"FD_{category} length {daily.size} differs from CAMS time "
                    f"coordinate length {len(source_month_days)}"
                )
            category_components["daily"] = dict(zip(source_month_days, daily))
            category_components["daily_variables"] = daily_names
        if weekly is not None:
            if weekly.size != 7:
                raise ValueError(f"FW_{category} must contain seven weekday factors")
            category_components["weekly"] = weekly
            category_components["weekly_variables"] = weekly_names
        if hourly is not None:
            if hourly.size != 24:
                raise ValueError(f"FH_{category} must contain 24 hourly factors")
            category_components["hourly"] = hourly
            category_components["hourly_variables"] = hourly_names

        components[str(category)] = category_components
    return components, source_month_days


def replace_compact_profile(
    values: pd.DataFrame, tv_id: int, periods: np.ndarray, factors: np.ndarray
) -> None:
    for period, factor in zip(periods, factors, strict=True):
        selection = (values["tv_id"] == tv_id) & (values["period"] == period)
        if selection.sum() != 1:
            raise ValueError(
                f"Default tv_values must contain exactly one row for "
                f"tv_id={tv_id}, period={period}; found {selection.sum()}"
            )
        values.loc[selection, "tv_factor"] = float(factor)


def monthly_from_daily(daily: dict[tuple[int, int], float]) -> np.ndarray:
    """Average CAMS daily factors per calendar month, normalised to mean 1."""
    monthly = []
    for month in range(1, 13):
        values = [factor for (m, _day), factor in daily.items() if m == month]
        if not values:
            raise ValueError(f"CAMS daily profile has no values for month {month}")
        monthly.append(float(np.mean(values)))
    return normalize_profile(np.asarray(monthly), "monthly CAMS profile")


def compact_cams_values(
    defaults: pd.DataFrame,
    mapping: pd.DataFrame,
    components: dict[str, dict[str, object]],
) -> pd.DataFrame:
    result = defaults.copy()
    indexed_mapping = mapping.set_index("time_profile")
    for category, category_components in components.items():
        row = indexed_mapping.loc[category]
        # Daily CAMS seasonality is stored as 12 monthly means in tv_values
        # (categories without daily data keep their default monthly factor).
        if "daily" in category_components:
            replace_compact_profile(
                result,
                int(row["mounth_factor"]),
                np.arange(1, 13),
                monthly_from_daily(category_components["daily"]),
            )
        if "weekly" in category_components:
            replace_compact_profile(
                result,
                int(row["day_factor"]),
                np.arange(1, 8),
                np.asarray(category_components["weekly"]),
            )
        # A single CAMS hourly profile fits the old compact schema. Category F
        # has three day-type profiles and is represented only in tv_series.
        if "hourly" in category_components:
            replace_compact_profile(
                result,
                int(row["hour_factor"]),
                np.arange(24),
                np.asarray(category_components["hourly"]),
            )
    return result


def lookup_default_vector(
    lookup: dict[tuple[int, int], float], tv_id: int, periods: np.ndarray
) -> np.ndarray:
    try:
        return np.asarray(
            [lookup[(int(tv_id), int(period))] for period in periods],
            dtype=np.float64,
        )
    except KeyError as error:
        raise ValueError(
            f"Default tv_values has no factor for tv_id/period {error.args[0]}"
        ) from error


def daily_values_for_dates(
    daily_lookup: dict[tuple[int, int], float], local_dates: pd.DatetimeIndex
) -> np.ndarray:
    output = np.empty(local_dates.size, dtype=np.float64)
    for index, timestamp in enumerate(local_dates):
        key = (timestamp.month, timestamp.day)
        if key in daily_lookup:
            output[index] = daily_lookup[key]
        elif key == (2, 29) and (2, 28) in daily_lookup and (3, 1) in daily_lookup:
            output[index] = 0.5 * (daily_lookup[(2, 28)] + daily_lookup[(3, 1)])
        else:
            raise ValueError(
                f"CAMS daily profile has no value for month/day {key}"
            )
    return output


def fallback_mapping_row(
    category: str, indexed_mapping: pd.DataFrame
) -> pd.Series:
    selected = category if FALLBACK_TIME_PROFILE is None else FALLBACK_TIME_PROFILE
    if selected not in indexed_mapping.index:
        raise ValueError(
            f"FALLBACK_TIME_PROFILE {selected!r} is absent from TIME_PROFILE_MAPPING"
        )
    return indexed_mapping.loc[selected]


def build_dated_series(
    mapping: pd.DataFrame,
    components: dict[str, dict[str, object]],
    defaults: pd.DataFrame,
    start_utc: str,
    end_utc: str,
) -> tuple[pd.DataFrame, dict[str, dict[str, str]]]:
    utc = pd.date_range(start=start_utc, end=end_utc, freq="h")
    if utc.empty:
        raise ValueError("Requested UTC time range is empty")
    if utc[0] != pd.Timestamp(start_utc) or utc[-1] != pd.Timestamp(end_utc):
        raise ValueError("UTC start and end must fall on exact hourly timestamps")

    local_standard = utc + pd.Timedelta(hours=LOCAL_STANDARD_UTC_OFFSET_HOURS)
    months = local_standard.month.to_numpy()
    weekdays = local_standard.weekday.to_numpy()
    hours = local_standard.hour.to_numpy()
    utc_years = utc.year.to_numpy()
    lookup = default_lookup(defaults)
    indexed_mapping = mapping.set_index("time_profile")
    frames: list[pd.DataFrame] = []
    audit: dict[str, dict[str, str]] = {}

    for category in SERIES_PROFILES:
        category_components = components[category]
        fallback = fallback_mapping_row(category, indexed_mapping)

        if "daily" in category_components:
            seasonal = daily_values_for_dates(
                category_components["daily"], local_standard
            )
            seasonal_source = "CAMS daily (replaces monthly default)"
        else:
            seasonal = lookup_default_vector(
                lookup, int(fallback["mounth_factor"]), months
            )
            seasonal_source = f"default tv_id {int(fallback['mounth_factor'])}"

        if "weekly" in category_components:
            weekly = np.asarray(category_components["weekly"])[weekdays]
            weekly_source = "CAMS weekly"
        else:
            weekly = lookup_default_vector(
                lookup, int(fallback["day_factor"]), weekdays + 1
            )
            weekly_source = f"default tv_id {int(fallback['day_factor'])}"

        if "hourly_day_type" in category_components:
            profiles = category_components["hourly_day_type"]
            hourly = np.empty(utc.size, dtype=np.float64)
            weekday_selection = weekdays < 5
            saturday_selection = weekdays == 5
            sunday_selection = weekdays == 6
            hourly[weekday_selection] = np.asarray(profiles["weekday"])[
                hours[weekday_selection]
            ]
            hourly[saturday_selection] = np.asarray(profiles["saturday"])[
                hours[saturday_selection]
            ]
            hourly[sunday_selection] = np.asarray(profiles["sunday"])[
                hours[sunday_selection]
            ]
            hourly_source = "CAMS weekday/Saturday/Sunday hourly"
        elif "hourly" in category_components:
            hourly = np.asarray(category_components["hourly"])[hours]
            hourly_source = "CAMS hourly"
        else:
            hourly = lookup_default_vector(
                lookup, int(fallback["hour_factor"]), hours
            )
            hourly_source = f"default tv_id {int(fallback['hour_factor'])}"

        factors = seasonal * weekly * hourly
        if not np.isfinite(factors).all() or np.any(factors < 0.0):
            raise ValueError(f"Profile {category} produced invalid hourly factors")

        # Normalize each UTC calendar year independently so annual emissions
        # are conserved despite leap years and different weekday calendars.
        for year in np.unique(utc_years):
            selection = utc_years == year
            annual_mean = float(factors[selection].mean())
            if annual_mean <= 0.0:
                raise ValueError(f"Profile {category}, year {year} has zero mean")
            factors[selection] /= annual_mean

        frames.append(
            pd.DataFrame(
                {
                    "time_profile": category,
                    "time_utc": utc.strftime("%Y-%m-%d %H:%M:%S"),
                    "tv_factor": factors,
                }
            )
        )
        audit[category] = {
            "seasonal": seasonal_source,
            "weekly": weekly_source,
            "hourly": hourly_source,
        }

    result = pd.concat(frames, ignore_index=True)
    return result, audit


def preserve_unrelated_series(
    generated: pd.DataFrame,
    default_series_file: Path,
    profiles: set[str],
    preserve: bool = PRESERVE_DEFAULT_SERIES,
) -> pd.DataFrame:
    if not preserve:
        return generated
    default_series_file = validate_input_file(
        default_series_file, "default tv_series file"
    )
    existing = pd.read_csv(default_series_file, dtype={"time_profile": "string"})
    required = {"time_profile", "time_utc", "tv_factor"}
    missing = sorted(required - set(existing.columns))
    if missing:
        raise ValueError(f"Default tv_series is missing columns: {missing}")
    existing = existing.loc[:, ["time_profile", "time_utc", "tv_factor"]].copy()
    existing["time_profile"] = existing["time_profile"].astype(str)
    existing = existing.loc[~existing["time_profile"].isin(profiles)]
    return pd.concat([existing, generated], ignore_index=True)


def validate_outputs(
    mapping: pd.DataFrame,
    values: pd.DataFrame,
    series: pd.DataFrame,
    start_utc: str,
    end_utc: str,
) -> None:
    if values.duplicated(["tv_id", "period"]).any():
        raise ValueError("Generated tv_values contains duplicate tv_id/period rows")
    if series.duplicated(["time_profile", "time_utc"]).any():
        raise ValueError("Generated tv_series contains duplicate profile/timestamp rows")
    if not np.isfinite(pd.to_numeric(series["tv_factor"], errors="raise")).all():
        raise ValueError("Generated tv_series contains non-finite factors")

    expected_time = pd.date_range(start=start_utc, end=end_utc, freq="h")
    for profile in SERIES_PROFILES:
        selected = series.loc[series["time_profile"].astype(str) == profile]
        timestamps = pd.to_datetime(selected["time_utc"])
        if len(selected) != len(expected_time):
            raise ValueError(
                f"Profile {profile} has {len(selected)} rows; expected {len(expected_time)}"
            )
        if not np.array_equal(timestamps.to_numpy(), expected_time.to_numpy()):
            raise ValueError(f"Profile {profile} is not a continuous UTC hourly series")
        factors = selected.assign(year=timestamps.dt.year).groupby("year")[
            "tv_factor"
        ].mean()
        if not np.allclose(factors.to_numpy(float), 1.0, rtol=0.0, atol=1e-12):
            raise ValueError(f"Profile {profile} yearly means are not one: {factors}")


def merged_tv_map(mapping: pd.DataFrame, default_map_file: Path) -> pd.DataFrame:
    """Default tv_map_em rows, with CAMS rows added for categories A--K."""
    default_map = pd.read_csv(default_map_file, dtype=str)
    missing = sorted(set(MAPPING_COLUMNS) - set(default_map.columns))
    if missing:
        raise ValueError(f"Default tv_map is missing columns: {missing}")
    default_map = default_map.loc[:, list(MAPPING_COLUMNS)]
    cams_rows = mapping.loc[:, list(MAPPING_COLUMNS)].astype(str)
    kept = default_map.loc[
        ~default_map["time_profile"].isin(set(cams_rows["time_profile"]))
    ]
    merged = pd.concat([kept, cams_rows], ignore_index=True)
    if merged["time_profile"].duplicated().any():
        raise ValueError("Merged tv_map contains duplicate time_profile rows")
    return merged


def write_csv(frame: pd.DataFrame, path: Path, overwrite: bool) -> None:
    path = path.expanduser().resolve()
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"Output already exists: {path}; use --overwrite or set "
            "OVERWRITE_OUTPUTS=True"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            frame.to_csv(temporary, index=False, float_format="%.12g")
        temporary_path.replace(path)
    except Exception:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
        raise


def main() -> None:
    args = parse_args()
    validate_output_paths(
        [args.output_mapping, args.output_values, args.output_series],
        args.overwrite,
    )
    cams_file = validate_input_file(args.cams_file, "CAMS temporal NetCDF")
    default_values_file = validate_input_file(
        args.default_values, "default tv_values file"
    )
    default_map_file = validate_input_file(args.default_map, "default tv_map file")
    mapping = mapping_frame()
    defaults = expand_default_aliases(read_default_values(default_values_file))

    with netCDF4.Dataset(cams_file) as dataset:
        for coordinate in ("longitude", "latitude"):
            if coordinate not in dataset.variables:
                raise ValueError(f"CAMS file has no {coordinate} coordinate")
        longitudes = np.asarray(dataset.variables["longitude"][:], dtype=float)
        latitudes = np.asarray(dataset.variables["latitude"][:], dtype=float)
        land_mask = read_land_mask(args.land_boundaries, longitudes, latitudes)
        print(
            f"Land mask contains {land_mask.sum()} of {land_mask.size} CAMS cells "
            f"({100.0 * land_mask.mean():.2f}%)"
        )
        components, _ = discover_cams_components(dataset, land_mask)

    compact_values = compact_cams_values(defaults, mapping, components)
    generated_series, audit = build_dated_series(
        mapping, components, defaults, args.start_utc, args.end_utc
    )
    complete_series = preserve_unrelated_series(
        generated_series,
        args.default_series,
        set(mapping["time_profile"].astype(str)),
        preserve=args.preserve_default_series,
    )
    validate_outputs(
        mapping, compact_values, complete_series, args.start_utc, args.end_utc
    )

    write_csv(
        merged_tv_map(mapping, default_map_file), args.output_mapping, args.overwrite
    )
    write_csv(compact_values, args.output_values, args.overwrite)
    write_csv(complete_series, args.output_series, args.overwrite)

    print("Temporal component sources (tv_values unless noted):")
    for category in mapping["time_profile"]:
        category = str(category)
        comps = components[category]
        seasonal = "CAMS daily -> monthly" if "daily" in comps else "default"
        weekly = "CAMS weekly" if "weekly" in comps else "default"
        if "hourly_day_type" in comps:
            hourly = "CAMS weekday/Saturday/Sunday hourly"
        elif "hourly" in comps:
            hourly = "CAMS hourly"
        else:
            hourly = "default"
        route = "tv_series" if category in SERIES_PROFILES else "tv_values"
        print(
            f"  {category} [{route}]: seasonal={seasonal}; "
            f"weekly={weekly}; hourly={hourly}"
        )
    print(f"Mapping written to {args.output_mapping}")
    print(f"Compact values written to {args.output_values}")
    print(f"Dated UTC series written to {args.output_series}")


if __name__ == "__main__":
    main()
