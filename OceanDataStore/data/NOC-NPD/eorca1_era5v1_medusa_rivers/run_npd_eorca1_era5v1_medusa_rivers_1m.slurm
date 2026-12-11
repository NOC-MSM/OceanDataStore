#!/bin/bash
#SBATCH --job-name=xfer_npd_eorca1_era5v1_1m
#SBATCH --partition=compute
#SBATCH --time=10:00:00
#SBATCH --ntasks-per-core=1
#SBATCH --ntasks-per-node=64
#SBATCH --ntasks-per-socket=32
#SBATCH --nodes=1

# ===================================================================
# run_npd_eorca1_era5v1_medusa_rivers_1m.slurm
#
# Description: SLURM script to send the eORCA1 + MEDUSA RIVER ERA5v1 monthly
# -mean netCDF outputs to Icechunk repository.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# Created On: 2026-09-04
#
# ===================================================================
# -- Python Environment -- #
# Activate miniforge environment:
source $MINIFORGE/bin/activate
conda activate env_ods

# -- Send eORCA1 + MEDUSA RIVER monthly-mean outputs to JASMIN OS -- #
echo "In Progress: Sending eORCA1 + MEDUSA RIVER ERA5v1 monthly-mean outputs to Icechunk..."

python3 send_npd_eorca1_era5v1_medusa_rivers.py \
    --datestr '' \
    --frequency 1m \
    --group_list gridT gridU gridV gridW gridF \
    --mode send \
    --exists

echo "Completed: Sent eORCA1 + MEDUSA RIVER ERA5v1 monthly-mean outputs to Icechunk."