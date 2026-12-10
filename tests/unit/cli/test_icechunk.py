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
test_icechunk.py

Unit tests for compatibility checks in OceanDataStore.cli.icechunk.

Authors:
    - Ollie Tooth
"""
import logging
from unittest.mock import MagicMock

import icechunk
import numpy as np
import pytest
import xarray as xr

from OceanDataStore.cli.exceptions import (
    AppendDimensionError,
    AppendDimensionSizeError,
    ChunkSizeError,
    DimensionNotFound,
    DimensionSizeError,
)
from OceanDataStore.cli.icechunk import (
    _check_icechunk_compatibility,
    _update_icechunk_store,
    _write_to_icechunk,
    send_to_icechunk,
    update_icechunk,
)


# --- Module Fixtures --- #
@pytest.fixture
def mock_repo():
    """Mock icechunk.Repository whose readonly_session().store is a MagicMock."""
    repo = MagicMock()
    repo.readonly_session.return_value.store = MagicMock()
    return repo


# --- Unit Tests --- #
class TestCheckIcechunkCompatibility:
    def test_store_not_found_raises(self, mocker, simple_dataset, mock_repo):
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr",
            side_effect=FileNotFoundError("store does not exist"),
        )
        with pytest.raises(FileNotFoundError, match="IcechunkStore not found"):
            _check_icechunk_compatibility(
                data=simple_dataset,
                dest="test/path",
                repo=mock_repo,
                branch="main",
                append_dim="time_counter",
                rechunk=None,
            )

    def test_dimension_size_mismatch_raises(self, mocker, simple_dataset, mock_repo):
        # Test DimensionSizeError when remote store has x=2 & source has x=3:
        store_ds = simple_dataset.isel(x=slice(0, 2))
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds
        )
        with pytest.raises(DimensionSizeError):
            _check_icechunk_compatibility(
                data=simple_dataset,
                dest="test/path",
                repo=mock_repo,
                branch="main",
                append_dim="time_counter",
                rechunk=None,
            )

    def test_dimension_not_found_raises(self, mocker, simple_dataset, mock_repo):
        # Test DimensionNotFound when source has additional 'z' dim:
        source_ds = xr.Dataset(
            {
                "tos": (
                    ["time_counter", "x", "y", "z"],
                    np.ones((5, 3, 3, 2), dtype="float32"),
                )
            },
            coords={"time_counter": np.arange(5)},
        )
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr", return_value=simple_dataset
        )
        with pytest.raises(DimensionNotFound):
            _check_icechunk_compatibility(
                data=source_ds,
                dest="test/path",
                repo=mock_repo,
                branch="main",
                append_dim="time_counter",
                rechunk=None,
            )

    def test_prepend_raises_append_dimension_error(self, mocker, simple_dataset, mock_repo):
        # Test AppendDimensionError when source data precedes store data in append_dim:
        store_ds = xr.Dataset(
            {"tos": (["time_counter", "x", "y"], np.ones((5, 3, 3), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds
        )

        with pytest.raises(AppendDimensionError):
            _check_icechunk_compatibility(
                data=simple_dataset,
                dest="test/path",
                repo=mock_repo,
                branch="main",
                append_dim="time_counter",
                rechunk=None,
            )

    def test_chunk_size_mismatch_raises(self, mocker, simple_dataset, mock_repo):
        # Test ChunkSizeError when store is chunked with x=3; rechunk requests x=2
        store_ds = simple_dataset.chunk({"time_counter": 5, "x": 3, "y": 3})
        store_ds["tos"].encoding["chunks"] = (5, 3, 3)  # as returned by xr.open_zarr
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds
        )
        with pytest.raises(ChunkSizeError):
            _check_icechunk_compatibility(
                data=simple_dataset,
                dest="test/path",
                repo=mock_repo,
                branch="main",
                append_dim="time_counter",
                rechunk={"x": 2},
            )

    def test_passes_for_valid_compatible_data(self, mocker, mock_repo):
        # Test compatibility check passes when appending is viable:
        store_ds = xr.Dataset(
            {"tos": (["time_counter", "x", "y"], np.ones((5, 3, 3), dtype="float32"))},
            coords={"time_counter": np.arange(5)},
        )
        source_ds = xr.Dataset(
            {"tos": (["time_counter", "x", "y"], np.ones((5, 3, 3), dtype="float32"))},
            coords={"time_counter": np.arange(5, 10)},
        )
        mocker.patch(
            "OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds
        )
        _check_icechunk_compatibility(
            data=source_ds,
            dest="test/path",
            repo=mock_repo,
            branch="main",
            append_dim="time_counter",
            rechunk=None,
        )


class TestWriteToIcechunk:
    def test_write_dataarray_calls_to_icechunk(self, mock_repo, mocker, caplog):
        # Test to_icechunk is called and timer logs "Sent tos to store" when writing DataArray:
        mock_to_icechunk = mocker.patch(
            "OceanDataStore.cli.icechunk.icechunk_xr.to_icechunk", return_value=None
        )
        dest = "bucket/prefix"

        da = xr.DataArray(
            np.ones((3, 3), dtype="float32"),
            dims=["time_counter", "x"],
            coords={"time_counter": np.arange(3)},
            name="tos",
        )

        with caplog.at_level(logging.INFO):
            _write_to_icechunk(data=da, dest=dest, repo=mock_repo, commit_message="test commit")

        mock_to_icechunk.assert_called_once()
        assert "Completed: Sent tos to store s3://bucket/prefix in" in caplog.text

    def test_write_dataset_calls_to_icechunk_and_logs_timer(self, mock_repo, mocker, caplog):
        # Test to_icechunk is called and timer logs "Sent dataset to store" when writing Dataset:
        mock_to_icechunk = mocker.patch(
            "OceanDataStore.cli.icechunk.icechunk_xr.to_icechunk", return_value=None
        )
        dest = "bucket/prefix"

        ds = xr.Dataset(
            {"tos": (["time_counter", "x"], np.ones((3, 3), dtype="float32"))},
            coords={"time_counter": np.arange(3)},
        )

        with caplog.at_level(logging.INFO):
            _write_to_icechunk(data=ds, dest=dest, repo=mock_repo, commit_message="test commit")

        mock_to_icechunk.assert_called_once()
        assert "Completed: Sent dataset to store s3://bucket/prefix in" in caplog.text


class TestUpdateIcechunkStore:
    def _make_dataset(self, time_vals):
        return xr.Dataset(
            {"tos": (["time_counter", "x"], np.ones((len(time_vals), 3), dtype="float32"))},
            coords={"time_counter": np.array(time_vals)},
        )

    def test_logs_passed_compatibility_checks(self, mock_repo, mocker, caplog):
        # Test "Passed Compatibility Checks" is always logged after compatibility check passes:
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.icechunk._append_to_icechunk", return_value=None)
        source_ds = self._make_dataset(np.arange(5, 10))
        dest = "bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_icechunk_store(
                data=source_ds, dest=dest, repo=mock_repo, commit_message="test commit"
            )

        assert f"Passed Compatibility Checks for IcechunkStore {dest}" in caplog.text

    def test_logs_updating_when_replace_only(self, mock_repo, mocker, caplog):
        # Test "Updating" is logged when source is fully within target (replace only, no append):
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.icechunk._replace_in_icechunk", return_value=None)
        source_ds = self._make_dataset(np.arange(2, 5))
        dest = "bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_icechunk_store(
                data=source_ds, dest=dest, repo=mock_repo, commit_message="test commit"
            )

        assert f"Updating {dest} along time_counter from 2 to 4." in caplog.text
        assert f"Appending to {dest}" not in caplog.text

    def test_logs_updating_and_appending_when_replace_and_append(self, mock_repo, mocker, caplog):
        # Test both "Updating" and "Appending" are logged when source overlaps and extends beyond target:
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.icechunk._replace_in_icechunk", return_value=None)
        mocker.patch("OceanDataStore.cli.icechunk._append_to_icechunk", return_value=None)
        source_ds = self._make_dataset(np.arange(2, 7))
        dest = "bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_icechunk_store(
                data=source_ds, dest=dest, repo=mock_repo, commit_message="test commit"
            )

        assert f"Updating {dest} along time_counter from 2 to 4." in caplog.text
        assert f"Appending to {dest} along time_counter from 5 to 6." in caplog.text

    def test_logs_appending_when_append_only(self, mock_repo, mocker, caplog):
        # Test "Appending to" is logged when source has no intersection with target (append only):
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(5))
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds)
        mocker.patch("OceanDataStore.cli.icechunk._append_to_icechunk", return_value=None)
        source_ds = self._make_dataset(np.arange(5, 10))
        dest = "bucket/prefix"

        with caplog.at_level(logging.INFO):
            _update_icechunk_store(
                data=source_ds, dest=dest, repo=mock_repo, commit_message="test commit"
            )

        assert f"Appending to {dest} along time_counter from 5 to 9." in caplog.text

    def test_raises_append_dimension_size_error(self, mock_repo, mocker):
        # Test AppendDimensionSizeError when source has non-contiguous overlap with target:
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        store_ds = self._make_dataset(np.arange(0, 10, 2))  # [0, 2, 4, 6, 8]
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=store_ds)
        source_ds = self._make_dataset(np.arange(0, 4))  # [0, 1, 2, 3] — non-contiguous overlap
        dest = "bucket/prefix"

        with pytest.raises(AppendDimensionSizeError):
            _update_icechunk_store(
                data=source_ds, dest=dest, repo=mock_repo, commit_message="test commit"
            )

    @pytest.mark.parametrize(
        ("target", "source", "region", "n_append"),
        [
            (np.arange(5), np.arange(2, 7), slice(2, 5), 2),  # replace & append
            (np.arange(10), np.arange(2, 5), slice(2, 5), 0),  # interior window
        ],
    )
    def test_replace_region_and_append_slice(self, mock_repo, mocker, target, source, region, n_append):
        # Test exact region & source slices passed to replace and append writers:
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=self._make_dataset(target))
        mock_replace = mocker.patch("OceanDataStore.cli.icechunk._replace_in_icechunk", return_value=None)
        mock_append = mocker.patch("OceanDataStore.cli.icechunk._append_to_icechunk", return_value=None)

        _update_icechunk_store(
            data=self._make_dataset(source), dest="bucket/prefix", repo=mock_repo, commit_message="test commit"
        )

        replace_kwargs = mock_replace.call_args.kwargs
        assert replace_kwargs["region"] == {"time_counter": region}
        np.testing.assert_array_equal(replace_kwargs["data"]["time_counter"].values, target[region])
        if n_append > 0:
            np.testing.assert_array_equal(
                mock_append.call_args.kwargs["data"]["time_counter"].values, source[-n_append:]
            )
        else:
            mock_append.assert_not_called()

    def test_misaligned_overlap_raises_without_writing(self, mock_repo, mocker):
        # Test gap in source overlap (target [0,1,2,3], source [1,3,4]) raises & no writer is called:
        mocker.patch("OceanDataStore.cli.icechunk._check_icechunk_compatibility", return_value=None)
        mocker.patch("OceanDataStore.cli.icechunk.xr.open_zarr", return_value=self._make_dataset(np.arange(4)))
        mock_replace = mocker.patch("OceanDataStore.cli.icechunk._replace_in_icechunk", return_value=None)
        mock_append = mocker.patch("OceanDataStore.cli.icechunk._append_to_icechunk", return_value=None)

        with pytest.raises(AppendDimensionSizeError):
            _update_icechunk_store(
                data=self._make_dataset([1, 3, 4]), dest="bucket/prefix", repo=mock_repo, commit_message="test"
            )

        mock_replace.assert_not_called()
        mock_append.assert_not_called()


class TestUpdateIcechunkStoreInMemory:
    """End-to-end updates against an in-memory Icechunk repository (real commits, no S3)."""

    @staticmethod
    def _make_dataset(time_vals, offset=0.0):
        # tos values encode time + offset, so misaligned writes are detectable:
        time_vals = np.asarray(time_vals)
        tos = np.repeat((time_vals + offset).astype("float32")[:, None], 3, axis=1)
        return xr.Dataset(
            {"tos": (["time_counter", "x"], tos)},
            coords={"time_counter": time_vals},
        )

    @pytest.fixture
    def repo(self):
        # Seed repository with tos = time for time_counter = [0, ..., 4] & curated global attributes:
        repo = icechunk.Repository.create(icechunk.in_memory_storage())
        _write_to_icechunk(
            data=self._make_dataset(np.arange(5)),
            dest="mem/repo",
            repo=repo,
            commit_message="seed",
            attrs={"title": "curated", "keep": "me"},
        )
        return repo

    @staticmethod
    def _read(repo):
        return xr.open_zarr(repo.readonly_session(branch="main").store, consolidated=False).load()

    @pytest.mark.parametrize(
        ("source_times", "expected_times", "expected_tos"),
        [
            # Replace [2, 3, 4] & append [5, 6]:
            (np.arange(2, 7), np.arange(7), [0, 1, 102, 103, 104, 105, 106]),
            # Interior window: replace [1, 2] only:
            (np.arange(1, 3), np.arange(5), [0, 101, 102, 3, 4]),
            # Pure append [5, 6]:
            (np.arange(5, 7), np.arange(7), [0, 1, 2, 3, 4, 105, 106]),
        ],
    )
    def test_update_writes_aligned_values(self, repo, source_times, expected_times, expected_tos):
        # Values are float32 integers copied without arithmetic, so exact equality is justified:
        _update_icechunk_store(
            data=self._make_dataset(source_times, offset=100.0),
            dest="mem/repo",
            repo=repo,
            commit_message="update",
        )

        ds = self._read(repo)
        np.testing.assert_array_equal(ds["time_counter"].values, expected_times)
        np.testing.assert_array_equal(
            ds["tos"].values, np.repeat(np.asarray(expected_tos, dtype="float32")[:, None], 3, axis=1)
        )

    def test_misaligned_overlap_raises_without_commit(self, repo):
        # Test gap in source overlap ([1, 3, 5] vs [0, ..., 4]) raises & leaves main unchanged:
        snapshot_before = repo.lookup_branch("main")

        with pytest.raises(AppendDimensionSizeError):
            _update_icechunk_store(
                data=self._make_dataset([1, 3, 5], offset=100.0),
                dest="mem/repo",
                repo=repo,
                commit_message="update",
            )

        assert repo.lookup_branch("main") == snapshot_before
        np.testing.assert_array_equal(self._read(repo)["time_counter"].values, np.arange(5))

    @pytest.mark.parametrize(
        "source_times",
        [np.arange(5, 7), np.arange(1, 3), np.arange(2, 7)],
        ids=["append", "replace", "replace_and_append"],
    )
    @pytest.mark.parametrize("attrs", [None, {"title": "updated", "new": "x"}], ids=["no_attrs", "attrs"])
    def test_update_preserves_store_attrs(self, repo, source_times, attrs):
        # Test store attrs are preserved, source-file attrs ignored & user attrs overlaid:
        source = self._make_dataset(source_times, offset=100.0)
        source.attrs = {"title": "from source file", "history": "source"}

        _update_icechunk_store(data=source, dest="mem/repo", repo=repo, commit_message="update", attrs=attrs)

        expected = {"title": "curated", "keep": "me", **(attrs or {})}
        assert self._read(repo).attrs == expected


class TestUpdateIcechunkErrors:
    """
    Errors raised while opening / writing to repositories must propagate (not be logged & skipped).
    """

    @staticmethod
    def _mock_obj_store(mocker, **method_kwargs):
        mock_cls = mocker.patch("OceanDataStore.cli.icechunk.ObjectStoreS3")
        for name, kwargs in method_kwargs.items():
            getattr(mock_cls.return_value, name).configure_mock(**kwargs)
        return mock_cls.return_value

    def test_update_missing_repo_raises(self, mocker, simple_dataset):
        self._mock_obj_store(mocker, open_icechunk_repo={"side_effect": icechunk.IcechunkError("no repo")})
        with pytest.raises(FileNotFoundError, match="Failed to open Icechunk repository at bucket/prefix"):
            update_icechunk(
                file=simple_dataset, bucket="bucket", object_prefix="prefix", credentials_file="credentials"
            )

    def test_update_write_error_propagates(self, mocker, simple_dataset):
        # Previously any IcechunkError (e.g., commit conflict) was logged as "Skipping Dataset" & swallowed:
        self._mock_obj_store(mocker)
        mocker.patch(
            "OceanDataStore.cli.icechunk._update_icechunk_store",
            side_effect=icechunk.IcechunkError("commit conflict"),
        )
        with pytest.raises(icechunk.IcechunkError, match="commit conflict"):
            update_icechunk(
                file=simple_dataset, bucket="bucket", object_prefix="prefix", credentials_file="credentials"
            )

    def test_update_no_variables_with_append_dim_raises(self, mocker, simple_dataset):
        self._mock_obj_store(mocker)
        with pytest.raises(ValueError, match="No variables to update"):
            update_icechunk(
                file=simple_dataset, bucket="bucket", object_prefix="prefix",
                credentials_file="credentials", append_dim="not_a_dim",
            )

    def test_send_create_error_raises(self, mocker, simple_dataset):
        # Previously raised UnboundLocalError ('repo') after logging at INFO level:
        self._mock_obj_store(mocker, create_icechunk_repo={"side_effect": icechunk.IcechunkError("repo exists")})
        with pytest.raises(icechunk.IcechunkError, match="repo exists"):
            send_to_icechunk(
                file=simple_dataset, bucket="bucket", object_prefix="prefix", credentials_file="credentials"
            )
