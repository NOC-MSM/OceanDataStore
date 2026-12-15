#!/bin/bash
#SBATCH --job-name=isas20_argo_monthly
#SBATCH --partition=compute
#SBATCH --time=03:00:00
#SBATCH --ntasks-per-core=1
#SBATCH --ntasks-per-node=64
#SBATCH --ntasks-per-socket=32
#SBATCH --nodes=1

# ==============================================================
# run_send_ISAS20_ARGO_monthly_to_os.slurm
#
# Description: SLURM script to send the ISAS20 ARGO 
# monthly datasets to Icechunk repository.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# Created On: 2026-05-29
#
# ==============================================================
set -euo pipefail

# -- Python Environment -- #
# Activate miniforge environment:
source $MINIFORGE/bin/activate
conda activate env_ods

# -- Send ISAS20 ARGO monthly to Icechunk -- #
echo "In Progress: Sending ISAS20 ARGO monthly to Icechunk..."

python3 send_ISAS20_ARGO_monthly_to_os.py

echo "Completed: Sent ISAS20 ARGO monthly to Icechunk."
