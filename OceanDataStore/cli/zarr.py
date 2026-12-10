# ===================================================================
# Copyright 2026 National Oceanography Centre
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#  http://www.apache.org/licenses/LICENSE-2.0.
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
# implied. See the License for the specific language governing
# permissions and limitations under the License.
# ===================================================================
"""
zarr.py

Description:
This module defines functions to send and update data in Zarr stores in
cloud object storage.

Authors:
    - Ollie Tooth
"""

import logging
import warnings
from typing import Any

import dask
import xarray as xr
from dask.distributed import Client, LocalCluster

from OceanDataStore.cli.exceptions import (
    AppendDimensionError,
    DimensionNotFound,
    DimensionSizeError,
    ObjectNotFound,
)
from OceanDataStore.cli.object_store import ObjectStoreS3
from OceanDataStore.cli.utils import (
    CaptureWarningsPlugin,
    CloseClientSessionPlugin,
    Timer,
    _check_chunk_sizes,
    _get_append_dim_overlap,
    _preprocess_dataset,
)

logger = logging.getLogger(__name__)


# ======== Define Zarr Validation Functions ======== #
def _validate_inputs(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None,
    profile: str | None,
    from_env: bool,
    variables: list[str] | None,
    append_dim: str,
    grid_filepath: str | None,
    update_coords: dict[str, str] | None,
    rechunk: dict[str, int] | None,
    attrs: dict[str, Any] | None,
    parallel: bool,
    zarr_version: int,
) -> None:
    """
    Validate the types of the inputs used to send or update a Zarr store.

    See ``send_to_zarr`` for a description of the parameters.

    Raises
    ------
    TypeError
        If any input has an invalid type.
    """
    if not isinstance(file, (list, str, xr.Dataset)):
        raise TypeError("file must be a list of strings, a string, or an xarray.Dataset.")
    if not isinstance(bucket, str):
        raise TypeError("bucket must be a string.")
    if not isinstance(object_prefix, str):
        raise TypeError("object_prefix must be a string.")
    if (credentials_file is not None) and (not isinstance(credentials_file, str)):
        raise TypeError("credentials_file must be a string.")
    if (profile is not None) and (not isinstance(profile, str)):
        raise TypeError("profile must be a string.")
    if not isinstance(from_env, bool):
        raise TypeError("from_env must be a boolean.")
    if variables is not None and (
        not isinstance(variables, list) or not all(isinstance(var, str) for var in variables)
    ):
        raise TypeError("variables must be a list of strings.")
    if not isinstance(append_dim, str):
        raise TypeError("append_dim must be a string.")
    if (grid_filepath is not None) and (not isinstance(grid_filepath, str)):
        raise TypeError("grid_filepath must be a string.")
    if (update_coords is not None) and (not isinstance(update_coords, dict)):
        raise TypeError("update_coords must be a dictionary.")
    if (rechunk is not None) and (not isinstance(rechunk, dict)):
        raise TypeError("rechunk must be a dictionary.")
    if (attrs is not None) and (not isinstance(attrs, dict)):
        raise TypeError("attrs must be a dictionary.")
    if not isinstance(parallel, bool):
        raise TypeError("parallel must be a boolean.")
    if not isinstance(zarr_version, int):
        raise TypeError("zarr_version must be an integer.")


def _check_zarr_store(obj_store: ObjectStoreS3, url: str) -> bool:
    """
    Check if a Zarr store exists at a specified URL path.

    Parameters
    ----------
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.

    Returns
    -------
    bool
        True if the store exists, False otherwise.
    """
    return obj_store.exists(url.replace("s3://", ""))


def _check_zarr_compatibility(
    data: xr.DataArray | xr.Dataset,
    obj_store: ObjectStoreS3,
    url: str,
    append_dim: str = "time_counter",
    rechunk: dict[str, int] | None = None,
    version: int = 3,
) -> None:
    """
    Check compatibility of data to update an existing Zarr store.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data used to update the existing Zarr store.
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.
    append_dim : str, default "time_counter"
        Dimension along which data is appended to the Zarr store.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to requested chunk sizes.
    version : int, default 3
        Zarr format version of the store.

    Raises
    ------
    ObjectNotFound
        If no store exists at ``url``.
    FileNotFoundError
        If the store cannot be opened with the given Zarr format version.
    DimensionSizeError
        If a non-append dimension differs in size from the store.
    DimensionNotFound
        If a non-append dimension is missing from the store.
    AppendDimensionError
        If ``data`` starts before the store along ``append_dim``.
    ChunkSizeError
        If ``rechunk`` differs from the store chunks.
    """
    # 1. Check if the object exists:
    if not _check_zarr_store(obj_store=obj_store, url=url):
        raise ObjectNotFound(object_name=url)

    # 2. Check Zarr store compatibility:
    try:
        ds_store = xr.open_zarr(
            store=url,
            storage_options=obj_store.get_storage_options(set_async=True),
            zarr_format=version,
        )
    except FileNotFoundError as e:
        raise FileNotFoundError(f"zarr version {version} is not compatible with the store: {e}") from e

    # 3. Check if core dimensions exist & sizes are compatible:
    dims_data = {dim: data.sizes[dim] for dim in data.dims if dim != append_dim}
    for dim, value in dims_data.items():
        if dim in ds_store.dims:
            if value != ds_store.sizes[dim]:
                raise DimensionSizeError(dim=dim, size=value, expected_size=ds_store.sizes[dim])
        else:
            raise DimensionNotFound(dim=dim, object_name=url)

    # 4. Check if append dimension values are compatible:
    if data[append_dim][0] < ds_store[append_dim][0]:
        raise AppendDimensionError(dim=append_dim)

    # 5. Check if specified chunks are compatible:
    _check_chunk_sizes(ds_store=ds_store, rechunk=rechunk)


# ======== Define Zarr Writer Functions ======== #
def _write_to_zarr(
    data: xr.DataArray | xr.Dataset,
    obj_store: ObjectStoreS3,
    url: str,
    version: int = 3,
) -> None:
    """
    Write data to a new Zarr store in object storage.

    If a store already exists at ``url``, writing is skipped.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data to write to the Zarr store.
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.
    version : int, default 3
        Zarr format version of the store.
    """
    # Convert DataArrays to Datasets:
    if isinstance(data, xr.DataArray):
        var = data.name
        data = data.to_dataset()
    else:
        var = None

    if _check_zarr_store(obj_store=obj_store, url=url):
        logger.info("Skipping Variable: Store already exists at %s", url)
    else:
        with Timer(action="send", dest=url, var=var), warnings.catch_warnings():
            # Catch consolidated metadata warnings:
            warnings.simplefilter(action="ignore", category=UserWarning)
            data.to_zarr(
                store=url,
                storage_options=obj_store.get_storage_options(set_async=True),
                mode="w",
                zarr_format=version,
            )


def _append_to_zarr(
    data: xr.DataArray | xr.Dataset,
    obj_store: ObjectStoreS3,
    url: str,
    append_dim: str = "time_counter",
    version: int = 3,
) -> None:
    """
    Append data to an existing Zarr store in object storage.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data to append to the existing Zarr store.
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.
    append_dim : str, default "time_counter"
        Dimension along which to append data.
    version : int, default 3
        Zarr format version of the store.
    """
    with Timer(action="append", dest=url), warnings.catch_warnings():
        # Catch consolidated metadata warnings:
        warnings.simplefilter(action="ignore", category=UserWarning)
        data.to_zarr(
            store=url,
            storage_options=obj_store.get_storage_options(set_async=True),
            append_dim=append_dim,
            zarr_format=version,
        )


def _replace_in_zarr(
    data: xr.Dataset,
    obj_store: ObjectStoreS3,
    url: str,
    region: dict[str, slice],
    version: int = 3,
    attrs: dict[str, Any] | None = None,
) -> None:
    """
    Replace a region of an existing Zarr store in object storage.

    Variables which do not include the region dimension are dropped
    before writing. Region writes do not update global attributes, so
    ``attrs`` (if given) are written afterwards.

    Parameters
    ----------
    data : xarray.Dataset
        Data used to replace values in the existing Zarr store.
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.
    region : dict[str, slice]
        Mapping of the append dimension name to the index slice of the
        Zarr store to replace.
    version : int, default 3
        Zarr format version of the store.
    attrs : dict[str, Any] | None, default None
        Global attributes which replace those of the Zarr store. If None,
        global attributes are unchanged.
    """
    # Drop variables w/o append dimension:
    append_dim = next(iter(region.keys()))
    drop_list = [var for var in data.variables if append_dim not in data[var].dims]
    data = data.drop_vars(drop_list)

    with Timer(action="replace", dest=url), warnings.catch_warnings():
        # Catch consolidated metadata warnings:
        warnings.simplefilter(action="ignore", category=UserWarning)
        data.to_zarr(
            store=url,
            storage_options=obj_store.get_storage_options(set_async=True),
            region=region,
            zarr_format=version,
        )
        if attrs is not None:
            # Writing an empty Dataset in append mode replaces store attributes only:
            xr.Dataset(attrs=attrs).to_zarr(
                store=url,
                storage_options=obj_store.get_storage_options(set_async=True),
                mode="a",
                zarr_format=version,
            )


def _update_zarr_store(
    data: xr.Dataset,
    obj_store: ObjectStoreS3,
    url: str,
    append_dim: str = "time_counter",
    rechunk: dict[str, int] | None = None,
    version: int = 3,
    attrs: dict[str, Any] | None = None,
) -> None:
    """
    Update an existing Zarr store by replacing and/or appending values.

    Source and target values along ``append_dim`` must be strictly
    increasing. Source values less than or equal to the final target value
    must match a contiguous run of target values exactly and are replaced.
    Remaining source values are appended.

    Global attributes of the Zarr store are preserved: the global
    attributes of ``data`` are ignored and ``attrs`` (if given) are
    added to / overwrite the existing store attributes.

    Parameters
    ----------
    data : xarray.Dataset
        Data used to update the existing Zarr store.
    obj_store : ObjectStoreS3
        Object store filesystem.
    url : str
        URL path to Zarr store.
    append_dim : str, default "time_counter"
        Dimension along which to replace and/or append data.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to requested chunk sizes.
    version : int, default 3
        Zarr format version of the store.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to / overwrite in the Zarr store.

    Raises
    ------
    AppendDimensionOrderError
        If source or target values along ``append_dim`` are not strictly
        increasing.
    AppendDimensionSizeError
        If overlapping source values do not match a contiguous run of
        store values.
    """
    # Check source Dataset compatibility with existing store:
    _check_zarr_compatibility(
        data=data,
        obj_store=obj_store,
        url=url,
        append_dim=append_dim,
        rechunk=rechunk,
        version=version,
    )
    logger.info("Passed Compatibility Checks for store %s", url)

    ds_target = xr.open_zarr(
        store=url,
        storage_options=obj_store.get_storage_options(set_async=True),
        zarr_format=version,
    )

    # Preserve target global attributes (appending replaces store attributes):
    ds_source = data.copy()
    ds_source.attrs = {**ds_target.attrs, **(attrs or {})}

    # Extract source & target append dimension values:
    target_append_dim = ds_target[append_dim].values
    source_append_dim = ds_source[append_dim].values

    # Determine overlap between source & target append dimensions:
    target_start, n_overlap = _get_append_dim_overlap(
        source=source_append_dim, target=target_append_dim, append_dim=append_dim, dest=url
    )
    has_append = n_overlap < source_append_dim.size

    # 1. Replace overlapping values in target store:
    if n_overlap > 0:
        logger.info(
            "Updating %s along %s from %s to %s.",
            url,
            append_dim,
            source_append_dim[0],
            source_append_dim[n_overlap - 1],
        )
        _replace_in_zarr(
            data=ds_source.isel({append_dim: slice(0, n_overlap)}),
            obj_store=obj_store,
            url=url,
            region={append_dim: slice(target_start, target_start + n_overlap)},
            version=version,
            # Region writes skip attributes -> write explicitly if no append follows:
            attrs=ds_source.attrs if (attrs and not has_append) else None,
        )

    # 2. Append remaining source values to target store:
    if has_append:
        logger.info(
            "Appending to %s along %s from %s to %s.",
            url,
            append_dim,
            source_append_dim[n_overlap],
            source_append_dim[-1],
        )
        _append_to_zarr(
            data=ds_source.isel({append_dim: slice(n_overlap, None)}),
            obj_store=obj_store,
            url=url,
            append_dim=append_dim,
            version=version,
        )


def _send_to_zarr(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    variables: list[str] | None = None,
    append_dim: str = "time_counter",
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    parallel: bool = False,
    zarr_version: int = 3,
) -> None:
    """
    Write data to a new Zarr store in object storage.

    See ``send_to_zarr`` for a description of the parameters.
    ``parallel`` determines whether files are opened and preprocessed
    in parallel using ``dask.delayed``.
    """
    _validate_inputs(
        file=file,
        bucket=bucket,
        object_prefix=object_prefix,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
        variables=variables,
        append_dim=append_dim,
        grid_filepath=grid_filepath,
        update_coords=update_coords,
        rechunk=rechunk,
        attrs=attrs,
        parallel=parallel,
        zarr_version=zarr_version,
    )

    # === Initialise Synchronous Object Store === #
    obj_store = ObjectStoreS3(
        anon=False,
        asynchronous=False,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
    )

    # === Preprocess Data === #
    ds_filepath = _preprocess_dataset(
        file=file,
        rechunk=rechunk,
        append_dim=append_dim,
        update_coords=update_coords,
        grid_filepath=grid_filepath,
        attrs=attrs,
        parallel=parallel,
    )
    if variables is None:
        variables = list(ds_filepath.data_vars)

    # === Send Dataset to Zarr store === #
    url = f"s3://{bucket}/{object_prefix}"
    logger.info("Sending Dataset to %s", url)
    _write_to_zarr(
        data=ds_filepath[variables],
        obj_store=obj_store,
        url=url,
        version=zarr_version,
    )

    # Release resources to avoid memory leaks:
    ds_filepath.close()


def _update_zarr(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    append_dim: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    variables: list[str] | None = None,
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    parallel: bool = False,
    zarr_version: int = 3,
) -> None:
    """
    Update an existing Zarr store in object storage.

    See ``update_zarr`` for a description of the parameters.
    ``parallel`` determines whether files are opened and preprocessed
    in parallel using ``dask.delayed``.
    """
    _validate_inputs(
        file=file,
        bucket=bucket,
        object_prefix=object_prefix,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
        variables=variables,
        append_dim=append_dim,
        grid_filepath=grid_filepath,
        update_coords=update_coords,
        rechunk=rechunk,
        attrs=attrs,
        parallel=parallel,
        zarr_version=zarr_version,
    )

    # === Initialise Synchronous Object Store === #
    obj_store = ObjectStoreS3(
        anon=False,
        asynchronous=False,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
    )

    # === Preprocess Data === #
    ds_filepath = _preprocess_dataset(
        file=file,
        rechunk=rechunk,
        append_dim=append_dim,
        update_coords=update_coords,
        grid_filepath=grid_filepath,
        attrs=attrs,
        parallel=parallel,
    )

    if variables is None:
        variables = list(ds_filepath.data_vars)
    # Consider variables with append dimension only:
    variables = [var for var in variables if append_dim in ds_filepath[var].dims]
    if len(variables) == 0:
        raise ValueError(f"No variables to update: no selected variables include append dimension {append_dim}.")

    # === Update Existing Zarr store === #
    url = f"s3://{bucket}/{object_prefix}"
    logger.info("Updating Dataset at %s", url)
    _update_zarr_store(
        data=ds_filepath[variables],
        obj_store=obj_store,
        url=url,
        append_dim=append_dim,
        rechunk=rechunk,
        version=zarr_version,
        attrs=attrs,
    )

    # Release resources to avoid memory leaks:
    ds_filepath.close()


# ============ Define Public Functions ============ #
def send_to_zarr(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    variables: list[str] | None = None,
    append_dim: str | None = None,
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    client: Client | None = None,
    dask_config_kwargs: dict[str, Any] | None = None,
    dask_cluster_kwargs: dict[str, Any] | None = None,
    zarr_version: int = 3,
) -> None:
    """
    Write data to a new Zarr store in object storage.

    Optionally uses an existing dask Client or a new dask LocalCluster to
    open, preprocess and write data. If a store already exists at the
    destination, writing is skipped.

    Parameters
    ----------
    file : list[str] | str | xarray.Dataset
        Glob pattern, filepath or list of filepaths to netCDF file(s).
        Users can also pass a single xarray.Dataset directly.
    bucket : str
        Name of the bucket in the object store. Bucket names can contain only
        lowercase letters, numbers, dots (.), and hyphens (-).
    object_prefix : str
        Prefix of the Zarr store in the bucket.
    credentials_file : str | None, default None
        Path to the AWS-style credentials file. If None, the file given by
        ``AWS_SHARED_CREDENTIALS_FILE`` is used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile of the credentials file to read. If None, ``default`` is used.
    from_env : bool, default False
        Whether to read credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.
    variables : list[str] | None, default None
        Variables to send. If None, all data variables will be sent.
    append_dim : str | None, default None
        Name of the dimension along which to concatenate multi-file
        datasets. If None, 'time_counter' is used.
    grid_filepath : str | None, default None
        Path to the model grid file used to update coordinate variables.
    update_coords : dict[str, str] | None, default None
        Mapping of dataset coordinate variable names to model grid file
        variable names used to update coordinates.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to chunk sizes. If None, on-disk
        chunks are used.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to the dataset.
    client : dask.distributed.Client | None, default None
        Existing dask Client. Note that this client is shut down on completion.
    dask_config_kwargs : dict[str, Any] | None, default None
        Dask configuration settings passed to ``dask.config.set()``.
        Ignored if ``client`` is provided.
    dask_cluster_kwargs : dict[str, Any] | None, default None
        Keyword arguments passed to ``dask.distributed.LocalCluster()``.
        Ignored if ``client`` is provided. If both are None, dask is not
        used to parallelise the workflow.
    zarr_version : int, default 3
        Zarr format version of the store (2 or 3).

    Raises
    ------
    TypeError
        If any input has an invalid type.
    ValueError
        If a filepath does not have a .nc extension or ``update_coords``
        is given without ``grid_filepath``.
    FileNotFoundError
        If a glob pattern matches no files.
    """
    # === Default Arguments === #
    if append_dim is None:
        append_dim = "time_counter"

    send_kwargs = {
        "file": file,
        "bucket": bucket,
        "object_prefix": object_prefix,
        "credentials_file": credentials_file,
        "profile": profile,
        "from_env": from_env,
        "variables": variables,
        "append_dim": append_dim,
        "grid_filepath": grid_filepath,
        "update_coords": update_coords,
        "rechunk": rechunk,
        "attrs": attrs,
        "zarr_version": zarr_version,
    }

    if client is not None:
        # === Send to Zarr store with existing Dask Client === #
        logger.info("Using existing Dask Cluster @ Client: %s", client.dashboard_link)
        # Register plugins: capture UserWarnings when rechunking data & close aiohttp.ClientSessions:
        client.register_plugin(CaptureWarningsPlugin())
        client.register_plugin(CloseClientSessionPlugin())

        _send_to_zarr(**send_kwargs, parallel=True)

        client.shutdown()
        logger.info("Existing Dask Client has been shutdown.")

    elif dask_cluster_kwargs is not None:
        # === Send to Zarr store with Dask === #
        if dask_config_kwargs is not None:
            dask.config.set(dask_config_kwargs)
            logger.info("Updated dask configuration settings.")

        with LocalCluster(**dask_cluster_kwargs) as cluster, Client(cluster) as local_client:
            logger.info(
                "Created LocalCluster with %s workers @ Client: %s",
                dask_cluster_kwargs.get("n_workers"),
                local_client.dashboard_link,
            )
            # Register plugins: capture UserWarnings when rechunking data & close aiohttp.ClientSessions:
            local_client.register_plugin(CaptureWarningsPlugin())
            local_client.register_plugin(CloseClientSessionPlugin())

            _send_to_zarr(**send_kwargs, parallel=True)

        logger.info("Dask Cluster has been shutdown.")

    else:
        # === Send to Zarr store without Dask === #
        _send_to_zarr(**send_kwargs, parallel=False)


def update_zarr(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    variables: list[str] | None = None,
    append_dim: str | None = None,
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    client: Client | None = None,
    dask_config_kwargs: dict[str, Any] | None = None,
    dask_cluster_kwargs: dict[str, Any] | None = None,
    zarr_version: int = 3,
) -> None:
    """
    Update data in an existing Zarr store in object storage.

    Source and store values along ``append_dim`` must be strictly
    increasing. Source values overlapping the store along ``append_dim``
    must match a contiguous run of store values and are replaced;
    remaining values are appended.

    Only variables including ``append_dim`` are updated. Global attributes
    of the store are preserved (global attributes of the source files are
    ignored); ``attrs`` are added to / overwrite them.

    Parameters
    ----------
    file : list[str] | str | xarray.Dataset
        Glob pattern, filepath or list of filepaths to netCDF file(s).
        Users can also pass a single xarray.Dataset directly.
    bucket : str
        Name of the bucket in the object store. Bucket names can contain only
        lowercase letters, numbers, dots (.), and hyphens (-).
    object_prefix : str
        Prefix of the Zarr store in the bucket.
    credentials_file : str | None, default None
        Path to the AWS-style credentials file. If None, the file given by
        ``AWS_SHARED_CREDENTIALS_FILE`` is used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile of the credentials file to read. If None, ``default`` is used.
    from_env : bool, default False
        Whether to read credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.
    variables : list[str] | None, default None
        Variables to update. If None, all data variables including
        ``append_dim`` will be updated.
    append_dim : str | None, default None
        Name of the dimension along which to replace and/or append data.
        If None, 'time_counter' is used.
    grid_filepath : str | None, default None
        Path to the model grid file used to update coordinate variables.
    update_coords : dict[str, str] | None, default None
        Mapping of dataset coordinate variable names to model grid file
        variable names used to update coordinates.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to chunk sizes. Must be consistent
        with the chunks of the existing store.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to / overwrite in the existing store.
    client : dask.distributed.Client | None, default None
        Existing dask Client. Note that this client is shut down on completion.
    dask_config_kwargs : dict[str, Any] | None, default None
        Dask configuration settings passed to ``dask.config.set()``.
        Ignored if ``client`` is provided.
    dask_cluster_kwargs : dict[str, Any] | None, default None
        Keyword arguments passed to ``dask.distributed.LocalCluster()``.
        Ignored if ``client`` is provided. If both are None, dask is not
        used to parallelise the workflow.
    zarr_version : int, default 3
        Zarr format version of the store (2 or 3).

    Raises
    ------
    ObjectNotFound
        If no store exists at the destination.
    ValueError
        If none of the selected variables include ``append_dim``.
    DimensionSizeError
        If a non-append dimension differs in size from the store.
    DimensionNotFound
        If a non-append dimension is missing from the store.
    AppendDimensionError
        If the source data starts before the store along ``append_dim``.
    AppendDimensionOrderError
        If source or store values along ``append_dim`` are not strictly
        increasing.
    AppendDimensionSizeError
        If overlapping source values do not match a contiguous run of
        store values.
    ChunkSizeError
        If ``rechunk`` differs from the store chunks.
    """
    # === Default Arguments === #
    if append_dim is None:
        append_dim = "time_counter"

    update_kwargs = {
        "file": file,
        "bucket": bucket,
        "object_prefix": object_prefix,
        "credentials_file": credentials_file,
        "profile": profile,
        "from_env": from_env,
        "variables": variables,
        "append_dim": append_dim,
        "grid_filepath": grid_filepath,
        "update_coords": update_coords,
        "rechunk": rechunk,
        "attrs": attrs,
        "zarr_version": zarr_version,
    }

    if client is not None:
        # === Update Zarr store with existing Dask Client === #
        logger.info("Using existing Dask Cluster @ Client: %s", client.dashboard_link)
        # Register plugins: capture UserWarnings when rechunking data & close aiohttp.ClientSessions:
        client.register_plugin(CaptureWarningsPlugin())
        client.register_plugin(CloseClientSessionPlugin())

        _update_zarr(**update_kwargs, parallel=True)

        client.shutdown()
        logger.info("Existing Dask Client has been shutdown.")

    elif dask_cluster_kwargs is not None:
        # === Update Zarr store with Dask === #
        if dask_config_kwargs is not None:
            dask.config.set(dask_config_kwargs)
            logger.info("Updated dask configuration settings.")

        with LocalCluster(**dask_cluster_kwargs) as cluster, Client(cluster) as local_client:
            logger.info(
                "Created LocalCluster with %s workers @ Client: %s",
                dask_cluster_kwargs.get("n_workers"),
                local_client.dashboard_link,
            )
            # Register plugins: capture UserWarnings when rechunking data & close aiohttp.ClientSessions:
            local_client.register_plugin(CaptureWarningsPlugin())
            local_client.register_plugin(CloseClientSessionPlugin())

            _update_zarr(**update_kwargs, parallel=True)

        logger.info("Dask Cluster has been shutdown.")

    else:
        # === Update Zarr store without Dask === #
        _update_zarr(**update_kwargs, parallel=False)
