d={}

input_path = '/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1'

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

d['CAMS_v8.1_2022_A']={
'source_type':'A',
'type':'CAMS_netCDF4',
'input_file_function': (lambda pol, _p=input_path: cams_file(pol, _p)),
'x':'lon',
'y':'lat',
'EPSG':4326,
'new_pollutants':'NO2= 0.0766613*NOX, NO= NOX-0.652*NO2, BZN=0.016*NMVOC, NMBVOC=NMVOC-BZN, PMC=PM10-PM2_5',
'def_emis':{'nox': 'NOX', 'co': 'CO', 'sox': 'SO2', 'pm10': 'PM10', 'pm2_5': 'PM2_5', 'nmvoc': 'NMVOC', 'ch4': 'CH4', 'nh3': 'NH3'},
'emission_inventory':{'A': 1010, 'C': 1020, 'B': 1040, 'D': 1050, 'E': 1060, 'F': 1070, 'G': 1080, 'H': 1080, 'I': 1080, 'J': 1090, 'K': 1100,'L': 1100},
'units':'Tg/year',
 }

d['CAMS_v8.1_2022']={
'source_type':'A',
'type':'CAMS_netCDF4_A+P',
'input_file_function': (lambda pol, _p=input_path: cams_file(pol, _p)),
'x':'lon',
'y':'lat',
'EPSG':4326,
'em_height_distr_table': "/data/oko/dusan/emPY_v2/configurations_CAMS/emission_height_distribution.csv",
'cells_top_heights': [21, 45, 72, 104, 139, 221, 318, 490, 695, 934, 1308],
'new_pollutants':'NO2= 0.0766613*NOX, NO= NOX-0.652*NO2, PMC=PM10-PM2_5',
'def_emis':{'nox': 'NOX', 'co': 'CO', 'sox': 'SO2', 'pm10': 'PM10', 'pm2_5': 'PM2_5', 'nmvoc': 'NMVOC', 'ch4': 'CH4', 'nh3': 'NH3','pmothr':'PMOTHR','pna':'PNA','pso4':'PSO4','poc':'POC','pec':'PEC'},
'emission_inventory':{'A': 501, 'B': 502,'C': 503, 'D': 504, 'E': 505, 'F': 506, 'G': 507, 'H': 508, 'I': 509, 'J': 510, 'K': 511,'L': 512},
'not_to_output':['NOX','PM2_5'],
'units':'Tg/year',
 }

