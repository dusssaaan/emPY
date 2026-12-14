#!/bin/bash
# Slurm job: COMBINE for the emPY new_oper CMAQ run (same program/settings as the operational combine)
# Usage: sbatch sbatch_combine_new_oper.sh YYYY-MM-DD
#
#SBATCH --job-name=combine_new_oper
#SBATCH --partition=user
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=64G
#SBATCH --time=02:00:00
#SBATCH --output=/data/oko/dusan/emPY_v2/data/cmaq_new_oper/combine/slurm-%j.out

DATE=${1:?usage: sbatch sbatch_combine_new_oper.sh YYYY-MM-DD}
HH=00; BEG=0; END=24
POSTDIR=/data/oko/dusan/emPY_v2/data/cmaq_new_oper/combine
# Intel runtime (same as run_cmaq_new_oper.sh; setvars returns 3 when already loaded)
set +eu
source /users/intel-test/oneapi/setvars.sh > /dev/null
set -eu
export LD_LIBRARY_PATH=/users/p6001/netcdf-fortran-4.5.2/netcdf-fortran-4.5.2-intel-netcdf4/lib:/users/p6001/netcdf-c-4.7.1/netcdf-c-4.7.1-intel-netcdf4/lib:/opt/intel/oneapi/compiler/2021.4.0/linux/compiler/lib/intel64_lin:/opt/intel/oneapi/compiler/2021.4.0/linux/lib:/opt/intel/oneapi/mkl/2021.4.0/lib/intel64
HERE=/data/oko/dusan/emPY_v2/cmaq_new_oper
exec /bin/csh -f "$HERE/run_combine_new_oper.csh" "$DATE" "$HH" "$BEG" "$END" "$POSTDIR"
