# What's New

## v0.4.0

!!! tip "Latest release"

### New Features

## v0.3.0

### New Features

* Added support for writing and reading groups in Zarr stores and Icechunk repositories by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/22
* Improved OceanDataCatalog HTML representation in notebooks by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/23
* Updated `OceanDataCatalog.open_dataset()` temporal and geographic subsetting. by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/30
* Add Phase I ocean observation processing scripts by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/31
* Refactored STAC creation to use CF-conventions stored as Dataset global attrs by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/32
* Added Phase I ocean observations to noc-stac by `@oj-tooth` in https://github.com/NOC-MSM/OceanDataStore/pull/33

**Full Changelog**: https://github.com/NOC-MSM/OceanDataStore/compare/v0.2.0...v0.3.0

## v0.2.0

### New Features

- **`send_to_zarr`** — Write local NetCDF files to Zarr v2/v3 stores in S3-compatible object storage, with optional Dask parallelism for large file collections.
- **`update_zarr`** — Append or replace data in existing Zarr stores with compatibility checks (chunk size, dimension compatibility).
- **`send_to_icechunk`** — Write local NetCDF files to new Icechunk repositories with transactional commit support.
- **`update_icechunk`** — Update existing Icechunk repositories with new data and commit tracking.
- **`list`** — List objects in a cloud object store bucket.
- **`OceanDataCatalog`** — Python API for searching the NOC STAC catalog and opening ARCO datasets as lazy `xarray.Dataset` objects with spatial and temporal subsetting.
- **Domain file support** (`--grid-filepath`) — Include model domain variables (e.g., longitude, latitude, grid metrics) in published stores.
- **Dask LocalCluster integration** — Parallel publishing of large simulations via a JSON-configurable LocalCluster.
- **Per-variable publishing** (`--variables`) — Select specific variables from multi-variable NetCDF files.
- **Chunk strategy control** (`--chunk-strategy`) — Override default chunk dimensions via a JSON configuration string.
- **NOC STAC catalog** — Four STAC collections published: `noc-npd-era5`, `noc-npd-jra55`, `noc-rapid-evolution`, `nsidc`.

**Full Changelog**: https://github.com/NOC-MSM/OceanDataStore/compare/v0.1.0...v0.2.0

## v0.1.0

### New Features

* Added support for writing and updating files to Zarr stores & Icechunk repositories in S3-compatibible cloud object stores (e.g., [JASMIN Object Store](https://help.jasmin.ac.uk/docs/short-term-project-storage/using-the-jasmin-object-store/)).

* Added `OceanDataCatalog` API to interface with a Spatio-Temporal Access Catalog ([STAC](https://stacspec.org/en)) to expose available collections of ocean model & observational data stored in the JASMIN Object Store, search catalogs by collection, variable names or platform (grid type) & subset & open Analysis-Ready Cloud Optimised datasets as lazy xarray Datasets.

* Added `noc-model-stac` STAC catalog creation CLI script, including logging, for NOC-NPD-ERA5v1, NOC-NPD-JRA55v1 and NOC-RAPID-Evolution collections.

**Full Changelog**: https://github.com/NOC-MSM/OceanDataStore/commits/v0.1.0