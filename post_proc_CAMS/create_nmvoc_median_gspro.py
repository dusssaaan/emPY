#!/usr/bin/env python3
"""Create median-by-GNFR CAMS NMVOC profiles in emPY gspro format.

The generated file retains the complete base emPY speciation file and appends
one CAMS-specific profile for every aggregated GNFR category A--L.  The CAMS
detailed-substance mass fractions are combined before conversion to CB6R3:

* for A--E and G--L, take the component-wise median across regions;
* for F, first take the arithmetic mean of F1--F4 within every region, then
  take the component-wise median across regions;
* normalize each resulting detailed-substance profile to sum to one;
* convert it to mol of CB6R3 surrogate per gram of total NMVOC.

The emPY speciation code uses coef1 / coef2.  Here coef1 stores the mol/g
coefficient directly, coef2 is one, and coef3 repeats the effective
coefficient for inspection.  UNR remains an audit quantity and is not emitted.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from create_nmvoc_cb6r3_profiles import (
    DEFAULT_MAPPING,
    DEFAULT_PROFILES,
    DEFAULT_WORKBOOK,
    STATUS_ORDER,
    read_mapping,
    read_profiles,
    read_workbook_species,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_SPEC = PROJECT_ROOT / "configurations_CAMS/spec_file.csv"
DEFAULT_OUTPUT_TEMPLATE = (
    "configurations_CAMS/spec_file_CAMS_NMVOC_median_{year}.csv"
)

GNFR_TO_PROFILE = {
    "A": 501,
    "B": 502,
    "C": 503,
    "D": 504,
    "E": 505,
    "F": 506,
    "G": 507,
    "H": 508,
    "I": 509,
    "J": 510,
    "K": 511,
    "L": 512,
}
F_SUBPROFILES = ("F1", "F2", "F3", "F4")
GSPRO_COLUMNS = ["cat", "old_name", "spec_name", "coef1", "coef2", "coef3"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Append median-by-GNFR CAMS NMVOC CB6R3 profiles to a copy of "
            "an existing emPY gspro-style speciation file."
        )
    )
    parser.add_argument("--year", type=int, default=2022)
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--profiles", type=Path, default=DEFAULT_PROFILES)
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING)
    parser.add_argument("--base-spec-file", type=Path, default=DEFAULT_BASE_SPEC)
    parser.add_argument(
        "--output",
        type=Path,
        help=(
            "Output CSV. The default is configurations_CAMS/"
            "spec_file_CAMS_NMVOC_median_YEAR.csv."
        ),
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow replacement of an existing derived output file.",
    )
    return parser.parse_args()


def aggregate_detailed_profiles(
    profiles: pd.DataFrame,
    species_codes: list[int],
) -> tuple[dict[str, np.ndarray], dict[str, dict[str, float]]]:
    code_columns = [str(code) for code in species_codes]
    aggregated: dict[str, np.ndarray] = {}
    metadata: dict[str, dict[str, float]] = {}

    for gnfr in GNFR_TO_PROFILE:
        if gnfr == "F":
            selected = profiles.loc[
                profiles["GNFR_Category"].isin(F_SUBPROFILES),
                ["ISO3", "GNFR_Category", *code_columns],
            ].copy()
            observed = selected.groupby("ISO3")["GNFR_Category"].agg(set)
            incomplete = observed[observed != set(F_SUBPROFILES)]
            if not incomplete.empty:
                details = ", ".join(
                    f"{iso}={sorted(categories)}"
                    for iso, categories in incomplete.items()
                )
                raise ValueError(f"Incomplete F1--F4 profiles: {details}")
            regional = selected.groupby("ISO3", sort=True)[code_columns].mean()
        else:
            regional = profiles.loc[
                profiles["GNFR_Category"].eq(gnfr),
                ["ISO3", *code_columns],
            ].set_index("ISO3")

        if regional.empty:
            raise ValueError(f"No regional profiles found for GNFR {gnfr}")
        if regional.index.duplicated().any():
            duplicate_iso = sorted(regional.index[regional.index.duplicated()].unique())
            raise ValueError(f"Duplicate regions for GNFR {gnfr}: {duplicate_iso}")

        component_median = regional[code_columns].median(axis=0).to_numpy(float)
        pre_normalization_sum = float(component_median.sum())
        if not np.isfinite(pre_normalization_sum) or pre_normalization_sum <= 0:
            raise ValueError(f"Invalid median profile sum for GNFR {gnfr}")
        normalized = component_median / pre_normalization_sum
        if not np.allclose(normalized.sum(), 1.0, rtol=0, atol=1e-12):
            raise ValueError(f"Normalized profile does not sum to one for GNFR {gnfr}")

        aggregated[gnfr] = normalized
        metadata[gnfr] = {
            "region_count": float(len(regional)),
            "pre_normalization_sum": pre_normalization_sum,
        }

    return aggregated, metadata


def conversion_matrix(
    mapping: pd.DataFrame,
    species_codes: list[int],
) -> tuple[pd.DataFrame, pd.Series]:
    mechanism_species = sorted(mapping["cmaq_emission_species"].unique())
    conversion = pd.DataFrame(
        0.0,
        index=species_codes,
        columns=mechanism_species,
    )
    for row in mapping.itertuples(index=False):
        conversion.loc[row.cams_code, row.cmaq_emission_species] += (
            row.mole_ratio / row.cams_mw_g_mol
        )

    code_status = (
        mapping[["cams_code", "mapping_status"]]
        .drop_duplicates()
        .groupby("cams_code")["mapping_status"]
        .agg(lambda values: "|".join(sorted(values)))
    )
    if code_status.str.contains(r"\|").any():
        raise ValueError("Each CAMS code must have exactly one mapping_status")
    return conversion, code_status


def create_gspro_rows(
    detailed_profiles: dict[str, np.ndarray],
    species_codes: list[int],
    conversion: pd.DataFrame,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for gnfr, profile_id in GNFR_TO_PROFILE.items():
        coefficients = detailed_profiles[gnfr] @ conversion.to_numpy(float)
        for species, coefficient in zip(conversion.columns, coefficients):
            if species == "UNR":
                continue
            value = float(coefficient)
            rows.append(
                {
                    "cat": profile_id,
                    "old_name": "NMVOC",
                    "spec_name": species,
                    "coef1": value,
                    "coef2": 1.0,
                    "coef3": value,
                }
            )

    result = pd.DataFrame(rows, columns=GSPRO_COLUMNS)
    values = result[["coef1", "coef2", "coef3"]].to_numpy(float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Generated gspro coefficients must be finite and non-negative")
    if result.duplicated(["cat", "old_name", "spec_name"]).any():
        raise ValueError("Generated gspro rows contain duplicate profile/species keys")
    return result


def audit_fractions(
    detailed_profiles: dict[str, np.ndarray],
    species_codes: list[int],
    code_status: pd.Series,
) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, float]] = {}
    for gnfr, fractions in detailed_profiles.items():
        by_status: dict[str, float] = {}
        for status in STATUS_ORDER:
            indices = [
                index
                for index, code in enumerate(species_codes)
                if code_status.loc[code] == status
            ]
            by_status[status] = float(fractions[indices].sum()) if indices else 0.0
        if not np.isclose(sum(by_status.values()), 1.0, rtol=0, atol=1e-12):
            raise ValueError(f"Mapping-status fractions do not sum to one for GNFR {gnfr}")
        result[gnfr] = by_status
    return result


def output_path(args: argparse.Namespace) -> Path:
    if args.output is not None:
        return args.output.expanduser().resolve()
    return (PROJECT_ROOT / DEFAULT_OUTPUT_TEMPLATE.format(year=args.year)).resolve()


def render_output(
    base_text: str,
    rows: pd.DataFrame,
    metadata: dict[str, dict[str, float]],
    year: int,
) -> str:
    lines = [base_text.rstrip(), "", ""]
    lines.extend(
        [
            f"# CAMS-REG v8.1 NMVOC median-by-GNFR profiles for {year}",
            "# Source profile is total NMVOC; coefficients are mol surrogate/g NMVOC.",
            "# coef1/coef2 is the coefficient used by emPY; coef2=1 and coef3 repeats it.",
            "# Component-wise regional medians were normalized at detailed-substance level.",
            "# GNFR F uses the regional arithmetic mean of F1-F4 before the regional median.",
            "# UNR is diagnostic only and is not emitted.",
        ]
    )
    for gnfr, profile_id in GNFR_TO_PROFILE.items():
        info = metadata[gnfr]
        lines.append(
            f"# GNFR {gnfr}; profile {profile_id}; regions={int(info['region_count'])}; "
            f"median_sum_before_normalization={info['pre_normalization_sum']:.12g}"
        )
        selected = rows.loc[rows["cat"].eq(profile_id)]
        lines.append(
            selected.to_csv(
                index=False,
                header=False,
                float_format="%.12g",
                lineterminator="\n",
            ).rstrip()
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    base_path = args.base_spec_file.expanduser().resolve()
    if not base_path.is_file():
        raise FileNotFoundError(f"Missing base speciation file: {base_path}")
    base = pd.read_csv(base_path, comment="#")
    if list(base.columns) != GSPRO_COLUMNS:
        raise ValueError(
            f"Base speciation columns must be {GSPRO_COLUMNS}, got {list(base.columns)}"
        )
    collisions = sorted(set(base["cat"].astype(int)) & set(GNFR_TO_PROFILE.values()))
    if collisions:
        raise ValueError(f"Base speciation file already uses CAMS profile IDs: {collisions}")

    workbook_species = read_workbook_species(args.workbook)
    mapping = read_mapping(args.mapping, workbook_species)
    species_codes = sorted(mapping["cams_code"].unique())
    profiles = read_profiles(args.profiles, species_codes, args.year)
    detailed, metadata = aggregate_detailed_profiles(profiles, species_codes)
    conversion, code_status = conversion_matrix(mapping, species_codes)
    rows = create_gspro_rows(detailed, species_codes, conversion)
    audits = audit_fractions(detailed, species_codes, code_status)

    destination = output_path(args)
    if destination.exists() and not args.overwrite:
        raise FileExistsError(
            f"Output already exists: {destination}. Use --overwrite to replace it."
        )
    destination.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_output(
        base_path.read_text(encoding="utf-8"),
        rows,
        metadata,
        args.year,
    )
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.write_text(rendered, encoding="utf-8")
    temporary.replace(destination)

    check = pd.read_csv(destination, comment="#")
    appended = check.loc[check["cat"].isin(GNFR_TO_PROFILE.values())].copy()
    if len(appended) != len(rows):
        raise ValueError("Reloaded output does not contain all generated rows")
    if appended.duplicated(["cat", "old_name", "spec_name"]).any():
        raise ValueError("Reloaded output contains duplicate CAMS profile rows")

    print(f"Created {destination}")
    print(f"Profiles: {len(GNFR_TO_PROFILE)}; gspro rows: {len(rows)}")
    print("Units of coef1/coef2: mol surrogate per g total NMVOC")
    for gnfr, profile_id in GNFR_TO_PROFILE.items():
        audit = audits[gnfr]
        excluded = audit["unreactive"] + audit["unresolved"]
        print(
            f"GNFR {gnfr} -> profile {profile_id}: "
            f"regions={int(metadata[gnfr]['region_count'])}, "
            f"pre-normalization sum={metadata[gnfr]['pre_normalization_sum']:.6f}, "
            f"group assumption={audit['group_assumption']:.6f}, "
            f"UNR+unresolved={excluded:.6f}"
        )


if __name__ == "__main__":
    main()
