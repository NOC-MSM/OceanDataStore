"""
test_zarr.py

Description:
Unit tests for zarr.py functions in OceanDataStore.cli.

Authors:
    - Ollie Tooth
"""
import logging

import numpy as np
import pytest
import xarray as xr

from OceanDataStore.cli.exceptions import (
    AppendDimensionError,
    AppendDimensionSizeError,
    ChunkSizeError,
    DimensionNotFound,
    DimensionSizeError,
    ObjectNotFound,
)
from OceanDataStore.cli.zarr import (
    _check_zarr_compatibility,
    _update_zarr_store,
    _write_to_zarr,
)


# --- Unit Tests --- #
class TestCheckZarrCompatibility:
    def test_object_not_found_raises(self, mock_obj_store, mocker):
        # Test ObjectNotFound when no store exists at the given URL:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=False)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        )
        with pytest.raises(ObjectNotFound):
            _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")

    def test_store_not_found_raises(self, mock_obj_store, mocker):
        # Test FileNotFoundError when zarr version is incompatible with the store:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", side_effect=FileNotFoundError("incompatible format"))
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        )
        with pytest.raises(FileNotFoundError):
            _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")

    def test_dimension_not_found_raises(self, mock_obj_store, mocker):
        # Test DimensionNotFound when source has additional 'x' dim not in store:
        store_ds = xr.Dataset(
            {"uo": (["time_counter"], np.ones(5, dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        )
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        with pytest.raises(DimensionNotFound):
            _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")

    def test_dimension_size_mismatch_raises(self, mock_obj_store, mocker):
        # Test DimensionSizeError when store has x=3 & source has x=4:
        store_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 3), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        ).chunk({"time_counter": 1, "x": 3})
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        with pytest.raises(DimensionSizeError):
            _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")

    def test_prepend_raises_append_dimension_error(self, mock_obj_store, mocker):
        # Test AppendDimensionError when source data precedes store data in append_dim:
        store_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        ).chunk({"time_counter": 1, "x": 4})
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(0, 5)},
        )
        with pytest.raises(AppendDimensionError):
            _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")

    def test_chunk_size_mismatch_raises(self, mock_obj_store, mocker):
        # Test ChunkSizeError when store is chunked with x=4; rechunk requests x=2:
        store_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        ).chunk({"time_counter": 1, "x": 4})
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        with pytest.raises(ChunkSizeError):
            _check_zarr_compatibility(
                data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key",
                rechunk={"x": 2},
            )

    def test_passes_for_valid_compatible_data(self, mock_obj_store, mocker):
        # Test compatibility check passes when appending is viable:
        store_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        ).chunk({"time_counter": 1, "x": 4})
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = xr.Dataset(
            {"uo": (["time_counter", "x"], np.ones((5, 4), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        _check_zarr_compatibility(data=source_ds, obj_store=mock_obj_store, url="s3://bucket/key")


class TestWriteToZarr:
    def test_logs_skip_when_store_exists(self, mock_obj_store, mocker, caplog):
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=True)
        mock_to_zarr = mocker.patch.object(xr.Dataset, "to_zarr", return_value=None)
        url = "s3://bucket/prefix"

        da = xr.DataArray(np.ones((3, 3), dtype="float32"),
                          dims=["time_counter", "x"],
                          coords={"time_counter": np.arange(3)},
                          name="tos",
                          )

        with caplog.at_level(logging.INFO):
            _write_to_zarr(data=da, obj_store=mock_obj_store, url=url)

        assert f"Skipping Variable: Store already exists at {url}" in caplog.text
        mock_to_zarr.assert_not_called()

    def test_write_dataarray_calls_to_zarr(self, mock_obj_store, mocker, caplog):
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=False)
        mock_to_zarr = mocker.patch.object(xr.Dataset, "to_zarr", return_value=None)
        url = "s3://bucket/prefix"

        da = xr.DataArray(np.ones((3, 3), dtype="float32"),
                          dims=["time_counter", "x"],
                          coords={"time_counter": np.arange(3)},
                          name="tos",
                          )

        with caplog.at_level(logging.INFO):
            _write_to_zarr(data=da, obj_store=mock_obj_store, url=url)

        mock_to_zarr.assert_called_once()
        assert "Completed: Sent tos to store s3://bucket/prefix in" in caplog.text

    def test_write_dataset_calls_to_zarr_and_logs_timer(self, mock_obj_store, mocker, caplog):
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_store", return_value=False)
        mock_to_zarr = mocker.patch.object(xr.Dataset, "to_zarr", return_value=None)
        url = "s3://bucket/prefix"

        ds = xr.Dataset({"tos": (["time_counter", "x"],
                                 np.ones((3, 3), dtype="float32")
                                 )},
                        coords={"time_counter": np.arange(3)},
                        )

        with caplog.at_level(logging.INFO):
            _write_to_zarr(data=ds, obj_store=mock_obj_store, url=url)

        mock_to_zarr.assert_called_once()
        assert "Completed: Sent dataset to store s3://bucket/prefix in" in caplog.text


class TestUpdateZarrStore:
    def _make_dataset(self, time_vals):
        return xr.Dataset(
            {"tos": (["time_counter", "x"], np.ones((len(time_vals), 3), dtype="float32"))},
            coords={"time_counter": np.array(time_vals)},
        )

    def test_logs_passed_compatibility_checks(self, mock_obj_store, mocker, caplog):
        # Test "Passed Compatibility Checks" is always logged after compatibility check passes:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.zarr._append_to_zarr", return_value=None)
        source_ds = self._make_dataset(np.arange(5, 10))
        url = "s3://bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_zarr_store(data=source_ds, obj_store=mock_obj_store, url=url)

        assert f"Passed Compatibility Checks for store {url}" in caplog.text

    def test_logs_updating_when_replace_only(self, mock_obj_store, mocker, caplog):
        # Test "Updating" is logged when source is fully within target (replace only, no append):
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.zarr._replace_in_zarr", return_value=None)
        source_ds = self._make_dataset(np.arange(2, 5))
        url = "s3://bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_zarr_store(data=source_ds, obj_store=mock_obj_store, url=url)

        assert f"Updating {url} along time_counter from 2 to 4." in caplog.text
        assert f"Appending to {url}" not in caplog.text

    def test_logs_updating_and_appending_when_replace_and_append(self, mock_obj_store, mocker, caplog):
        # Test both "Updating" and "Appending" are logged when source overlaps and extends beyond target:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.zarr._replace_in_zarr", return_value=None)
        mocker.patch("OceanDataStore.cli.zarr._append_to_zarr", return_value=None)
        source_ds = self._make_dataset(np.arange(2, 7))
        url = "s3://bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_zarr_store(data=source_ds, obj_store=mock_obj_store, url=url)

        assert f"Updating {url} along time_counter from 2 to 4." in caplog.text
        assert f"Appending to {url} along time_counter from 5 to 6." in caplog.text

    def test_logs_appending_when_append_only(self, mock_obj_store, mocker, caplog):
        # Test only "Appending to" is logged when source has no intersection with target (append only):
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        mock_replace = mocker.patch("OceanDataStore.cli.zarr._replace_in_zarr", return_value=None)
        mock_append = mocker.patch("OceanDataStore.cli.zarr._append_to_zarr", return_value=None)
        source_ds = self._make_dataset(np.arange(5, 10))
        url = "s3://bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_zarr_store(data=source_ds, obj_store=mock_obj_store, url=url)

        assert f"Updating {url}" not in caplog.text
        assert f"Appending to {url} along time_counter from 5 to 9." in caplog.text
        mock_replace.assert_not_called()
        np.testing.assert_array_equal(
            mock_append.call_args.kwargs["data"]["time_counter"].values, np.arange(5, 10)
        )

    @pytest.mark.parametrize(
        ("target", "source", "region", "n_append"),
        [
            (np.arange(5), np.arange(2, 7), slice(2, 5), 2),  # replace & append
            (np.arange(10), np.arange(2, 5), slice(2, 5), 0),  # interior window
        ],
    )
    def test_replace_region_and_append_slice(self, mock_obj_store, mocker, target, source, region, n_append):
        # Test exact region & source slices passed to replace and append writers:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=self._make_dataset(target))
        mock_replace = mocker.patch("OceanDataStore.cli.zarr._replace_in_zarr", return_value=None)
        mock_append = mocker.patch("OceanDataStore.cli.zarr._append_to_zarr", return_value=None)

        _update_zarr_store(data=self._make_dataset(source), obj_store=mock_obj_store, url="s3://bucket/prefix")

        replace_kwargs = mock_replace.call_args.kwargs
        assert replace_kwargs["region"] == {"time_counter": region}
        np.testing.assert_array_equal(replace_kwargs["data"]["time_counter"].values, target[region])
        if n_append > 0:
            np.testing.assert_array_equal(
                mock_append.call_args.kwargs["data"]["time_counter"].values, source[-n_append:]
            )
        else:
            mock_append.assert_not_called()

    def test_misaligned_overlap_raises_without_writing(self, mock_obj_store, mocker):
        # Test gap in source overlap (target [0,1,2,3], source [1,3,4]) raises & no writer is called:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=self._make_dataset(np.arange(4)))
        mock_replace = mocker.patch("OceanDataStore.cli.zarr._replace_in_zarr", return_value=None)
        mock_append = mocker.patch("OceanDataStore.cli.zarr._append_to_zarr", return_value=None)

        with pytest.raises(AppendDimensionSizeError):
            _update_zarr_store(
                data=self._make_dataset([1, 3, 4]), obj_store=mock_obj_store, url="s3://bucket/prefix"
            )

        mock_replace.assert_not_called()
        mock_append.assert_not_called()

    def test_raises_append_dimension_size_error(self, mock_obj_store, mocker):
        # Test AppendDimensionSizeError when source has non-contiguous overlap with target:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(0, 10, 2))  # [0, 2, 4, 6, 8]
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        source_ds = self._make_dataset(np.arange(0, 4))  # [0, 1, 2, 3] — 0 & 2 intersect, but 1 & 3 fall within range
        url = "s3://bucket/prefix"

        with pytest.raises(AppendDimensionSizeError):
            _update_zarr_store(data=source_ds, obj_store=mock_obj_store, url=url)

    def test_logs_sending_variable_for_new_dataarray(self, mock_obj_store, mocker, caplog):
        # Test "Sending Variable" is logged when DataArray variable is not present in target store:
        mocker.patch("OceanDataStore.cli.zarr._check_zarr_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))  # contains "tos"
        mocker.patch("OceanDataStore.cli.zarr.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.zarr._write_to_zarr", return_value=None)
        source_da = xr.DataArray(
            np.ones((5, 3), dtype="float32"),
            dims=["time_counter", "x"],
            coords={"time_counter": np.arange(5, 10)},
            name="so",
        )
        url = "s3://bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_zarr_store(data=source_da, obj_store=mock_obj_store, url=url)

        assert "Sending Variable so" in caplog.text
