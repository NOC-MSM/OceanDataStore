# =========================================================
# update_ISAS20_ARGO_monthly_to_os.py
#
# Script to update ISAS ARGO20 monthly data to Icechunk
# repository in JASMIN cloud object storage.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# =========================================================
import logging
import os

import xarray as xr
import zarr

from OceanDataStore.cli import initialise_logging, update_icechunk
from OceanDataStore.data.utils import (
    compute_cell_area,
    compute_cell_thickness,
    compute_dx,
    compute_dy,
    compute_land_sea_mask,
)

logger = logging.getLogger(__name__)


def main(year: int):
    # ========== Initialise OceanDataStore Logging ========== #
    initialise_logging()

    # ========== Prepare Data ========== #
    # Open ISAS ARGO20 monthly datasets:
    filepath = f"/dssgfs01/scratch/otooth/npd_data/observations/ISAS/{year}/ISAS20_ARGO_*_fld_PSAL.nc"
    ds_psal = xr.open_mfdataset(filepath, combine="by_coords", data_vars="all", engine="netcdf4", chunks={})
    logger.info("Completed: Opened ISAS20 ARGO salinity datasets.")

    filepath = f"/dssgfs01/scratch/otooth/npd_data/observations/ISAS/{year}/ISAS20_ARGO_*_fld_TEMP.nc"
    ds_temp = xr.open_mfdataset(filepath, combine="by_coords", data_vars="all", engine="netcdf4", chunks={})
    logger.info("Completed: Opened ISAS20 ARGO temperature datasets.")

    # Merge practical salinity and temperature datasets:
    ds = xr.merge([ds_psal, ds_temp])
    logger.info("Completed: Merged ISAS20 ARGO salinity and temperature datasets.")

    # Rename variables to standard names:
    ds = ds.rename({"TEMP": "thetao",
                    "PSAL": "so",
                    "TEMP_ERR": "thetao_err",
                    "PSAL_ERR": "so_error",
                    "TEMP_PCTVAR": "thetao_pct_var",
                    "PSAL_PCTVAR": "so_pct_var"
                    })
    
    # Update variable attributes:
    ds["thetao"].attrs.update({
        "long_name": "In-situ Temperature",
    })
    ds["so"].attrs.update({
        "long_name": "Practical Salinity",
    })
    ds["thetao_err"].attrs.update({
        "long_name": "In-situ Temperature Error",
    })
    ds["so_error"].attrs.update({
        "long_name": "Practical Salinity Error",
    })
    ds["thetao_pct_var"].attrs.update({
        "long_name": "In-situ Temperature Error - Percentage Variance",
    })
    ds["so_pct_var"].attrs.update({
        "long_name": "Practical Salinity Error - Percentage Variance",
    })

    # Update global attributes:
    ds.attrs.clear()

    ds = ds.assign_attrs({
        "Conventions": "CF-1.4",
        "title": "ISAS temperature, salinity, dissolved oxygen monthly timeseries.",
        "description": "The ISAS20_ARGO release (2002-2020) is interpolated on 187 standard depth levels between 0-5500 m depth and 0.5° x 0.5° global horizontal grid. ISAS20 use the version 8 of ISAS and updated statistics to produce the monthly analysis (Monthly Climatology and annual STD computed from WOA18A5B7).",
        "source": "Numerical models: Objective Analysis. In-situ observations: Argo, Marine Mammals Exploring the Oceans Pole to Pole (MEOP), Ice-Tethered Profilers (ITP), Tropical Moored Buoy Array, ThermoSalinoGraphes (TSG), CTD profiles (CCHDO, ICES, WHOI, LOPS).",
        "dataset_type": "observation",
        "product_type": "timeseries",
        "product_version": "1.0",
        "institution": "LOPS Laboratory (IFREMER, Univ. of Brest, CNRS, IRD), Brest, France",
        "citation": "Kolodziejczyk, N., Prigent-Mazella, A., Gaillard, F. (2021) ISAS temperature and salinity gridded fields. SEANOE. https://doi.org/10.17882/52367",
        "references": "Gaillard, F., Reynaud, T., Thierry, V., Kolodziejczyk, N., von Schuckmann, K. (2016) In-situ based reanalysis of the global ocean temperature and salinity with ISAS: variability of the heat content and steric height. Journal of Climate, 29(4), 1305-1323. Publisher version: https://doi.org/10.1175/JCLI-D-15-0028.1 Open access version: https://archimer.ifremer.fr/doc/00309/42030/ ",
        "acknowledgement": "ISAS products of monthly grid fields of temperature and salinity are freely made available by the SNO Argo France to the LOPS laboratory (supported by UBO / CNRS / Ifremer / IRD) and by the IUEM Observatory (OSU IUEM / CNRS / INSU), at the DOI: https://doi.org/10.17882/52367",
        "license": "ISAS20_ARGO data were obtained from https://doi.org/10.17882/52367 and are provided under a Creative Commons Attribution 4.0 International (CC BY 4.0) License https://creativecommons.org/licenses/by/4.0/",
        "doi": "https://doi.org/10.17882/52367",
        "platform": "gr",
        "horizontal_grid_type": "regular rectilinear",
        "horizontal_grid_resolution": "0.5 degree",
        "vertical_grid_type": "z",
        "vertical_grid_coordinate": "depth",
        "vertical_grid_levels": 187,
        "aggregation": "mean",
        "aggregation_frequency": "monthly",
        "status": "completed",
        "update_frequency": "None",
        "bbox": "[-180.0, 180.0, -90.0, 90.0]",
    })

    # Add ancillary variables:
    ds['mask'] = compute_land_sea_mask(ds['thetao'].isel(time=0, depth=0))
    ds['dx'] = compute_dx(ds)
    ds['dy'] = compute_dy(ds)
    ds['cell_area'] = compute_cell_area(ds)
    ds['cell_thickness'] = compute_cell_thickness(ds)

    # Add custom ancillary variables:
    ds['cell_volume'] = ds['cell_thickness'] * ds['cell_area']

    # Update attributes for custom ancillary variables:
    ds['cell_volume'].attrs.update({
        'long_name': "Grid-Cell Volume",
        'standard_name': "cell_volume",
        'units': "m3",
    })
    logger.info("Completed: Added ancillary variables.")

    # ========== Send to Icechunk Repository ========== #
    bucket = "isas"
    prefix = "isas20_argo_monthly"
    branch = "main"
    commit_message = f"Updated ISAS20 ARGO monthly for year {year}."
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_kwargs = {
            "temporary_directory": script_dir,
            "local_directory": script_dir,
        }
    cluster_kwargs = {
            "n_workers" : 12,
            "threads_per_worker" : 1,
            "memory_limit":"8GB"
        }
    
    # Optimise chunk sizes for spatial analysis:
    ds = ds.chunk({'time': 1, 'depth': 10, 'latitude': 545, 'longitude': 360})

    # Update variable encodings:
    blosccodec = zarr.codecs.BloscCodec(cname="zstd", clevel=3, shuffle="shuffle")
    for var in list(ds.data_vars) + list(ds.coords):
        ds[var].encoding['compressors'] = [blosccodec]

    update_icechunk(
        file=ds,
        bucket=bucket,
        object_prefix=prefix,
        profile="noc_msm",
        append_dim='time',
        branch=branch,
        commit_message=commit_message,
        dask_config_kwargs=config_kwargs,
        dask_cluster_kwargs=cluster_kwargs,
        )

if __name__ == "__main__":
    for year in range(2003, 2021):
        logger.info(f"Processing year: {year}")
        main(year=year)
