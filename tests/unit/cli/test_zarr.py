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
    send_to_zarr,
    update_zarr,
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
        store_ds["uo"].encoding["chunks"] = (1, 4)  # as returned by xr.open_zarr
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


class TestUpdateZarrStoreLocal:
    """
    End-to-end updates against a local Zarr store (mock object store returns empty storage options).
    """

    @staticmethod
    def _make_dataset(time_vals, offset=0.0):
        # tos values encode time + offset, so misaligned writes are detectable:
        time_vals = np.asarray(time_vals)
        tos = np.repeat((time_vals + offset).astype("float32")[:, None], 3, axis=1)
        return xr.Dataset({"tos": (["time_counter", "x"], tos)}, coords={"time_counter": time_vals})

    @pytest.fixture
    def url(self, tmp_path):
        # Seed store with tos = time for time_counter = [0, ..., 4] & curated global attributes:
        path = str(tmp_path / "store.zarr")
        ds = self._make_dataset(np.arange(5))
        ds.attrs = {"title": "curated", "keep": "me"}
        ds.to_zarr(path, mode="w", zarr_format=3)
        return path

    @pytest.mark.parametrize(
        ("source_times", "expected_tos"),
        [
            (np.arange(5, 7), [0, 1, 2, 3, 4, 105, 106]),
            (np.arange(1, 3), [0, 101, 102, 3, 4]),
            (np.arange(2, 7), [0, 1, 102, 103, 104, 105, 106]),
        ],
        ids=["append", "replace", "replace_and_append"],
    )
    @pytest.mark.parametrize("attrs", [None, {"title": "updated", "new": "x"}], ids=["no_attrs", "attrs"])
    def test_update_values_and_preserves_store_attrs(self, mock_obj_store, url, source_times, expected_tos, attrs):
        # Test store attrs are preserved, source-file attrs ignored & user attrs overlaid:
        # Local paths require storage_options=None (zarr rejects unused storage_options):
        mock_obj_store.get_storage_options.return_value = None
        source = self._make_dataset(source_times, offset=100.0)
        source.attrs = {"title": "from source file", "history": "source"}

        _update_zarr_store(data=source, obj_store=mock_obj_store, url=url, attrs=attrs)

        ds = xr.open_zarr(url)
        assert ds.attrs == {"title": "curated", "keep": "me", **(attrs or {})}
        # Values are float32 integers copied without arithmetic, so exact equality is justified:
        np.testing.assert_array_equal(
            ds["tos"].values, np.repeat(np.asarray(expected_tos, dtype="float32")[:, None], 3, axis=1)
        )


class TestZarrCredentials:
    @pytest.mark.parametrize("func", [send_to_zarr, update_zarr])
    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"credentials_file": 1}, "credentials_file must be a string"),
            ({"profile": 1}, "profile must be a string"),
            ({"from_env": "yes"}, "from_env must be a boolean"),
        ],
        ids=["credentials_file", "profile", "from_env"],
    )
    def test_invalid_credentials_type_raises(self, mocker, simple_dataset, func, kwargs, match):
        mock_cls = mocker.patch("OceanDataStore.cli.zarr.ObjectStoreS3")
        with pytest.raises(TypeError, match=match):
            func(file=simple_dataset, bucket="bucket", object_prefix="prefix", **kwargs)
        mock_cls.assert_not_called()

    def test_credentials_passed_to_object_store(self, mocker, simple_dataset):
        mock_cls = mocker.patch("OceanDataStore.cli.zarr.ObjectStoreS3")
        mocker.patch("OceanDataStore.cli.zarr._write_to_zarr")
        send_to_zarr(
            file=simple_dataset,
            bucket="bucket",
            object_prefix="prefix",
            credentials_file="credentials",
            profile="jasmin",
        )
        kwargs = mock_cls.call_args.kwargs
        assert kwargs["credentials_file"] == "credentials"
        assert kwargs["profile"] == "jasmin"
        assert kwargs["from_env"] is False
