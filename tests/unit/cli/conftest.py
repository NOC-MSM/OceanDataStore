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
conftest.py

Shared fixtures for OceanDataStore CLI unit tests.
"""
from unittest.mock import MagicMock

import numpy as np
import pytest
import xarray as xr

from OceanDataStore.cli.object_store import ObjectStoreS3


@pytest.fixture(autouse=True)
def clear_fs_instance_cache():
    """
    Clear the fsspec instance cache before & after each test.
    fsspec caches filesystem instances by constructor arguments, so
    ObjectStoreS3 instances would otherwise be shared between tests.
    """
    ObjectStoreS3.clear_instance_cache()
    yield
    ObjectStoreS3.clear_instance_cache()


@pytest.fixture
def credentials_dict():
    """
    Fixture providing a dictionary of dummy S3 credentials for testing.
    """
    return {
        "access_key_id": "dummy_access_key_id",
        "secret_access_key": "dummy_secret",
        "endpoint_url": "https://example.com",
    }


@pytest.fixture
def store_with_args(credentials_dict, mocker, monkeypatch):
    """
    Fixture providing example ObjectStoreS3 instance with credentials read
    from environment variables (from_env=True).
    Mocks s3fs.S3FileSystem.__init__ to prevent real connection attempts.
    """
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", credentials_dict["access_key_id"])
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", credentials_dict["secret_access_key"])
    monkeypatch.setenv("AWS_ENDPOINT_URL", credentials_dict["endpoint_url"])
    mocker.patch("OceanDataStore.cli.object_store.s3fs.S3FileSystem.__init__", return_value=None)
    return ObjectStoreS3(anon=True, asynchronous=False, from_env=True)


@pytest.fixture
def mock_obj_store():
    """
    MagicMock ObjectStoreS3 including stubbed credential/option dicts.
    """
    store = MagicMock(spec=ObjectStoreS3)
    store._store_credentials = {
        "access_key_id": "dummy_access_key_id",
        "secret_access_key": "dummy_secret",
        "endpoint_url": "https://example.com",
    }
    store._storage_options = {
        "anon": False,
        "asynchronous": True,
        "secret": "dummy_secret",
        "key": "dummy_access_key_id",
        "client_kwargs": {"endpoint_url": "https://example.com"},
        "config_kwargs": {
            "request_checksum_calculation": "when_required",
            "response_checksum_validation": "when_required",
            },
    }
    store.get_storage_options.return_value = {}
    return store


@pytest.fixture
def simple_dataset():
    """
    Fixture providing sample xr.Dataset.
    """
    ds = xr.Dataset(
        {"tos": (["time_counter", "x", "y"], np.ones((5, 3, 3), dtype="float32"))},
        coords={"time_counter": np.arange(5)},
        )
    return ds


@pytest.fixture
def simple_dataarray(simple_dataset):
    """
    Fixture providing sample xr.DataArray.
    """
    da = simple_dataset["tos"]
    da.name = "tos"
    return da
