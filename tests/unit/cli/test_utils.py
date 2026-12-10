"""
test_utils.py

Unit tests for utility functions in OceanDataStore.cli.utils.
"""
import numpy as np
import pytest
import xarray as xr

from OceanDataStore.cli.exceptions import (
    AppendDimensionOrderError,
    AppendDimensionSizeError,
)
from OceanDataStore.cli.utils import (
    CaptureWarningsPlugin,
    Timer,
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
        with pytest.raises(FileNotFoundError):
            _preprocess_dataset(file="/tmp/nonexistent_ods_test_glob_*.nc")

    def test_dataset_input_passes_validation(self, simple_dataset):
        result = _preprocess_dataset(file=simple_dataset)
        assert isinstance(result, xr.Dataset)
