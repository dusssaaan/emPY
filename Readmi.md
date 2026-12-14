# Run old oper 
/users/oko001/miniforge3/envs/supergeo/bin/python -m to_domain.run_to_domain configurations_oper.emPY_config_file

/users/oko001/miniforge3/envs/supergeo/bin/python -m speciate.run_spec configurations_oper.emPY_config_file

/users/oko001/miniforge3/envs/supergeo/bin/python -m time_variation.time_variation configurations_oper.emPY_config_file 06-08-2026 12 0

# Run CAMS new only
/users/oko001/miniforge3/envs/supergeo/bin/python -m to_domain.run_to_domain configurations_CAMS.emPY_config_file 11-12-2026 00 0

/users/oko001/miniforge3/envs/supergeo/bin/python -m speciate.run_spec configurations_CAMS.emPY_config_file 11-12-2026 00 0

/users/oko001/miniforge3/envs/supergeo/bin/python -m time_variation.time_variation configurations_CAMS.emPY_config_file 11-12-2026 12 0


