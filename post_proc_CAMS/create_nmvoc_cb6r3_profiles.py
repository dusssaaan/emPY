#!/usr/bin/env python3
"""Convert CAMS-REG detailed NMVOC profiles to CB6R3_AE7 coefficients."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


DEFAULT_CAMS_ROOT = Path(
    "/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/cams_profiles"
)
DEFAULT_WORKBOOK = DEFAULT_CAMS_ROOT / "README_NMVOC_and_PM_speciation.xlsx"
DEFAULT_PROFILES = (
    DEFAULT_CAMS_ROOT
    / "NMVOC"
    / "CAMS-REG-v8_1_NMVOC_speciation_substances.csv"
)
DEFAULT_MAPPING = Path(__file__).with_name("cams_nmvoc_to_cb6r3_ae7.csv")

ID_COLUMNS = ["Year", "ISO3", "GNFR_Category"]
MAPPING_COLUMNS = [
    "cams_code",
    "cams_name",
    "cams_mw_g_mol",
    "c_atoms",
    "cmaq_emission_species",
    "mole_ratio",
    "mapping_status",
    "mapping_basis",
    "note",
]
STATUS_ORDER = [
    "exact",
    "rule",
    "group_assumption",
    "unreactive",
    "unresolved",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create country-, year-, and GNFR-specific CB6R3_AE7 NMVOC "
            "speciation coefficients in mol of mechanism surrogate per gram "
            "of total NMVOC."
        )
    )
    parser.add_argument("--year", type=int, default=2022)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--profiles", type=Path, default=DEFAULT_PROFILES)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "Output CSV. By default it is written under data/cmaq_CAMS using "
            "the selected year in the file name."
        ),
    )
    parser.add_argument(
        "--include-unr",
        action="store_true",
        help=(
            "Include the diagnostic UNR coefficient. UNR is not a transported "
            "species in CMAQ cb6r3_ae7_aq."
        ),
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow replacement of an existing derived output CSV.",
    )
    return parser.parse_args()


def read_workbook_species(path: Path) -> pd.DataFrame:
    table = pd.read_excel(
        path,
        sheet_name="NMVOC_detailed_species",
        header=8,
        usecols=["substance code", "substance name", "molecular weight", "#C-atoms"],
    )
    table = table.dropna(subset=["substance code"]).copy()
    table = table.rename(
        columns={
            "substance code": "cams_code",
            "substance name": "cams_name",
            "molecular weight": "cams_mw_g_mol",
            "#C-atoms": "c_atoms",
        }
    )
    table["cams_code"] = table["cams_code"].astype(int)
    return table


def read_mapping(path: Path, workbook_species: pd.DataFrame) -> pd.DataFrame:
    mapping = pd.read_csv(path, keep_default_na=False)
    missing = set(MAPPING_COLUMNS) - set(mapping.columns)
    if missing:
        raise ValueError(f"Mapping is missing columns: {sorted(missing)}")
    mapping = mapping[MAPPING_COLUMNS].copy()
    for column in ("cams_code", "cams_mw_g_mol", "c_atoms", "mole_ratio"):
        mapping[column] = pd.to_numeric(mapping[column], errors="raise")
    mapping["cams_code"] = mapping["cams_code"].astype(int)

    if mapping.duplicated(["cams_code", "cmaq_emission_species"]).any():
        duplicates = mapping.loc[
            mapping.duplicated(["cams_code", "cmaq_emission_species"], keep=False),
            ["cams_code", "cmaq_emission_species"],
        ]
        raise ValueError(f"Duplicate mapping rows:\n{duplicates.to_string(index=False)}")
    if (mapping["mole_ratio"] <= 0).any():
        raise ValueError("All mapping mole_ratio values must be positive")
    unknown_status = set(mapping["mapping_status"]) - set(STATUS_ORDER)
    if unknown_status:
        raise ValueError(f"Unknown mapping_status values: {sorted(unknown_status)}")

    metadata_columns = ["cams_code", "cams_name", "cams_mw_g_mol", "c_atoms"]
    mapping_metadata = mapping[metadata_columns].drop_duplicates()
    if mapping_metadata.duplicated("cams_code").any():
        raise ValueError("Repeated mapping rows disagree on CAMS species metadata")

    expected_codes = set(workbook_species["cams_code"])
    actual_codes = set(mapping_metadata["cams_code"])
    if expected_codes != actual_codes:
        raise ValueError(
            "Mapping/workbook code mismatch: "
            f"missing={sorted(expected_codes - actual_codes)}, "
            f"extra={sorted(actual_codes - expected_codes)}"
        )

    check = workbook_species.merge(
        mapping_metadata,
        on="cams_code",
        how="outer",
        suffixes=("_workbook", "_mapping"),
        validate="one_to_one",
    )
    names_equal = (
        check["cams_name_workbook"].str.strip()
        == check["cams_name_mapping"].str.strip()
    )
    mw_equal = np.isclose(
        check["cams_mw_g_mol_workbook"],
        check["cams_mw_g_mol_mapping"],
        rtol=0,
        atol=1e-6,
    )
    carbon_equal = np.isclose(
        check["c_atoms_workbook"],
        check["c_atoms_mapping"],
        rtol=0,
        atol=1e-6,
    )
    if not (names_equal & mw_equal & carbon_equal).all():
        bad = check.loc[
            ~(names_equal & mw_equal & carbon_equal),
            [
                "cams_code",
                "cams_name_workbook",
                "cams_name_mapping",
                "cams_mw_g_mol_workbook",
                "cams_mw_g_mol_mapping",
                "c_atoms_workbook",
                "c_atoms_mapping",
            ],
        ]
        raise ValueError(
            "Mapping metadata differs from the CAMS workbook:\n"
            + bad.to_string(index=False)
        )
    return mapping


def read_profiles(path: Path, species_codes: list[int], year: int) -> pd.DataFrame:
    profiles = pd.read_csv(path, sep=";")
    missing_ids = set(ID_COLUMNS) - set(profiles.columns)
    if missing_ids:
        raise ValueError(f"Profile file is missing columns: {sorted(missing_ids)}")

    expected = {str(code) for code in species_codes}
    actual = set(profiles.columns) - set(ID_COLUMNS)
    if expected != actual:
        raise ValueError(
            "Profile/mapping code mismatch: "
            f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}"
        )
    values = profiles[sorted(expected, key=int)].apply(
        pd.to_numeric, errors="raise"
    )
    if values.isna().any().any():
        raise ValueError("NMVOC profile fractions contain missing values")
    if (values < 0).any().any():
        raise ValueError("NMVOC profile fractions contain negative values")
    row_sums = values.sum(axis=1)
    if not np.allclose(row_sums, 1.0, rtol=0, atol=1e-9):
        raise ValueError(
            "NMVOC profile rows do not sum to one: "
            f"minimum={row_sums.min():.15g}, maximum={row_sums.max():.15g}"
        )

    selected = profiles.loc[profiles["Year"].eq(year)].copy()
    if selected.empty:
        available = sorted(profiles["Year"].unique())
        raise ValueError(f"Year {year} is unavailable; available years: {available}")
    if selected.duplicated(ID_COLUMNS).any():
        raise ValueError(f"Duplicate {ID_COLUMNS} combinations in selected profiles")
    return selected


def create_coefficients(
    profiles: pd.DataFrame,
    mapping: pd.DataFrame,
    include_unr: bool,
) -> pd.DataFrame:
    codes = sorted(mapping["cams_code"].unique())
    code_strings = [str(code) for code in codes]
    source_fractions = profiles[code_strings].to_numpy(dtype=float)

    species = sorted(mapping["cmaq_emission_species"].unique())
    conversion = pd.DataFrame(0.0, index=codes, columns=species)
    for row in mapping.itertuples(index=False):
        conversion.loc[row.cams_code, row.cmaq_emission_species] += (
            row.mole_ratio / row.cams_mw_g_mol
        )
    coefficients = source_fractions @ conversion.to_numpy()
    coefficient_table = pd.DataFrame(coefficients, columns=species)
    if not include_unr and "UNR" in coefficient_table:
        coefficient_table = coefficient_table.drop(columns="UNR")

    code_status = (
        mapping[["cams_code", "mapping_status"]]
        .drop_duplicates()
        .groupby("cams_code")["mapping_status"]
        .agg(lambda values: "|".join(sorted(values)))
    )
    if code_status.str.contains(r"\|").any():
        raise ValueError("Each CAMS code must have exactly one mapping_status")

    audit = {}
    for status in STATUS_ORDER:
        status_codes = [
            str(code) for code in codes if code_status.loc[code] == status
        ]
        audit[f"{status}_source_mass_fraction"] = (
            profiles[status_codes].sum(axis=1).to_numpy()
            if status_codes
            else np.zeros(len(profiles))
        )

    result = pd.concat(
        [
            profiles[ID_COLUMNS].reset_index(drop=True),
            pd.DataFrame(audit),
            coefficient_table,
        ],
        axis=1,
    )
    numeric = result.drop(columns=ID_COLUMNS).to_numpy(dtype=float)
    if not np.isfinite(numeric).all() or (numeric < 0).any():
        raise ValueError("Generated coefficients are not finite and non-negative")
    audit_sum = result[
        [f"{status}_source_mass_fraction" for status in STATUS_ORDER]
    ].sum(axis=1)
    if not np.allclose(audit_sum, 1.0, rtol=0, atol=1e-9):
        raise ValueError("Mapping-status source mass fractions do not sum to one")
    return result


def output_path(args: argparse.Namespace) -> Path:
    if args.output is not None:
        return args.output.expanduser().resolve()
    return (
        Path.cwd()
        / "data"
        / "cmaq_CAMS"
        / f"CAMS-REG-v8_1_NMVOC_cb6r3_ae7_profiles_{args.year}.csv"
    ).resolve()


def main() -> None:
    args = parse_args()
    workbook_species = read_workbook_species(args.workbook)
    mapping = read_mapping(args.mapping, workbook_species)
    profiles = read_profiles(
        args.profiles,
        workbook_species["cams_code"].tolist(),
        args.year,
    )
    result = create_coefficients(profiles, mapping, args.include_unr)

    destination = output_path(args)
    if destination.exists() and not args.overwrite:
        raise FileExistsError(
            f"Output already exists: {destination}. Use --overwrite to replace it."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    result.to_csv(temporary, index=False, float_format="%.12g")
    temporary.replace(destination)

    assumed = result["group_assumption_source_mass_fraction"]
    unreactive = result["unreactive_source_mass_fraction"]
    unresolved = result["unresolved_source_mass_fraction"]
    mechanism_columns = [
        column
        for column in result.columns
        if column not in ID_COLUMNS
        and not column.endswith("_source_mass_fraction")
    ]
    print(f"Created {destination}")
    print(f"Profiles: {len(result)} for year {args.year}")
    print(f"CB6R3_AE7 columns: {', '.join(mechanism_columns)}")
    print(
        "Group-assumption source mass fraction; profile-unweighted "
        f"(min/mean/max): {assumed.min():.6f} / "
        f"{assumed.mean():.6f} / {assumed.max():.6f}"
    )
    print(
        "UNR source mass fraction; profile-unweighted (min/mean/max): "
        f"{(unreactive + unresolved).min():.6f} / "
        f"{(unreactive + unresolved).mean():.6f} / "
        f"{(unreactive + unresolved).max():.6f}"
    )
    print(
        "  unresolved part (min/mean/max): "
        f"{unresolved.min():.6f} / {unresolved.mean():.6f} / "
        f"{unresolved.max():.6f}"
    )
    print("Units of mechanism columns: mol surrogate per g total NMVOC")
    print("GNFR F1-F4 profiles are retained separately; no F aggregation was assumed.")


if __name__ == "__main__":
    main()
