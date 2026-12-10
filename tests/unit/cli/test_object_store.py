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
test_object_store.py

Description:
Unit tests for the ObjectStoreS3 class in OceanDataStore.cli.object_store.

Authors:
    - Ollie Tooth
"""

import copy
import json
import logging

import pytest

from OceanDataStore.cli.object_store import ObjectStoreS3

# Dummy AWS-style credentials file with two profiles (no real credentials):
CREDENTIALS_INI = """\
[default]
aws_access_key_id = dummy_access_key_id
aws_secret_access_key = dummy_secret
endpoint_url = https://example.com

[other]
aws_access_key_id = other_access_key_id
aws_secret_access_key = other_secret
endpoint_url = https://other.example.com
"""


# --- Module Fixtures --- #
@pytest.fixture
def credentials_file(tmp_path):
    path = tmp_path / "credentials"
    path.write_text(CREDENTIALS_INI)
    return path


@pytest.fixture
def mock_s3fs_init(mocker):
    return mocker.patch("OceanDataStore.cli.object_store.s3fs.S3FileSystem.__init__", return_value=None)


# --- Unit Tests --- #
class TestObjectStoreS3Initialization:
    def test_init_with_args(self, store_with_args, credentials_dict):
        # Test environment credentials and remote options are set correctly:
        assert store_with_args._store_credentials == credentials_dict
        assert store_with_args._storage_options["anon"] is True
        assert store_with_args._storage_options["asynchronous"] is False

    def test_init_with_credentials_file(self, credentials_file, credentials_dict, mock_s3fs_init):
        store = ObjectStoreS3(credentials_file=str(credentials_file))
        assert store._store_credentials == credentials_dict
        assert store._storage_options["key"] == credentials_dict["access_key_id"]
        assert store._storage_options["secret"] == credentials_dict["secret_access_key"]
        assert store._storage_options["client_kwargs"]["endpoint_url"] == credentials_dict["endpoint_url"]

    def test_init_with_profile(self, credentials_file, mock_s3fs_init):
        store = ObjectStoreS3(credentials_file=str(credentials_file), profile="other")
        assert store._store_credentials["access_key_id"] == "other_access_key_id"
        assert store._store_credentials["endpoint_url"] == "https://other.example.com"

    def test_init_defaults_to_aws_credentials_file(self, credentials_file, mock_s3fs_init, monkeypatch, tmp_path):
        # No arguments -> 'default' profile of ~/.aws/credentials:
        monkeypatch.delenv("AWS_SHARED_CREDENTIALS_FILE", raising=False)
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / ".aws").mkdir()
        credentials_file.rename(tmp_path / ".aws" / "credentials")
        store = ObjectStoreS3()
        assert store._store_credentials["access_key_id"] == "dummy_access_key_id"

    def test_init_from_env_unset_defaults_to_none(self, mock_s3fs_init, monkeypatch):
        for var in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_ENDPOINT_URL"):
            monkeypatch.delenv(var, raising=False)
        store = ObjectStoreS3(anon=True, asynchronous=False, from_env=True)
        assert store._store_credentials == {"access_key_id": None, "secret_access_key": None, "endpoint_url": None}

    @pytest.mark.parametrize("kwargs", [{"credentials_file": "credentials"}, {"profile": "other"}])
    def test_init_from_env_with_credentials_file_raises(self, mock_s3fs_init, kwargs):
        with pytest.raises(ValueError, match="not both"):
            ObjectStoreS3(from_env=True, **kwargs)


class TestObjectStoreS3LoadCredentialsFile:
    def test_default_profile(self, credentials_file, credentials_dict):
        assert ObjectStoreS3.load_credentials_file(credentials_file=str(credentials_file)) == credentials_dict

    def test_named_profile(self, credentials_file):
        creds = ObjectStoreS3.load_credentials_file(credentials_file=str(credentials_file), profile="other")
        assert creds == {
            "access_key_id": "other_access_key_id",
            "secret_access_key": "other_secret",
            "endpoint_url": "https://other.example.com",
        }

    def test_shared_credentials_file_env_var(self, credentials_file, monkeypatch):
        monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(credentials_file))
        assert ObjectStoreS3.load_credentials_file(profile="other")["access_key_id"] == "other_access_key_id"

    def test_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            ObjectStoreS3.load_credentials_file(credentials_file="/nonexistent/ods_test_credentials")

    def test_missing_profile_lists_profile_names(self, credentials_file):
        with pytest.raises(ValueError, match=r"Profile 'missing' not found.*\['default', 'other'\]"):
            ObjectStoreS3.load_credentials_file(credentials_file=str(credentials_file), profile="missing")

    @pytest.mark.parametrize("key", ["aws_access_key_id", "aws_secret_access_key"])
    def test_missing_key_raises(self, tmp_path, key):
        path = tmp_path / "credentials"
        path.write_text("\n".join(line for line in CREDENTIALS_INI.splitlines() if not line.startswith(key)))
        with pytest.raises(ValueError, match=f"'{key}' not defined in profile 'default'"):
            ObjectStoreS3.load_credentials_file(credentials_file=str(path))

    def test_missing_endpoint_url_warns(self, tmp_path, caplog):
        path = tmp_path / "credentials"
        path.write_text("[default]\naws_access_key_id = a\naws_secret_access_key = b\n")
        with caplog.at_level(logging.WARNING):
            creds = ObjectStoreS3.load_credentials_file(credentials_file=str(path))
        assert creds["endpoint_url"] is None
        assert "'endpoint_url' not defined" in caplog.text

    def test_session_token_warns(self, tmp_path, caplog):
        path = tmp_path / "credentials"
        path.write_text(CREDENTIALS_INI.replace("[other]", "aws_session_token = c\n\n[other]"))
        with caplog.at_level(logging.WARNING):
            creds = ObjectStoreS3.load_credentials_file(credentials_file=str(path))
        assert "session_token" not in creds
        assert "'aws_session_token' is not supported" in caplog.text

    def test_json_credentials_file_raises_migration_hint(self, tmp_path):
        path = tmp_path / "credentials.json"
        path.write_text(json.dumps({"token": "a", "secret": "b", "endpoint_url": "https://example.com"}))
        with pytest.raises(ValueError, match="JSON credentials files are no longer supported"):
            ObjectStoreS3.load_credentials_file(credentials_file=str(path))


class TestObjectStoreS3GetRemoteOptions:
    def test_get_storage_options_contents(self, store_with_args):
        opts = store_with_args._storage_options
        assert "anon" in opts
        assert "asynchronous" in opts
        assert "secret" in opts
        assert "key" in opts
        assert "client_kwargs" in opts
        assert "config_kwargs" in opts

    def test_get_storage_options_values(self, store_with_args, credentials_dict):
        opts = store_with_args.get_storage_options()
        assert opts["anon"] is True
        assert opts["asynchronous"] is False
        assert opts["secret"] == credentials_dict["secret_access_key"]
        assert opts["key"] == credentials_dict["access_key_id"]
        assert opts["client_kwargs"]["endpoint_url"] == credentials_dict["endpoint_url"]
        assert opts["config_kwargs"]["request_checksum_calculation"] == "when_required"
        assert opts["config_kwargs"]["response_checksum_validation"] == "when_required"

    def test_get_storage_options_async(self, store_with_args, credentials_dict):
        opts = store_with_args.get_storage_options(set_async=True)
        # Updated asynchronous option:
        assert opts["asynchronous"] is True
        # Remaining storage options remain unchanged:
        assert opts["anon"] is True
        assert opts["secret"] == credentials_dict["secret_access_key"]
        assert opts["key"] == credentials_dict["access_key_id"]
        assert opts["client_kwargs"]["endpoint_url"] == credentials_dict["endpoint_url"]
        assert opts["config_kwargs"]["request_checksum_calculation"] == "when_required"
        assert opts["config_kwargs"]["response_checksum_validation"] == "when_required"

    def test_get_storage_options_async_does_not_mutate_instance(self, store_with_args):
        # Requesting asynchronous options must not change the instance's own options:
        store_with_args.get_storage_options(set_async=True)
        assert store_with_args._storage_options["asynchronous"] is False
        assert store_with_args.get_storage_options()["asynchronous"] is False


class TestObjectStoreS3IcechunkConfig:
    def test_icechunk_config_does_not_mutate_inputs(self, store_with_args, credentials_dict, mocker):
        mock_s3_storage = mocker.patch("OceanDataStore.cli.object_store.icechunk.s3_storage")
        mocker.patch("OceanDataStore.cli.object_store.icechunk.RepositoryConfig")
        storage_config_kwargs = {"region": "us-east-1", "force_path_style": True}
        storage_settings_kwargs = {"unsafe_use_conditional_update": False}
        repository_config_kwargs = {}
        inputs = copy.deepcopy([storage_config_kwargs, storage_settings_kwargs, repository_config_kwargs])

        store_with_args._icechunk_storage_and_config(
            bucket="bucket",
            prefix="prefix",
            storage_config_kwargs=storage_config_kwargs,
            storage_settings_kwargs=storage_settings_kwargs,
            repository_config_kwargs=repository_config_kwargs,
        )

        # Input configs are unchanged (no bucket, prefix or credentials inserted):
        assert [storage_config_kwargs, storage_settings_kwargs, repository_config_kwargs] == inputs
        # Storage is defined using bucket, prefix & instance credentials:
        kwargs = mock_s3_storage.call_args.kwargs
        assert kwargs["bucket"] == "bucket"
        assert kwargs["prefix"] == "prefix"
        assert kwargs["access_key_id"] == credentials_dict["access_key_id"]
        assert kwargs["secret_access_key"] == credentials_dict["secret_access_key"]
        assert kwargs["endpoint_url"] == credentials_dict["endpoint_url"]

    def test_icechunk_config_user_values_take_precedence(self, store_with_args, mocker):
        mock_s3_storage = mocker.patch("OceanDataStore.cli.object_store.icechunk.s3_storage")
        mocker.patch("OceanDataStore.cli.object_store.icechunk.RepositoryConfig")

        store_with_args._icechunk_storage_and_config(
            bucket="bucket", prefix="prefix", storage_config_kwargs={"region": "eu-west-2"}
        )

        assert mock_s3_storage.call_args.kwargs["region"] == "eu-west-2"
        assert mock_s3_storage.call_args.kwargs["force_path_style"] is True
