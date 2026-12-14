#!/bin/bash
# Run CMAQ (00 UTC forecast, hours 0-24) with the emPY new_oper emissions.
#
# Usage:  run_cmaq_new_oper.sh YYYY-MM-DD [NEW_START]
#   NEW_START  false (default): restart from yesterday's CGRID
#                               (own new_oper run if present, else the operational one)
#              true           : cold start from the static ICON profile
#
# Inputs : emissions   /data/oko/dusan/emPY_v2/data/cmaq_new_oper/outputs-time_variate-new_oper/
#          meteorology, boundary conditions: same as the operational run (/data/oko/products)
# Output : /data/oko/dusan/emPY_v2/data/cmaq_new_oper/cctm/YYYY/MM/YYYY-MM-DD_00/
#          (CMAQ logs in .../LOGS, run log run_cmaq_new_oper.log)
set -euo pipefail

if [ $# -lt 1 ]; then
    echo "usage: $0 YYYY-MM-DD [NEW_START true|false]"; exit 1
fi
DATE=$1
NEW_START=${2:-false}
YYYY=${DATE:0:4}; MM=${DATE:5:2}

HERE=$(cd "$(dirname "$0")" && pwd)
export OUTROOT=/data/oko/dusan/emPY_v2/data/cmaq_new_oper/cctm
OUTDIR=${OUTROOT}/${YYYY}/${MM}/${DATE}_00
WORKDIR=${OUTDIR}/work
mkdir -p "${WORKDIR}"

# same compiler / library environment as /users/oko001/app/cmaq_cctm/bin/run_cmaq.sh
# setvars.sh returns 3 when the oneAPI environment is already loaded (e.g. exported by Slurm)
set +eu
source /users/intel-test/oneapi/setvars.sh > /dev/null
rc=$?
set -eu
if [ $rc -ne 0 ] && [ $rc -ne 3 ]; then echo "setvars.sh failed (rc=$rc)"; exit $rc; fi
export LD_LIBRARY_PATH=/users/p6001/netcdf-fortran-4.5.2/netcdf-fortran-4.5.2-intel-netcdf4/lib:/users/p6001/netcdf-c-4.7.1/netcdf-c-4.7.1-intel-netcdf4/lib:/opt/intel/oneapi/vpl/2021.6.0/lib:/opt/intel/oneapi/tbb/2021.4.0/env/../lib/intel64/gcc4.8:/opt/intel/oneapi/mpi/2021.4.0//libfabric/lib:/opt/intel/oneapi/mpi/2021.4.0//lib/release:/opt/intel/oneapi/mpi/2021.4.0//lib:/opt/intel/oneapi/mkl/2021.4.0/lib/intel64:/opt/intel/oneapi/ippcp/2021.4.0/lib/intel64:/opt/intel/oneapi/ipp/2021.4.0/lib/intel64:/opt/intel/oneapi/dnnl/2021.4.0/cpu_dpcpp_gpu_dpcpp/lib:/opt/intel/oneapi/debugger/10.2.4/gdb/intel64/lib:/opt/intel/oneapi/debugger/10.2.4/libipt/intel64/lib:/opt/intel/oneapi/debugger/10.2.4/dep/lib:/opt/intel/oneapi/dal/2021.4.0/lib/intel64:/opt/intel/oneapi/compiler/2021.4.0/linux/lib:/opt/intel/oneapi/compiler/2021.4.0/linux/lib/x64:/opt/intel/oneapi/compiler/2021.4.0/linux/lib/emu:/opt/intel/oneapi/compiler/2021.4.0/linux/lib/oclfpga/host/linux64/lib:/opt/intel/oneapi/compiler/2021.4.0/linux/lib/oclfpga/linux64/lib:/opt/intel/oneapi/compiler/2021.4.0/linux/compiler/lib/intel64_lin:/opt/intel/oneapi/ccl/2021.4.0/lib/cpu_gpu_dpcpp

# CMAQ writes CTM_LOG_* into the current directory; the csh script moves them to OUTDIR/LOGS
cd "${WORKDIR}"
"${HERE}/run_new_oper_00_0_24.csh" "${DATE}" "${NEW_START}" "${OUTDIR}" "${WORKDIR}" \
    2>&1 | tee "${OUTDIR}/run_cmaq_new_oper.log"
