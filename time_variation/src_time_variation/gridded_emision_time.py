#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Wed Sep 25 12:55:40 2019

@author: p6001
"""
import time
import os
import numpy as np
import netCDF4
import datetime

coef=(10**6/(8760*3600))

# IOAPI vertical interfaces are taken from this BCON file: the first NLAYS+1 values
# (the 11 emission layers use the first 12 interfaces of the 33-layer grid).
VGLVLS_SOURCE = '/data/users/oko001/cmaq_oper_data/static_and_default_files/BCON_v532_ala2km_33_2021_profile'

def read_vglvls(nlay, source=VGLVLS_SOURCE):
    if not os.path.isfile(source):
        raise FileNotFoundError(f'Missing VGLVLS source file: {source}')
    with netCDF4.Dataset(source) as ds:
        vglvls = np.asarray(ds.getncattr('VGLVLS'), dtype='float32')
    if vglvls.size < nlay + 1:
        raise ValueError(f'{source} has {vglvls.size} VGLVLS values; {nlay + 1} needed')
    return vglvls[:nlay + 1]

def area_time_arrays(time_zone, input_dir,var_names,dic_time_matrix, dic_time_map,dim,ni,nj,dic_array_nc):
   
   
   
   start_time=time.time() 
    
   # Gridded inputs are either 2D (ni, nj) or 3D (levels, ni, nj). The number of
   # output layers is the number of levels of the 3D inputs (1 if all are 2D).
   n_lev = 1
   for file in (set(os.listdir(input_dir))-set(['point_sources'])):
        if not file.endswith('.npy'):
           continue
        shape = np.load('{0}/{1}'.format(input_dir,file), mmap_mode='r').shape
        if len(shape) == 3:
           if n_lev not in (1, shape[0]):
              raise ValueError(f'3D inputs have different level counts: {file} {shape}')
           n_lev = shape[0]
   print(f'gridded emissions with {n_lev} layer(s)')

   dic_species={}
   for spec in var_names:
       # float32 keeps memory use manageable for many species x layers x hours
       dic_species[spec]=np.zeros([dim,n_lev,ni,nj], dtype=np.float32)
                                                                                                                                                                                                                                                                                                                                                                
   for file in (set(os.listdir(input_dir))-set(['point_sources'])):
        f_split=file.split( "-" )
            
        if f_split[1][:-4] in dic_species.keys():
        
           if int(f_split[0]) in dic_time_map.keys():
            
              au=np.load('{0}/{1}'.format(input_dir,file))
              # 2D field -> one layer; 3D field -> its own levels (layers, ni, nj)
              au3 = au if au.ndim == 3 else au[np.newaxis, :, :]
              n_file_lev = au3.shape[0]

              if dic_time_map[int(f_split[0])] not  in dic_array_nc.keys():
                 # time factor per hour: shape (dim,) -> (dim, levels, ni, nj)
                 au2=np.einsum("lkm,i->ilkm",au3,dic_time_matrix[dic_time_map[int(f_split[0])]])
              else:

                 print(f'time matrix is applied for {int(f_split[0])} and {file}')
                 # time factor per hour and cell: shape (dim, ni, nj)
                 au2=np.einsum("lkm,ikm->ilkm",au3,dic_array_nc[dic_time_map[int(f_split[0])]])

              # a 2D field goes to the first layer; a 3D field fills its levels
              dic_species[f_split[1][:-4]][:,:n_file_lev,:,:]+=au2.astype(np.float32)
            
           else:
              print('{0}-{1} is not taking to time variation'.format(f_split[0],f_split[1][:-4])) 
   
   list_spec=list(dic_species.keys())
   for _ in list_spec:
       if np.sum(dic_species[_])==0:
          del dic_species[_] 
    
   print('numpy arrays are done in {0:.1f} sec'.format(time.time() - start_time))  
   return dic_species;


#writing to netcdf ############################################################################
def gridded_to_netCDF(output_dir,out_file_name,var_names,dic_species,datum,projection,grid_params,dim ):
        
       
    if not os.path.exists(output_dir):
       os.makedirs(output_dir)
     
    # if some pollutans has zero emisions do not take it to the outputs    
    var_names_sel= { key: var_names[key] for key in dic_species }
    var_names=var_names_sel
    # number of layers comes from the time-varied arrays: (hours, layers, ni, nj)
    nlay = int(next(iter(dic_species.values())).shape[1])

    global_params={ 'CDATE':np.int32('{0}{1:03d}'.format(datetime.datetime.today().year,datetime.datetime.today().timetuple().tm_yday)),
                    'P_ALP':projection['lat_1'],
                    'P_BET':projection['lat_2'],
                    'P_GAM':projection['lon_0'],
                    'XCENT':projection['lon_0'],
                    'YCENT':projection['lat_0'],
                    'CTIME':np.int32(63057),
                    'DATE_TIME':np.int32(2),
                    'EXEC_ID':"???????????????? ",
                    'FILEDESC':"gridded emissions",
                    'FTYPE':np.int32(1),
                    'GDTYP':np.int32(2),
                    'HISTORY':"",
                    'IOAPI_VERSION':"Id",
                    'NC_STEP':np.int32(1),
                    'NLAYS':np.int32(nlay),
                    'NTHIK':np.int32(1),
                    'NVARS':np.int32(len(dic_species.keys())),
                    'SDATE':np.int32('{0}{1:03d}'.format(datum.year,datum.timetuple().tm_yday)),
                    'STIME':np.int32( datum.hour *10000 ),
                    'TSTEP':np.int32(10000),
                    'UPNAM':"OPENEOUT        ",
                    'VAR-LIST':"".join('{0:16s}'.format(f) for f in dic_species.keys()),
                    'VGLVLS':read_vglvls(nlay),
                    'VGTOP':np.float32(0.),
                    'VGTYP':-np.int32(1),
                    'WDATE':np.int32('{0}{1:03d}'.format(datetime.datetime.today().year,datetime.datetime.today().timetuple().tm_yday)),
                    'WTIME':np.int32(63057),
                    'NCOLS':np.int32(grid_params['nj']),
                    'NROWS':np.int32(grid_params['ni']),
                    'XORIG':grid_params['XORIG'],
                    'YORIG':grid_params['YORIG'],
                    'XCELL':grid_params['XCELL'],
                    'YCELL':grid_params['XCELL'],
                    'GDNAM':f"{out_file_name.split('-')[0]}"}
   
    
    with netCDF4.Dataset(f'{output_dir}/{out_file_name}',mode='w') as out:
    
         # create globals
         for global_par in global_params:
                         
            out.setncattr(global_par, global_params[global_par])

         # create dimensions
        
         out.createDimension('TSTEP', None)
         out.createDimension('DATE-TIME', size=global_params['DATE_TIME'])
         out.createDimension('LAY', size=global_params['NLAYS'])
         out.createDimension('VAR', size=global_params['NVARS'])
         out.createDimension('COL', size=global_params['NCOLS'])
         out.createDimension('ROW', size=global_params['NROWS'])
         
         # create TFLAGS
         out.createVariable('TFLAG', np.int32, ('TSTEP', 'VAR', 'DATE-TIME'),fill_value=None)
         out.variables['TFLAG'][:,:,1]= np.array( [[  int( 10000 * ( datum + datetime.timedelta( hours=i ) ).hour )  for i in range(0,dim) ] for var in range(0, global_params['NVARS']) ] ).transpose()
         out.variables['TFLAG'][:,:,0]= np.array( [[  int(f'{(datum + datetime.timedelta(hours=x)).year}{(datum + datetime.timedelta(hours=x)).timetuple().tm_yday:03d}') for x in range( 0, dim ) ] for var in range(0, global_params['NVARS']) ] ).transpose()
         out.variables['TFLAG'].setncatts({'units': '<YYYYDDD,HHMMSS>', 'long_name':'TFLAG           ' , 'var_desc':'Timestep-valid flags:  (1) YYYYDDD or (2) HHMMSS                                '  })
   
         # create variables
         for name in var_names:
             
             out.createVariable(name, np.float32, ('TSTEP', 'LAY', 'ROW', 'COL'),fill_value=None)
             out.variables[name].setncatts({'units': var_names[name][0], 'long_name': var_names[name][1], 'var_desc': var_names[name][2]})     
             out.variables[name][:,:,:,:]=dic_species[name]*coef 
         












