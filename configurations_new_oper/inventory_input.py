"""
Inventory inputs for configurations_new_oper

OUTSIDE Slovakia: CAMS-REG-ANT v8.1 2022 (as configurations_CAMS), masked by the area fraction
                  of each cell outside Slovakia (mask_out).
INSIDE Slovakia:  Slovak national inventories of the operational run (as configurations_oper):
                  pol_v1, pol_point, kominy_2022, CDV_2019_new, SVK_resHeat_15_85.
TNO_SK_2015_A / TNO_SK_2015_P are NOT used (CAMS replaces TNO outside Slovakia).
"""
d={}

config_path = '/data/oko/dusan/emPY_v2/configurations_new_oper/'

cams_input_path = '/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1'

# PM2.5 components (PEC, POC, PSO4, PNA, PMOTHR) are not original CAMS files: they are
# created from CAMS PM2.5 by post_proc_CAMS/speciate_pm25_netcdf.py and read from its output.
pm_split_path = '/data/oko/dusan/emPY_v2/data/cmaq_CAMS/CAMS-REG-ANT_v8.1_PM_speciated_2022'
PM_SPLIT = ('pec', 'poc', 'pso4', 'pna', 'pmothr')

def cams_file(pol, cams_path, year=2022):
    base = pm_split_path if pol in PM_SPLIT else cams_path
    return f"{base}/CAMS-REG-ANT_EUR_0.05x0.1_anthro_{pol}_v8.1_yearly/CAMS-REG-ANT_EUR_0.05x0.1_anthro_{pol}_v8.1_yearly_{year}.nc"

# CAMS-REG anthropogenic area emissions
#
# NOx convention: CAMS-REG-ANT v8.1 NOx is mass expressed as NO
# (standard_name ..._nox_expressed_as_nitric_oxide, molecular_weight 30),
# unlike TNO / national inventories where NOx is mass expressed as NO2.
# Split 5 % of NOx molecules to NO2 and 95 % to NO:
#   NO2 [g NO2] = 0.05 * NOX[g as NO] * 46.006/30.006 = 0.0766613 * NOX
#   NO  [g NO]  = 0.95 * NOX[g as NO] = NOX - 0.652*NO2
# (the TNO formula NO2=0.05*NOX, NO=0.652*NOX-0.652*NO2 would lose 35 % of NOx here)

d['CAMS_v8.1_2022']={
'source_type':'A',
'type':'CAMS_netCDF4_A+P',
'input_file_function': (lambda pol, _p=cams_input_path: cams_file(pol, _p)),
'x':'lon',
'y':'lat',
'EPSG':4326,
'em_height_distr_table': config_path + "emission_height_distribution.csv",
'cells_top_heights': [21, 45, 72, 104, 139, 221, 318, 490, 695, 934, 1308],
'new_pollutants':'NO2= 0.0766613*NOX, NO= NOX-0.652*NO2, PMC=PM10-PM2_5',
'def_emis':{'nox': 'NOX', 'co': 'CO', 'sox': 'SO2', 'pm10': 'PM10', 'pm2_5': 'PM2_5', 'nmvoc': 'NMVOC', 'ch4': 'CH4', 'nh3': 'NH3','pmothr':'PMOTHR','pna':'PNA','pso4':'PSO4','poc':'POC','pec':'PEC'},
'emission_inventory':{'A': 501, 'B': 502,'C': 503, 'D': 504, 'E': 505, 'F': 506, 'G': 507, 'H': 508, 'I': 509, 'J': 510, 'K': 511,'L': 512},
'not_to_output':['NOX','PM2_5'],
'units':'Tg/year',
# multiply every regridded CAMS field by the fraction of the cell OUTSIDE Slovakia
# (mask file = emPY_config_file mask_area, built by make_sk_mask.py)
'mask_out': True,
 }


#############################################################################
# Slovak national inventories, copied unchanged from configurations_oper/inventory_input.py
# (NOx there is mass as NO2: NO2 = 0.05*NOX, NO = 0.652*(NOX-NO2))
input_path = '/data/users/oko001/cmaq_oper_data/static_and_default_files/input_emPY/'

# polnohosp. emisie
# plosne
d['pol_v1']={
'source_type':'A',
'type':'csv',
'input_file': input_path + 'polnohosp_plosne_uniform',
'sep':',',
'encoding':'utf-8',
'one_cat':2100,
'x':'x',
'y':'y',
'grid_dx':100,
'grid_dy':100,
'EPSG':3035,
'new_pollutants':'NO2= 0.05*NOX, NO= 0.652*NOX-0.652*NO2, BZN=0.016*NMVOC, NMBVOC=NMVOC-BZN,PMC=PM10-PM2_5',
'def_emis':{'NH3': 'NH3', 'NMVOC': 'NMVOC','NOX':'NOX','PM25': 'PM2_5','PM10': 'PM10','CH4': 'CH4','CO': 'CO' },
'units':'tonne/year',
 }
# ako body druzstva
d['pol_point']={
'source_type':'P',
'type':'shape',
'one_cat':2100,
'def_heights':'zero',
'shape_file': input_path + 'polnohosp_zbgis/zbgis_emisie.shp',
'def_emis':{'NH3': 'NH3', 'NMVOC': 'NMVOC','NOX':'NOX','PM25': 'PM2_5','PM10': 'PM10','CH4': 'CH4','CO': 'CO' },
'new_pollutants':'NO2= 0.05*NOX, NO= 0.652*NOX-0.652*NO2, BZN=0.016*NMVOC, NMBVOC=NMVOC-BZN,PMC=PM10-PM2_5',
'units':'tonne/year',
 }

# neuplne kominy, nahradit, chyba napr NMVOC 
d['kominy_2022']={
'source_type':'P',
'type':'csv',
# corrected copy of kominy_cmaq_2022_v1 (coordinates of N=12510, invalid stack diameter /
# temperature / velocity of 270 stacks), made by configurations_new_oper/fix_kominy.py;
# every changed value is listed in kominy_cmaq_2022_v2_fixed_changes.csv
'input_file':'/data/oko/dusan/emPY_v2/data/input_emPY/kominy_cmaq_2022_v2_fixed.csv',
'sep':',',
'encoding':'utf-8',
'cat_internal':'SNAP',
'x':'lon_dom',
'y':'lat_dom',
'def_heights':True,
'ID': 'N',
'EPSG':4326,
'new_pollutants':'NO2= 0.05*NOX, NO= 0.652*NOX-0.652*NO2,PMC=PM10-PM2_5',
'def_emis':{'nox': 'NOX','benzen':'BZN','co': 'CO', 'so2': 'SO2', 'nh3': 'NH3', 'PM10 (t)': 'PM10','PM2,5 (t)': 'PM2_5'},
'emission_inventory':{1: 2010},
'units':'tonne/year',
'height': 'Vyska',
'diameter': 'stack diameter',
'temperature': 'TeplotaSpalin',
'velocity': 'RychlostSpalin',
 }


# CDV

d['CDV_2019_new']={
'source_type':'L',
'shape_file': input_path + 'shape_doprv_zjed_2020/shape_doprv_zjed_2020.shp',
'one_cat':2070,
'def_emis':{'BaP': 'BAP','NO2':'NO2', 'NO':'NO', 'PM10':'PM10','PM2':'PM2_5','Benzen':'BZN','SO2':'SO2','NMVOC':'NMVOC', 'NH3':'NH3','CO':'CO'},
'new_pollutants':'CH4=0.06*NMVOC, NMBVOC=NMVOC-CH4, PMC = PM10 - PM2_5',
'units':'kg/year',
}

# kureniska

d['SVK_resHeat_15_85']={
'source_type':'A',
'type':'csv+shape',
'input_file': input_path + 'SK_2015_resHeat_N15-L85_all_fuels_NA_SO4_FPRM.csv',
'shape_file': input_path + 'geom/Slovakia_zastavane2.shp',
'sep':';',
'encoding':'utf-8',
'cat_internal':'SRC_TYPE',
'source_id':'ZSJ',
'shape_id':'ZSJ_ID',
'def_emis':{'SO2_g': 'SO2', 'NH3_g': 'NH3', 'CH4_g': 'CH4', 'CO_g': 'CO', 'NOX_g': 'NOX', 'NMVOC_g': 'NMVOC', 'C6H6_g': 'BZN', 'BAP_mg': 'BAP', 'PM10_g': 'PM10', 'PM2_5_g': 'PM2_5', 'BC_g': 'PEC', 'OC_g': 'POC', 'NA_g': 'PNA', 'SO4_g': 'PSO4'},
'new_pollutants':'NMBVOC=NMVOC-BZN, PMC = PM10 - PM2_5, PMOTHR = PM2_5-PEC-POC-PNA-PSO4,NO2= 0.05*NOX, NO= 0.652*NOX-0.652*NO2',
'emission_inventory':{202020101: 2021, 2020202: 2022, 202020301: 2023, 202020302: 2023, 202020303: 2023, 202020304: 2023, 202020401: 2024},
'units':'g/year',
 }

