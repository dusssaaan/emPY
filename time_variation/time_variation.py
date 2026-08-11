#!/usr/bin/env python3
"""
TIME VARIATION SCRIPT

example of usage
python -m time_variation.time_variation configurations_oper.emPY_config_file 06-08-2026 00 0

Function:    
reading numpy arrays after speciation, preparing time matrices from time maping and time series files,
applying the time matrices to the numpy arrays,
saving the emissions to netcdf files

now you need read old netcdf file in which the fields will be saving 

Libraries and moduls needed:
libraries: pandas, numpy, netCDF4, time, pytz, datetime, os, netCDF4

Revision History:
    
28.01.2019 D. Stefanik: creating first version of script

"""

# import libraries
import pandas as pd
import time
import os
import datetime
from .src_time_variation import time_matrix as tm
from .src_time_variation import gridded_emision_time as gt
from .src_time_variation import point_emision_time as pt
import sys
import importlib.util
import importlib
import pytz
import numpy as np


# load emPY_config_file and its arguments
config_file = sys.argv[1]
config = importlib.import_module(config_file)
extra_args = sys.argv[2:]
emPY_config_file = config.emPY_config(*extra_args)

###################### read configuration file 
# grid parameters
grid_params = emPY_config_file['grid_params']
ni          = grid_params['ni']
nj          = grid_params['nj']
projection  = emPY_config_file['projection']

# general parameters

em_cat_file = pd.read_csv(emPY_config_file["em_cat_file"]) #emission category file
var_names   = emPY_config_file["var_names"] # metadata for pollutants in cmaq input netcdf file
spec_file   = emPY_config_file["spec_file"]


# time_variate section parameters

datum               = emPY_config_file["datum"]
input_dir           = emPY_config_file["time_variate_input_dir"]
output_dir          = emPY_config_file["time_variate_output_dir"]
out_grid_file_name  = emPY_config_file["out_grid_file_name"]
out_stack_file_name = emPY_config_file["out_stack_file_name"]

T_ZONE     = emPY_config_file["T_ZONE"]
tv_mapping = pd.read_csv(emPY_config_file["tv_mapping"])
tv_values  = pd.read_csv(emPY_config_file["tv_values"]) 
tv_series  = pd.read_csv(emPY_config_file["tv_series"])
dic_array  = emPY_config_file["dic_array"]
datum_map  = emPY_config_file["datum_map"]
dim        = emPY_config_file["dim"]

#########################################################################################################
# proper sript, nothing to set up
#########################################################################################################
start_time = time.time()

#species_write to netcdf file
cmaq_sp=list(pd.read_csv( spec_file, comment='#')['spec_name'].unique())

for _ in cmaq_sp: 
      if _ not in var_names: 
          sys.exit(f'!!!! Error: {_} not in var names and will not be in output')
          
var_names_sel= { key: var_names[key] for key in cmaq_sp }


time_zone=pytz.timezone(T_ZONE)

if not os.path.exists(output_dir):
   os.makedirs(output_dir)


dic_array_nc={}
for cat in dic_array:
    dic_array_nc[cat]= np.load(dic_array[cat])


dic_time_map=dict(zip(em_cat_file['cat_internal'], em_cat_file['time_profile']))
dic_time_matrix=tm.time_matrix(time_zone, tv_values, tv_mapping, tv_series, em_cat_file, datum_map, dim)

print("####################### Processing area sources ############################################")

dic_species=gt.area_time_arrays(time_zone, input_dir,var_names,dic_time_matrix, dic_time_map,dim,ni,nj,dic_array_nc)
gt.gridded_to_netCDF(output_dir,out_grid_file_name,var_names_sel,dic_species,datum_map,projection,grid_params,dim )

if os.path.isdir(input_dir+'/point_sources'):
   print("####################### Processing point sources ############################################")
   points = pd.read_csv( input_dir+'/point_sources/speciate_points' )
   dic_species=pt.point_time_arrays(dic_time_map,em_cat_file,points,dim,dic_time_matrix,var_names)
   pt.point_to_netCDF(output_dir,out_stack_file_name,var_names_sel,dic_species,datum_map,projection,grid_params,dim )
else:
   print('no point sources detected') 


print('Program run succesfully:-) in {0:.1f} sec'.format(time.time() - start_time))  
