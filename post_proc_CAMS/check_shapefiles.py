#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Sep  3 08:27:18 2026

@author: p6001
"""

import geopandas as gpd
import matplotlib.pyplot as plt

# Read a layer from the GeoPackage
gdf = gpd.read_file("/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-v8_1_PM_speciation_fine_2020.gpkg")

for cat in gdf["GNFR_Category"].unique():
    subset = gdf[gdf["GNFR_Category"] == cat]
    subset['all'] = subset['EC_fine'] + subset['OC_fine'] + subset['SO4_fine'] + subset['Na_fine'] + subset['OthMin_fine']
    subset['all'] = subset['all'].round(2)
    
    subset.plot(
    column="all",
    cmap="viridis",
    legend=True,
    edgecolor="black",
    linewidth=0.3,
    figsize=(10, 8)
    )
    plt.title(f"sum of all in {cat}, {subset['all'].min()}, {subset['all'].max()}")
    plt.axis("off")
    plt.show()

#%%
import pandas as pd


nmvoc = pd.read_csv("/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1/cams_profiles/NMVOC/CAMS-REG-v8_1_NMVOC_speciation_substances.csv", sep = ';' )

nmvoc_2022=nmvoc[nmvoc['Year']==2022]


dic_nmvoc = {}
for cat in nmvoc["GNFR_Category"].unique():
    dic_nmvoc[cat] = nmvoc_2022[nmvoc_2022["GNFR_Category"] == cat]
    

#%%    
spec_files = pd.read_csv("/data/oko/dusan/emPY_v2/configurations_CAMS/spec_file.csv")

for pol in ['AACD', 'ACET', 'ACROLEIN', 'ALD2', 'ALDX', 'BENZ', 'BUTADIENE13',
       'ETH', 'ETHA', 'ETHY', 'ETOH', 'FACD', 'FORM', 'IOLE', 'KET', 'MEOH',
       'OLE', 'PACD', 'PAR', 'PRPA', 'TERP', 'TOL', 'XYLMN']:
    
    if pol not in spec_files['spec_name'].unique():
        
       print(pol) 

#%%
for pol in [ 'CH4', 
        'FORM',     'PAR',    'FACD',    'ETHA',     'ETH',     'OLE',
   'XYLMN',     'TOL',    'ETOH',    'IOLE',    'ALD2',    'MEOH',    'ALDX',
    'TERP',    'ACET',       'PNCOM',    'PH2O' ]:
    
    if pol not in ['AACD', 'ACET', 'ACROLEIN', 'ALD2', 'ALDX', 'BENZ', 'BUTADIENE13',
           'ETH', 'ETHA', 'ETHY', 'ETOH', 'FACD', 'FORM', 'IOLE', 'KET', 'MEOH',
           'OLE', 'PACD', 'PAR', 'PRPA', 'TERP', 'TOL', 'XYLMN']:
        print(pol) 