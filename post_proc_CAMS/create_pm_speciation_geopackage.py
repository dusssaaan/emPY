#!/usr/bin/env python3
"""Join CAMS-REG fine-PM profiles to country and marine-region polygons.

Marine geometries are approximate: the CAMS profile archive identifies the
marine regions but does not provide their spatial masks. This script uses IHO
Sea Areas v3 from Marine Regions, Natural Earth for the Caspian Sea and land,
and defines ATL as the remaining North Atlantic water inside the output extent.
"""

import argparse
import shutil
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import box


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE_FILE = Path(
    "/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/"
    "cams_profiles/PM/CAMS-REG-v8_1_PM_speciation_fine.csv"
)
DEFAULT_BOUNDARY_ARCHIVE = (
    PROJECT_ROOT
    / "data/boundaries/natural_earth/ne_50m_admin_0_countries.zip"
)
DEFAULT_BOUNDARY_URL = (
    "https://naturalearth.s3.amazonaws.com/5.1.1/50m_cultural/"
    "ne_50m_admin_0_countries.zip"
)
DEFAULT_MARINE_ARCHIVE = (
    PROJECT_ROOT / "data/boundaries/marine_regions/cams_iho_regions.zip"
)
MARINE_REGION_MRGIDS = {
    "ATL": (1912,),
    "BAR": (4247,),
    "BAS": (2401, 2402, 2407, 2409),
    "BLS": (3319, 3320),
    "ENC": (2389,),
    "GRS": (2356,),
    "IRC": (2357,),
    "KAR": (4246,),
    "MED": (
        4279, 4280, 3322, 3351, 3386, 3314, 3315, 3369, 3363, 3324, 3346,
    ),
    "NOS": (2350, 2374, 2379),
    "NWS": (2353,),
    "PSG": (4266,),
}
_MARINE_MRGIDS = sorted(
    {mrgid for mrgids in MARINE_REGION_MRGIDS.values() for mrgid in mrgids}
)
DEFAULT_MARINE_URL = "https://geo.vliz.be/geoserver/MarineRegions/wfs?" + (
    urllib.parse.urlencode(
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "MarineRegions:iho",
            "CQL_FILTER": f"mrgid IN ({','.join(map(str, _MARINE_MRGIDS))})",
            "srsName": "CRS:84",
            "outputFormat": "shape-zip",
        }
    )
)
DEFAULT_CASPIAN_ARCHIVE = (
    PROJECT_ROOT
    / "data/boundaries/natural_earth/ne_50m_geography_marine_polys.zip"
)
DEFAULT_CASPIAN_URL = (
    "https://naturalearth.s3.amazonaws.com/5.1.1/50m_physical/"
    "ne_50m_geography_marine_polys.zip"
)
PROFILE_COLUMNS = [
    "EC_fine",
    "OC_fine",
    "SO4_fine",
    "Na_fine",
    "OthMin_fine",
]
DEFAULT_BOUNDS = (-29.95, 30.025, 59.95, 71.975)
OVERLAY_GRID_SIZE = 1.0e-7


def _validate_archive(archive_path, required_shapefile):
    """Check that a cached ZIP is intact and contains the expected shapefile."""
    try:
        with zipfile.ZipFile(archive_path) as archive:
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                raise ValueError(
                    f"Corrupt member {corrupt_member!r} in {archive_path}"
                )
            if required_shapefile not in archive.namelist():
                raise ValueError(
                    f"{required_shapefile} is missing from {archive_path}"
                )
    except zipfile.BadZipFile as error:
        raise ValueError(f"Invalid boundary ZIP archive: {archive_path}") from error


def ensure_archive(archive_path, download_url, required_shapefile, source_name):
    """Download an archive once and reuse the validated cached copy."""
    archive_path = Path(archive_path).expanduser().resolve()
    if archive_path.is_file():
        _validate_archive(archive_path, required_shapefile)
        return archive_path

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{archive_path.name}.",
            suffix=".part",
            dir=archive_path.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            print(f"Downloading {source_name} from {download_url}")
            with urllib.request.urlopen(download_url, timeout=60) as response:
                shutil.copyfileobj(response, temporary_file)
        _validate_archive(temporary_path, required_shapefile)
        temporary_path.replace(archive_path)
    except Exception as error:
        retained = f"; incomplete download retained at {temporary_path}"
        raise RuntimeError(f"Could not obtain {source_name}{retained}") from error

    return archive_path


def read_profiles(profile_file, year):
    """Read and validate one year of CAMS fine-PM profiles."""
    profile_file = Path(profile_file).expanduser().resolve()
    if not profile_file.is_file():
        raise FileNotFoundError(f"Missing CAMS profile table: {profile_file}")

    profiles = pd.read_csv(profile_file, sep=";", dtype={"ISO3": "string"})
    required_columns = {"Year", "ISO3", "GNFR_Category", *PROFILE_COLUMNS}
    missing_columns = sorted(required_columns - set(profiles.columns))
    if missing_columns:
        raise ValueError(
            f"CAMS profile table is missing columns: {missing_columns}"
        )

    profiles = profiles.loc[
        profiles["Year"] == year,
        ["Year", "ISO3", "GNFR_Category", *PROFILE_COLUMNS],
    ].copy()
    if profiles.empty:
        available_years = sorted(pd.read_csv(profile_file, sep=";", usecols=["Year"])["Year"].unique())
        raise ValueError(
            f"Year {year} is absent from the CAMS table; available years: "
            f"{available_years}"
        )

    profiles["ISO3"] = profiles["ISO3"].str.strip().str.upper()
    profiles["GNFR_Category"] = (
        profiles["GNFR_Category"].astype("string").str.strip()
    )
    if profiles[["ISO3", "GNFR_Category"]].isna().any().any():
        raise ValueError("CAMS profiles contain missing ISO3 or GNFR_Category values")
    duplicate_mask = profiles.duplicated(["ISO3", "GNFR_Category"], keep=False)
    if duplicate_mask.any():
        duplicates = profiles.loc[
            duplicate_mask, ["ISO3", "GNFR_Category"]
        ].drop_duplicates()
        raise ValueError(
            "Duplicate CAMS profiles for ISO3/GNFR_Category: "
            f"{duplicates.to_dict(orient='records')}"
        )

    profiles[PROFILE_COLUMNS] = profiles[PROFILE_COLUMNS].apply(
        pd.to_numeric, errors="raise"
    )
    values = profiles[PROFILE_COLUMNS].to_numpy(dtype=float)
    if not np.all(np.isfinite(values)):
        raise ValueError("CAMS profiles contain non-finite fractions")
    if np.any(values < 0.0):
        raise ValueError("CAMS profiles contain negative fractions")
    profile_sums = values.sum(axis=1)
    if not np.allclose(profile_sums, 1.0, rtol=0.0, atol=1.0e-6):
        bad_rows = profiles.loc[
            ~np.isclose(profile_sums, 1.0, rtol=0.0, atol=1.0e-6),
            ["ISO3", "GNFR_Category"],
        ].copy()
        bad_rows["fraction_sum"] = profile_sums[
            ~np.isclose(profile_sums, 1.0, rtol=0.0, atol=1.0e-6)
        ]
        raise ValueError(
            "CAMS fine-PM fractions do not sum to 1: "
            f"{bad_rows.to_dict(orient='records')}"
        )

    return profiles


def read_country_boundaries(archive_path, bounds):
    """Read, identify, clip, and dissolve Natural Earth country geometries."""
    boundaries = gpd.read_file(f"zip://{archive_path}")
    required_columns = {"ISO_A3_EH", "ADM0_A3", "geometry"}
    missing_columns = sorted(required_columns - set(boundaries.columns))
    if missing_columns:
        raise ValueError(
            f"Natural Earth data are missing columns: {missing_columns}"
        )
    if boundaries.crs is None:
        raise ValueError("Natural Earth boundaries have no CRS")
    boundaries = boundaries.to_crs("EPSG:4326")

    preferred_iso3 = boundaries["ISO_A3_EH"].astype("string").str.upper()
    fallback_iso3 = boundaries["ADM0_A3"].astype("string").str.upper()
    valid_preferred = preferred_iso3.str.fullmatch(r"[A-Z]{3}", na=False)
    boundaries["ISO3"] = preferred_iso3.where(valid_preferred, fallback_iso3)

    min_lon, min_lat, max_lon, max_lat = bounds
    if not (min_lon < max_lon and min_lat < max_lat):
        raise ValueError(f"Invalid domain bounds: {bounds}")
    domain = box(min_lon, min_lat, max_lon, max_lat)
    boundaries = boundaries.loc[
        boundaries.geometry.notna() & boundaries.geometry.intersects(domain),
        ["ISO3", "geometry"],
    ].copy()
    boundaries["geometry"] = boundaries.geometry.intersection(domain)
    boundaries = boundaries.loc[
        ~boundaries.geometry.is_empty & boundaries["ISO3"].notna()
    ]
    boundaries = boundaries.dissolve(by="ISO3", as_index=False)
    if not boundaries.geometry.is_valid.all():
        boundaries["geometry"] = boundaries.geometry.make_valid()
    return boundaries


def _clip_and_clean(geometry, domain, land):
    """Clip a water geometry to the domain and remove Natural Earth land."""
    geometry = geometry.intersection(domain).difference(land)
    if not geometry.is_valid:
        geometry = geometry.buffer(0)
    return geometry


def read_marine_boundaries(
    marine_archive, caspian_archive, country_boundaries, bounds
):
    """Build non-land polygons for the 13 CAMS marine profile codes."""
    iho = gpd.read_file(f"zip://{marine_archive}")
    required_columns = {"mrgid", "geometry"}
    missing_columns = sorted(required_columns - set(iho.columns))
    if missing_columns:
        raise ValueError(f"IHO data are missing columns: {missing_columns}")
    if iho.crs is None:
        raise ValueError("IHO marine boundaries have no CRS")
    iho = iho.to_crs("EPSG:4326")
    iho["mrgid"] = pd.to_numeric(iho["mrgid"], errors="raise").astype(int)

    missing_mrgids = sorted(set(_MARINE_MRGIDS) - set(iho["mrgid"]))
    if missing_mrgids:
        raise ValueError(f"IHO archive is missing MRGIDs: {missing_mrgids}")

    caspian = gpd.read_file(f"zip://{caspian_archive}")
    if not {"name", "geometry"}.issubset(caspian.columns):
        raise ValueError("Natural Earth marine data lack name or geometry")
    if caspian.crs is None:
        raise ValueError("Natural Earth marine data have no CRS")
    caspian = caspian.to_crs("EPSG:4326")
    caspian = caspian.loc[caspian["name"] == "Caspian Sea"]
    if len(caspian) != 1:
        raise ValueError(
            "Expected one Natural Earth Caspian Sea feature, "
            f"found {len(caspian)}"
        )

    min_lon, min_lat, max_lon, max_lat = bounds
    domain = box(min_lon, min_lat, max_lon, max_lat)
    land = country_boundaries.geometry.union_all()
    geometries = {}
    for iso3, mrgids in MARINE_REGION_MRGIDS.items():
        selected = iho.loc[iho["mrgid"].isin(mrgids), "geometry"]
        if len(selected) != len(mrgids):
            raise ValueError(
                f"Marine region {iso3} expected {len(mrgids)} IHO features, "
                f"found {len(selected)}"
            )
        geometries[iso3] = _clip_and_clean(selected.union_all(), domain, land)

    geometries["CAS"] = _clip_and_clean(
        caspian.geometry.iloc[0], domain, land
    )

    # Remove small boundary slivers between adjacent source polygons. Earlier
    # entries in MARINE_REGION_MRGIDS take precedence; observed overlaps are
    # far smaller than the intended 0.1-degree target grid.
    claimed = None
    for iso3 in (code for code in geometries if code != "ATL"):
        geometry = geometries[iso3]
        if claimed is not None:
            geometry = geometry.difference(
                claimed, grid_size=OVERLAY_GRID_SIZE
            )
        geometries[iso3] = geometry
        claimed = (
            geometry
            if claimed is None
            else claimed.union(geometry, grid_size=OVERLAY_GRID_SIZE)
        )

    # CAMS ATL means the remaining North-East Atlantic. Remove every named
    # CAMS marine region. Fixed-precision overlay can retain negligible
    # numerical slivers, far below the intended 0.1-degree target grid.
    geometries["ATL"] = geometries["ATL"].difference(
        claimed, grid_size=OVERLAY_GRID_SIZE
    )

    empty_regions = sorted(
        iso3 for iso3, geometry in geometries.items() if geometry.is_empty
    )
    if empty_regions:
        raise ValueError(f"Marine geometries are empty: {empty_regions}")
    marine = gpd.GeoDataFrame(
        {"ISO3": list(geometries), "geometry": list(geometries.values())},
        crs="EPSG:4326",
    )
    if not marine.geometry.is_valid.all():
        marine["geometry"] = marine.geometry.make_valid()
    return marine


def create_geopackage(
    profile_file,
    year,
    boundary_archive,
    boundary_url,
    marine_archive,
    marine_url,
    caspian_archive,
    caspian_url,
    output_file,
    layer,
    bounds,
    strict_iso3=False,
    overwrite=False,
):
    """Create the joined country/category GeoPackage and return its GeoDataFrame."""
    profiles = read_profiles(profile_file, year)
    boundary_archive = ensure_archive(
        boundary_archive,
        boundary_url,
        "ne_50m_admin_0_countries.shp",
        "Natural Earth country boundaries",
    )
    marine_archive = ensure_archive(
        marine_archive, marine_url, "iho.shp", "Marine Regions IHO Sea Areas"
    )
    caspian_archive = ensure_archive(
        caspian_archive,
        caspian_url,
        "ne_50m_geography_marine_polys.shp",
        "Natural Earth marine polygons",
    )
    countries = read_country_boundaries(boundary_archive, bounds)
    marine = read_marine_boundaries(
        marine_archive, caspian_archive, countries, bounds
    )
    boundaries = pd.concat([countries, marine], ignore_index=True)
    boundaries = gpd.GeoDataFrame(
        boundaries, geometry="geometry", crs="EPSG:4326"
    )

    unmatched_iso3 = sorted(set(profiles["ISO3"]) - set(boundaries["ISO3"]))
    if unmatched_iso3 and strict_iso3:
        raise ValueError(
            "CAMS ISO3 values have no country or marine polygon in the domain: "
            f"{unmatched_iso3}"
        )
    if unmatched_iso3:
        print(
            "Warning: skipping CAMS codes without country or marine polygons: "
            + ", ".join(unmatched_iso3)
        )

    joined = profiles.merge(
        boundaries,
        on="ISO3",
        how="inner",
        validate="many_to_one",
    )
    joined = gpd.GeoDataFrame(joined, geometry="geometry", crs="EPSG:4326")
    joined = joined.sort_values(["ISO3", "GNFR_Category"]).reset_index(drop=True)
    joined = joined[
        ["Year", "ISO3", "GNFR_Category", *PROFILE_COLUMNS, "geometry"]
    ]

    output_file = Path(output_file).expanduser().resolve()
    output_file.parent.mkdir(parents=True, exist_ok=True)
    if output_file.exists() and not overwrite:
        raise FileExistsError(
            f"Output already exists: {output_file}; use --overwrite to replace it"
        )
    joined.to_file(output_file, layer=layer, driver="GPKG", index=False)
    print(f"Created {output_file}")
    print(
        f"Layer {layer!r}: {len(joined)} rows, "
        f"{joined['ISO3'].nunique()} country/marine regions, "
        f"{joined['GNFR_Category'].nunique()} GNFR categories"
    )
    return joined


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, default=2020)
    parser.add_argument("--input-csv", type=Path, default=DEFAULT_PROFILE_FILE)
    parser.add_argument(
        "--boundary-archive", type=Path, default=DEFAULT_BOUNDARY_ARCHIVE
    )
    parser.add_argument("--boundary-url", default=DEFAULT_BOUNDARY_URL)
    parser.add_argument(
        "--marine-archive", type=Path, default=DEFAULT_MARINE_ARCHIVE
    )
    parser.add_argument("--marine-url", default=DEFAULT_MARINE_URL)
    parser.add_argument(
        "--caspian-archive", type=Path, default=DEFAULT_CASPIAN_ARCHIVE
    )
    parser.add_argument("--caspian-url", default=DEFAULT_CASPIAN_URL)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--layer")
    parser.add_argument(
        "--bounds",
        nargs=4,
        type=float,
        metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"),
        default=DEFAULT_BOUNDS,
    )
    parser.add_argument(
        "--strict-iso3",
        action="store_true",
        help="Fail instead of skipping codes without country or marine polygons.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacement of an existing GeoPackage.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    output_file = args.output or (
        PROJECT_ROOT
        / "data/cmaq_CAMS"
        / f"CAMS-REG-v8_1_PM_speciation_fine_{args.year}.gpkg"
    )
    layer = args.layer or f"pm_fine_{args.year}"
    create_geopackage(
        profile_file=args.input_csv,
        year=args.year,
        boundary_archive=args.boundary_archive,
        boundary_url=args.boundary_url,
        marine_archive=args.marine_archive,
        marine_url=args.marine_url,
        caspian_archive=args.caspian_archive,
        caspian_url=args.caspian_url,
        output_file=output_file,
        layer=layer,
        bounds=tuple(args.bounds),
        strict_iso3=args.strict_iso3,
        overwrite=args.overwrite,
    )


if __name__ == "__main__":
    main()
