"""
set the parameters for the emPY scripts

configurations_new_oper:
  OUTSIDE Slovakia  CAMS-REG-ANT v8.1 2022 (3D, 11 layers), masked by mask_outside_SK.npy
  INSIDE  Slovakia  Slovak national inventories of the operational run
                    (kominy_2022 stacks, CDV_2019_new, pol_v1, pol_point, SVK_resHeat_15_85)
  output: one 3D gridded file EM_new_oper-... and one stack file EM_new_oper_STACK-...

usage (from /data/oko/dusan/emPY_v2):
  python configurations_new_oper/make_sk_mask.py          # only once, creates the masks
  python -m to_domain.run_to_domain     configurations_new_oper.emPY_config_file 11-12-2026 00 0
  python -m speciate.run_spec           configurations_new_oper.emPY_config_file 11-12-2026 00 0
  python -m time_variation.time_variation configurations_new_oper.emPY_config_file 11-12-2026 00 0
"""
import datetime
import os
import netCDF4
import numpy as np

def emPY_config( datum= "01-01-2010", forecast = "00", start = 0 ):
    """
    datum in form dd-mm-YYYY
    forecast: '00' or '12'
    start: 0 or 24
    """
    
    datum     = datetime.datetime.strptime( datum,'%d-%m-%Y')
    datum_str = datum.strftime('%Y-%m-%d')
    
    forecast = str( forecast )
    start    = int( start  )  
    end      = start + 24
    
    
    
    ##############################
    #general settings
    
    # set projection
    
    projection={'proj': 'lcc',
     'lat_1': 48.80182647705078,
     'lat_2': 48.80182647705078,
     'lat_0': 48.80182647705078,
     'lon_0': 18.11156463623047,
     'x_0': 0,
     'y_0': 0,
     'a': 6370000.0,
     'b': 6370000.0,
     'units': 'm',
     'no_defs': True}
    
    # set grid parameters
    grid_params={'XCELL': 2000,
     'XORIG': -495000,
     'YORIG': -367000,
     'ni': 367,
     'nj': 495}
    
    ##############################
    #settings for to_domain
    
    # import inventory inputs
    from . import inventory_input
    
    config_path = "/data/oko/dusan/emPY_v2/configurations_new_oper/"
    
    # import dictionary from inventory input
    dic_inv=inventory_input.d
    
    #list of inventory inputs which you want to take in the domain
    #uncoment if you want all  
    #list_inv=dic_inv.keys()
    # or take just specific ones in list
    list_inv=['CAMS_v8.1_2022', 'kominy_2022', 'CDV_2019_new', 'pol_v1', 'pol_point', 'SVK_resHeat_15_85']
    #define outpu directory of the to domain
    data_path = '/data/oko/dusan/emPY_v2/data/cmaq_new_oper'
    to_domain_output_directory = f'{data_path}/outputs-to_domain-new_oper'
    
    #set True if you want to have regriding control check in output
    check_regrid=True #False
    
    #set mask out file for the area sources which can be creating using the mask_out tool in tools 
    # CAMS (inventory key 'mask_out') is multiplied by the fraction of each cell OUTSIDE Slovakia
    # (area weighted; Slovak boundary = union of ZSJ polygons of the national res. heating inventory)
    mask_area = config_path + 'mask_outside_SK.npy'
    
    #set shape file for masking out the point sources
    #mask_point='/data/em/data/input/mask/silesia_and_malopolska_common_boundary.shp'
    
    #parameters for the stacks which do not contain parameters in the invetory input
    #this default parameters will be use.
    parameters = {}
    parameters[1010] = ('SO2', {31.69: {'height': 176.1, 'temperature': 368.4, 'velocity': 12.5, 'diameter': 6.8},
                                    0.03: {'height': 125.9, 'temperature': 401.2, 'velocity': 10.4, 'diameter': 4.1},
                                       0: {'height':  33.3, 'temperature': 470.7, 'velocity':  8.2, 'diameter': 1.4}})
    parameters[1030] = ('SO2', {3.169: {'height': 111.2, 'temperature': 417.1, 'velocity': 10.7, 'diameter': 3.5},
                                  0.3169: {'height':  53.3, 'temperature': 458.7, 'velocity': 11.1, 'diameter': 2.0},
                                       0: {'height':  36.2, 'temperature': 412.0, 'velocity':  9.5, 'diameter': 1.9}})
    parameters[1034] = parameters[1030]
    parameters[1040] = ('CO',  {3.169: {'height':  39.0, 'temperature': 365.0, 'velocity': 10.4, 'diameter': 2.3},
                                    0.03: {'height':  30.6, 'temperature': 396.4, 'velocity': 11.5, 'diameter': 1.5},
                                       0: {'height':  22.6, 'temperature': 435.8, 'velocity':  8.9, 'diameter': 1.3}})
    parameters[1050] = ('CH4', {0.3169: {'height':  27.7, 'temperature': 344.0, 'velocity':  1.7, 'diameter': 3.1},
                              0.000000317: {'height':  17.0, 'temperature': 301.3, 'velocity':  7.6, 'diameter': 1.5},
                                        0: {'height':  11.0, 'temperature': 307.7, 'velocity':  8.1, 'diameter': 0.9}})
    parameters[1060] = ('NMVOC',{0.3169: {'height':  16.1, 'temperature': 298.8, 'velocity':  9.1, 'diameter': 1.3},
                                     0.003: {'height':  11.0, 'temperature': 307.7, 'velocity':  8.1, 'diameter': 0.9},
                                         0: {'height':  13.6, 'temperature': 347.2, 'velocity':  7.0, 'diameter': 0.9}})
    parameters[1090] = ('PM10', {0.3169: {'height': 126.2, 'temperature': 398.1, 'velocity': 11.8, 'diameter': 2.2},
                                      0.03: {'height':  39.7, 'temperature': 402.3, 'velocity':  9.0, 'diameter': 1.6},
                                         0: {'height':  22.5, 'temperature': 391.2, 'velocity':  8.1, 'diameter': 1.2}})
    
    parameters[1100]=parameters[1050]
    parameters[1080]=parameters[1040]
    
    ##############################
    #setting for speciate
    
    #####
    #set input directory
    speciate_input_dir= to_domain_output_directory
    # set the output directory
    speciate_output_dir=f'{data_path}/outputs-speciation-new_oper'
    # set the aero spec file
    spec_file= config_path + 'spec_file.csv'
    
    #emission category file
    em_cat_file= config_path + 'emission_categories.csv'
    
    #list inventory for area sources which you want if other than to domain make specific list
    #list_inv_area_spec=['CDV_2019_new']   #'pol_point','pol_v1'
    
    #list inventory for point sources which you want if other than to domain make specific list
    #list_inv_point_spec=['TNO_SK_2015_P']
    
    
    ##############################
    #setting for time_variate
    #set input directory
    time_variate_input_dir= speciate_output_dir #/data/dusan/emPY/data/outputs-speciation/  #speciate_output_dir'/data/dusan/emPY/data/outputs-speciation-2019_CDV_faza2'
    # set the output directory
    time_variate_output_dir=f'{data_path}/outputs-time_variate-new_oper'
    #name of output files in form out_file_name-datum
    out_grid_file_name=f'EM_new_oper-{datum_str}_{forecast}_for_{start}+{end}.nc'
    out_stack_file_name=f'EM_new_oper_STACK-{datum_str}_{forecast}_for_{start}+{end}.nc'
    
    #define main time ZONE of domain names must be recognized by library pytz
    T_ZONE='Europe/Prague'
    #time variate _mapping files 
    tv_mapping=config_path + 'tv_map_em_CAMS.csv'
    tv_values=config_path + 'tv_values_CAMS.csv'
    #time variate _mapping files
    tv_series=config_path + 'tv_series_CAMS.csv'
    
    # time array for residential heating based on HDD, used for time profile '9020', i.e. for BOTH
    # CAMS GNFR C (cat 503) and the Slovak residential heating (cats 2021-2024).
    # Spatial/daily part = HDD/HDD_mean (identical to the operational emfac_*.npy files);
    # hourly part = fh below (the CAMS configuration profile).  The operational emfac files use
    # instead the TNO hourly factors from static_and_default_files/hourly_factors_res_heating_TNO.csv;
    # both have a daily sum of 24, so daily totals are the same, only the diurnal shape differs.
    res_heat_tm = True # set False if no 
    if res_heat_tm:    

        inp_metcro_path = f'/data/oko/products/pycip/{datum.year}/{datum.month:02d}/{datum_str}_{forecast}'
        # mean temperature
        td = netCDF4.Dataset(f'{inp_metcro_path}/METCRO2D_PYCIP-{datum.isoformat()[:10]}_{forecast}_for_{start}+{end}.nc')
        Td = np.array( td['TEMP2'][:,0,:,:].mean(axis = 0) )
        # hdd mean from 2021
        inp_hdd_annual = f'/data/users/oko001/cmaq_oper_data/static_and_default_files/hdd_mean_2021.npy'
        hdd_mean = np.load( inp_hdd_annual )
        
        fh = [0.3643, 0.3073, 0.2659, 0.1944, 0.2111, 0.3399, 0.4552, 0.5267,
         0.5875, 0.5413, 0.4396, 0.4088, 0.4775, 0.7976, 0.7837, 0.9920,
         1.4752, 2.6366, 2.9885, 2.8722, 2.4165, 1.8139, 1.5661, 0.5382]

        if forecast    ==  '12':

           fh = fh[12:] + fh[:13]

        elif forecast  ==  '00':

           fh = fh + [0.3643]

        def calc_res_heat_em_fac(Td, fh, hdd_mean):

           hdd = 286.15 -Td
           hdd[ hdd < 0 ] = 0

           return np.einsum('i,jk -> ijk', fh, hdd[:,:]/hdd_mean[:,:] ) #  not implemented: Non-heating share f = 0.2: the factor is now [f + (1-f)* HDD / HDD_mean_prev]*fh

        em_fac =  calc_res_heat_em_fac(Td, fh, hdd_mean)
        
        # key must be text: emission categories store time_profile as '9020'
        dic_array={'9020': em_fac}
    else: 
        dic_array={}

    dim = 25 # time dimenson of final netcdf files
    
    # specific for oper run normaly set datum_map = datum
    
    if forecast == '00' and start == 0:

        datum_map = datum

    elif forecast == '00' and start == 24:
    
        datum_map = datum + datetime.timedelta(days=1)
    
    elif forecast == '12' and start == 0:
    
        datum_map = datum + datetime.timedelta(hours=12)
    
    elif forecast == '12' and start == 24:
    
        datum_map = datum + datetime.timedelta(hours=36)
    
    var_names={
    'AACD': ['moles/s', 'AACD', 'Model species AACD'],
    'ACET': ['moles/s', 'ACET', 'Model species ACET'],
    'ACROLEIN': ['moles/s', 'ACROLEIN', 'Model species ACROLEIN'],
    'ALD2': ['moles/s', 'ALD2', 'Model species ALD2'],
    'ALD2_PRIMARY': ['moles/s', 'ALD2_PRIMARY', 'Model species ALD2_PRIMARY'],
    'ALDX': ['moles/s', 'ALDX', 'Model species ALDX'],
    'BAP': ['g/s', 'BAP', 'Model species BAP'],
    'BENZ': ['moles/s', 'BENZ', 'Model species BENZ'],
    'BENZENE': ['moles/s', 'BENZENE', 'Model species BENZENE'],
    'BUTADIENE13': ['moles/s', 'BUTADIENE13', 'Model species BUTADIENE13'],
    'CH4': ['moles/s', 'CH4', 'Model species CH4'],
    'CO': ['moles/s', 'CO', 'Model species CO'],
    'ETH': ['moles/s', 'ETH', 'Model species ETH'],
    'ETHA': ['moles/s', 'ETHA', 'Model species ETHA'],
    'ETHY': ['moles/s', 'ETHY', 'Model species ETHY'],
    'ETOH': ['moles/s', 'ETOH', 'Model species ETOH'],
    'FORM': ['moles/s', 'FORM', 'Model species FORM'],
    'FORM_PRIMARY': ['moles/s', 'FORM_PRIMARY', 'Model species FORM_PRIMARY'],
    'FACD': ['moles/s', 'FACD', 'Model species FACD'],
    'HONO': ['moles/s', 'HONO', 'Model species HONO'],
    'IOLE': ['moles/s', 'IOLE', 'Model species IOLE'],
    'ISOP': ['moles/s', 'ISOP', 'Model species ISOP'],
    'KET': ['moles/s', 'KET', 'Model species KET'],
    'MEOH': ['moles/s', 'MEOH', 'Model species MEOH'],
    'NAPH': ['moles/s', 'NAPH', 'Model species NAPH'],
    'NH3': ['moles/s', 'NH3', 'Model species NH3'],
    'NH3_FERT': ['moles/s', 'NH3_FERT', 'Model species NH3_FERT'],
    'NO': ['moles/s', 'NO', 'Model species NO'],
    'NO2': ['moles/s', 'NO2', 'Model species NO2'],
    'NR': ['moles/s', 'NR', 'Model species NR'],
    'NVOL': ['moles/s', 'NVOL', 'Model species NVOL'],
    'OLE': ['moles/s', 'OLE', 'Model species OLE'],
    'PACD': ['moles/s', 'PACD', 'Model species PACD'],
    'PAL': ['g/s', 'PAL', 'Model species PAL'],
    'PAR': ['moles/s', 'PAR', 'Model species PAR'],
    'PCA': ['g/s', 'PCA', 'Model species PCA'],
    'PCL': ['g/s', 'PCL', 'Model species PCL'],
    'PEC': ['g/s', 'PEC', 'Model species PEC'],
    'PFE': ['g/s', 'PFE', 'Model species PFE'],
    'PH2O': ['g/s', 'PH2O', 'Model species PH2O'],
    'PK': ['g/s', 'PK', 'Model species PK'],
    'PMC': ['g/s', 'PMC', 'Model species PMC'],
    'PMFINE': ['g/s', 'PMFINE', 'Model species PMFINE'],
    'PMG': ['g/s', 'PMG', 'Model species PMG'],
    'PMN': ['g/s', 'PMN', 'Model species PMN'],
    'PMOTHR': ['g/s', 'PMOTHR', 'Model species PMOTHR'],
    'PNA': ['g/s', 'PNA', 'Model species PNA'],
    'PNCOM': ['g/s', 'PNCOM', 'Model species PNCOM'],
    'PNH4': ['g/s', 'PNH4', 'Model species PNH4'],
    'PNO3': ['g/s', 'PNO3', 'Model species PNO3'],
    'POC': ['g/s', 'POC', 'Model species POC'],
    'PRPA': ['moles/s', 'PRPA', 'Model species PRPA'],
    'PSI': ['g/s', 'PSI', 'Model species PSI'],
    'PSO4': ['g/s', 'PSO4', 'Model species PSO4'],
    'PTI': ['g/s', 'PTI', 'Model species PTI'],
    'SO2': ['moles/s', 'SO2', 'Model species SO2'],
    'SOAALK': ['moles/s', 'SOAALK', 'Model species SOAALK'],
    'SULF': ['moles/s', 'SULF', 'Model species SULF'],
    'TERP': ['moles/s', 'TERP', 'Model species TERP'],
    'TOL': ['moles/s', 'TOL', 'Model species TOL'],
    'UNK': ['moles/s', 'UNK', 'Model species UNK'],
    'UNR': ['moles/s', 'UNR', 'Model species UNR'],
    'VOC_INV': ['g/s', 'VOC_INV', 'Model species VOC_INV'],
    'XYL': ['moles/s', 'XYL', 'Model species XYL'],
    'XYLMN': ['moles/s', 'XYLMN', 'Model species XYLMN']}
    
    
    return locals()
