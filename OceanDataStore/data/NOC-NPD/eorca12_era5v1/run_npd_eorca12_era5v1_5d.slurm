#!/bin/bash
#SBATCH --job-name=npd_eorca12_era5v1_5d
#SBATCH --time=10:00:00
#SBATCH --mem=60G
#SBATCH --account=noc_msm
#SBATCH --partition=standard
#SBATCH --qos=standard

# ===================================================================
# run_npd_eorca12_era5v1_5d.slurm
#
# Description: SLURM script to send the eORCA12 ERA5v1 5-day-mean
# netCDF outputs to Icechunk repository.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# Created On: 2026-08-12
#
# ===================================================================
# -- Python Environment -- #
# Activate miniforge environment:
source ~/miniforge3/bin/activate
conda activate env_jasmin_os

# -- Send eORCA12 5-day-mean outputs to JASMIN OS -- #
echo "In Progress: Sending eORCA12 ERA5v1 5-day-mean outputs to Icechunk..."

python3 send_npd_eorca12_era5v1_5d.py \
    --datestr 2026 \
    --group_list gridT gridU gridV \
    --mode update \
    --source gws \

echo "Completed: Sent eORCA12 ERA5v1 5-day-mean outputs to Icechunk."