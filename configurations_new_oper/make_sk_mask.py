#!/usr/bin/env python3
"""
Build the area-weighted "outside Slovakia" mask for the 2 km LCC domain.

The Slovak boundary is the union of the ZSJ (basic settlement unit) polygons
used by the Slovak national residential-heating inventory
(input_emPY/geom/Slovakia_ZSJ_2015_asi_oprava.shp), so it is consistent with
the national inventories.  Interior rings (slivers between ZSJ polygons) are
removed; Slovakia has no enclaves.

Outputs (in this directory):
  mask_outside_SK.npy  fraction of each grid cell OUTSIDE Slovakia (367, 495)
  mask_inside_SK.npy   1 - mask_outside_SK
  SK_boundary_lcc.gpkg the dissolved boundary in the model projection

usage: python make_sk_mask.py
"""
from pathlib import Path
import numpy as np
import geopandas as gpd
import shapely
from shapely.geometry import Polygon, MultiPolygon

HERE = Path(__file__).resolve().parent
ZSJ = ('/data/users/oko001/cmaq_oper_data/static_and_default_files/'
       'input_emPY/geom/Slovakia_ZSJ_2015_asi_oprava.shp')
PROJ = {'proj': 'lcc', 'lat_1': 48.80182647705078, 'lat_2': 48.80182647705078,
        'lat_0': 48.80182647705078, 'lon_0': 18.11156463623047, 'x_0': 0,
        'y_0': 0, 'a': 6370000.0, 'b': 6370000.0, 'units': 'm', 'no_defs': True}
XORIG, YORIG, XCELL, NI, NJ = -495000.0, -367000.0, 2000.0, 367, 495


def drop_holes(geom):
    if isinstance(geom, Polygon):
        return Polygon(geom.exterior)
    return MultiPolygon([Polygon(p.exterior) for p in geom.geoms])


def main():
    zsj = gpd.read_file(ZSJ).to_crs(PROJ)
    sk = shapely.make_valid(zsj.geometry.union_all())
    sk = drop_holes(sk)
    # keep only polygons larger than 1 km2 (removes possible tiny artefacts)
    if isinstance(sk, MultiPolygon):
        sk = MultiPolygon([p for p in sk.geoms if p.area > 1e6])
    print(f'SK area {sk.area/1e6:.1f} km2, parts: '
          f'{len(sk.geoms) if isinstance(sk, MultiPolygon) else 1}')
    gpd.GeoDataFrame({'name': ['Slovakia (ZSJ union)']}, geometry=[sk],
                     crs=PROJ).to_file(HERE / 'SK_boundary_lcc.gpkg', driver='GPKG')

    x0 = XORIG + np.arange(NJ) * XCELL
    y0 = YORIG + np.arange(NI) * XCELL
    X0, Y0 = np.meshgrid(x0, y0)            # row i = y (south->north), col j = x
    boxes = shapely.box(X0, Y0, X0 + XCELL, Y0 + XCELL)
    shapely.prepare(sk)
    inside = np.zeros((NI, NJ))
    inter = shapely.intersects(sk, boxes)
    full = shapely.contains_properly(sk, boxes)
    inside[full] = 1.0
    part = inter & ~full
    inside[part] = shapely.area(shapely.intersection(boxes[part], sk)) / XCELL**2
    inside = np.clip(inside, 0.0, 1.0)
    outside = 1.0 - inside
    np.save(HERE / 'mask_inside_SK.npy', inside)
    np.save(HERE / 'mask_outside_SK.npy', outside)
    print(f'cells fully inside {full.sum()}, border cells {part.sum()}, '
          f'SK area from mask {inside.sum()*XCELL**2/1e6:.1f} km2')


if __name__ == '__main__':
    main()
