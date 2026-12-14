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
from pathlib import Path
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
# strip stray spaces in time_profile names (e.g. " A", "C ") so they match tv_map / tv_series keys
if not pd.api.types.is_numeric_dtype(em_cat_file["time_profile"]):
    em_cat_file["time_profile"] = em_cat_file["time_profile"].str.strip()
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

output_path = Path(output_dir).expanduser().resolve()
input_path = Path(input_dir).expanduser().resolve()
point_input = input_path / "point_sources" / "speciate_points"
if "list_inv_point_spec" in emPY_config_file:
    expected_point_sources = bool(emPY_config_file["list_inv_point_spec"])
else:
    expected_point_sources = any(
        emPY_config_file["dic_inv"][name]["source_type"] == "P"
        and emPY_config_file["dic_inv"][name].get("def_heights") != "zero"
        for name in emPY_config_file["list_inv"]
    )
has_point_sources = point_input.is_file()
final_grid_path = output_path / out_grid_file_name
final_stack_path = output_path / out_stack_file_name

missing_inputs = []
if not input_path.is_dir():
    missing_inputs.append(str(input_path))
if not any(input_path.glob("*.npy")):
    missing_inputs.append(str(input_path / "*.npy"))
if expected_point_sources and not has_point_sources:
    missing_inputs.append(str(point_input))
if missing_inputs:
    sys.exit("Missing time-variation inputs: " + ", ".join(missing_inputs))

invalid_outputs = [
    str(path) for path in (final_grid_path, final_stack_path)
    if path.exists() and not path.is_file()
]
if invalid_outputs:
    sys.exit("Output targets are not files: " + ", ".join(invalid_outputs))

output_path.mkdir(parents=True, exist_ok=True)
for generated_file in (final_grid_path, final_stack_path):
    if generated_file.is_file():
        generated_file.unlink()
output_dir = str(output_path)


dic_time_map=dict(zip(em_cat_file["cat_internal"], em_cat_file["time_profile"]))
dic_time_matrix=tm.time_matrix(time_zone, tv_values, tv_mapping, tv_series, em_cat_file, datum_map, dim)

print("####################### Processing area sources ############################################")

dic_species=gt.area_time_arrays(time_zone, input_dir,var_names,dic_time_matrix, dic_time_map,dim,ni,nj,dic_array)
gt.gridded_to_netCDF(output_dir,out_grid_file_name,var_names_sel,dic_species,datum_map,projection,grid_params,dim )

if has_point_sources:
   print("####################### Processing point sources ############################################")
   points = pd.read_csv(point_input)
   dic_species=pt.point_time_arrays(dic_time_map,em_cat_file,points,dim,dic_time_matrix,var_names)
   pt.point_to_netCDF(output_dir,out_stack_file_name,var_names_sel,dic_species,datum_map,projection,grid_params,dim )
else:
   print("no point sources detected")

required_outputs = [final_grid_path]
if has_point_sources:
    required_outputs.append(final_stack_path)
missing_outputs = [str(path) for path in required_outputs if not path.is_file()]
if missing_outputs:
    sys.exit("Run incomplete; expected outputs were not created: " + ", ".join(missing_outputs))

print("Program ran successfully in {0:.1f} sec".format(time.time() - start_time))
