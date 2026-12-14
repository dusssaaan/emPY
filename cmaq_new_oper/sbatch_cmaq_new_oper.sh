#!/bin/bash
# Slurm job: CMAQ with the emPY new_oper emissions (same size as the operational cctm job:
# 23 nodes x 40 tasks; the run script starts mpirun -np 900 on a 30x30 decomposition).
#
# Usage:  sbatch sbatch_cmaq_new_oper.sh YYYY-MM-DD [NEW_START]
#
#SBATCH --job-name=cctm_new_oper
#SBATCH --partition=user
#SBATCH --nodes=23
#SBATCH --ntasks-per-node=40
#SBATCH --exclusive
#SBATCH --time=02:00:00
#SBATCH --output=/data/oko/dusan/emPY_v2/data/cmaq_new_oper/cctm/slurm-%j.out

DATE=${1:?usage: sbatch sbatch_cmaq_new_oper.sh YYYY-MM-DD [NEW_START]}
NEW_START=${2:-false}

echo "job $SLURM_JOB_ID on $SLURM_JOB_NUM_NODES nodes ($SLURM_NTASKS tasks): $SLURM_JOB_NODELIST"
/data/oko/dusan/emPY_v2/cmaq_new_oper/run_cmaq_new_oper.sh "$DATE" "$NEW_START"
