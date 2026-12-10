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
utils.py

Description:
This module defines utility functions and classes for the OceanDataStore CLI.

Authors:
    - Ollie Tooth
"""

from __future__ import annotations

import glob
import logging
import time
from types import TracebackType
from typing import TYPE_CHECKING, Any, Literal, Self

import numpy as np
import s3fs
import xarray as xr
from distributed.diagnostics.plugin import WorkerPlugin

from OceanDataStore.cli.exceptions import (
    AppendDimensionOrderError,
    AppendDimensionSizeError,
    ChunkSizeError,
)
from OceanDataStore.cli.object_store import ObjectStoreS3

if TYPE_CHECKING:
    from dask.distributed import Worker

logger = logging.getLogger(__name__)


# -- Define Dask WorkerPlugins -- #
class CaptureWarningsPlugin(WorkerPlugin):
    """Dask WorkerPlugin redirecting worker warnings (e.g., rechunking UserWarnings) to logging."""

    def setup(self, worker: Worker) -> None:
        """Enable capture of warnings by the logging system on the worker."""
        logging.captureWarnings(True)

    def teardown(self, worker: Worker) -> None:
        """Disable capture of warnings by the logging system on the worker."""
        logging.captureWarnings(False)


class CloseClientSessionPlugin(WorkerPlugin):
    """Dask WorkerPlugin closing cached s3fs client sessions on worker teardown."""

    async def teardown(self, worker: Worker) -> None:
        """Close the aiobotocore sessions of all cached s3fs filesystems & clear the cache."""
        for fs in list(s3fs.S3FileSystem._cache.values()):
            try:
                if getattr(fs, "_s3", None) is not None:
                    await fs._s3.close()
            except Exception:
                # Best-effort cleanup: failing to close a session must not fail teardown.
                logger.debug("Failed to close s3fs client session.", exc_info=True)
        s3fs.S3FileSystem.clear_instance_cache()


# -- Utility Classes & Functions -- #
class Timer:
    """
    Context manager logging the time taken to write data to an object store.

    Parameters
    ----------
    action : {'send', 'replace', 'append'}
        Action performed on the store.
    dest : str
        Destination path of the store in the object store.
    var : str | None, default None
        Name of the variable written to the store. If None, the
        whole dataset is assumed to be written.

    Raises
    ------
    ValueError
        If ``action`` is not one of 'send', 'replace' or 'append'.
    """

    def __init__(self, action: Literal["send", "replace", "append"], dest: str, var: str | None = None) -> None:
        if action == "send":
            self.action = f"Sent {var} to" if var is not None else "Sent dataset to"
        elif action == "replace":
            self.action = f"Updated {var} in" if var is not None else "Updated"
        elif action == "append":
            self.action = f"Appended {var} to" if var is not None else "Appended to"
        else:
            raise ValueError("Invalid action: must be 'send', 'replace' or 'append'.")
        self.dest = dest

    def __enter__(self) -> Self:
        """Start the timer."""
        self.t_start = time.perf_counter()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Stop the timer and log the elapsed time (seconds) if no exception was raised."""
        self.t_end = time.perf_counter()
        if exc_type is not None:
            return
        logger.info(
            "Completed: %s store s3://%s in %.2f seconds",
            self.action,
            self.dest.replace("s3://", ""),
            self.t_end - self.t_start,
        )


def _get_append_dim_overlap(
    source: np.ndarray,
    target: np.ndarray,
    append_dim: str,
    dest: str,
) -> tuple[int, int]:
    """
    Determine the overlap of source and target values along the append dimension.

    Source values less than or equal to the final target value must match
    a contiguous run of target values exactly. These are replaced in the
    target, and any remaining source values are appended.

    Ordering uses element-wise comparison (not ``np.diff``), so numeric,
    ``datetime64`` and cftime object arrays are all supported.

    Parameters
    ----------
    source : numpy.ndarray
        1-D source values along the append dimension.
    target : numpy.ndarray
        1-D target store values along the append dimension.
    append_dim : str
        Name of the append dimension.
    dest : str
        Path to the target store (used in error messages).

    Returns
    -------
    tuple[int, int]
        ``(target_start, n_overlap)``: replace
        ``target[target_start:target_start + n_overlap]`` with
        ``source[:n_overlap]``, then append ``source[n_overlap:]``.
        A pure append returns ``(target.size, 0)``.

    Raises
    ------
    AppendDimensionOrderError
        If the source or target values are not strictly increasing.
    AppendDimensionSizeError
        If overlapping source values do not exactly match a contiguous
        run of target values.
    """
    # Strictly increasing (NaT / NaN compare False & are rejected):
    if not np.all(target[1:] > target[:-1]):
        raise AppendDimensionOrderError(dim=append_dim, object_name=dest)
    if not np.all(source[1:] > source[:-1]):
        raise AppendDimensionOrderError(dim=append_dim, object_name="source data")

    # Source is strictly increasing, so overlapping values are a leading prefix:
    n_overlap = int(np.count_nonzero(source <= target[-1]))
    if n_overlap == 0:
        return target.size, 0

    # Locate first overlapping source value in target:
    start = np.flatnonzero(target == source[0])
    if start.size == 0:
        raise AppendDimensionSizeError(dim=append_dim, size=n_overlap, expected_size=0)
    target_start = int(start[0])

    # Overlapping source values must match a contiguous run of target values:
    window = target[target_start : target_start + n_overlap]
    matches = window == source[: window.size]
    n_matched = window.size if np.all(matches) else int(np.argmin(matches))
    if n_matched != n_overlap:
        raise AppendDimensionSizeError(dim=append_dim, size=n_overlap, expected_size=n_matched)

    return target_start, n_overlap


def _check_chunk_sizes(ds_store: xr.Dataset, rechunk: dict[str, int] | None) -> None:
    """
    Check requested chunk sizes against the encoded chunks of an existing store.

    Only data variables are checked: in-memory index coordinates (e.g.,
    ``time_counter``) are written using default chunks rather than ``rechunk``.

    Encoded (target) chunks are compared per variable, so stores whose
    variables are chunked differently are supported.

    Parameters
    ----------
    ds_store : xarray.Dataset
        Dataset opened from the existing store (Zarr or Icechunk).
    rechunk : dict[str, int] | None
        Mapping of dimension names to requested chunk sizes. If None,
        no check is performed.

    Raises
    ------
    ChunkSizeError
        If a requested chunk size differs from the encoded chunk size of
        a data variable including that dimension.
    """
    if rechunk is None:
        return
    for var in ds_store.data_vars:
        store_chunks = ds_store[var].encoding.get("chunks")
        if store_chunks is None:
            continue
        for dim, size in zip(ds_store[var].dims, store_chunks, strict=True):
            if (dim in rechunk) and (rechunk[dim] != size):
                raise ChunkSizeError(chunks=rechunk, store_chunks={dim: size})


def _preprocess_dataset(
    file: list[str] | str | xr.Dataset,
    rechunk: dict[str, int] | None = None,
    append_dim: str | None = None,
    update_coords: dict[str, str] | None = None,
    grid_filepath: str | None = None,
    attrs: dict[str, Any] | None = None,
    parallel: bool = False,
) -> xr.Dataset:
    """
    Preprocess the dataset to be sent to the object store.

    Parameters
    ----------
    file : list[str] | str | xarray.Dataset
        Glob pattern, filepath or list of filepaths to netCDF file(s).
        Users can also pass a single xarray.Dataset directly.
    rechunk : dict[str, int] | None, default None
        Mapping of dimension names to dask chunk sizes. If None, dask
        chunks will be set to on-disk chunks.
    append_dim : str | None, default None
        Name of the dimension along which to concatenate multi-file
        datasets. If None, 'time_counter' is used.
    update_coords : dict[str, str] | None, default None
        Mapping of coordinate variables to update using the model
        grid file. Keys are coordinate variable names in the
        dataset to be sent, and values are the corresponding
        variable names in the model grid file. If None, no
        coordinates will be updated.
    grid_filepath : str | None, default None
        Filepath to the model grid file used to update coordinate
        variables. Required if ``update_coords`` is not None.
    attrs : dict[str, Any] | None, default None
        Global attributes to add to the dataset. If None, no
        attributes will be added.
    parallel : bool, default False
        Whether to open and preprocess the files in parallel
        using ``dask.delayed``.

    Returns
    -------
    xarray.Dataset
        Preprocessed (multi-file) dataset with optionally
        updated coordinates, chunk sizes and attributes.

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

    # === Verify Inputs === #
    if not isinstance(file, (list, str, xr.Dataset)):
        raise TypeError("filepaths must be a list, a string or an xarray Dataset.")
    if isinstance(file, list):
        for fpath in file:
            if not isinstance(fpath, str):
                raise TypeError("filepaths must be a list of strings.")
            if not fpath.endswith(".nc"):
                raise ValueError("Invalid file extension: only .nc files are supported.")
    elif isinstance(file, str) and not file.endswith(".nc"):
        raise ValueError("Invalid file extension: only .nc files are supported.")
    if (rechunk is not None) and (not isinstance(rechunk, dict)):
        raise TypeError("rechunk must be a dictionary.")
    if not isinstance(append_dim, str):
        raise TypeError("append_dim must be a string.")
    if (update_coords is not None) and (not isinstance(update_coords, dict)):
        raise TypeError("update_coords must be a dictionary.")
    if (grid_filepath is not None) and (not isinstance(grid_filepath, str)):
        raise TypeError("grid_filepath must be a string.")
    if (attrs is not None) and (not isinstance(attrs, dict)):
        raise TypeError("attrs must be a dictionary.")
    if not isinstance(parallel, bool):
        raise TypeError("parallel must be a boolean.")

    # === Load netCDF dataset === #
    if rechunk is None:
        # Default to dask chunks equal to on-disk chunks:
        rechunk = {}

    # File names from str / glob pattern:
    if isinstance(file, str):
        if "*" in file:
            filepaths = sorted(glob.glob(file))
            if len(filepaths) == 0:
                raise FileNotFoundError(f"No files found matching {file}")
        else:
            filepaths = [file]
    # File names from list:
    elif isinstance(file, list):
        filepaths = file

    if isinstance(file, xr.Dataset):
        # Use input dataset:
        ds_filepath = file.chunk(rechunk)
    elif len(filepaths) > 1:
        # Open multi-file dataset:
        ds_filepath = xr.open_mfdataset(
            filepaths,
            engine="h5netcdf",
            chunks=rechunk,
            parallel=parallel,
            concat_dim=append_dim,
            combine="nested",
            data_vars="minimal",
            coords="minimal",
            compat="override",
        )
    else:
        # Open single file dataset:
        ds_filepath = xr.open_dataset(filepaths[0], engine="h5netcdf", chunks=rechunk)

    # === Update coordinates using model grid file === #
    if update_coords is not None:
        if grid_filepath is None:
            raise ValueError("grid_filepath must be specified to update coordinate variables.")
        ds_grid = xr.open_dataset(grid_filepath)
        # Update coordinate variables using model grid file:
        for key, grid_var in update_coords.items():
            coord_data = ds_grid[grid_var].squeeze(drop=True)
            # Rechunk coordinate dimensions included in user specified chunks:
            coord_chunks = {dim: rechunk[dim] for dim in coord_data.dims if dim in rechunk}
            ds_filepath = ds_filepath.assign_coords({key: coord_data.chunk(coord_chunks)})
        logger.info("Completed: Updated coordinate variables.")

    # === Update Attributes === #
    if attrs is not None:
        ds_filepath = ds_filepath.assign_attrs(attrs)

    return ds_filepath


# -- Command Line Interface Utility Functions -- #
def list_objects(
    dest: str,
    credentials_file: str | None = None,
    profile: str | None = None,
    from_env: bool = False,
) -> list[str]:
    """
    List the objects contained inside a bucket / object prefix.

    The listing is also written to the log.

    Parameters
    ----------
    dest : str
        Destination path in the object store (``bucket`` or ``bucket/prefix``).
    credentials_file : str | None, default None
        Path to the AWS-style credentials file. If None, the file given by
        ``AWS_SHARED_CREDENTIALS_FILE`` is used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile of the credentials file to read. If None, ``default`` is used.
    from_env : bool, default False
        Whether to read credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.

    Returns
    -------
    list[str]
        Paths of the objects contained inside the bucket / object prefix.
    """
    # === Initialise synchronous object store === #
    obj_store = ObjectStoreS3(
        anon=False,
        asynchronous=False,
        credentials_file=credentials_file,
        profile=profile,
        from_env=from_env,
    )

    objects = obj_store.ls(dest)
    logger.info(objects)

    return objects
