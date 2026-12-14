"""
AREA TO DOMAIN SCRIPT

Function:    
- area_to_grid: prepare emisions from csv and shape file to numpy array
- regridding_control: check how many emissions from the source file is
  in the grid and compare the numbers

Libraries and modules needed: 
libraries: numpy, pandas, shapely, pyproj, netCDF4, time, os
modules:

Revision History:
    
30.01.2019 D. Stefanik: creating first version of script
"""


import numpy as np
import pandas as pd
import pyproj
import shapely
import time
import os
import re
from netCDF4 import Dataset
from pathlib import Path
from shapely.ops import transform as shapely_transform


def _coordinate_edges(centres, coordinate_name):
    """Return cell edges for a strictly increasing regular 1-D coordinate."""
    centres = np.asarray(centres, dtype=float)
    if centres.ndim != 1 or centres.size < 2:
        raise ValueError(f"{coordinate_name} must be a 1-D coordinate with at least two cells")

    differences = np.diff(centres)
    if np.any(differences <= 0):
        raise ValueError(f"{coordinate_name} must be strictly increasing")
    if not np.allclose(differences, np.median(differences), rtol=1e-4, atol=1e-7):
        raise ValueError(f"{coordinate_name} must be regularly spaced")

    edges = np.empty(centres.size + 1, dtype=float)
    edges[1:-1] = (centres[:-1] + centres[1:]) / 2.0
    edges[0] = centres[0] - differences[0] / 2.0
    edges[-1] = centres[-1] + differences[-1] / 2.0
    return edges


def _domain_bounds_in_source_crs(projection, grid_params, source_crs):
    """Transform a densified model-domain boundary to the source CRS."""
    XORIG = grid_params['XORIG']
    YORIG = grid_params['YORIG']
    XCELL = grid_params['XCELL']
    nj = grid_params['nj']
    ni = grid_params['ni']
    xmax = XORIG + nj * XCELL
    ymax = YORIG + ni * XCELL

    x_samples = np.linspace(XORIG, xmax, 101)
    y_samples = np.linspace(YORIG, ymax, 101)
    boundary_x = np.concatenate([
        x_samples,
        np.full_like(y_samples, xmax),
        x_samples[::-1],
        np.full_like(y_samples, XORIG),
    ])
    boundary_y = np.concatenate([
        np.full_like(x_samples, YORIG),
        y_samples,
        np.full_like(x_samples, ymax),
        y_samples[::-1],
    ])

    transformer = pyproj.Transformer.from_crs(
        pyproj.CRS.from_user_input(projection),
        pyproj.CRS.from_user_input(source_crs),
        always_xy=True,
    )
    source_x, source_y = transformer.transform(boundary_x, boundary_y)
    return min(source_x), min(source_y), max(source_x), max(source_y)


def _cams_overlap_weights(lon, lat, source_crs, projection, grid_params):
    """Build conservative source-cell to model-cell overlap weights."""
    lon_edges = _coordinate_edges(lon, 'longitude')
    lat_edges = _coordinate_edges(lat, 'latitude')
    domain_bounds = _domain_bounds_in_source_crs(projection, grid_params, source_crs)

    lon_cells = np.flatnonzero(
        (lon_edges[:-1] < domain_bounds[2])
        & (lon_edges[1:] > domain_bounds[0])
    )
    lat_cells = np.flatnonzero(
        (lat_edges[:-1] < domain_bounds[3])
        & (lat_edges[1:] > domain_bounds[1])
    )
    if lon_cells.size == 0 or lat_cells.size == 0:
        raise ValueError('The CAMS grid does not overlap the model domain')

    lon_slice = slice(int(lon_cells[0]), int(lon_cells[-1]) + 1)
    lat_slice = slice(int(lat_cells[0]), int(lat_cells[-1]) + 1)
    selected_lon_edges = lon_edges[lon_slice.start:lon_slice.stop + 1]
    selected_lat_edges = lat_edges[lat_slice.start:lat_slice.stop + 1]

    XORIG = grid_params['XORIG']
    YORIG = grid_params['YORIG']
    XCELL = grid_params['XCELL']
    nj = grid_params['nj']
    ni = grid_params['ni']
    domain_polygon = shapely.geometry.box(
        XORIG,
        YORIG,
        XORIG + nj * XCELL,
        YORIG + ni * XCELL,
        ccw=True,
    )
    transformer = pyproj.Transformer.from_crs(
        pyproj.CRS.from_user_input(source_crs),
        pyproj.CRS.from_user_input(projection),
        always_xy=True,
    )

    source_indices = []
    target_indices = []
    weights = []
    nlon = lon_slice.stop - lon_slice.start

    for source_i in range(lat_slice.stop - lat_slice.start):
        for source_j in range(nlon):
            source_polygon = shapely.geometry.box(
                selected_lon_edges[source_j],
                selected_lat_edges[source_i],
                selected_lon_edges[source_j + 1],
                selected_lat_edges[source_i + 1],
                ccw=True,
            )
            projected_polygon = shapely_transform(transformer.transform, source_polygon)
            if not projected_polygon.intersects(domain_polygon):
                continue

            source_area = projected_polygon.area
            if source_area <= 0:
                continue

            min_x, min_y, max_x, max_y = projected_polygon.bounds
            jmin = max(int(np.floor((min_x - XORIG) / XCELL)), 0)
            jmax = min(int(np.floor((max_x - XORIG) / XCELL)), nj - 1)
            imin = max(int(np.floor((min_y - YORIG) / XCELL)), 0)
            imax = min(int(np.floor((max_y - YORIG) / XCELL)), ni - 1)
            source_index = source_i * nlon + source_j

            for target_i in range(imin, imax + 1):
                target_y = YORIG + target_i * XCELL
                for target_j in range(jmin, jmax + 1):
                    target_x = XORIG + target_j * XCELL
                    target_polygon = shapely.geometry.box(
                        target_x,
                        target_y,
                        target_x + XCELL,
                        target_y + XCELL,
                        ccw=True,
                    )
                    overlap_area = projected_polygon.intersection(target_polygon).area
                    if overlap_area > 0:
                        source_indices.append(source_index)
                        target_indices.append(target_i * nj + target_j)
                        weights.append(overlap_area / source_area)

    if not weights:
        raise ValueError('No CAMS source cells overlap the model grid cells')

    return (
        lat_slice,
        lon_slice,
        np.asarray(source_indices, dtype=np.int64),
        np.asarray(target_indices, dtype=np.int64),
        np.asarray(weights, dtype=float),
    )


def _cams_variable_data(variable, lat_name, lon_name, lat_slice, lon_slice):
    """Read the single yearly time slice in latitude-longitude order."""
    if variable.dimensions == ('time', lat_name, lon_name):
        if variable.shape[0] != 1:
            raise ValueError(
                f"Variable {variable.name} has {variable.shape[0]} time steps; expected one yearly value"
            )
        data = variable[0, lat_slice, lon_slice]
    elif variable.dimensions == (lat_name, lon_name):
        data = variable[lat_slice, lon_slice]
    else:
        raise ValueError(
            f"Variable {variable.name} has unsupported dimensions {variable.dimensions}"
        )

    data = np.asarray(np.ma.filled(data, 0.0), dtype=float)
    data[~np.isfinite(data)] = 0.0
    return data


def _tonnes_per_year_factor(units):
    """Return the multiplier from a yearly CAMS mass unit to tonnes/year."""
    normalised_units = str(units).strip().lower().replace(' ', '')
    if normalised_units in {'tg', 'tg/year', 'tgyr-1'}:
        return 1.0e6
    if normalised_units in {'tonne', 'tonnes', 'tonne/year', 'tonnes/year', 't/year'}:
        return 1.0
    if normalised_units in {'kg', 'kg/year', 'kgyr-1'}:
        return 1.0e-3
    if normalised_units in {'g', 'g/year', 'gyr-1'}:
        return 1.0e-6
    raise ValueError(f"Unsupported CAMS emission unit: {units}")


def _apply_new_pollutants(pollutant_grids, equations):
    """Apply the configured emPY pollutant equations to NumPy grids."""
    if not equations:
        return pollutant_grids

    for equation in equations.split(','):
        output_name, expression = equation.split('=', 1)
        output_name = output_name.strip()
        result = pd.eval(
            expression.strip(),
            local_dict=pollutant_grids,
            engine='python',
            parser='pandas',
        )
        result = np.asarray(result, dtype=float)
        if result.ndim == 0:
            reference_shape = next(iter(pollutant_grids.values())).shape
            result = np.full(reference_shape, float(result))
        pollutant_grids[output_name] = result
        print(f'Equation {equation.strip()} was applied')
    return pollutant_grids


def output_def_emis(inventory):
    """Return def_emis without pollutants configured only for intermediate use."""
    def_emis = inventory.get('def_emis')
    if not def_emis:
        raise ValueError('Inventory requires def_emis')

    excluded = inventory.get('not_to_output', [])
    if isinstance(excluded, str) or not isinstance(excluded, (list, tuple, set)):
        raise ValueError('not_to_output must be a list, tuple, or set of pollutant names')
    excluded = set(excluded)
    if any(not isinstance(name, str) or not name.strip() for name in excluded):
        raise ValueError('not_to_output must contain non-empty pollutant names')

    calculated_pollutants = set()
    for equation in inventory.get('new_pollutants', '').split(','):
        if equation.strip() and '=' in equation:
            calculated_pollutants.add(equation.split('=', 1)[0].strip())
    available = set(def_emis.values()) | calculated_pollutants
    unknown = sorted(excluded - available)
    if unknown:
        raise ValueError(
            f'not_to_output contains unknown pollutants: {unknown}; '
            f'available pollutants: {sorted(available)}'
        )

    return {
        source_name: pollutant_name
        for source_name, pollutant_name in def_emis.items()
        if pollutant_name not in excluded
    }


def _cams_input_pollutants(inventory):
    """Return CAMS source-file names mapped to emPY pollutant names."""
    def_emis = inventory.get('def_emis')
    if not def_emis:
        raise ValueError('CAMS_netCDF4 inventory requires def_emis')

    calculated_pollutants = set()
    for equation in inventory.get('new_pollutants', '').split(','):
        if equation.strip():
            if '=' not in equation:
                raise ValueError(f'Invalid pollutant equation: {equation}')
            calculated_pollutants.add(equation.split('=', 1)[0].strip())

    input_pollutants = {
        source_name: pollutant_name
        for source_name, pollutant_name in def_emis.items()
        if source_name not in calculated_pollutants
    }
    if not input_pollutants:
        raise ValueError('CAMS_netCDF4 inventory requires input pollutants in def_emis')
    return input_pollutants, calculated_pollutants


def validate_cams_netcdf_inventory(inventory):
    """Validate CAMS files and metadata without reading emission arrays."""
    input_file_function = inventory.get('input_file_function')
    if not callable(input_file_function):
        raise ValueError('CAMS_netCDF4 inventory requires a callable input_file_function')

    input_pollutants, calculated_pollutants = _cams_input_pollutants(inventory)
    output_def_emis(inventory)

    sector_categories = inventory.get('emission_inventory')
    if not sector_categories:
        raise ValueError('CAMS_netCDF4 inventory requires emission_inventory')

    lon_name = inventory.get('x', 'lon')
    lat_name = inventory.get('y', 'lat')
    reference_lon = None
    reference_lat = None

    for file_pollutant, pollutant_name in input_pollutants.items():
        input_file = Path(input_file_function(file_pollutant))
        if not input_file.is_file():
            raise FileNotFoundError(f'Missing CAMS input file: {input_file}')

        with Dataset(input_file) as dataset:
            if lon_name not in dataset.variables or lat_name not in dataset.variables:
                raise ValueError(
                    f"Missing CAMS coordinates {lon_name!r}/{lat_name!r} in {input_file}"
                )

            lon = np.asarray(dataset.variables[lon_name][:], dtype=float)
            lat = np.asarray(dataset.variables[lat_name][:], dtype=float)
            _coordinate_edges(lon, 'longitude')
            _coordinate_edges(lat, 'latitude')
            if reference_lon is None:
                reference_lon = lon
                reference_lat = lat
            else:
                if lon.shape != reference_lon.shape or not np.allclose(lon, reference_lon):
                    raise ValueError(f'Longitude coordinate differs in {input_file}')
                if lat.shape != reference_lat.shape or not np.allclose(lat, reference_lat):
                    raise ValueError(f'Latitude coordinate differs in {input_file}')

            for sector in sector_categories:
                matches = [
                    variable_name for variable_name in dataset.variables
                    if variable_name.startswith(f'{sector}_')
                ]
                if len(matches) != 1:
                    raise ValueError(
                        f"Expected one CAMS variable for sector {sector!r} in {input_file}; "
                        f"found {matches}"
                    )
                variable = dataset.variables[matches[0]]
                supported_dimensions = (
                    variable.dimensions == (lat_name, lon_name)
                    or (
                        variable.dimensions == ('time', lat_name, lon_name)
                        and variable.shape[0] == 1
                    )
                )
                if not supported_dimensions:
                    raise ValueError(
                        f"Variable {variable.name} has unsupported dimensions "
                        f"{variable.dimensions} and shape {variable.shape}"
                    )
                _tonnes_per_year_factor(
                    getattr(variable, 'units', inventory.get('units', ''))
                )

    available_pollutants = set(input_pollutants.values()) | calculated_pollutants
    missing_outputs = set(inventory['def_emis'].values()) - available_pollutants
    if missing_outputs:
        raise ValueError(
            f'CAMS output pollutants are not read or calculated: {sorted(missing_outputs)}'
        )

    if inventory.get('type') == 'CAMS_netCDF4_A+P':
        _cams_vertical_multiplication_matrix(inventory)

    return reference_lon, reference_lat


def _height_band_bounds(column_name):
    """Parse a height-band label such as 0 - 20 into numeric bounds."""
    match = re.fullmatch(
        r'\s*([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)\s*',
        str(column_name),
    )
    if match is None:
        raise ValueError(
            f"Invalid emission-height column {column_name!r}; expected e.g. '0 - 20'"
        )
    lower, upper = (float(value) for value in match.groups())
    if upper <= lower:
        raise ValueError(
            f'Emission-height interval {column_name!r} must have positive width'
        )
    return lower, upper


def _height_label(height):
    """Format a model-layer top height as a stable CSV column label."""
    height = float(height)
    return str(int(height)) if height.is_integer() else f'{height:g}'


def _cams_vertical_multiplication_matrix(inventory):
    """Allocate CAMS effective-height bands to configured model layers.

    Emissions are assumed to be uniformly distributed within each CAMS height
    band. Therefore, a model layer receives the CAMS band fraction multiplied
    by the fraction of that height band overlapping the model layer.
    """
    distribution_file = inventory.get('em_height_distr_table')
    if not distribution_file:
        raise ValueError(
            'CAMS_netCDF4_A+P inventory requires em_height_distr_table'
        )
    distribution_path = Path(distribution_file)
    if not distribution_path.is_file():
        raise FileNotFoundError(
            f'Missing CAMS emission-height distribution table: {distribution_path}'
        )

    cells_top_heights = np.asarray(inventory.get('cells_top_heights', []), dtype=float)
    if cells_top_heights.ndim != 1 or cells_top_heights.size == 0:
        raise ValueError(
            'CAMS_netCDF4_A+P inventory requires a non-empty cells_top_heights list'
        )
    if not np.all(np.isfinite(cells_top_heights)):
        raise ValueError('cells_top_heights must contain only finite values')
    if cells_top_heights[0] <= 0 or np.any(np.diff(cells_top_heights) <= 0):
        raise ValueError('cells_top_heights must be positive and strictly increasing')

    distribution = pd.read_csv(distribution_path)
    distribution.columns = [str(column).strip() for column in distribution.columns]
    if 'cat_internal' not in distribution.columns:
        raise ValueError(
            f'CAMS height table {distribution_path} requires a cat_internal column'
        )
    if distribution['cat_internal'].duplicated().any():
        duplicates = distribution.loc[
            distribution['cat_internal'].duplicated(keep=False), 'cat_internal'
        ].tolist()
        raise ValueError(
            f'CAMS height table contains duplicate cat_internal values: {duplicates}'
        )

    metadata_columns = {'cat_internal', 'name'}
    height_columns = [
        column for column in distribution.columns if column not in metadata_columns
    ]
    if not height_columns:
        raise ValueError(f'CAMS height table {distribution_path} has no height bands')

    height_bands = [(_height_band_bounds(column), column) for column in height_columns]
    height_bands.sort(key=lambda item: item[0][0])
    if not np.isclose(height_bands[0][0][0], 0.0):
        raise ValueError('The first CAMS emission-height band must start at 0 m')
    for previous, current in zip(height_bands[:-1], height_bands[1:]):
        if not np.isclose(previous[0][1], current[0][0]):
            raise ValueError(
                'CAMS emission-height bands must be contiguous; '
                f'{previous[1]!r} is followed by {current[1]!r}'
            )
    if cells_top_heights[-1] < height_bands[-1][0][1]:
        raise ValueError(
            f'Top model height {cells_top_heights[-1]:g} m does not cover the '
            f'highest CAMS emission band ending at {height_bands[-1][0][1]:g} m'
        )

    try:
        distribution['cat_internal'] = pd.to_numeric(
            distribution['cat_internal'], errors='raise'
        ).astype(int)
        for _, column in height_bands:
            distribution[column] = pd.to_numeric(distribution[column], errors='raise')
    except (TypeError, ValueError) as error:
        raise ValueError(
            f'CAMS height table {distribution_path} contains non-numeric values'
        ) from error
    distribution = distribution.set_index('cat_internal', verify_integrity=True)

    categories = list(dict.fromkeys(
        int(category) for category in inventory['emission_inventory'].values()
    ))
    missing_categories = sorted(set(categories) - set(distribution.index))
    if missing_categories:
        raise ValueError(
            f'CAMS height table is missing categories: {missing_categories}'
        )

    profile_values = distribution.loc[
        categories, [column for _, column in height_bands]
    ].to_numpy(dtype=float)
    if not np.all(np.isfinite(profile_values)):
        raise ValueError('CAMS emission-height fractions must be finite')
    if np.any(profile_values < 0):
        raise ValueError('CAMS emission-height fractions must be non-negative')
    profile_sums = profile_values.sum(axis=1)
    if not np.allclose(profile_sums, 1.0, rtol=0.0, atol=1e-6):
        invalid = {
            category: profile_sum
            for category, profile_sum in zip(categories, profile_sums)
            if not np.isclose(profile_sum, 1.0, rtol=0.0, atol=1e-6)
        }
        raise ValueError(
            f'CAMS emission-height fractions must sum to 1 by category: {invalid}'
        )

    layer_bottoms = np.concatenate(([0.0], cells_top_heights[:-1]))
    matrix_values = np.zeros((len(categories), len(cells_top_heights)), dtype=float)
    for band_index, ((band_bottom, band_top), _) in enumerate(height_bands):
        band_width = band_top - band_bottom
        overlaps = np.maximum(
            0.0,
            np.minimum(cells_top_heights, band_top)
            - np.maximum(layer_bottoms, band_bottom),
        )
        matrix_values += profile_values[:, band_index, np.newaxis] * (
            overlaps[np.newaxis, :] / band_width
        )

    matrix_sums = matrix_values.sum(axis=1)
    if not np.allclose(matrix_sums, 1.0, rtol=0.0, atol=1e-10):
        raise RuntimeError(
            'CAMS vertical multiplication matrix does not conserve category totals'
        )

    return pd.DataFrame(
        matrix_values,
        index=pd.Index(categories, name='cat_internal'),
        columns=[_height_label(height) for height in cells_top_heights],
    )


def cams_netcdf_to_grid(inventory, output_dir, name, projection, grid_params,
                        mask_out=False, check_regrid=False):
    """Conservatively regrid yearly CAMS-REG anthropogenic emissions.

    CAMS values are totals per lon/lat source cell. Each value is distributed
    to the model grid according to projected polygon-overlap area, matching the
    conservative concept used by area_to_grid. The overlap map is built once
    and reused for every pollutant and GNFR sector.
    """
    start_time = time.time()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    input_file_function = inventory['input_file_function']
    input_pollutants, _ = _cams_input_pollutants(inventory)
    output_pollutants = list(dict.fromkeys(output_def_emis(inventory).values()))
    sector_categories = inventory['emission_inventory']
    lon_name = inventory.get('x', 'lon')
    lat_name = inventory.get('y', 'lat')
    source_crs = pyproj.CRS.from_epsg(inventory.get('EPSG', 4326))
    reference_lon, reference_lat = validate_cams_netcdf_inventory(inventory)

    vertical_matrix = None
    if inventory.get('type') == 'CAMS_netCDF4_A+P':
        vertical_matrix = _cams_vertical_multiplication_matrix(inventory)
        matrix_file = output_path / 'multiple_matrix.csv'
        vertical_matrix.to_csv(matrix_file, float_format='%.12g')
        print(f'CAMS vertical multiplication matrix saved to {matrix_file}', flush=True)

    print('Building conservative CAMS-to-domain overlap weights', flush=True)
    lat_slice, lon_slice, source_indices, target_indices, weights = _cams_overlap_weights(
        reference_lon,
        reference_lat,
        source_crs,
        projection,
        grid_params,
    )
    intersecting_source_indices = np.unique(source_indices)
    target_size = grid_params['ni'] * grid_params['nj']
    output_shape = (grid_params['ni'], grid_params['nj'])
    category_grids = {int(category): {} for category in set(sector_categories.values())}
    source_totals = {int(category): {} for category in set(sector_categories.values())}

    for file_pollutant, pollutant_name in input_pollutants.items():
        input_file = Path(input_file_function(file_pollutant))
        print(f'Reading CAMS pollutant {pollutant_name} from {input_file}', flush=True)
        with Dataset(input_file) as dataset:
            lon = np.asarray(dataset.variables[lon_name][:], dtype=float)
            lat = np.asarray(dataset.variables[lat_name][:], dtype=float)
            if lon.shape != reference_lon.shape or not np.allclose(lon, reference_lon):
                raise ValueError(f'Longitude coordinate differs in {input_file}')
            if lat.shape != reference_lat.shape or not np.allclose(lat, reference_lat):
                raise ValueError(f'Latitude coordinate differs in {input_file}')

            for sector, category in sector_categories.items():
                matches = [
                    variable_name for variable_name in dataset.variables
                    if variable_name.startswith(f'{sector}_')
                ]
                if len(matches) != 1:
                    raise ValueError(
                        f"Expected one CAMS variable for sector {sector!r} in {input_file}; "
                        f"found {matches}"
                    )

                variable = dataset.variables[matches[0]]
                factor = _tonnes_per_year_factor(
                    getattr(variable, 'units', inventory.get('units', ''))
                )
                source_values = _cams_variable_data(
                    variable,
                    lat_name,
                    lon_name,
                    lat_slice,
                    lon_slice,
                ).reshape(-1)
                if source_values.size <= int(source_indices.max()):
                    raise ValueError(f'Unexpected CAMS data shape for variable {variable.name}')

                gridded_values = np.bincount(
                    target_indices,
                    weights=source_values[source_indices] * weights * factor,
                    minlength=target_size,
                ).reshape(output_shape)
                category = int(category)
                if pollutant_name in category_grids[category]:
                    category_grids[category][pollutant_name] += gridded_values
                else:
                    category_grids[category][pollutant_name] = gridded_values

                source_total = source_values[intersecting_source_indices].sum() * factor
                source_totals[category][pollutant_name] = (
                    source_totals[category].get(pollutant_name, 0.0) + source_total
                )

    mask = None
    if mask_out is not False:
        mask = np.load(mask_out)
        if mask.shape != output_shape:
            raise ValueError(
                f'CAMS mask has shape {mask.shape}; expected {output_shape}'
            )

    saved_outputs = []
    for category, pollutant_grids in category_grids.items():
        pollutant_grids = _apply_new_pollutants(
            pollutant_grids,
            inventory.get('new_pollutants'),
        )
        for pollutant_name in output_pollutants:
            if pollutant_name not in pollutant_grids:
                raise ValueError(
                    f"Output pollutant {pollutant_name!r} was not read or calculated"
                )
            output_grid = pollutant_grids[pollutant_name]
            if mask is not None:
                output_grid = output_grid * mask
            if vertical_matrix is not None:
                layer_factors = vertical_matrix.loc[category].to_numpy(dtype=float)
                output_grid = layer_factors[:, np.newaxis, np.newaxis] * output_grid
            if np.any(output_grid != 0):
                output_file = output_path / f'{category}-{pollutant_name}-{name}'
                np.save(output_file, output_grid)
                saved_outputs.append(str(output_file) + '.npy')

    if check_regrid:
        print(f'################# CHECKING regriding of {name} inventory')
        print('Input totals below include complete CAMS cells intersecting the domain;')
        print('grid totals exclude the fractions of boundary cells outside the domain.')
        for category in sorted(category_grids):
            for pollutant_name in input_pollutants.values():
                input_total = source_totals[category].get(pollutant_name, 0.0)
                output_total = category_grids[category][pollutant_name].sum()
                difference = output_total - input_total
                percent = difference / input_total * 100.0 if input_total else 0.0
                print(
                    f'cat {category}, pollutant {pollutant_name}, '
                    f'difference {difference:.6f} t/year ({percent:.3f}%)'
                )

    print(
        f'Data for {name} are regrided in {time.time() - start_time:.3f} seconds; '
        f'{len(saved_outputs)} arrays were created'
    )
    return saved_outputs



def area_to_grid(emis_file, shape_file, output_dir, name, def_emis, projection, grid_params,source_type,mask_out):

    if not os.path.exists(output_dir):
       os.makedirs(output_dir)
    
    XORIG=grid_params['XORIG']
    YORIG=grid_params['YORIG']
    XCELL=grid_params['XCELL']
    nj=grid_params['nj']
    ni=grid_params['ni']
    
    
    start_time = time.time()
    
    
    shape_file=shape_file.to_crs(projection)
    polyg=shapely.geometry.box(XORIG,YORIG,XORIG+nj*XCELL,YORIG+ni*XCELL,ccw=True)
    shape_file=shape_file[shape_file['geometry'].intersects(polyg) == True]
           
    
    emis_file=emis_file[emis_file['IJ'].isin(list(shape_file['IJ'].unique()))]
    
      
    dic_out={}   
    for sn in emis_file['cat_internal'].unique():
        for de in def_emis.values():
            de='{0}_{1}'.format(de,sn)
            dic_out[de]=np.zeros([ni,nj])
     
    # IJ -> geometry lookup (first polygon per IJ, as sec.index[0] before); a dict instead
    # of filtering shape_file for every row (O(N^2), hours for the 1.6 M-row pol_v1)
    geom_by_ij={}
    for ij_key, geom in zip(shape_file['IJ'], shape_file['geometry']):
        geom_by_ij.setdefault(int(ij_key), geom)

    for sn in emis_file['cat_internal'].unique():

        print('Processing cat: {}'.format(sn))

        emis_que=emis_file[(emis_file['cat_internal']==sn)]


        for index, em in emis_que.iterrows():


            ij=int(em['IJ'])

            pol2=geom_by_ij[ij]
            
            a=pol2.bounds
            
            if not pol2.is_valid:
               pol2=pol2.buffer(0)
               print('Be carefull, polygon {} was bad definned, buffer(0) was used to repair it'.format(index))
            
            jmin=int((a[0]-XORIG)/(XCELL))
            jmax=int((a[2]-XORIG)/(XCELL))
            
            imin=int((a[1]-YORIG)/(XCELL))
            imax=int((a[3]-YORIG)/(XCELL))
             
            if jmin < 0: jmin=0
            if imin < 0: imin=0
            if jmax > nj-1: jmax=nj-1 
            if imax > ni-1: imax=ni-1   
            
                      
            for i in range(imin,imax+1):
                for j in range(jmin,jmax+1):
                    x=j*XCELL+XORIG
                    y=i*XCELL+YORIG
                    
                    pol=shapely.geometry.box(x,y,x+XCELL,y+XCELL,ccw=True)
                    
                    if source_type == 'A': coef=pol2.intersection(pol).area/pol2.area
                    else: coef=pol2.intersection(pol).length/pol2.length  
                    
                    for de in def_emis.values():
                        dic_out['{0}_{1}'.format(de,sn)][i,j]+=coef*em[de]
      
        print("cat {0} is regrided in {1:.3f} seconds ---".format(sn,time.time() - start_time))  
        
    if mask_out != False:
       mask=np.load(mask_out)
       
       for sn in emis_file['cat_internal'].unique():
           for de in def_emis.values():    
               dic_out['{0}_{1}'.format(de,sn)]=dic_out['{0}_{1}'.format(de,sn)]*mask
    
       print("Data are masked by {}".format(mask_out))   
        
    for sn in emis_file['cat_internal'].unique():    
        for de in def_emis.values():
            if np.mean(dic_out[f'{de}_{sn}'])!=0:
               np.save(f'{output_dir}/{sn}-{de}-{name}', dic_out[f'{de}_{sn}'])  
            
        
        
    print("Data for {0} are regrided in {1:.3f} seconds".format(name,time.time() - start_time))
    

    
    
    
def regridding_control(emis_file, shape_file, output_dir, name, def_emis, projection, grid_params):
    
    XORIG=grid_params['XORIG']
    YORIG=grid_params['YORIG']
    XCELL=grid_params['XCELL']
    nj=grid_params['nj']
    ni=grid_params['ni']
        
    dic_con={}
    
    shape_file=shape_file.to_crs(projection)
    polyg=shapely.geometry.box(XORIG,YORIG,XORIG + nj*XCELL,YORIG+ ni*XCELL,ccw=True)
    shape_file=shape_file[shape_file['geometry'].intersects(polyg) == True]

    
    emis_file=emis_file[emis_file['IJ'].isin(list(shape_file['IJ'].unique()))]
 
    
    for sn in emis_file['cat_internal'].unique():
        for de in def_emis.values():
            dic_con['{0}_{1}'.format(de,sn)]=0
    
    for sn in emis_file['cat_internal'].unique():
        for de in def_emis.values():
                   
            sk2=emis_file[(emis_file['cat_internal']==sn)]       
            dic_con['{0}_{1}'.format(de,sn)]+=np.sum(sk2[de])
    
    print('################# CHECKING regriding of {0} inventory'.format(name))
             
    for sn in emis_file['cat_internal'].unique():
        for de in def_emis.values():   
            
            if f'{de}_{sn}' in dic_con.keys():
            
                b=np.sum(dic_con[f'{de}_{sn}'])     
                
                if b !=0:
                
                    a=np.sum(np.load(f'{output_dir}/{sn}-{de}-{name}.npy')) 
                    per=np.round((a-b)/b*100,1) 
                
                else:     
                    a=0
                    per=0
                               
                print('cat {0}, pollutant {1}, diference {2:.2f} in percent {3}'.format(sn,de, a-b, per))
                print('value in grid {0:.3f}'.format(a))
                print('value in source file {0:.3f}'.format(b))
            
            
                   
        
            
        
               
        
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
