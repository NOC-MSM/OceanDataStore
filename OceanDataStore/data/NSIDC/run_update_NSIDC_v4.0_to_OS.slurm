#!/bin/bash
#SBATCH --job-name=ods_NSIDC_SII_v4.0
#SBATCH --partition=test
#SBATCH --time=00:20:00
#SBATCH --ntasks-per-core=1
#SBATCH --ntasks-per-node=64
#SBATCH --ntasks-per-socket=32
#SBATCH --nodes=1

# ================================================================
# run_update_NSIDC_v4.0_to_OS.slurm
#
# Description: SLURM script to update the NSIDC sea ice observations
# data in the JASMIN Object Store.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# Created On: 2026-12-11
#
# ================================================================
set -euo pipefail

# -- Python Environment -- #
# Activate miniforge environment:
source $MINIFORGE/bin/activate
conda activate env_ods

# -- Update NSIDC Sea Ice Index v4.0 in JASMIN OS -- #
echo "In Progress: Updating NSIDC Sea Ice Index v4.0 in Icechunk..."

python3 update_NSIDC_SII_v4.0_to_os.py

echo "Completed: Updated NSIDC Sea Ice Index v4.0 in Icechunk."
