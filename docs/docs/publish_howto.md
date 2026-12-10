# How-To Guide — Publish :material-cloud-upload:

Here, we describe some of the most common OceanDataStore publishing operations in a concise how-to guide (inspired by the excellent documentation of [Icechunk](https://icechunk.io/en/latest/howto/)).

Each operation can be performed using either the `ods` command line interface (CLI) or the equivalent Python function imported from `OceanDataStore.cli`. The tables accompanying each example list the Python parameter, the corresponding CLI flag and their meaning.

For more detailed documentation on the OceanDataStore CLI, users should visit the API [Reference].

[Reference]: cli_reference.md

---

## How do I set up my credentials?

* OceanDataStore reads object store credentials from an AWS-style credentials file (as used by the AWS CLI and [s5cmd](https://github.com/peak/s5cmd)), which can contain one or more named profiles. By default, this file is located at `~/.aws/credentials`:

```ini
[default]
aws_access_key_id = my_access_key_id
aws_secret_access_key = my_secret_access_key
endpoint_url = https://my.object.store

[jasmin]
aws_access_key_id = my_other_access_key_id
aws_secret_access_key = my_other_secret_access_key
endpoint_url = https://my.other.object.store
```

* Here, `endpoint_url` is the endpoint URL of your S3-compatible object store. Note that defining `endpoint_url` in the credentials file is an OceanDataStore convention (AWS tools usually read `endpoint_url` from `~/.aws/config`).

* By default, OceanDataStore uses the `default` profile of `~/.aws/credentials` (or the file given by the `AWS_SHARED_CREDENTIALS_FILE` environment variable). To use another profile or credentials file:

=== "CLI"

    ```bash
    ods list --profile jasmin -b bucket_name
    ods list -c /path/to/credentials --profile jasmin -b bucket_name
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import list_objects

    list_objects(dest="bucket_name", profile="jasmin")
    list_objects(dest="bucket_name", credentials_file="/path/to/credentials", profile="jasmin")
    ```

* Alternatively, credentials can be read from the `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_ENDPOINT_URL` environment variables:

=== "CLI"

    ```bash
    ods list --from-env -b bucket_name
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import list_objects

    list_objects(dest="bucket_name", from_env=True)
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `credentials_file` | `-c` / `--credentials-file` | Path to the AWS-style credentials file (default: `$AWS_SHARED_CREDENTIALS_FILE` or `~/.aws/credentials`) |
| `profile` | `--profile` | Profile of the credentials file to use (default: `default`) |
| `from_env` | `--from-env` | Read credentials from environment variables instead of a credentials file (cannot be combined with `credentials_file` or `profile`) |

* The same credential options are available for every `send_to_*` and `update_*` operation described below.

!!! warning "Migrating from JSON credentials files"

    JSON credentials files are no longer supported from OceanDataStore v0.4.0. To migrate, copy the values of your JSON file into a profile of your credentials file as follows: `token` → `aws_access_key_id`, `secret` → `aws_secret_access_key` and `endpoint_url` → `endpoint_url`.

---

## How do I send a single NetCDF file to a Zarr store?

* To send a local NetCDF file to a Zarr store in an S3-compatible object store, we can use `send_to_zarr`:

=== "CLI"

    ```bash
    ods send_to_zarr -f /path/to/file.nc --profile my_profile -b bucket_name -p prefix -zv 3
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import send_to_zarr

    send_to_zarr(
        file="/path/to/file.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        zarr_version=3,
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path to the local NetCDF file |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `zarr_version` | `-zv` | Zarr version — `2` or `3` |

* In the example above, the variable(s) will be stored in a single Zarr v3 store at the `<bucket_name>/<prefix>` path.

---

## How do I send a single NetCDF file to an Icechunk repository?

* To create a new Icechunk repository in an S3-compatible object store from a variable `var` contained in a local NetCDF file, we can use `send_to_icechunk`:

=== "CLI"

    ```bash
    ods send_to_icechunk -f /path/to/file.nc --profile my_profile -b bucket_name -p prefix \
                         -v var -br "main" -cm "Initial commit"
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import send_to_icechunk

    send_to_icechunk(
        file="/path/to/file.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        variables=["var"],
        branch="main",
        commit_message="Initial commit",
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path to the local NetCDF file |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `variables` | `-v` | Name of the variable(s) to write/update to the Icechunk repository |
| `branch` | `-br` | Icechunk branch to commit to |
| `commit_message` | `-cm` | Commit message recorded with this transaction |

* Note, `send_to_icechunk` accepts two additional arguments, `branch` (`-br`) and `commit_message` (`-cm`), which define the branch on which to perform the transaction and the commit message to record.

---

## How do I send multiple NetCDF files to a Zarr store in parallel?

* To create a new Zarr store using a large number of NetCDF files, we can use [dask](https://www.dask.org) with `send_to_zarr` by passing a Dask configuration:

=== "CLI"

    ```bash
    ods send_to_zarr -f /path/to/files*.nc --profile my_profile -b bucket_name -p prefix \
                     -cs '{"x":2160, "y":1803}' -dc dask_config.json -zv 3
    ```

    The `dask_config.json` configures a dask LocalCluster:

    ```json
    {
        "config_kwargs": {
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/"
        },
        "cluster_kwargs": {
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB"
        }
    }
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import send_to_zarr

    send_to_zarr(
        file="/path/to/files*.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        rechunk={"x": 2160, "y": 1803},
        dask_config_kwargs={
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/",
        },
        dask_cluster_kwargs={
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB",
        },
        zarr_version=3,
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path(s) to the local NetCDF files (a list of paths or a glob pattern in Python) |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `rechunk` | `-cs` | Chunk strategy used to rechunk model data |
| `dask_config_kwargs`, `dask_cluster_kwargs` | `-dc` | Dask configuration (Python: two dictionaries; CLI: path to a JSON file containing `config_kwargs` and `cluster_kwargs`) |
| `zarr_version` | `-zv` | Zarr version — `2` or `3` |

* In the example above, a dask LocalCluster with 12 single-threaded workers, each with 2 GB of available memory, is used to transform a large collection of NetCDF files into a single Zarr store.

* We also rechunk the original NetCDF data in the process of writing to Zarr, such that the new chunks are comprised of 2160 values along the `x`-dimension and 1803 values along the `y`-dimension.

* Users are strongly recommended to implement `send_to_zarr` workflows using a job scheduler, such as SLURM or PBS, to either run the LocalCluster on a single compute node or to use an existing SLURMCluster or PBSCluster (dask jobqueue).

!!! warning
    Users should set `threads_per_worker: 1` in their Dask configuration when reading NetCDF4 datasets with `send_to_zarr` or `update_zarr` because HDF5 serialises threaded access within a process, meaning it does not scale well with multiple threads per worker.

---

## How do I send multiple NetCDF files to an Icechunk repository in parallel?

* To create a new Icechunk repository using a large number of NetCDF files, we can use [dask](https://www.dask.org) with `send_to_icechunk` by passing a Dask configuration:

=== "CLI"

    ```bash
    ods send_to_icechunk -f /path/to/files*.nc --profile my_profile -b bucket_name -p prefix \
                         -gf /path/to/domain_cfg.nc -uc '{"lon":"lon_new", "lat":"lat_new"}' \
                         -cs '{"x":2160, "y":1803}' -dc dask_config.json -br "main" -cm "New big commit message..."
    ```

    The `dask_config.json` configures a dask LocalCluster:

    ```json
    {
        "config_kwargs": {
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/"
        },
        "cluster_kwargs": {
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB"
        }
    }
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import send_to_icechunk

    send_to_icechunk(
        file="/path/to/files*.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        grid_filepath="/path/to/domain_cfg.nc",
        update_coords={"lon": "lon_new", "lat": "lat_new"},
        rechunk={"x": 2160, "y": 1803},
        dask_config_kwargs={
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/",
        },
        dask_cluster_kwargs={
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB",
        },
        branch="main",
        commit_message="New big commit message...",
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path(s) to the local NetCDF files (a list of paths or a glob pattern in Python) |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `grid_filepath` | `-gf` | Path to model grid file containing domain variables |
| `update_coords` | `-uc` | Coordinate variables to update, mapping `{current_coord: new_coord}` (CLI: given as a JSON string) |
| `rechunk` | `-cs` | Chunk strategy used to rechunk model data |
| `dask_config_kwargs`, `dask_cluster_kwargs` | `-dc` | Dask configuration (Python: two dictionaries; CLI: path to a JSON file containing `config_kwargs` and `cluster_kwargs`) |
| `branch` | `-br` | Icechunk branch to commit to |
| `commit_message` | `-cm` | Commit message recorded with this transaction |

* In the example above, a dask LocalCluster with 12 single-threaded workers, each with 2 GB of available memory, is used to transform a large collection of NetCDF files into a single Icechunk repository.

* We also rechunk the original NetCDF data in the process of writing to Icechunk, such that the new chunks are comprised of 2160 values along the `x`-dimension and 1803 values along the `y`-dimension.

* Finally, `update_coords` (`-uc`) is used to update the coordinates of the Dataset using a single model domain NetCDF file whose path is given by `grid_filepath` (`-gf`). The mapping relates coordinates in the original Dataset to the coordinates in the model domain reference Dataset by which they will be replaced.

---

## How do I append new data to an existing Zarr store?

* To update an existing Zarr store in an S3-compatible object store, we can use `update_zarr`:

=== "CLI"

    ```bash
    ods update_zarr -f /path/to/file.nc --profile my_profile -b bucket_name -p prefix \
                    -v thetao_con -ad time_counter -zv 3
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import update_zarr

    update_zarr(
        file="/path/to/file.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        variables=["thetao_con"],
        append_dim="time_counter",
        zarr_version=3,
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path to the local NetCDF file |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `variables` | `-v` | Name of the variable(s) to write/update to the Zarr store |
| `append_dim` | `-ad` | Name of the dimension along which to append data |
| `zarr_version` | `-zv` | Zarr version — `2` or `3` |

* In the example above, we will replace and/or append new values of variable `thetao_con` stored at the local filepath to the `/bucket_name/prefix` Zarr v3 store, provided it already exists in the object store.

**Note:** compatibility checks must be passed before local data will be appended to an existing store, these include chunk size & dimension compatibility.

---

## How do I append new data to an existing Icechunk repository?

* To update an existing Icechunk repository in an S3-compatible object store, we can use `update_icechunk`:

=== "CLI"

    ```bash
    ods update_icechunk -f /path/to/file.nc --profile my_profile -b bucket_name -p prefix \
                        -v thetao_con -ad time_counter -br "main" -cm "Update commit message..."
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import update_icechunk

    update_icechunk(
        file="/path/to/file.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        variables=["thetao_con"],
        append_dim="time_counter",
        branch="main",
        commit_message="Update commit message...",
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path to the local NetCDF file |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `variables` | `-v` | Name of the variable(s) to write/update to the Icechunk repository |
| `append_dim` | `-ad` | Name of the dimension along which to append data |
| `branch` | `-br` | Icechunk branch to commit to |
| `commit_message` | `-cm` | Commit message recorded with this transaction |

* In the example above, we will replace and/or append new values of variable `thetao_con` stored at the local filepath to the `/bucket_name/prefix` Icechunk repository, provided it already exists in the object store.

**Note:** compatibility checks must be passed before local data will be appended to an existing repository, these include chunk size & dimension compatibility.

---

## How do I update an existing Zarr store with multiple files in parallel?

* To update an existing Zarr store in an object store using a large number of files, we can use [dask](https://www.dask.org) with `update_zarr` as we showed above with `send_to_zarr`:

=== "CLI"

    ```bash
    ods update_zarr -f /path/to/files*.nc --profile my_profile -b bucket_name -p prefix \
                    -gf /path/to/domain_cfg.nc -uc '{"lat":"lat_new", "lon":"lon_new"}' \
                    -cs '{"x":500, "y":500, "depthw":25}' -ad time \
                    -dc dask_config.json -zv 3
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import update_zarr

    update_zarr(
        file="/path/to/files*.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        grid_filepath="/path/to/domain_cfg.nc",
        update_coords={"lat": "lat_new", "lon": "lon_new"},
        rechunk={"x": 500, "y": 500, "depthw": 25},
        append_dim="time",
        dask_config_kwargs={
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/",
        },
        dask_cluster_kwargs={
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB",
        },
        zarr_version=3,
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path(s) to the local NetCDF files (a list of paths or a glob pattern in Python) |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `grid_filepath` | `-gf` | Path to model grid file containing domain variables |
| `update_coords` | `-uc` | Coordinate variables to update, mapping `{current_coord: new_coord}` (CLI: given as a JSON string) |
| `rechunk` | `-cs` | Chunk strategy used to rechunk model data |
| `append_dim` | `-ad` | Name of the dimension along which to append data |
| `dask_config_kwargs`, `dask_cluster_kwargs` | `-dc` | Dask configuration (Python: two dictionaries; CLI: path to a JSON file containing `config_kwargs` and `cluster_kwargs`) |
| `zarr_version` | `-zv` | Zarr version — `2` or `3` |

* In the example above, we rechunk the original NetCDF data in the process of writing to Zarr, such that the new chunks are comprised of 500 values along the `x`-dimension, 500 values along the `y`-dimension, and 25 values along the `depthw`-dimension.

---

## How do I update an existing Icechunk repository with multiple files in parallel?

* To update an existing Icechunk repository with a large collection of files, we can use [dask](https://www.dask.org) with `update_icechunk`:

=== "CLI"

    ```bash
    ods update_icechunk -f /path/to/files*.nc --profile my_profile -b bucket_name -p prefix \
                        -cs '{"x":500, "y":500, "depthw":25}' -ad time \
                        -dc dask_config.json -br "main" -cm "Update commit message..."
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import update_icechunk

    update_icechunk(
        file="/path/to/files*.nc",
        bucket="bucket_name",
        object_prefix="prefix",
        profile="my_profile",
        rechunk={"x": 500, "y": 500, "depthw": 25},
        append_dim="time",
        dask_config_kwargs={
            "temporary_directory": "/path/to/tmp/",
            "local_directory": "/path/to/tmp/",
        },
        dask_cluster_kwargs={
            "n_workers": 12,
            "threads_per_worker": 1,
            "memory_limit": "2GB",
        },
        branch="main",
        commit_message="Update commit message...",
    )
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `file` | `-f` | Path(s) to the local NetCDF files (a list of paths or a glob pattern in Python) |
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `bucket` | `-b` | Bucket name in the object store |
| `object_prefix` | `-p` | Object prefix (path within the bucket) |
| `rechunk` | `-cs` | Chunk strategy used to rechunk model data |
| `append_dim` | `-ad` | Name of the dimension along which to append data |
| `dask_config_kwargs`, `dask_cluster_kwargs` | `-dc` | Dask configuration (Python: two dictionaries; CLI: path to a JSON file containing `config_kwargs` and `cluster_kwargs`) |
| `branch` | `-br` | Icechunk branch to commit to |
| `commit_message` | `-cm` | Commit message recorded with this transaction |

* In the example above, we rechunk the original NetCDF data in the process of writing to Icechunk, such that the new chunks are comprised of 500 values along the `x`-dimension, 500 values along the `y`-dimension, and 25 values along the `depthw`-dimension.

---

## How do I list objects in my bucket?

* To list all objects contained within a bucket, we can use `list` (CLI) or `list_objects` (Python):

=== "CLI"

    ```bash
    ods list --profile my_profile -b bucket_name
    ```

=== "Python"

    ```python
    from OceanDataStore.cli import list_objects

    list_objects(dest="bucket_name", profile="my_profile")
    ```

| Parameter | Flag | Meaning |
|-----------|------|---------|
| `profile` | `--profile` | Profile of the AWS credentials file (`~/.aws/credentials`) |
| `dest` | `-b` (& `-p`) | Bucket name in the object store, optionally followed by `/prefix` (CLI: built from `-b` and `-p`) |

---

## Next Steps

* [Examples](publish_examples.md) — End-to-end examples of publishing datasets with OceanDataStore
* [CLI Reference](cli_reference.md) — complete reference to the available flags when using the OceanDataStore CLI
