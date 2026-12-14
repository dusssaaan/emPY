#!/usr/bin/env python3
"""Create five spatially speciated CAMS PM2.5 NetCDF inventories.

The input CAMS file is never modified. Each output retains the input grid,
time coordinate, GNFR sector variables, units, dtype, chunking, and
compression. The output SumAllSectors is recalculated from its speciated
sector variables.

Country and marine-region fractions come from the CAMS profile GeoPackage.
Where no matching polygon/profile exists, the legacy emPY numeric PM2.5
profile is used so that total PM2.5 mass is conserved. For the aggregate
F_RoadTransport sector, an F profile is calculated in each region as the
component-wise median of the CAMS F1, F2, F3, and F4 profiles.
"""

import argparse
import datetime
import os
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from netCDF4 import Dataset


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_FILE = Path(
    "/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/"
    "CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly/"
    "CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly_2022.nc"
)
DEFAULT_PROFILE_FILE = (
    PROJECT_ROOT
    / "data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg"
)
DEFAULT_PROFILE_LAYER = "pm_fine_2020"
DEFAULT_PROFILE_YEAR = 2020
DEFAULT_FALLBACK_SPEC_FILE = (
    PROJECT_ROOT / "configurations_CAMS/spec_file.csv"
)
DEFAULT_OUTPUT_ROOT = (
    PROJECT_ROOT / "data/cmaq_CAMS/CAMS-REG-ANT_v8.1_PM_speciated_2022"
)

PROFILE_OUTPUTS = {
    "EC_fine": ("pec", "PEC"),
    "OC_fine": ("poc", "POC"),
    "SO4_fine": ("pso4", "PSO4"),
    "Na_fine": ("pna", "PNA"),
    "OthMin_fine": ("pmothr", "PMOTHR"),
}
F_SUBPROFILES = ("F1", "F2", "F3", "F4")
SECTOR_PROFILES = {
    "A_PublicPower": "A",
    "B_Industry": "B",
    "C_OtherStationaryComb": "C",
    "D_Fugitives": "D",
    "E_Solvents": "E",
    "F_RoadTransport": "F",
    "G_Shipping": "G",
    "H_Aviation": "H",
    "I_OffRoad": "I",
    "J_Waste": "J",
    "K_AgriLivestock": "K",
    "L_AgriOther": "L",
}
GNFR_FALLBACK_PROFILES = {
    "A": 1,
    "B": 4,
    "C": 2,
    "D": 5,
    "E": 6,
    "F": 7,
    "G": 8,
    "H": 8,
    "I": 8,
    "J": 9,
    "K": 10,
    "L": 10,
}


def read_spatial_profiles(profile_file, layer, year):
    """Read and validate one year of spatial CAMS fine-PM profiles."""
    profile_file = Path(profile_file).expanduser().resolve()
    if not profile_file.is_file():
        raise FileNotFoundError(f"Missing profile GeoPackage: {profile_file}")

    profiles = gpd.read_file(profile_file, layer=layer)
    required = {
        "Year",
        "ISO3",
        "GNFR_Category",
        *PROFILE_OUTPUTS,
        "geometry",
    }
    missing = sorted(required - set(profiles.columns))
    if missing:
        raise ValueError(f"Profile GeoPackage is missing columns: {missing}")
    if profiles.crs is None:
        raise ValueError("Profile GeoPackage has no coordinate system")

    profiles = profiles.loc[profiles["Year"] == year].copy()
    if profiles.empty:
        raise ValueError(f"Profile year {year} is absent from {profile_file}")
    profiles["ISO3"] = profiles["ISO3"].astype(str).str.strip().str.upper()
    profiles["GNFR_Category"] = (
        profiles["GNFR_Category"].astype(str).str.strip().str.upper()
    )
    duplicate = profiles.duplicated(["ISO3", "GNFR_Category"], keep=False)
    if duplicate.any():
        values = profiles.loc[
            duplicate, ["ISO3", "GNFR_Category"]
        ].drop_duplicates()
        raise ValueError(
            "Duplicate ISO3/GNFR profiles: "
            f"{values.to_dict(orient='records')}"
        )

    columns = list(PROFILE_OUTPUTS)
    profiles[columns] = profiles[columns].apply(
        pd.to_numeric, errors="raise"
    )
    values = profiles[columns].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0.0).any():
        raise ValueError("Spatial PM profiles contain invalid fractions")
    row_sums = values.sum(axis=1)
    if not np.allclose(
        row_sums, 1.0, rtol=0.0, atol=1.0e-6
    ):
        raise ValueError("Spatial PM profile fractions do not sum to one")
    profiles[columns] = values / row_sums[:, np.newaxis]
    profiles = add_median_f_profiles(profiles)
    return profiles


def add_median_f_profiles(profiles):
    """Add one normalized, component-wise median F profile per region."""
    components = profiles.loc[
        profiles["GNFR_Category"].isin(F_SUBPROFILES)
    ].copy()
    if components.empty:
        raise ValueError(
            "Cannot build aggregate F profiles: F1--F4 profiles are absent"
        )

    observed = components.groupby("ISO3")["GNFR_Category"].agg(set)
    required = set(F_SUBPROFILES)
    incomplete = observed.loc[observed != required]
    if not incomplete.empty:
        details = {
            iso3: sorted(required - categories)
            for iso3, categories in incomplete.items()
        }
        raise ValueError(
            "Cannot build aggregate F profiles; missing subprofiles by "
            f"region: {details}"
        )

    columns = list(PROFILE_OUTPUTS)
    medians = components.groupby("ISO3", as_index=False)[columns].median()
    median_values = medians[columns].to_numpy(dtype=float)
    median_sums = median_values.sum(axis=1)
    if not np.isfinite(median_values).all() or (median_values < 0.0).any():
        raise ValueError("Median F profiles contain invalid fractions")
    if (median_sums <= 0.0).any():
        raise ValueError("Median F profiles have a non-positive fraction sum")
    medians[columns] = median_values / median_sums[:, np.newaxis]

    region_data = components[
        ["Year", "ISO3", "geometry"]
    ].drop_duplicates("ISO3")
    aggregate_f = region_data.merge(
        medians, on="ISO3", how="inner", validate="one_to_one"
    )
    aggregate_f["GNFR_Category"] = "F"
    aggregate_f = aggregate_f[
        ["Year", "ISO3", "GNFR_Category", *columns, "geometry"]
    ]

    profiles = profiles.loc[profiles["GNFR_Category"] != "F"]
    combined = pd.concat([profiles, aggregate_f], ignore_index=True)
    return gpd.GeoDataFrame(
        combined, geometry="geometry", crs=profiles.crs
    )


def read_fallback_profiles(spec_file):
    """Read legacy numeric PM2.5 profiles for spatially unmatched cells."""
    spec_file = Path(spec_file).expanduser().resolve()
    if not spec_file.is_file():
        raise FileNotFoundError(f"Missing emPY speciation file: {spec_file}")
    spec = pd.read_csv(spec_file, comment="#")
    output_names = {output_name for _, output_name in PROFILE_OUTPUTS.values()}
    fallbacks = {}
    for profile_code, numeric_profile in GNFR_FALLBACK_PROFILES.items():
        selected = spec.loc[
            (spec["cat"] == numeric_profile)
            & (spec["old_name"] == "PM2_5")
            & spec["spec_name"].isin(output_names)
        ]
        coefficients = {
            output_name: 0.0 for output_name in output_names
        }
        coefficients.update(
            dict(
                zip(
                    selected["spec_name"],
                    selected["coef1"] / selected["coef2"],
                )
            )
        )
        values = np.fromiter(coefficients.values(), dtype=float)
        if not np.isfinite(values).all() or (values < 0.0).any():
            raise ValueError(
                f"Fallback PM2.5 profile {numeric_profile} is invalid"
            )
        coefficient_sum = values.sum()
        if not np.isclose(
            coefficient_sum, 1.0, rtol=0.0, atol=1.0e-6
        ):
            raise ValueError(
                f"Fallback PM2.5 profile {numeric_profile} does not sum to one"
            )
        coefficients = {
            name: value / coefficient_sum
            for name, value in coefficients.items()
        }
        fallbacks[profile_code] = coefficients
    return fallbacks


def assign_regions(profiles, latitudes, longitudes):
    """Assign each CAMS grid-cell centre to at most one profile region."""
    lon_grid, lat_grid = np.meshgrid(longitudes, latitudes)
    points = gpd.GeoDataFrame(
        {"cell_index": np.arange(lat_grid.size)},
        geometry=gpd.points_from_xy(lon_grid.ravel(), lat_grid.ravel()),
        crs="EPSG:4326",
    )
    regions = profiles[["ISO3", "geometry"]].drop_duplicates("ISO3")
    regions = regions.to_crs("EPSG:4326")
    joined = gpd.sjoin(points, regions, how="left", predicate="within")
    duplicated = joined["cell_index"].duplicated(keep=False)
    if duplicated.any():
        examples = joined.loc[
            duplicated, ["cell_index", "ISO3"]
        ].head(20)
        raise ValueError(
            "Some CAMS cell centres intersect multiple profile regions: "
            f"{examples.to_dict(orient='records')}"
        )

    region_grid = np.full(lat_grid.size, None, dtype=object)
    matched = joined["ISO3"].notna()
    region_grid[joined.loc[matched, "cell_index"].to_numpy(dtype=int)] = (
        joined.loc[matched, "ISO3"].to_numpy(dtype=object)
    )
    return region_grid.reshape(lat_grid.shape)


def make_coefficient_masks(profiles, region_grid, fallbacks):
    """Create five coefficient masks and assignment masks for every sector."""
    all_masks = {}
    assignment_masks = {}
    output_names = [output_name for _, output_name in PROFILE_OUTPUTS.values()]
    for profile_code in SECTOR_PROFILES.values():
        fallback = fallbacks[profile_code]
        masks = {
            output_name: np.full(
                region_grid.shape,
                fallback[output_name],
                dtype=np.float64,
            )
            for output_name in output_names
        }
        selected = profiles.loc[
            profiles["GNFR_Category"] == profile_code
        ].set_index("ISO3")
        assigned = np.zeros(region_grid.shape, dtype=bool)
        if not selected.empty:
            assigned = np.isin(
                region_grid, selected.index.to_numpy(dtype=object)
            )
            region_values = region_grid[assigned]
            for mask in masks.values():
                mask[assigned] = 0.0
            for column, (_, output_name) in PROFILE_OUTPUTS.items():
                lookup = selected[column].to_dict()
                masks[output_name][assigned] = np.fromiter(
                    (lookup[region] for region in region_values),
                    dtype=float,
                    count=region_values.size,
                )

        coefficient_sum = sum(masks.values())
        if not np.allclose(
            coefficient_sum, 1.0, rtol=0.0, atol=1.0e-6
        ):
            raise ValueError(
                f"Coefficient masks for profile {profile_code} do not sum to one"
            )
        all_masks[profile_code] = masks
        assignment_masks[profile_code] = assigned
    return all_masks, assignment_masks


def output_paths(input_file, output_root):
    """Return CAMS-style output paths keyed by uppercase pollutant name."""
    input_file = Path(input_file)
    output_root = Path(output_root).expanduser().resolve()
    if "_pm2_5_" not in input_file.name or "_pm2_5_" not in input_file.parent.name:
        raise ValueError(
            "Input directory and filename must contain the token '_pm2_5_'"
        )
    paths = {}
    for _, (file_token, output_name) in PROFILE_OUTPUTS.items():
        directory = input_file.parent.name.replace(
            "_pm2_5_", f"_{file_token}_"
        )
        filename = input_file.name.replace("_pm2_5_", f"_{file_token}_")
        paths[output_name] = output_root / directory / filename
    return paths


def _variable_creation_options(variable):
    """Copy supported storage options from a netCDF4 variable."""
    options = {}
    if "_FillValue" in variable.ncattrs():
        options["fill_value"] = variable.getncattr("_FillValue")
    filters = variable.filters() or {}
    for key in ("zlib", "complevel", "shuffle", "fletcher32"):
        if key in filters:
            options[key] = filters[key]
    chunks = variable.chunking()
    if isinstance(chunks, (list, tuple)):
        options["chunksizes"] = tuple(chunks)
    return options


def _create_variable_like(output_dataset, source_variable, name):
    """Create a variable with the input dtype, dimensions, storage, and attrs."""
    variable = output_dataset.createVariable(
        name,
        source_variable.datatype,
        source_variable.dimensions,
        **_variable_creation_options(source_variable),
    )
    attributes = {
        key: source_variable.getncattr(key)
        for key in source_variable.ncattrs()
        if key != "_FillValue"
    }
    variable.setncatts(attributes)
    return variable


def _update_emission_metadata(variable, output_name):
    """Replace PM2.5 identifiers while retaining the source metadata layout."""
    if "long_name" in variable.ncattrs():
        variable.long_name = variable.long_name.replace(
            "pm2_5", output_name.lower()
        )
    if "standard_name" in variable.ncattrs():
        variable.standard_name = variable.standard_name.replace(
            "pm2p5", output_name.lower()
        )
    variable.pollutant = output_name


def _open_outputs(source, paths, profile_file, profile_year, overwrite):
    """Create temporary output datasets, returning datasets and temp paths."""
    existing = [path for path in paths.values() if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(
            "Output files already exist; use --overwrite to replace them: "
            + ", ".join(map(str, existing))
        )

    datasets = {}
    temporary_paths = {}
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    for output_name, final_path in paths.items():
        final_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{final_path.name}.",
            suffix=".tmp",
            dir=final_path.parent,
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)
        temporary_paths[output_name] = temporary_path
        output = Dataset(temporary_path, "w", format=source.data_model)
        datasets[output_name] = output

        for name, dimension in source.dimensions.items():
            output.createDimension(
                name, None if dimension.isunlimited() else len(dimension)
            )
        output.setncatts(
            {name: source.getncattr(name) for name in source.ncattrs()}
        )
        output.title = (
            f"CAMS-REG v8.1 annual anthropogenic {output_name} emissions "
            "spatially speciated from PM2.5"
        )
        output.pm2_5_source_file = str(Path(source.filepath()).resolve())
        output.pm_speciation_profile_file = str(
            Path(profile_file).expanduser().resolve()
        )
        output.pm_speciation_profile_year = profile_year
        new_history = (
            f"{timestamp}: created {output_name} from CAMS PM2.5 using "
            "post_proc_CAMS/speciate_pm25_netcdf.py"
        )
        old_history = source.getncattr("history") if "history" in source.ncattrs() else ""
        output.history = new_history + ("\n" + old_history if old_history else "")
    return datasets, temporary_paths


def create_speciated_files(
    input_file,
    profile_file,
    profile_layer,
    profile_year,
    fallback_spec_file,
    output_root,
    overwrite=False,
):
    """Create five CAMS-style NetCDF files and return paths and diagnostics."""
    input_file = Path(input_file).expanduser().resolve()
    if not input_file.is_file():
        raise FileNotFoundError(f"Missing CAMS PM2.5 input file: {input_file}")

    profiles = read_spatial_profiles(
        profile_file, profile_layer, profile_year
    )
    fallbacks = read_fallback_profiles(fallback_spec_file)
    paths = output_paths(input_file, output_root)
    datasets = {}
    temporary_paths = {}
    completed = False
    diagnostics = []
    try:
        with Dataset(input_file) as source:
            required_variables = {
                "time",
                "lat",
                "lon",
                "SumAllSectors",
                *SECTOR_PROFILES,
            }
            missing = sorted(required_variables - set(source.variables))
            if missing:
                raise ValueError(
                    f"Input PM2.5 NetCDF is missing variables: {missing}"
                )
            latitudes = np.asarray(source.variables["lat"][:], dtype=float)
            longitudes = np.asarray(source.variables["lon"][:], dtype=float)
            region_grid = assign_regions(profiles, latitudes, longitudes)
            masks, assignment_masks = make_coefficient_masks(
                profiles, region_grid, fallbacks
            )
            datasets, temporary_paths = _open_outputs(
                source,
                paths,
                profile_file,
                profile_year,
                overwrite,
            )

            emission_names = [*SECTOR_PROFILES, "SumAllSectors"]
            for output_name, output in datasets.items():
                for name, source_variable in source.variables.items():
                    if name in emission_names:
                        continue
                    variable = _create_variable_like(
                        output, source_variable, name
                    )
                    variable[:] = source_variable[:]
                for name in emission_names:
                    variable = _create_variable_like(
                        output, source.variables[name], name
                    )
                    _update_emission_metadata(variable, output_name)

            source_shape = source.variables["SumAllSectors"].shape
            totals = {
                output_name: np.zeros(source_shape, dtype=np.float64)
                for output_name in paths
            }
            input_sector_total = np.zeros(source_shape, dtype=np.float64)
            for sector_name, profile_code in SECTOR_PROFILES.items():
                emissions = np.asarray(
                    source.variables[sector_name][:], dtype=np.float64
                )
                if emissions.shape[-2:] != region_grid.shape:
                    raise ValueError(
                        f"{sector_name} grid {emissions.shape[-2:]} does not "
                        f"match coordinates {region_grid.shape}"
                    )
                if not np.isfinite(emissions).all() or (emissions < 0.0).any():
                    raise ValueError(
                        f"{sector_name} contains negative or non-finite values"
                    )
                input_sector_total += emissions
                assigned = assignment_masks[profile_code]
                fallback_cells = ~assigned
                fallback_emission = float(
                    emissions[..., fallback_cells].sum(dtype=np.float64)
                )
                input_emission = float(emissions.sum(dtype=np.float64))

                output_mass = 0.0
                for output_name in paths:
                    values = (
                        emissions
                        * masks[profile_code][output_name][np.newaxis, :, :]
                    )
                    datasets[output_name].variables[sector_name][:] = values
                    totals[output_name] += values
                    output_mass += float(values.sum(dtype=np.float64))
                if not np.isclose(
                    output_mass,
                    input_emission,
                    rtol=1.0e-9,
                    atol=1.0e-12,
                ):
                    raise ValueError(
                        f"{sector_name} speciation does not conserve mass: "
                        f"{output_mass} != {input_emission}"
                    )
                diagnostics.append(
                    {
                        "sector": sector_name,
                        "profile": profile_code,
                        "profile_rows": int(
                            (
                                profiles["GNFR_Category"] == profile_code
                            ).sum()
                        ),
                        "input_emission": input_emission,
                        "fallback_emission": fallback_emission,
                    }
                )

            for output_name, values in totals.items():
                datasets[output_name].variables["SumAllSectors"][:] = values

            combined_output = sum(
                float(values.sum(dtype=np.float64))
                for values in totals.values()
            )
            combined_input = float(
                input_sector_total.sum(dtype=np.float64)
            )
            if not np.isclose(
                combined_output,
                combined_input,
                rtol=1.0e-9,
                atol=1.0e-12,
            ):
                raise ValueError(
                    "Combined output files do not conserve PM2.5 mass: "
                    f"{combined_output} != {combined_input}"
                )
        for output in datasets.values():
            output.close()
        datasets.clear()
        for output_name, temporary_path in temporary_paths.items():
            temporary_path.replace(paths[output_name])
        completed = True
    finally:
        for output in datasets.values():
            output.close()
        if not completed:
            for temporary_path in temporary_paths.values():
                temporary_path.unlink(missing_ok=True)

    return paths, diagnostics


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_FILE)
    parser.add_argument("--profiles", type=Path, default=DEFAULT_PROFILE_FILE)
    parser.add_argument("--profile-layer", default=DEFAULT_PROFILE_LAYER)
    parser.add_argument(
        "--profile-year", type=int, default=DEFAULT_PROFILE_YEAR
    )
    parser.add_argument(
        "--fallback-spec-file",
        type=Path,
        default=DEFAULT_FALLBACK_SPEC_FILE,
    )
    parser.add_argument(
        "--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacement of existing derived NetCDF files.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    paths, diagnostics = create_speciated_files(
        input_file=args.input,
        profile_file=args.profiles,
        profile_layer=args.profile_layer,
        profile_year=args.profile_year,
        fallback_spec_file=args.fallback_spec_file,
        output_root=args.output_root,
        overwrite=args.overwrite,
    )
    print("Spatial PM2.5 speciation diagnostics:")
    for item in diagnostics:
        input_emission = item["input_emission"]
        fallback_percent = (
            0.0
            if input_emission == 0.0
            else 100.0 * item["fallback_emission"] / input_emission
        )
        print(
            f"  {item['sector']}: profile {item['profile']}, "
            f"profile rows {item['profile_rows']}, "
            f"fallback emission {fallback_percent:.4f}%"
        )
    print("Created files:")
    for output_name, path in paths.items():
        print(f"  {output_name}: {path}")


if __name__ == "__main__":
    main()
