# CAMS post-processing for CMAQ

This directory contains stand-alone post-processing tools for the CAMS-REG-ANT inventory:

1. **PM2.5 speciation**
   - `create_pm_speciation_geopackage.py` builds a GeoPackage with PM2.5 speciation profiles per country (or sea area) and GNFR sector.
   - `speciate_pm25_netcdf.py` uses this GeoPackage to split the original CAMS PM2.5 emissions into five new inventories: `PEC`, `POC`, `PSO4`, `PNA` and `PMOTHR`.
2. **NMVOC speciation**
   - `create_nmvoc_cb6r3_profiles.py` converts the detailed CAMS NMVOC profiles into the emission surrogate species of the CMAQ mechanism `cb6r3_ae7_aq`.

The scripts do not modify the original CAMS NetCDF files. New NetCDF files are written to a derived data directory of the project.

## Environment and working directory

Run all commands from the root of the emPY repository:

```bash
cd /data/oko/dusan/emPY_v2
```

The existing Mamba environment `geo` is used:

```bash
mamba run -n geo python --version
```

No additional packages need to be installed.

---

## 1. Create the PM2.5 GeoPackage

Basic run:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py
```

Default inputs and settings:

| Setting | Value |
|---|---|
| Profile table | `/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/cams_profiles/PM/CAMS-REG-v8_1_PM_speciation_fine.csv` |
| Profile year | `2020` |
| Longitude range | `-29.95` to `59.95` |
| Latitude range | `30.025` to `71.975` |
| GeoPackage layer | `pm_fine_2020` |
| Output | `/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg` |

The script uses country boundaries from Natural Earth, marine areas from IHO and a special geometry for the Caspian Sea. If the local boundary archives do not exist, the script tries to download them. Marine geometries are approximations, because the CAMS profile archive does not provide its own spatial masks for seas.

An existing GeoPackage is not overwritten without permission. To create it again deliberately:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py --overwrite
```

A custom year, input and output can be given as follows:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py \
  --year 2020 \
  --input-csv /path/to/CAMS-REG-v8_1_PM_speciation_fine.csv \
  --output /path/to/PM_speciation_2020.gpkg \
  --layer pm_fine_2020
```

All arguments:

```bash
mamba run -n geo python post_proc_CAMS/create_pm_speciation_geopackage.py --help
```

---

## 2. Create the five PM2.5 NetCDF inventories

After the GeoPackage has been created, run:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py
```

Default source file:

```text
/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly/CAMS-REG-ANT_EUR_0.05x0.1_anthro_pm2_5_v8.1_yearly_2022.nc
```

The script uses:

- GeoPackage: `data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg`;
- layer: `pm_fine_2020`;
- profile year: `2020`;
- the old numerical PM2.5 profiles from `configurations_CAMS/spec_file.csv`, used only as a fallback for cells without a suitable spatial profile.

Results are written to:

```text
/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-ANT_v8.1_PM_speciated_2022/
```

Five CAMS-style directories with NetCDF files are created:

| Output species | GeoPackage column | Token in NetCDF file name |
|---|---|---|
| `PEC` | `EC_fine` | `pec` |
| `POC` | `OC_fine` | `poc` |
| `PSO4` | `SO4_fine` | `pso4` |
| `PNA` | `Na_fine` | `pna` |
| `PMOTHR` | `OthMin_fine` | `pmothr` |

Each new NetCDF file keeps the dimensions, coordinates, the twelve GNFR sector variables, the data type, the compression and the units of the original PM2.5 file. The variable `SumAllSectors` is recalculated for each new species from the sector variables.

To use custom paths:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py \
  --input /path/to/original_pm2_5_2022.nc \
  --profiles /path/to/PM_speciation_2020.gpkg \
  --profile-layer pm_fine_2020 \
  --profile-year 2020 \
  --fallback-spec-file /data/oko/dusan/emPY_v2/configurations_CAMS/spec_file.csv \
  --output-root /path/to/new_output
```

Existing derived NetCDF files are not overwritten without permission. To recreate the default results deliberately:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py --overwrite
```

All arguments:

```bash
mamba run -n geo python post_proc_CAMS/speciate_pm25_netcdf.py --help
```

### How the profile is selected

Each NetCDF sector variable is assigned a fixed GNFR category, for example `A_PublicPower -> A` and `G_Shipping -> G`.

- If the GeoPackage contains the combination `ISO3 + GNFR_Category` for a cell, the spatial profile from the GeoPackage is used.
- Otherwise the numerical fallback profile is used:

| GNFR | Fallback profile | GNFR | Fallback profile |
|---|---:|---|---:|
| A | 1 | G | 8 |
| B | 4 | H | 8 |
| C | 2 | I | 8 |
| D | 5 | J | 9 |
| E | 6 | K | 10 |
| F | 7 | L | 10 |

This procedure means that no PM2.5 is lost in cells without a suitable polygon or profile. Before use, the script normalises the validated fractions to sum to `1` and checks that the total mass is preserved.

### Aggregated profile for sector F

The CAMS table contains the profiles `F1`, `F2`, `F3` and `F4`, but the annual emission NetCDF file has one common variable, `F_RoadTransport`. For each region, the script therefore builds a synthetic profile `F`: for each of the five output species it takes the median of F1 to F4, and normalises the five values to sum to `1`.

The calculation stops with an error if a region with road-transport profiles does not have all four profiles F1 to F4. The numerical profile `7` is used for the sector `F_RoadTransport` only in cells that have no corresponding region with a synthetic F profile.

### Check after the calculation

For each sector the script prints:

- the GNFR category used;
- the number of matching profiles in the GeoPackage;
- the percentage of emissions that used the fallback profile;
- the paths of all five NetCDF files created.

If the input columns are wrong, a spatial assignment is duplicated, emissions are negative, or the mass is not preserved, the calculation stops without replacing existing results.

---

## 3. NMVOC speciation for CMAQ `cb6r3_ae7_aq`

The mapping of individual substances is stored in `cams_nmvoc_to_cb6r3_ae7.csv`. One CAMS code can produce several Carbon Bond surrogate species. For example, one mole of 1-butene produces one mole of `OLE` and two moles of `PAR` per mole of 1-butene.

Each mapping row has one of the following statuses:

| Status | Meaning |
|---|---|
| `exact` | The substance is an explicit species of the mechanism. |
| `rule` | A standard EPA Carbon Bond rule is applied directly. |
| `group_assumption` | CAMS gives only a group or an average compound, so an assumption is needed. The assumption is recorded in the columns `mapping_basis` and `note`. |
| `unreactive` | A low-reactivity group, stored only as the diagnostic species `UNR`. |
| `unresolved` | The chemical structure cannot be determined reliably from the CAMS name. |

Create the profiles for 2022:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py \
  --year 2022
```

Default output:

```text
data/cmaq_CAMS/CAMS-REG-v8_1_NMVOC_cb6r3_ae7_profiles_2022.csv
```

Each row of the output corresponds to one combination of `Year + ISO3 + GNFR_Category`. The species columns are in the unit `mol surrogate / g total NMVOC`. To get a molar emission rate in mol/s, multiply the column by the NMVOC emission rate in g/s.

The diagnostic columns `*_source_mass_fraction` show what part of the original NMVOC mass belongs to each mapping-confidence class. By default `UNR` is not written to the output, because it is not a transported species of the CMAQ mechanism `cb6r3_ae7_aq`. To include it for auditing:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py \
  --year 2022 \
  --include-unr \
  --output /path/to/profiles.csv
```

An existing output is not overwritten without `--overwrite`. All arguments:

```bash
mamba run -n geo python post_proc_CAMS/create_nmvoc_cb6r3_profiles.py --help
```

### Important limitations of the NMVOC mapping

- `BENZ` is the emission species name in the standard CMAQ DESID file. CMAQ maps it to the model species `BENZENE`.
- `PACD` is produced from higher and unspecified acids according to the EPA S2S rule. Before it is used, `PACD` must be added to the emPY configuration, and the corresponding rule must be checked in CMAQ DESID.
- CAMS code 931 (`other others`) has no chemical identity that allows a mechanistic mapping. It remains as `UNR` with the status `unresolved`.
- For unspecified alkenes, the same share of terminal and internal double bonds is assumed. This is an explicitly labelled working assumption.
- The molecular weights of codes 311, 312 and 314 in the source workbook do not match the usual molecular weight of C6H12. The script keeps the values from the source workbook, and the mapping table contains a note about this.
- The profiles `F1` to `F4` are kept separate. Unless explicitly requested, the script does not create a common profile `F_RoadTransport`.
- This step creates a checkable table of coefficients. It does not yet create new NetCDF files, and it is not connected automatically to `speciate/run_spec.py`.
