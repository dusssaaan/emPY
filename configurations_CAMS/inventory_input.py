d={}

input_path = '/data/oko/dusan/CAMS_DATA/emis_CAMS-REG-ANT_v8.1'

# CAMS-REG anthropogenic area emissions

d['CAMS_v8.1_2022_A']={
'source_type':'A',
'type':'CAMS_netCDF4',
'input_file_function': (lambda pol: f"{input_path}/CAMS-REG-ANT_EUR_0.05x0.1_anthro_{pol}_v8.1_yearly/CAMS-REG-ANT_EUR_0.05x0.1_anthro_{pol}_v8.1_yearly_2022.nc"),
'x':'lon',
'y':'lat',
'EPSG':4326,
'new_pollutants':'NO2= 0.05*NOX, NO= 0.652*NOX-0.652*NO2, BZN=0.016*NMVOC, NMBVOC=NMVOC-BZN',
'input_pollutants':{'NOX': 'nox', 'CO': 'co', 'SO2': 'sox', 'PM10': 'pm10', 'PM2_5': 'pm2_5', 'NMVOC': 'nmvoc', 'CH4': 'ch4', 'NH3': 'nh3'},
'def_emis':{'NO2': 'NO2', 'NO': 'NO', 'BZN': 'BZN', 'CO': 'CO', 'SO2': 'SO2', 'PM10': 'PM10', 'PM2_5': 'PM2_5', 'NMBVOC': 'NMBVOC', 'CH4': 'CH4', 'NH3': 'NH3'},
'emission_inventory':{'A': 1010, 'C': 1020, 'B': 1040, 'D': 1050, 'E': 1060, 'F': 1070, 'G': 1080, 'H': 1080, 'I': 1080, 'J': 1090, 'K': 1100,'L': 1100},
'units':'Tg/year',
 }
