"""
send_npd_eorca12_era5v1.py

Description:
This script writes NOC Near-Present Day output netCDF files
to a remote Icechunk repository in JASMIN cloud object storage.

Authors:
    - Ollie Tooth
"""
# === Import Dependencies === #
import argparse
import logging
import os

import xarray as xr
import zarr
from nemo_cookbook import NEMODataTree

from OceanDataStore import OceanDataCatalog
from OceanDataStore.cli import initialise_logging, send_to_icechunk, update_icechunk

logger = logging.getLogger(__name__)

# === Utility Functions === #
def add_ancillary_attrs(
    ds: xr.Dataset,
    grid_type: str="T"
    ) -> xr.Dataset:
    """
    Add attributes to NEMO model grid ancillary variables.

    Parameters
    ----------
    ds : xr.Dataset
        Input xarray.Dataset.
    grid_type : str, optional
        Type of NEMO grid to add ancillary attributes.
        Default is "T".

    Returns
    -------
    xr.Dataset
        xarray.Dataset with added ancillary variable attributes.
    """
    ugrid_type = grid_type.upper()
    lgrid_type = grid_type.lower()

    # Longitude:
    if f"glam{lgrid_type}." in ds:
        ds[f"glam{lgrid_type}."].encoding.update({"dtype": "float32"})
        ds[f"glam{lgrid_type}."].attrs["standard_name"] = "longitude"
        ds[f"glam{lgrid_type}."].attrs["long_name"] = f"Longitude of Ocean {ugrid_type}-Grid Points"
        ds[f"glam{lgrid_type}."].attrs["units"] = "degree_east"
    # Latitude:
    if f"gphit{lgrid_type}." in ds:
        ds[f"gphit{lgrid_type}."].encoding.update({"dtype": "float32"})
        ds[f"gphit{lgrid_type}."].attrs["standard_name"] = "latitude"
        ds[f"gphit{lgrid_type}."].attrs["long_name"] = f"Latitude of Ocean {ugrid_type}-Grid Points"
        ds[f"gphit{lgrid_type}."].attrs["units"] = "degree_north"
    # Depth:
    if f"depth{lgrid_type}." in ds:
        ds[f"depth{lgrid_type}."].encoding.update({"dtype": "float32"})
        ds[f"depth{lgrid_type}."].attrs["standard_name"] = "depth"
        ds[f"depth{lgrid_type}."].attrs["long_name"] = f"Depth of Ocean {ugrid_type}-Grid Points"
        ds[f"depth{lgrid_type}."].attrs["positive"] = "down"
        ds[f"depth{lgrid_type}."].attrs["units"] = "m"
    # Land-Sea Masks:
    if f"{lgrid_type}mask" in ds:
        ds[f"{lgrid_type}mask"].attrs["standard_name"] = "land_sea_mask"
        ds[f"{lgrid_type}mask"].attrs["long_name"] = f"Ocean {ugrid_type}-Grid Land-Sea Mask"
    if f"{lgrid_type}maskutil" in ds:
        ds[f"{lgrid_type}maskutil"].attrs["standard_name"] = "land_sea_unique_point_mask"
        ds[f"{lgrid_type}maskutil"].attrs["long_name"] = f"Ocean {ugrid_type}-Grid Land-Sea Unique Point Mask"
    # Grid Scale Factors:
    if f"e1{lgrid_type}" in ds:
        ds[f"e1{lgrid_type}"].attrs["standard_name"] = "cell_x_length"
        ds[f"e1{lgrid_type}"].attrs["long_name"] = f"Horizontal {ugrid_type}-Grid Scale Factor in X-Direction"
        ds[f"e1{lgrid_type}"].attrs["units"] = "m"
    if f"e2{lgrid_type}" in ds:
        ds[f"e2{lgrid_type}"].attrs["standard_name"] = "cell_y_length"
        ds[f"e2{lgrid_type}"].attrs["long_name"] = f"Horizontal {ugrid_type}-Grid Scale Factor in Y-Direction"
        ds[f"e2{lgrid_type}"].attrs["units"] = "m"
    if f"e3{lgrid_type}_0" in ds:
        ds[f"e3{lgrid_type}_0"].attrs["standard_name"] = "cell_thickness"
        ds[f"e3{lgrid_type}_0"].attrs["long_name"] = f"Reference Vertical {ugrid_type}-Grid Scale Factor in Z-Direction"
        ds[f"e3{lgrid_type}_0"].attrs["units"] = "m"

    return ds

# === Main Function === #
def main(profile: str = "noc_msm",
         datestr: str = "197601",
         group_list: list | None = None,
         mode: str = "send",
         exists: bool = False,
         source: str = "os"
         ) -> None:
    """
    Send NEMO output netCDF files to a material NEMODataTree
    stored in an Icechunk Repository in JASMIN OS.

    Parameters
    ----------
    profile : str
        Profile for JASMIN OS credentials.
    datestr : str, optional
        Date string of NEMO output netCDF files used
        to identify the specific files to send via "YYYY" or "YYYYMM".
        Default is "197601" -> 1976-01.
    group_list : list, optional
        List of NEMODataTree grid nodes to send to Icechunk Repository.
        Default is ["gridT", "gridU", "gridV", "gridW", "gridF"].
    mode : str, optional
        Mode of operation for writing data to Icechunk Repository.
        Options are "send" (default) or "update".
    exists : bool, optional
        Flag indicating whether the Icechunk Repository already exists.
        Default is False.
    source : str, optional
        Source of NEMO model output. Options are "os" for JASMIN cloud
        object store or "gws" for JASMIN AtlantiS GWS. Default is "os".

    Returns
    -------
    None
    """
    # === Initialize logging === #
    initialise_logging()

    # === Open NOC Near-Present Day domain configuration files === #
    # Define simulation output data directory:
    data_dir = "/gws/ssde/j25b/atlantis/NPD"
    ds_dom_parent = xr.open_dataset(f"{data_dir}/eORCA12/Domain/eORCA12_ERA5v1_domain_cfg_subbasin_masks.nc").squeeze(drop=True)

    logger.info("Completed: Opened NEMO parent domain_cfg files.")

    if source == "os":
        # Open NOC STAC Catalog:
        catalog = OceanDataCatalog(catalog_name="noc-stac")

    # === Open NOC Near-Present Day netCDF files === #
    # Scalar variables on NEMO T-points:
    gridT_vars = ['hfds', 'somxl010', 'so_abs', 'thetao_con', 'sos_abs', 'sowaflup', 'tos_con', 'zos']
    if source == "os":
        ds_gridT_2d = catalog.open_dataset(id="noc-npd-era5/npd-eorca12-era5v1/r1i1c1f1/T5d_3d")
        ds_gridT_3d = catalog.open_dataset(id="noc-npd-era5/npd-eorca12-era5v1/r1i1c1f1/T5d_4d")
        ds_gridT_parent = xr.merge([ds_gridT_2d, ds_gridT_3d], compat='no_conflicts')[gridT_vars]
        
    elif source == "gws":
        ds_gridT_parent = xr.open_mfdataset(f"{data_dir}/prepublished/eORCA12/2026/eORCA12_5d_grid_T_{datestr}*.nc",
                                            preprocess = lambda ds: ds[gridT_vars],
                                            data_vars="all",
                                            chunks={}
                                            )
    # Pre-Processing:
    ds_gridT_parent = (ds_gridT_parent
                .rename({"somxl010": "mlotst", "sowaflup": "wfo"})
                .drop_vars(["time_centered"])
                )

    # Sea Ice variables on NEMO T-points:
    icemod_vars = ["siconc", "sivolu"]
    if source == "os":
        ds_icemod_parent = catalog.open_dataset(id="noc-npd-era5/npd-eorca12-era5v1/r1i1c1f1/I5d_3d",
                                                variable_names=icemod_vars
                                                )
    elif source == "gws":
        ds_icemod_parent = xr.open_mfdataset(f"{data_dir}/prepublished/eORCA12/2026/eORCA12_5d_icemod_{datestr}*.nc",
                                             preprocess = lambda ds: ds[icemod_vars],
                                             data_vars="all",
                                             chunks={}
                                             )
    # Pre-Processing:
    ds_icemod_parent = (ds_icemod_parent
                .rename({"sivolu": "sithick"})
                .drop_vars(["time_centered"])
                )

    logger.info("Completed: Opened NEMO gridT & icemod 5d netCDF files.")

    # Vector variables on NEMO U-points:
    gridU_vars = ["uo"]
    if source == "os":
        ds_gridU_parent = catalog.open_dataset(id="noc-npd-era5/npd-eorca12-era5v1/r1i1c1f1/U5d_4d")

    elif source == "gws":
        ds_gridU_parent = xr.open_mfdataset(f"{data_dir}/prepublished/eORCA12/2026/eORCA12_5d_grid_U_{datestr}*.nc",
                                            preprocess = lambda ds: ds[gridU_vars],
                                            data_vars="all",
                                            chunks={}
                                            )
    # Pre-Processing:
    ds_gridU_parent = ds_gridU_parent.drop_vars(["time_centered"])

    logger.info("Completed: Opened NEMO gridU 5d netCDF files.")

    # Vector variables on NEMO V-points:
    gridV_vars = ["vo"]
    if source == "os":
        ds_gridV_parent = catalog.open_dataset(id="noc-npd-era5/npd-eorca12-era5v1/r1i1c1f1/V5d_4d")

    elif source == "gws":
        ds_gridV_parent = xr.open_mfdataset(f"{data_dir}/prepublished/eORCA12/2026/eORCA12_5d_grid_V_{datestr}*.nc",
                                            preprocess = lambda ds: ds[gridV_vars],
                                            data_vars="all",
                                            chunks={}
                                            )
    # Pre-Processing:
    ds_gridV_parent = ds_gridV_parent.drop_vars(["time_centered"])

    logger.info("Completed: Opened NEMO gridV 5d netCDF files.")

    # === Create NEMODataTree from NEMO model datasets === #
    # Define datasets dictionary for NEMODataTree:
    if datestr == "197":
        time_slice = slice("1976-01-01", "1979-12-31")
    elif datestr == "198":
        time_slice = slice("1980-01-01", "1989-12-31")
    elif datestr == "199":
        time_slice = slice("1990-01-01", "1999-12-31")
    elif datestr == "200":
        time_slice = slice("2000-01-01", "2009-12-31")
    elif datestr == "201":
        time_slice = slice("2010-01-01", "2019-12-31")
    elif datestr == "202":
        time_slice = slice("2020-01-01", "2026-12-31")
    elif datestr == "19":
        time_slice = slice("1976-01-01", "1999-12-31")
    elif datestr == "20":
        time_slice = slice("2000-01-01", "2026-12-31")
    else:
        time_slice = slice("2026-04-01", None)

    datasets = {"parent": {"domain": ds_dom_parent,
                           "gridT": ds_gridT_parent.sel(time_counter=time_slice),
                           "icemod": ds_icemod_parent.sel(time_counter=time_slice),
                           "gridU": ds_gridU_parent.sel(time_counter=time_slice),
                           "gridV": ds_gridV_parent.sel(time_counter=time_slice),
                           },
                }

    # Create NEMODataTree - building land-sea masks on-the-fly:
    nemo = NEMODataTree.from_datasets(datasets=datasets,
                                      nests=None,
                                      iperio=True,
                                      nftype="T",
                                      vco_ref=False,
                                      read_mask=True
                                      )

    # CF-Compliant variable attributes:
    nemo["gridT"]["tos_con"].attrs["long_name"] = "Sea Surface Conservative Temperature"
    nemo["gridT"]["sos_abs"].attrs["long_name"] = "Sea Surface Absolute Salinity"
    nemo["gridT"]["hfds"].attrs["long_name"] = "Total Downward Heat Flux at Sea Surface"
    nemo["gridT"]["wfo"].attrs["long_name"] = "Net Upward Water Flux at Sea Surface"
    nemo["gridT"]["thetao_con"].attrs["long_name"] = "Sea Water Conservative Temperature"
    nemo["gridT"]["so_abs"].attrs["long_name"] = "Sea Water Absolute Salinity"
    nemo["gridT"]["siconc"].attrs["long_name"] = "Sea Ice Area Fraction"
    nemo["gridT"]["sithick"].attrs["long_name"] = "Sea Ice Thickness Derived From Sea Ice Volume per Unit Area"
    nemo["gridU"]["uo"].attrs["long_name"] = "Sea Water Velocity along X-Axis"
    nemo["gridV"]["vo"].attrs["long_name"] = "Sea Water Velocity along Y-Axis"
    
    logger.info("Completed: Created NEMODataTree from NEMO model datasets for 5d data.")

    # === Write NEMODataTree to Icechunk Repository === #
    bucket = "npd-eorca12-era5v1"
    prefix = "eorca12-era5v1-5d"
    variable_commits = True
    if source == "os":
        config_kwargs = {
                "temporary_directory":f"{os.getcwd()}/5d/",
                "local_directory":f"{os.getcwd()}/5d/"
            }
        cluster_kwargs = {
                "n_workers" : 20,
                "threads_per_worker" : 1,
                "memory_limit":"8GB"
            }
    else:
        config_kwargs = None
        cluster_kwargs = None

    if group_list is None:
        group_list = ["gridT", "gridU", "gridV", "gridW", "gridF"]

    for group in group_list:
        logger.info(f"In Progress: Sending {group} to Icechunk Repository: {bucket}/{prefix}")
        # Extract NEMODataTree grid node as xarray.Dataset:
        ds = add_ancillary_attrs(nemo[group].to_dataset(), grid_type=group[-1])

        # Update variable encodings:
        blosccodec = zarr.codecs.BloscCodec(cname="zstd", clevel=3, shuffle="shuffle")
        for var in list(ds.data_vars) + list(ds.coords):
            # Set variable compression:
            ds[var].encoding.clear()
            ds[var].encoding['compressors'] = [blosccodec]

            # Rechunking by variable dimensionality:
            if ds[var].dims == ("j", "i"):
                ds[var] = ds[var].chunk({"j": 1803, "i": 2160})
            elif ds[var].dims == ("time_counter", "j", "i"):
                ds[var] = ds[var].chunk({"time_counter": 1, "j": 1803, "i": 2160})
            elif ds[var].dims == ("time_counter", "ncatice", "j", "i"):
                ds[var] = ds[var].chunk({"time_counter": 1, "ncatice": 5, "j": 1803, "i": 2160})
            elif ds[var].dims == ("time_counter", "k", "j", "i"):
                ds[var] = ds[var].chunk({"time_counter": 1, "k": 3, "j": 1803, "i": 2160})

        # Remove Dataset global attributes:
        ds.attrs.clear()

        # Define commit message for Icechunk Repository:
        commit_message = f"Added NOC Near-Present Day eORCA12 {group} 5d."

        # Send xarray.Dataset to Icechunk Repository:
        if mode == "send":
            send_to_icechunk(
                file=ds,
                bucket=bucket,
                object_prefix=prefix,
                profile=profile,
                exists=exists,
                group=group,
                variables=None,
                append_dim='time_counter',
                grid_filepath=None,
                update_coords=None,
                rechunk=None,
                attrs=None,
                branch="main",
                commit_message=commit_message,
                variable_commits=variable_commits,
                dask_config_kwargs=config_kwargs,
                dask_cluster_kwargs=cluster_kwargs,
                icechunk_config=None,
                )

        # Update existing xarray.Dataset in Icechunk Repository:
        elif mode == "update":
            update_icechunk(
                file=ds,
                bucket=bucket,
                object_prefix=prefix,
                profile=profile,
                group=group,
                variables=None,
                append_dim='time_counter',
                grid_filepath=None,
                update_coords=None,
                rechunk=None,
                attrs=None,
                branch="main",
                commit_message=commit_message,
                dask_config_kwargs=config_kwargs,
                dask_cluster_kwargs=cluster_kwargs,
                icechunk_config=None,
                )
        
        # Update exists flag to True following first NEMODataTree grid node:
        if (mode == "send") and (exists is False):
            exists = True
        logger.info(f"Completed: Sent {group} to Icechunk Repository: {bucket}/{prefix}")


if __name__ == "__main__":
    # =========== INPUTS =========== #
    parser = argparse.ArgumentParser(
        description="Send NEMO output netCDF files to NEMODataTree stored in an Icechunk Repository in JASMIN OS."
    )
    parser.add_argument(
        "--profile",
        type=str,
        default="noc_msm",
        help="Profile for JASMIN OS credentials",
    )
    parser.add_argument(
        "--datestr",
        type=str,
        default="1976",
        help="Date string of the output dataset in 'YYYY' or 'YYYYMM' format",
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="send",
        help="Mode of operation: 'send' or 'update'",
    )
    parser.add_argument(
        "--exists",
        action="store_true",
        help="Flag indicating whether the Icechunk Repository already exists",
    )
    parser.add_argument(
        "--group_list",
        type=str,
        nargs="+",
        default=["gridT", "gridU", "gridV", "gridW", "gridF"],
        help="List of NEMODataTree grid nodes to send to Icechunk Repository",
    )
    parser.add_argument(
        "--source",
        type=str,
        default="os",
        help="Source of NEMO model output: 'os' for JASMIN cloud object store or 'gws' for JASMIN AtlantiS GWS",
    )

    # Parse command-line arguments
    args = parser.parse_args()

    # =========== MAIN =========== #
    main(profile=args.profile,
         datestr=args.datestr,
         group_list=args.group_list,
         mode=args.mode,
         exists=args.exists,
         source=args.source,
         )
