# =========================================================
# update_NSIDC_SII_v4.0_to_os.py
#
# Script to update NSIDC Sea Ice Index version 4.0 in
# Icechunk repositories in JASMIN cloud object storage.
#
# Created By: Ollie Tooth (oliver.tooth@noc.ac.uk)
# =========================================================
import logging
import os

import numpy as np
import xarray as xr
import zarr
    
from OceanDataStore import OceanDataCatalog
from OceanDataStore.cli import initialise_logging, update_icechunk

logger = logging.getLogger(__name__)


def main():
    # ========== Initialise OceanDataStore Logging ========== #
    initialise_logging()

    # ========== Initialise OceanDataStore Catalog ========== #
    # Open NSIDC Sea Ice Index v4.0 Dataset from Icechunk repository in OceanDataStore:
    catalog = OceanDataCatalog(catalog_name="noc-stac")

    # Antarctic Monthly Data:
    ds_ods = catalog.open_dataset(id="nsidc/nsidc_sea_ice_index_v4_antarctic_monthly")
    latest_antarctic_datetime = ds_ods["time"][-1].values
    logger.info(f"Latest NSIDC Sea Ice Index v4.0 Antarctic Monthly Data in OceanDataStore Icechunk repository -> {latest_antarctic_datetime}")

    # Arctic Monthly Data:
    ds_ods = catalog.open_dataset(id="nsidc/nsidc_sea_ice_index_v4_arctic_monthly")
    latest_arctic_datetime = ds_ods["time"][-1].values
    logger.info(f"Latest NSIDC Sea Ice Index v4.0 Arctic Monthly Data in OceanDataStore Icechunk repository -> {latest_arctic_datetime}")

    # ========== Prepare Data ========== #
    # Open NSIDC Sea Ice Index v4.0 datasets:
    ds_si_arctic = xr.open_dataset("/dssgfs01/scratch/otooth/npd_data/observations/NSIDC/NSIDC_Sea_Ice_Index_v4_Arctic_combined.nc")

    ds_si_antarctic = xr.open_dataset("/dssgfs01/scratch/otooth/npd_data/observations/NSIDC/NSIDC_Sea_Ice_Index_v4_Antarctic_combined.nc")

    # Select only data from the latest datetime in the Icechunk repository:
    ds_si_arctic = ds_si_arctic.sel(time=slice(latest_arctic_datetime + np.timedelta64(1, "D"), None))
    ds_si_antarctic = ds_si_antarctic.sel(time=slice(latest_antarctic_datetime + np.timedelta64(1, "D"), None))

    # Optimise chunk sizes for spatial analysis:
    ds_si_arctic = ds_si_arctic.chunk({'time': 12, 'y': 448, 'x': 304})
    ds_si_antarctic = ds_si_antarctic.chunk({'time': 12, 'y': 332, 'x': 316})

    # Update variable encodings:
    blosccodec = zarr.codecs.BloscCodec(cname="zstd", clevel=3, shuffle="shuffle")
    for var in list(ds_si_arctic.data_vars) + list(ds_si_arctic.coords):
        ds_si_arctic[var].encoding['compressors'] = [blosccodec]
    for var in list(ds_si_antarctic.data_vars) + list(ds_si_antarctic.coords):
        ds_si_antarctic[var].encoding['compressors'] = [blosccodec]

    # Update global CF-metadata attributes:
    ds_si_arctic.attrs.clear()
    ds_si_arctic = ds_si_arctic.assign_attrs({
        "Conventions": "CF-1.6",
        "title": "NSIDC Sea Ice Index, Version 4 - Arctic",
        "description": "NSIDC Sea Ice Index version 4.0 - Arctic sea ice area fraction, sea ice extent and total sea ice area timeseries.",
        "source": "Satellite observations: Sea Ice Concentrations from Nimbus-7 SMMR and DMSP SSM/I-SSMIS Passive Microwave Data (GSFC). AMSR2 Daily Polar Gridded Sea Ice Concentrations (AMSR2).",
        "dataset_type": "observation",
        "product_type": "timeseries",
        "product_version" : "1.0",
        "institution": "National Snow and Ice Data Center; Cooperative Institute for Research in Environmental Sciences; University of Colorado at Boulder; Boulder, CO",
        "citation": "Fetterer, F., Knowles, K., Meier, W. N., Savoie, M., Windnagel, A. K. & Stafford, T. (2025). Sea Ice Index. (G02135, Version 4). [Data Set]. Boulder, Colorado USA. National Snow and Ice Data Center. https://doi.org/10.7265/a98x-0f50. Date Accessed 05-29-2026.",
        "references": "Windnagel, A., Stafford, T., Fetterer, F., Meier, W. (2025). Sea Ice Index Version 4 Analysis. NSIDC Special Report 28. Boulder CO, USA: National Snow and Ice Data Center.",
        "acknowledgement": "These data are produced and supported by the NASA National Snow and Ice Data Center Distributed Active Archive Center.",
        "license": "NSIDC Sea Ice Index, Version 4 data were obtained from https://nsidc.org/data/g02135/versions/4 and are provided under a U.S. Government Works License https://www.usa.gov/government-works",
        "doi": "10.7265/a98x-0f50",
        "platform": "gn",
        "horizontal_grid_type": "curvilinear",
        "horizontal_grid_resolution": "25 km",
        "aggregation": "mean",
        "aggregation_frequency": "monthly",
        "status": "ongoing",
        "update_frequency": "quarterly",
        "bbox": "[-180.0, 180.0, 30.98, 90.0]",
    })

    ds_si_antarctic.attrs.clear()
    ds_si_antarctic = ds_si_antarctic.assign_attrs({
        "Conventions": "CF-1.6",
        "title": "NSIDC Sea Ice Index, Version 4 - Antarctic",
        "description": "NSIDC Sea Ice Index, Version 4 - Antarctic sea ice area fraction, sea ice extent and total sea ice area timeseries.",
        "source": "Satellite observations: Sea Ice Concentrations from Nimbus-7 SMMR and DMSP SSM/I-SSMIS Passive Microwave Data (GSFC). AMSR2 Daily Polar Gridded Sea Ice Concentrations (AMSR2).",
        "dataset_type": "observation",
        "product_type": "timeseries",
        "product_version" : "1.0",
        "institution": "National Snow and Ice Data Center; Cooperative Institute for Research in Environmental Sciences; University of Colorado at Boulder; Boulder, CO",
        "citation": "Fetterer, F., Knowles, K., Meier, W. N., Savoie, M., Windnagel, A. K. & Stafford, T. (2025). Sea Ice Index. (G02135, Version 4). [Data Set]. Boulder, Colorado USA. National Snow and Ice Data Center. https://doi.org/10.7265/a98x-0f50. Date Accessed 05-29-2026.",
        "references": "Windnagel, A., Stafford, T., Fetterer, F., Meier, W. (2025). Sea Ice Index Version 4 Analysis. NSIDC Special Report 28. Boulder CO, USA: National Snow and Ice Data Center.",
        "acknowledgement": "These data are produced and supported by the NASA National Snow and Ice Data Center Distributed Active Archive Center.",
        "license": "NSIDC Sea Ice Index, Version 4 data were obtained from https://nsidc.org/data/g02135/versions/4 and are provided under a U.S. Government Works License https://www.usa.gov/government-works",
        "doi": "10.7265/a98x-0f50",
        "platform": "gn",
        "horizontal_grid_type": "curvilinear",
        "horizontal_grid_resolution": "25 km",
        "aggregation": "mean",
        "aggregation_frequency": "monthly",
        "status": "ongoing",
        "update_frequency": "quarterly",
        "bbox": "[-180.0, 180.0, -90.0, -39.23089]",
    })

    # ========== Send to Icechunk Repository ========== #
    bucket = "nsidc"
    branch = "main"
    script_dir = os.path.dirname(os.path.abspath(__file__))
    config_kwargs = {
            "temporary_directory": script_dir,
            "local_directory": script_dir,
        }
    cluster_kwargs = {
            "n_workers" : 10,
            "threads_per_worker" : 1,
            "memory_limit":"3GB"
        }

    # -- Sea Ice Index v4.0 - Arctic -- #
    update_icechunk(
        file=ds_si_arctic,
        bucket=bucket,
        object_prefix="nsidc_sea_ice_index_v4_arctic_monthly",
        profile="noc_msm",
        append_dim='time',
        attrs=ds_si_arctic.attrs,
        branch=branch,
        commit_message="Updated NSIDC Sea Ice Index version 4 - Arctic.",
        dask_config_kwargs=config_kwargs,
        dask_cluster_kwargs=cluster_kwargs,
        )
    
    # -- Sea Ice Index v4.0 - Antarctic -- #
    update_icechunk(
        file=ds_si_antarctic,
        bucket=bucket,
        object_prefix="nsidc_sea_ice_index_v4_antarctic_monthly",
        profile="noc_msm",
        append_dim='time',
        attrs=ds_si_antarctic.attrs,
        branch=branch,
        commit_message="Updated NSIDC Sea Ice Index version 4 - Antarctic.",
        dask_config_kwargs=config_kwargs,
        dask_cluster_kwargs=cluster_kwargs,
        )

if __name__ == "__main__":
    main()
