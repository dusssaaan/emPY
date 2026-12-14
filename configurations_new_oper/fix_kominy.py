"""Create a corrected copy of the Slovak stack inventory kominy_cmaq_2022_v1.

The original file (owned by oko001) is not modified. Output:
  data/input_emPY/kominy_cmaq_2022_v2_fixed.csv        corrected inventory
  data/input_emPY/kominy_cmaq_2022_v2_fixed_changes.csv one row per changed value

Rules
1. Coordinates: rows with lat == lon (lon copied from lat) get the median lon of
   the other stacks of the same facility (ICO); latitude is kept.
2. Stack parameters are fixed only for real stacks (height > 0). Rows with
   height 0 are fugitive / ground-level sources (conveyors, storage, ...): they
   keep height 0 and zero exit velocity, i.e. no plume rise, as before.
3. For stacks with height > 0 a parameter is invalid if
     diameter    <= 0 m  or > 8 m
     temperature <= 0 degC (file is in degC; 0 = missing)
     velocity    <= 0 m/s or > 50 m/s
   Invalid values are replaced by the median of the valid values of
     a) the other stacks of the same facility (ICO) in the same height class,
     b) else the same facility,
     c) else all stacks in the same height class,
   height classes: (0,20], (20,50], (50,100], >100 m.
   The diameter column 'stack diameter' is the one used by emPY; PlochaUstia is
   recomputed from it for consistency.
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

SRC = Path('/data/users/oko001/cmaq_oper_data/static_and_default_files/input_emPY/kominy_cmaq_2022_v1')
OUT_DIR = Path('/data/oko/dusan/emPY_v2/data/input_emPY')
OUT = OUT_DIR / 'kominy_cmaq_2022_v2_fixed.csv'
LOG = OUT_DIR / 'kominy_cmaq_2022_v2_fixed_changes.csv'

H, D, T, V = 'Vyska', 'stack diameter', 'TeplotaSpalin', 'RychlostSpalin'
VALID = {
    D: lambda x: (x > 0) & (x <= 8),
    T: lambda x: x > 0,
    V: lambda x: (x > 0) & (x <= 50),
}


def main():
    df = pd.read_csv(SRC)
    orig = df.copy()
    changes = []

    def log(i, col, old, new, rule):
        changes.append(dict(N=df.at[i, 'N'], ICO=df.at[i, 'ICO'], facility=df.at[i, 'nazov_p'].strip(),
                            source=str(df.at[i, 'NazovMV']).strip(), column=col, old=old, new=new, rule=rule))

    # 1. coordinates
    bad_xy = np.isclose(df['lat_dom'], df['lon_dom'])
    for i in df.index[bad_xy]:
        same = df[(df['ICO'] == df.at[i, 'ICO']) & ~bad_xy]
        if same.empty:
            print(f'WARNING: N={df.at[i, "N"]} has lat==lon and no other stack of the facility; left unchanged')
            continue
        new_lon = float(same['lon_dom'].median())
        for col in ('lon_dom', 'ZemDlzka'):
            log(i, col, df.at[i, col], new_lon, 'lat==lon: facility median longitude')
            df.at[i, col] = new_lon

    # 2./3. stack parameters
    df['_hclass'] = pd.cut(df[H], [0, 20, 50, 100, np.inf], include_lowest=False)
    stack = df[H] > 0
    for col, ok in VALID.items():
        valid = stack & ok(df[col])
        for i in df.index[stack & ~valid]:
            fac = df['ICO'] == df.at[i, 'ICO']
            hc = df['_hclass'] == df.at[i, '_hclass']
            for mask, rule in ((fac & hc & valid, 'facility + height class median'),
                               (fac & valid, 'facility median'),
                               (hc & valid, 'height class median')):
                if mask.any():
                    new = float(df.loc[mask, col].median())
                    log(i, col, df.at[i, col], new, f'invalid ({col}={df.at[i, col]}): {rule}')
                    df.at[i, col] = new
                    break
    # keep exit area consistent with the corrected diameter
    changed_d = df[D] != orig[D]
    df.loc[changed_d, 'PlochaUstia'] = np.pi * df.loc[changed_d, D] ** 2 / 4
    df = df.drop(columns='_hclass')

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    ch = pd.DataFrame(changes)
    ch.to_csv(LOG, index=False)

    # summary
    e = ['nox', 'so2', 'co', 'PM10 (t)']
    print(f'written {OUT}  ({len(df)} stacks)')
    print(f'written {LOG}  ({len(ch)} changed values in {ch["N"].nunique()} stacks)')
    print(ch.groupby('column')['N'].nunique().rename('stacks changed').to_string())
    print('ground-level sources kept with height 0:', int((df[H] <= 0).sum()))
    left = stack & ~(VALID[D](df[D]) & VALID[T](df[T]) & VALID[V](df[V]))
    print('stacks (height>0) still with an invalid parameter:', int(left.sum()))
    assert np.allclose(df[e].sum(), orig[e].sum()), 'emissions must be unchanged'
    return 0


if __name__ == '__main__':
    sys.exit(main())
