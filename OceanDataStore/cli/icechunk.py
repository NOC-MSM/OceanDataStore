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
icechunk.py

Description:
This module defines the functions to send and update Icechunk repositories
in object storage.

Authors:
    - Ollie Tooth
"""

import copy
import logging
from typing import Any

import dask
import icechunk
import icechunk.xarray as icechunk_xr
import xarray as xr
from dask.distributed import Client, LocalCluster

from OceanDataStore.cli.exceptions import (
    AppendDimensionError,
    DimensionNotFound,
    DimensionSizeError,
)
from OceanDataStore.cli.object_store import DEFAULT_ICECHUNK_CONFIG, ObjectStoreS3
from OceanDataStore.cli.utils import (
    CaptureWarningsPlugin,
    Timer,
    _check_chunk_sizes,
    _get_append_dim_overlap,
    _preprocess_dataset,
)

logger = logging.getLogger(__name__)


# ======== Define Icechunk Validation Functions ======== #
def _check_icechunk_compatibility(
    data: xr.DataArray | xr.Dataset,
    dest: str,
    repo: icechunk.Repository,
    branch: str,
    append_dim: str,
    rechunk: dict[str, int] | None,
    group: str | None = None,
) -> None:
    """
    Check compatibility of data to update an existing IcechunkStore.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data used to update the existing IcechunkStore.
    dest : str
        Path to Icechunk repository in the object store.
    repo : icechunk.Repository
        Icechunk repository containing the IcechunkStore.
    branch : str
        Branch of the Icechunk repository to read.
    append_dim : str
        Dimension along which data is appended to the IcechunkStore.
    rechunk : dict[str, int] | None
        Mapping of dimension names to requested chunk sizes.
    group : str | None, default None
        Group in IcechunkStore to update.

    Raises
    ------
    FileNotFoundError
        If the IcechunkStore (group) does not exist on the branch.
    DimensionSizeError
        If a non-append dimension differs in size from the IcechunkStore.
    DimensionNotFound
        If a non-append dimension is missing from the IcechunkStore.
    AppendDimensionError
        If ``data`` starts before the IcechunkStore along ``append_dim``.
    ChunkSizeError
        If ``rechunk`` differs from the IcechunkStore chunks.
    """
    # === Initialise IcechunkStore from session === #
    store = repo.readonly_session(branch=branch).store

    # 1. Check if IcechunkStore exists:
    try:
        ds_store = xr.open_zarr(store, group=group, consolidated=False)
    except FileNotFoundError as e:
        raise FileNotFoundError(f"IcechunkStore not found in repository: {e}") from e

    # 2. Check if core dimensions exist in IcechunkStore & sizes are consistent:
    dims_data = {dim: data.sizes[dim] for dim in data.dims if dim != append_dim}
    for dim, value in dims_data.items():
        if dim in ds_store.dims:
            if value != ds_store.sizes[dim]:
                raise DimensionSizeError(dim=dim, size=value, expected_size=ds_store.sizes[dim])
        else:
            raise DimensionNotFound(dim=dim, object_name=dest)

    # 3. Check if append dimension values are consistent:
    if data[append_dim][0] < ds_store[append_dim][0]:
        raise AppendDimensionError(dim=append_dim)

    # 4. Check if specified chunks are consistent:
    _check_chunk_sizes(ds_store=ds_store, rechunk=rechunk)


# ======== Define Icechunk Writer Functions ======== #
def _write_to_icechunk(
    data: xr.DataArray | xr.Dataset,
    dest: str,
    repo: icechunk.Repository,
    commit_message: str,
    branch: str = "main",
    attrs: dict | None = None,
    group: str | None = None,
) -> None:
    """
    Write data to an IcechunkStore and commit to the repository.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data to write to the IcechunkStore.
    dest : str
        Path to Icechunk repository in the object store.
    repo : icechunk.Repository
        Icechunk repository in which to write data.
    commit_message : str
        Commit message recorded in the Icechunk repository.
    branch : str, default "main"
        Branch on which to commit data.
    attrs : dict | None, default None
        Global attributes to write to the IcechunkStore group.
    group : str | None, default None
        Group in IcechunkStore to write data to.
    """
    # === Convert DataArrays to Datasets === #
    if isinstance(data, xr.DataArray):
        var = data.name
        data = data.to_dataset()
    else:
        var = None

    # === Update Dataset Attributes === #
    if attrs is not None:
        data.attrs.update(attrs)

    # === Write Data & Attributes to IcechunkStore & Commit === #
    with Timer(action="send", dest=dest, var=var):
        session = repo.writable_session(branch=branch)
        icechunk_xr.to_icechunk(data, session=session, group=group, mode="a")
        session.commit(message=commit_message)


def _append_to_icechunk(
    data: xr.DataArray | xr.Dataset,
    dest: str,
    repo: icechunk.Repository,
    commit_message: str,
    branch: str = "main",
    group: str | None = None,
    append_dim: str = "time_counter",
) -> None:
    """
    Append data to an existing IcechunkStore and commit to the repository.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data to append to the existing IcechunkStore.
    dest : str
        Path to Icechunk repository in the object store.
    repo : icechunk.Repository
        Icechunk repository in which to append data.
    commit_message : str
        Commit message recorded in the Icechunk repository.
    branch : str, default "main"
        Branch on which to commit data.
    group : str | None, default None
        Group in IcechunkStore to append data to.
    append_dim : str, default "time_counter"
        Dimension along which to append data.
    """
    # === Convert DataArrays to Datasets === #
    if isinstance(data, xr.DataArray):
        data = data.to_dataset()

    # === Append Data to IcechunkStore & Commit === #
    with Timer(action="append", dest=dest):
        session = repo.writable_session(branch=branch)
        icechunk_xr.to_icechunk(obj=data, session=session, group=group, append_dim=append_dim)
        session.commit(message=commit_message)


def _replace_in_icechunk(
    data: xr.DataArray | xr.Dataset,
    dest: str,
    region: dict[str, slice],
    repo: icechunk.Repository,
    commit_message: str,
    branch: str = "main",
    group: str | None = None,
    attrs: dict[str, Any] | None = None,
) -> None:
    """
    Replace a region of an existing IcechunkStore and commit to the repository.

    Variables which do not include the region dimension are dropped
    before writing. Region writes do not update global attributes, so
    ``attrs`` (if given) are written in the same commit.

    Parameters
    ----------
    data : xarray.DataArray | xarray.Dataset
        Data used to replace values in the existing IcechunkStore.
    dest : str
        Path to Icechunk repository in the object store.
    region : dict[str, slice]
        Mapping of the append dimension name to the index slice of the
        IcechunkStore to replace.
    repo : icechunk.Repository
        Icechunk repository in which to replace data.
    commit_message : str
        Commit message recorded in the Icechunk repository.
    branch : str, default "main"
        Branch on which to commit data.
    group : str | None, default None
        Group in IcechunkStore in which to replace data.
    attrs : dict[str, Any] | None, default None
        Global attributes which replace those of the IcechunkStore group.
        If None, global attributes are unchanged.
    """
    # === Convert DataArrays to Datasets === #
    if isinstance(data, xr.DataArray):
        data = data.to_dataset()

    # Drop variables w/o append dimension:
    append_dim = next(iter(region.keys()))
    drop_list = [var for var in data.variables if append_dim not in data[var].dims]
    data = data.drop_vars(drop_list)

    # === Write Data (& Attributes) to IcechunkStore & Commit === #
    with Timer(action="replace", dest=dest):
        session = repo.writable_session(branch=branch)
        icechunk_xr.to_icechunk(obj=data, session=session, region=region, group=group)
        if attrs is not None:
            # Writing an empty Dataset in append mode replaces group attributes only:
            icechunk_xr.to_icechunk(obj=xr.Dataset(attrs=attrs), session=session, group=group, mode="a")
        session.commit(message=commit_message)


def _update_icechunk_store(
    data: xr.Dataset,
    dest: str,
    repo: icechunk.Repository,
    commit_message: str,
    branch: str = "main",
    group: str | None = None,
    append_dim: str = "time_counter",
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
) -> None:
    """
    Update an existing IcechunkStore by replacing and/or appending values.

    Source and target values along ``append_dim`` must be strictly
    increasing. Source values less than or equal to the final target value
    must match a contiguous run of target values exactly and are replaced
    (one commit). Remaining source values are appended (one commit).

    Global attributes of the IcechunkStore are preserved: the global
    attributes of ``data`` are ignored and ``attrs`` (if given) are
    added to / overwrite the existing IcechunkStore attributes.

    Parameters
    ----------
    data : xarray.Dataset
        Data used to update the existing IcechunkStore.
    dest : str
        Path to Icechunk repository in the object store.
    repo : icechunk.Repository
        Icechunk repository containing the IcechunkStore.
    commit_message : str
        Commit message prefix recorded in the Icechunk repository.
    branch : str, default "main"
        Branch on which to commit data.
    group : str | None, default None
        Group in IcechunkStore to update.
    append_dim : str, default "time_counter"
        Dimension along which to replace and/or append data.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to requested chunk sizes.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to / overwrite in the IcechunkStore.

    Raises
    ------
    AppendDimensionOrderError
        If source or target values along ``append_dim`` are not strictly
        increasing.
    AppendDimensionSizeError
        If overlapping source values do not match a contiguous run of
        IcechunkStore values.
    """
    # Extract source & target append dimension values:
    store = repo.readonly_session(branch=branch).store
    ds_target = xr.open_zarr(store, group=group, consolidated=False)
    target_append_dim = ds_target[append_dim].values
    source_append_dim = data[append_dim].values

    # Preserve target global attributes (appending replaces group attributes):
    ds_source = data.copy()
    ds_source.attrs = {**ds_target.attrs, **(attrs or {})}

    _check_icechunk_compatibility(
        data=ds_source,
        dest=dest,
        repo=repo,
        branch=branch,
        append_dim=append_dim,
        rechunk=rechunk,
        group=group,
    )
    logger.info("Passed Compatibility Checks for IcechunkStore %s", dest)

    # Determine overlap between source & target append dimensions:
    target_start, n_overlap = _get_append_dim_overlap(
        source=source_append_dim, target=target_append_dim, append_dim=append_dim, dest=dest
    )
    has_append = n_overlap < source_append_dim.size

    # 1. Replace overlapping values in target IcechunkStore:
    if n_overlap > 0:
        rep_start = source_append_dim[0]
        rep_end = source_append_dim[n_overlap - 1]
        logger.info("Updating %s along %s from %s to %s.", dest, append_dim, rep_start, rep_end)
        rep_commit_message = f"{commit_message} -> Updated {dest} along {append_dim} from {rep_start} to {rep_end}."

        _replace_in_icechunk(
            data=ds_source.isel({append_dim: slice(0, n_overlap)}),
            repo=repo,
            dest=dest,
            region={append_dim: slice(target_start, target_start + n_overlap)},
            commit_message=rep_commit_message,
            branch=branch,
            group=group,
            # Region writes skip attributes -> write explicitly if no append follows:
            attrs=ds_source.attrs if (attrs and not has_append) else None,
        )

    # 2. Append remaining source values to target IcechunkStore:
    if has_append:
        app_start = source_append_dim[n_overlap]
        app_end = source_append_dim[-1]
        logger.info("Appending to %s along %s from %s to %s.", dest, append_dim, app_start, app_end)
        app_commit_message = f"{commit_message} -> Appended to {dest} along {append_dim} from {app_start} to {app_end}."

        _append_to_icechunk(
            data=ds_source.isel({append_dim: slice(n_overlap, None)}),
            repo=repo,
            dest=dest,
            commit_message=app_commit_message,
            branch=branch,
            group=group,
            append_dim=append_dim,
        )


def _send_to_icechunk(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    exists: bool = False,
    group: str | None = None,
    variables: list[str] | None = None,
    append_dim: str = "time_counter",
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    parallel: bool = False,
    branch: str = "main",
    commit_message: str = "Sent data to Icechunk repository",
    variable_commits: bool = False,
    icechunk_config: dict[str, dict[str, Any]] | None = None,
) -> None:
    """
    Write data to an Icechunk repository in object storage.

    See ``send_to_icechunk`` for a description of the parameters.
    ``parallel`` determines whether files are opened and preprocessed
    in parallel using ``dask.delayed``.
    """
    # === Initialise Synchronous Object Store === #
    obj_store = ObjectStoreS3(
        anon=False,
        asynchronous=False,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
    )

    if icechunk_config is None:
        icechunk_config = copy.deepcopy(DEFAULT_ICECHUNK_CONFIG)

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

    # Extract append dimension values:
    if append_dim in ds_filepath.dims:
        source_append_dim = ds_filepath[append_dim].values
        append_range = f"along {append_dim} from {source_append_dim[0]} to {source_append_dim[-1]}"

    # === Send Variables to Icechunk Repo === #
    repo_kwargs = {
        "bucket": bucket,
        "prefix": object_prefix,
        "storage_config_kwargs": icechunk_config["storage_config_kwargs"],
        "repository_config_kwargs": icechunk_config["repository_config_kwargs"],
        "storage_settings_kwargs": icechunk_config["storage_settings_kwargs"],
    }
    if exists:
        # Open existing Icechunk repo:
        try:
            repo = obj_store.open_icechunk_repo(**repo_kwargs)
        except icechunk.IcechunkError:
            logger.error("Failed to open existing Icechunk repository at %s/%s", bucket, object_prefix)
            raise
    else:
        # Create new Icechunk repo:
        try:
            repo = obj_store.create_icechunk_repo(**repo_kwargs)
        except icechunk.IcechunkError:
            logger.error(
                "Failed to create new Icechunk repository at %s/%s (does a repository already exist?)",
                bucket,
                object_prefix,
            )
            raise

    dest = f"{bucket}/{object_prefix}"
    if variable_commits:
        # Write each variable using separate commits to the repo:
        for var in variables:
            logger.info("Sending Variable: %s", var)
            if append_dim in ds_filepath[var].dims:
                snd_commit_message = f"{commit_message} -> Sent {var} {append_range}."
            else:
                snd_commit_message = f"{commit_message} -> Sent {var}."

            _write_to_icechunk(
                data=ds_filepath[var],
                attrs=dict(ds_filepath.attrs),
                dest=dest,
                repo=repo,
                commit_message=snd_commit_message,
                branch=branch,
                group=group,
            )
    else:
        # Write all variables using single commit to the repo:
        logger.info("Sending Dataset: %s", object_prefix)
        if append_dim in ds_filepath.dims:
            snd_commit_message = f"{commit_message} -> Sent dataset {append_range}."
        else:
            snd_commit_message = f"{commit_message} -> Sent dataset."

        _write_to_icechunk(
            data=ds_filepath[variables],
            dest=dest,
            repo=repo,
            commit_message=snd_commit_message,
            branch=branch,
            group=group,
        )

    # Release resources to avoid memory leaks:
    ds_filepath.close()


def _update_icechunk(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    group: str | None = None,
    variables: list[str] | None = None,
    append_dim: str = "time_counter",
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    parallel: bool = False,
    branch: str = "main",
    commit_message: str = "Updated data in Icechunk repository",
    icechunk_config: dict[str, dict[str, Any]] | None = None,
) -> None:
    """
    Update data in an existing Icechunk repository in object storage.

    See ``update_icechunk`` for a description of the parameters.
    ``parallel`` determines whether files are opened and preprocessed
    in parallel using ``dask.delayed``.
    """
    # === Initialise Synchronous Object Store === #
    obj_store = ObjectStoreS3(
        anon=False,
        asynchronous=False,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
    )

    if icechunk_config is None:
        icechunk_config = copy.deepcopy(DEFAULT_ICECHUNK_CONFIG)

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

    # === Open Existing Icechunk Repo === #
    try:
        repo = obj_store.open_icechunk_repo(
            bucket=bucket,
            prefix=object_prefix,
            storage_config_kwargs=icechunk_config["storage_config_kwargs"],
            repository_config_kwargs=icechunk_config["repository_config_kwargs"],
            storage_settings_kwargs=icechunk_config["storage_settings_kwargs"],
        )
    except icechunk.IcechunkError as e:
        raise FileNotFoundError(f"Failed to open Icechunk repository at {bucket}/{object_prefix}: {e}") from e

    # === Update Variables in Icechunk Repo === #
    logger.info("Updating Dataset %s", object_prefix)
    _update_icechunk_store(
        data=ds_filepath[variables],
        dest=f"{bucket}/{object_prefix}",
        repo=repo,
        commit_message=commit_message,
        branch=branch,
        group=group,
        append_dim=append_dim,
        rechunk=rechunk,
        attrs=attrs,
    )

    # Release resources to avoid memory leaks:
    ds_filepath.close()


# ============ Define Public Functions ============ #
def send_to_icechunk(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    exists: bool = False,
    group: str | None = None,
    variables: list[str] | None = None,
    append_dim: str | None = None,
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    branch: str | None = None,
    commit_message: str | None = None,
    variable_commits: bool = False,
    dask_config_kwargs: dict[str, Any] | None = None,
    dask_cluster_kwargs: dict[str, Any] | None = None,
    icechunk_config: dict[str, dict[str, Any]] | None = None,
) -> None:
    """
    Write data to an Icechunk repository in object storage.

    Optionally uses a dask LocalCluster to open, preprocess and write data.

    Parameters
    ----------
    file : list[str] | str | xarray.Dataset
        Glob pattern, filepath or list of filepaths to netCDF file(s).
        Users can also pass a single xarray.Dataset directly.
    bucket : str
        Name of the bucket in the object store. Bucket names can contain only
        lowercase letters, numbers, dots (.), and hyphens (-).
    object_prefix : str
        Prefix of the Icechunk repository in the bucket.
    credentials_file : str | None, default None
        Path to the AWS-style credentials file. If None, the file given by
        ``AWS_SHARED_CREDENTIALS_FILE`` is used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile of the credentials file to read. If None, ``default`` is used.
    from_env : bool, default False
        Whether to read credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.
    exists : bool, default False
        Whether to write to an existing Icechunk repository (True) or
        create a new repository (False).
    group : str | None, default None
        Group in Icechunk repository to write data to.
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
    branch : str | None, default None
        Branch on which to commit data. If None, 'main' is used.
    commit_message : str | None, default None
        Commit message prefix recorded in the Icechunk repository.
        If None, 'Sent data to Icechunk repository' is used.
    variable_commits : bool, default False
        Whether to write each variable to the Icechunk repository using
        a separate commit.
    dask_config_kwargs : dict[str, Any] | None, default None
        Dask configuration settings passed to ``dask.config.set()``.
        Only used when ``dask_cluster_kwargs`` is provided.
    dask_cluster_kwargs : dict[str, Any] | None, default None
        Keyword arguments passed to ``dask.distributed.LocalCluster()``.
        If None, dask is not used to parallelise the workflow.
    icechunk_config : dict[str, dict[str, Any]] | None, default None
        Icechunk configuration containing the keys ``storage_config_kwargs``,
        ``repository_config_kwargs`` and ``storage_settings_kwargs``.
        If None, ``DEFAULT_ICECHUNK_CONFIG`` is used.

    Raises
    ------
    TypeError
        If any input has an invalid type.
    ValueError
        If a filepath does not have a .nc extension, ``update_coords``
        is given without ``grid_filepath``, or ``from_env=True`` is
        combined with ``credentials_file`` / ``profile``.
    FileNotFoundError
        If a glob pattern matches no files or the credentials file does
        not exist.
    icechunk.IcechunkError
        If the Icechunk repository cannot be created (e.g., it already
        exists and ``exists=False``) or opened.
    """
    # === Default Arguments === #
    if append_dim is None:
        append_dim = "time_counter"
    if branch is None:
        branch = "main"
    if commit_message is None:
        commit_message = "Sent data to Icechunk repository"

    send_kwargs = {
        "file": file,
        "bucket": bucket,
        "object_prefix": object_prefix,
        "credentials_file": credentials_file,
        "profile": profile,
        "from_env": from_env,
        "exists": exists,
        "group": group,
        "variables": variables,
        "append_dim": append_dim,
        "grid_filepath": grid_filepath,
        "update_coords": update_coords,
        "rechunk": rechunk,
        "attrs": attrs,
        "branch": branch,
        "commit_message": commit_message,
        "variable_commits": variable_commits,
        "icechunk_config": icechunk_config,
    }

    if dask_cluster_kwargs is not None:
        # === Send to Icechunk repo with Dask === #
        if dask_config_kwargs is not None:
            dask.config.set(dask_config_kwargs)
            logger.info("Updated dask configuration settings.")

        with LocalCluster(**dask_cluster_kwargs) as cluster, Client(cluster) as client:
            logger.info(
                "Created LocalCluster with %s workers @ Client: %s",
                dask_cluster_kwargs.get("n_workers"),
                client.dashboard_link,
            )
            # Catch UserWarnings when rechunking data:
            client.register_plugin(CaptureWarningsPlugin())

            _send_to_icechunk(**send_kwargs, parallel=True)

        logger.info("Dask Cluster has been shutdown.")

    else:
        # === Send to Icechunk repo without Dask === #
        _send_to_icechunk(**send_kwargs, parallel=False)


def update_icechunk(
    file: list[str] | str | xr.Dataset,
    bucket: str,
    object_prefix: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
    group: str | None = None,
    variables: list[str] | None = None,
    append_dim: str | None = None,
    grid_filepath: str | None = None,
    update_coords: dict[str, str] | None = None,
    rechunk: dict[str, int] | None = None,
    attrs: dict[str, Any] | None = None,
    branch: str | None = None,
    commit_message: str | None = None,
    dask_config_kwargs: dict[str, Any] | None = None,
    dask_cluster_kwargs: dict[str, Any] | None = None,
    icechunk_config: dict[str, dict[str, Any]] | None = None,
) -> None:
    """
    Update data in an existing Icechunk repository in object storage.

    Source and repository values along ``append_dim`` must be strictly increasing.
    Source values overlapping the repository along ``append_dim`` must match a
    contiguous run of repository values and are replaced; remaining values are
    appended.

    Only variables including ``append_dim`` are updated. Global attributes
    of the repository are preserved (global attributes of the source files
    are ignored); ``attrs`` are added to / overwrite them.

    Parameters
    ----------
    file : list[str] | str | xarray.Dataset
        Glob pattern, filepath or list of filepaths to netCDF file(s).
        Users can also pass a single xarray.Dataset directly.
    bucket : str
        Name of the bucket in the object store. Bucket names can contain only
        lowercase letters, numbers, dots (.), and hyphens (-).
    object_prefix : str
        Prefix of the Icechunk repository in the bucket.
    credentials_file : str | None, default None
        Path to the AWS-style credentials file. If None, the file given by
        ``AWS_SHARED_CREDENTIALS_FILE`` is used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile of the credentials file to read. If None, ``default`` is used.
    from_env : bool, default False
        Whether to read credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.
    group : str | None, default None
        Group in Icechunk repository to update.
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
        with the chunks of the existing repository.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to / overwrite in the existing repository.
    branch : str | None, default None
        Branch on which to commit data. If None, 'main' is used.
    commit_message : str | None, default None
        Commit message prefix recorded in the Icechunk repository.
        If None, 'Updated data in Icechunk repository' is used.
    dask_config_kwargs : dict[str, Any] | None, default None
        Dask configuration settings passed to ``dask.config.set()``.
        Only used when ``dask_cluster_kwargs`` is provided.
    dask_cluster_kwargs : dict[str, Any] | None, default None
        Keyword arguments passed to ``dask.distributed.LocalCluster()``.
        If None, dask is not used to parallelise the workflow.
    icechunk_config : dict[str, dict[str, Any]] | None, default None
        Icechunk configuration containing the keys ``storage_config_kwargs``,
        ``repository_config_kwargs`` and ``storage_settings_kwargs``.
        If None, ``DEFAULT_ICECHUNK_CONFIG`` is used.

    Raises
    ------
    FileNotFoundError
        If a glob pattern matches no files or the repository / store
        does not exist.
    ValueError
        If none of the selected variables include ``append_dim``, or
        ``from_env=True`` is combined with ``credentials_file`` / ``profile``.
    DimensionSizeError
        If a non-append dimension differs in size from the repository.
    DimensionNotFound
        If a non-append dimension is missing from the repository.
    AppendDimensionError
        If the source data starts before the repository along ``append_dim``.
    AppendDimensionOrderError
        If source or repository values along ``append_dim`` are not
        strictly increasing.
    AppendDimensionSizeError
        If overlapping source values do not match a contiguous run of
        repository values.
    ChunkSizeError
        If ``rechunk`` differs from the repository chunks.
    """
    # === Default Arguments === #
    if append_dim is None:
        append_dim = "time_counter"
    if branch is None:
        branch = "main"
    if commit_message is None:
        commit_message = "Updated data in Icechunk repository"

    update_kwargs = {
        "file": file,
        "bucket": bucket,
        "object_prefix": object_prefix,
        "credentials_file": credentials_file,
        "profile": profile,
        "from_env": from_env,
        "group": group,
        "variables": variables,
        "append_dim": append_dim,
        "grid_filepath": grid_filepath,
        "update_coords": update_coords,
        "rechunk": rechunk,
        "attrs": attrs,
        "branch": branch,
        "commit_message": commit_message,
        "icechunk_config": icechunk_config,
    }

    if dask_cluster_kwargs is not None:
        # === Update Icechunk repo with Dask === #
        if dask_config_kwargs is not None:
            dask.config.set(dask_config_kwargs)
            logger.info("Updated dask configuration settings.")

        with LocalCluster(**dask_cluster_kwargs) as cluster, Client(cluster) as client:
            logger.info(
                "Created LocalCluster with %s workers @ Client: %s",
                dask_cluster_kwargs.get("n_workers"),
                client.dashboard_link,
            )
            # Catch UserWarnings when rechunking data:
            client.register_plugin(CaptureWarningsPlugin())

            _update_icechunk(**update_kwargs, parallel=True)

        logger.info("Dask Cluster has been shutdown.")

    else:
        # === Update Icechunk repo without Dask === #
        _update_icechunk(**update_kwargs, parallel=False)
