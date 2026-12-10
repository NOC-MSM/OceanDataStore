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
test_utils.py

Unit tests for utility functions in OceanDataStore.cli.utils.
"""
import logging
import re

import numpy as np
import pytest
import xarray as xr

from OceanDataStore.cli.exceptions import (
    AppendDimensionOrderError,
    AppendDimensionSizeError,
    ChunkSizeError,
)
from OceanDataStore.cli.utils import (
    CaptureWarningsPlugin,
    Timer,
    _check_chunk_sizes,
    _get_append_dim_overlap,
    _preprocess_dataset,
)


# --- Unit Tests --- #
class TestGetAppendDimOverlap:
    @pytest.mark.parametrize(
        ("target", "source", "expected"),
        [
            (np.arange(5), np.arange(5, 10), (5, 0)),  # pure append
            (np.arange(5), np.arange(2, 5), (2, 3)),  # replace tail only
            (np.arange(5), np.arange(2, 7), (2, 3)),  # replace tail & append
            (np.arange(10), np.arange(2, 5), (2, 3)),  # interior window
            (np.arange(5), np.arange(5), (0, 5)),  # exact match
            (np.arange(5), np.array([4]), (4, 1)),  # final value only
            (np.arange(0.0, 5.0), np.arange(3.0, 8.0), (3, 2)),  # float values
        ],
    )
    def test_numeric_overlap(self, target, source, expected):
        assert _get_append_dim_overlap(source, target, "time_counter", "dest") == expected

    def test_datetime64_overlap(self):
        # Monthly datetime64 axis: target Jan–Jun 2000, source Apr–Aug 2000:
        target = np.arange("2000-01", "2000-07", dtype="datetime64[M]").astype("datetime64[ns]")
        source = np.arange("2000-04", "2000-09", dtype="datetime64[M]").astype("datetime64[ns]")
        assert _get_append_dim_overlap(source, target, "time_counter", "dest") == (3, 3)

    def test_cftime_overlap(self):
        # 360_day calendar axis as cftime object array:
        cftime = pytest.importorskip("cftime")
        target = np.array([cftime.Datetime360Day(2000, m, 16) for m in range(1, 7)])
        source = np.array([cftime.Datetime360Day(2000, m, 16) for m in range(4, 9)])
        assert _get_append_dim_overlap(source, target, "time_counter", "dest") == (3, 3)

    @pytest.mark.parametrize(
        ("target", "source", "object_name"),
        [
            (np.array([0, 2, 1, 3]), np.array([4, 5]), "dest"),  # unordered target
            (np.array([0, 1, 1, 2]), np.array([3, 4]), "dest"),  # duplicated target
            (np.arange(5), np.array([5, 7, 6]), "source data"),  # unordered source
            (np.arange(5), np.array([3, 4, 4]), "source data"),  # duplicated source
            (
                np.array(["2000-01", "NaT", "2000-03"], dtype="datetime64[ns]"),
                np.array(["2000-04"], dtype="datetime64[ns]"),
                "dest",
            ),  # NaT in target
        ],
    )
    def test_not_strictly_increasing_raises(self, target, source, object_name):
        with pytest.raises(AppendDimensionOrderError, match=f"in {object_name} are not strictly increasing"):
            _get_append_dim_overlap(source, target, "time_counter", "dest")

    @pytest.mark.parametrize(
        ("target", "source"),
        [
            (np.arange(4), np.array([1, 3, 4])),  # gap in source overlap
            (np.array([0, 2, 4, 6]), np.array([1, 2])),  # source[0] not in target
            (np.arange(0, 10, 2), np.arange(4)),  # source interleaves target values
            (np.array([0, 1, 3]), np.array([1, 2, 3, 4])),  # source has value missing from target
        ],
    )
    def test_misaligned_overlap_raises(self, target, source):
        with pytest.raises(AppendDimensionSizeError):
            _get_append_dim_overlap(source, target, "time_counter", "dest")



class TestTimer:
    def test_send_dataset_action(self):
        t = Timer("send", "dest/path")
        assert t.action == "Sent dataset to"

    def test_send_variable_action(self):
        t = Timer("send", "dest/path", var="tos")
        assert t.action == "Sent tos to"

    def test_replace_dataset_action(self):
        t = Timer("replace", "dest/path")
        assert t.action == "Updated"

    def test_replace_variable_action(self):
        t = Timer("replace", "dest/path", var="tos")
        assert t.action == "Updated tos in"

    def test_append_dataset_action(self):
        t = Timer("append", "dest/path")
        assert t.action == "Appended to"

    def test_append_variable_action(self):
        t = Timer("append", "dest/path", var="tos")
        assert t.action == "Appended tos to"

    def test_invalid_action_raises(self):
        with pytest.raises(ValueError, match="Invalid action"):
            Timer("invalid", "dest/path")

    def test_context_manager_sets_timing(self):
        with Timer("send", "dest/path") as t:
            pass
        assert hasattr(t, "t_start")
        assert hasattr(t, "t_end")
        assert t.t_end >= t.t_start


class TestCaptureWarningsPlugin:
    def test_setup_calls_capture_warnings_true(self, mocker):
        mock_capture = mocker.patch("OceanDataStore.cli.utils.logging.captureWarnings")
        plugin = CaptureWarningsPlugin()
        plugin.setup(None)
        mock_capture.assert_called_once_with(True)

    def test_teardown_calls_capture_warnings_false(self, mocker):
        mock_capture = mocker.patch("OceanDataStore.cli.utils.logging.captureWarnings")
        plugin = CaptureWarningsPlugin()
        plugin.teardown(None)
        mock_capture.assert_called_once_with(False)


class TestPreprocessDataset:
    def test_invalid_filepaths_type(self):
        with pytest.raises(TypeError, match="filepaths must be a list"):
            _preprocess_dataset(file=42)

    def test_list_with_non_string_element(self):
        with pytest.raises(TypeError, match="filepaths must be a list of strings"):
            _preprocess_dataset(file=[1, 2])

    def test_str_invalid_extension(self):
        with pytest.raises(ValueError, match="Invalid file extension"):
            _preprocess_dataset(file="data.nc4")

    def test_list_invalid_extension(self):
        with pytest.raises(ValueError, match="Invalid file extension"):
            _preprocess_dataset(file=["data.nc4"])

    def test_invalid_rechunk_type(self):
        with pytest.raises(TypeError, match="rechunk must be a dictionary"):
            _preprocess_dataset(file="data.nc", rechunk=42)

    def test_invalid_append_dim_type(self):
        with pytest.raises(TypeError, match="append_dim must be a string"):
            _preprocess_dataset(file="data.nc", append_dim=5)

    def test_invalid_update_coords_type(self):
        with pytest.raises(TypeError, match="update_coords must be a dictionary"):
            _preprocess_dataset(file="data.nc", update_coords="bad")

    def test_invalid_grid_filepath_type(self):
        with pytest.raises(TypeError, match="grid_filepath must be a string"):
            _preprocess_dataset(file="data.nc", grid_filepath=99)

    def test_invalid_attrs_type(self):
        with pytest.raises(TypeError, match="attrs must be a dictionary"):
            _preprocess_dataset(file="data.nc", attrs="bad")

    def test_invalid_parallel_type(self):
        with pytest.raises(TypeError, match="parallel must be a boolean"):
            _preprocess_dataset(file="data.nc", parallel="yes")

    def test_glob_no_files_raises(self):
        # Error message reports the glob pattern (not an empty list of matches):
        pattern = "/tmp/nonexistent_ods_test_glob_*.nc"
        with pytest.raises(FileNotFoundError, match=re.escape(f"No files found matching {pattern}")):
            _preprocess_dataset(file=pattern)

    def test_dataset_input_passes_validation(self, simple_dataset):
        result = _preprocess_dataset(file=simple_dataset)
        assert isinstance(result, xr.Dataset)

    def test_netcdf4_single_and_multi_file(self, simple_dataset, tmp_path):
        # Test NetCDF4 (HDF5) files can be opened with the installed dependencies (h5netcdf[h5py]):
        paths = []
        for i, sl in enumerate([slice(0, 2), slice(2, 5)]):
            path = tmp_path / f"data_{i}.nc"
            simple_dataset.isel(time_counter=sl).to_netcdf(path, engine="h5netcdf")
            paths.append(str(path))

        ds_single = _preprocess_dataset(file=paths[0])
        assert ds_single.sizes["time_counter"] == 2

        ds_multi = _preprocess_dataset(file=str(tmp_path / "data_*.nc"))
        np.testing.assert_array_equal(ds_multi["time_counter"].values, np.arange(5))

    def test_update_coords_without_rechunk(self, simple_dataset, tmp_path):
        # Test coordinates are updated from grid file when no chunk strategy is given (previously KeyError):
        grid = xr.Dataset({"glamt": (["t", "x", "y"], np.full((1, 3, 3), 2.5, dtype="float64"))})
        grid_path = tmp_path / "grid.nc"
        grid.to_netcdf(grid_path, engine="h5netcdf")

        ds = _preprocess_dataset(
            file=simple_dataset, update_coords={"nav_lon": "glamt"}, grid_filepath=str(grid_path)
        )

        assert ds["nav_lon"].dims == ("x", "y")
        # Values are copied without arithmetic, so exact equality is justified:
        np.testing.assert_array_equal(ds["nav_lon"].values, np.full((3, 3), 2.5))

    def test_update_coords_with_partial_rechunk(self, simple_dataset, tmp_path):
        # Test only grid dims included in rechunk are rechunked (others remain single chunk):
        grid = xr.Dataset({"glamt": (["t", "x", "y"], np.ones((1, 3, 3)))})
        grid_path = tmp_path / "grid.nc"
        grid.to_netcdf(grid_path, engine="h5netcdf")

        ds = _preprocess_dataset(
            file=simple_dataset, rechunk={"x": 1}, update_coords={"nav_lon": "glamt"}, grid_filepath=str(grid_path)
        )

        assert ds["nav_lon"].chunks == ((1, 1, 1), (3,))


class TestTimerLogging:
    def test_logs_on_success(self, caplog):
        with caplog.at_level(logging.INFO), Timer(action="send", dest="bucket/prefix"):
            pass
        assert "Completed: Sent dataset to store s3://bucket/prefix" in caplog.text

    def test_does_not_log_completed_on_exception(self, caplog):
        with caplog.at_level(logging.INFO), pytest.raises(RuntimeError), Timer(action="send", dest="bucket/prefix"):
            raise RuntimeError("write failed")
        assert "Completed" not in caplog.text


class TestCheckChunkSizes:
    @staticmethod
    def _store(chunks_tos, chunks_sos):
        # Mimic xr.open_zarr: encoded (on-store) chunks are stored per variable in .encoding:
        ds = xr.Dataset(
            {
                "tos": (["time_counter", "x"], np.ones((4, 6))),
                "sos": (["time_counter", "x"], np.ones((4, 6))),
            },
            coords={"time_counter": np.arange(4)},
        )
        ds["tos"].encoding["chunks"] = chunks_tos
        ds["sos"].encoding["chunks"] = chunks_sos
        # Index coordinate written with default (non-rechunked) chunks:
        ds["time_counter"].encoding["chunks"] = (4,)
        return ds

    def test_none_rechunk_passes(self):
        _check_chunk_sizes(self._store((1, 6), (1, 6)), rechunk=None)

    def test_matching_chunks_pass(self):
        # Index coordinate chunks (4,) must not trigger an error for time_counter=1:
        _check_chunk_sizes(self._store((1, 6), (1, 6)), rechunk={"time_counter": 1, "x": 6})

    def test_mismatched_chunks_raise(self):
        with pytest.raises(ChunkSizeError):
            _check_chunk_sizes(self._store((1, 6), (1, 6)), rechunk={"x": 3})

    def test_heterogeneous_store_chunks(self):
        # Dataset.chunks raises for inconsistent chunks; per-variable check identifies the mismatch:
        store = self._store((1, 6), (1, 3))
        with pytest.raises(ChunkSizeError):
            _check_chunk_sizes(store, rechunk={"x": 6})
        _check_chunk_sizes(store, rechunk={"time_counter": 1})
