# OceanDataStore CLI :material-cloud-upload:

### Mandatory Arguments

| Long version | Short Version | Description |
|---|---|---|
| action | | Specify the action: `send_to_zarr`, `send_to_icechunk`, `update_zarr`, `update_icechunk` or `list`. |
| `--filepaths` | `-f` | Paths to the files to send or update. Not required for the `list` action. |
| `--bucket` | `-b` | Bucket name. |

### Optional Arguments

| Flag | Short Version | Description |
|---|---|---|
| `--prefix` | `-p` | Object prefix (default=`None`). |
| `--credentials-file` | `-c` | Path to the AWS-style credentials file for the object store (default=`None`). If not provided, `$AWS_SHARED_CREDENTIALS_FILE` or `~/.aws/credentials` is used. |
| `--profile` | | Profile of the credentials file to use (default=`None`). If not provided, the `default` profile is used. |
| `--from-env` | | Flag to read object store credentials from the environment variables `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_ENDPOINT_URL` instead of a credentials file. |
| `--append-dim` | `-ad` | Append dimension (default=`time_counter`). |
| `--variables` | `-v` | Variables to send (default=`None`). Default `None` will send all variables. |
| `--chunk-strategy` | `-cs` | Chunk strategy as a JSON string (default=`None`). E.g., '{\"time_counter\": 1, \"x\": 100, \"y\": 100}' |
| `--dask-configuration` | `-dc` | Path to the JSON file defining the Dask Local Cluster configuration (default=`None`). |
| `--grid-filepath` | `-gf` | File path to model grid file containing domain information (default=`None`). |
| `--update-coords` | `-uc` | Coordinate dimensions to update as a JSON string (default=`None`). E.g., '{\"nav_lon\": \"glamt\", \"nav_lat\": \"gphit\"}' |
| `--attributes` | `-at` | Attributes to add to the dataset as a JSON string. E.g., '{\"title\": \"my_dataset\"}'. When updating, the existing store attributes are preserved and these attributes are added to / overwrite them; global attributes of the source files are ignored. |
| `--zarr-version` | `-zv` | Zarr version used to create the zarr store (default=`3`). Options are `2` (v2) or `3` (v3). |
| `--branch` | `-br` | Branch of Icechunk repository to commit changes to (default=`main`). |
| `--commit-message` | `-cm` | Commit message to be recorded when committing changes to Icechunk repository. (default=`"Add new data to my Icechunk repository"`). |
| `--variable-commits` | `-vc` | Flag to send variables to Icechunk repository using independent commits. |
| `--icechunk-configuration` | `-ic` | Path to the JSON file defining the Icechunk storage and repository configurations (default=`None`). |

---

# OceanDataStore Python API

::: OceanDataStore.cli.send_to_zarr

::: OceanDataStore.cli.update_zarr

::: OceanDataStore.cli.send_to_icechunk

::: OceanDataStore.cli.update_icechunk

---

## Next Steps

* [How-To Guide](publish_howto.md) — concise how-to-guide of the most common OceanDataStore publishing operations
* [Examples](publish_examples.md) — End-to-end examples of publishing datasets with OceanDataStore