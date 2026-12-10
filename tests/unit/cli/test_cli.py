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
test_cli.py

Unit tests for the command line interface in OceanDataStore.cli.cli.
"""
import json
import logging

import pytest

from OceanDataStore.cli.arg_parser import create_parser
from OceanDataStore.cli.cli import process_action
from OceanDataStore.cli.object_store import DEFAULT_ICECHUNK_CONFIG

BASE_ARGS = ["-f", "data.nc", "-c", "credentials", "-b", "bucket", "-p", "prefix"]


def _parse(action, *extra):
    return create_parser().parse_args([action, *BASE_ARGS, *extra])


class TestProcessAction:
    def test_send_to_icechunk_uses_default_icechunk_config(self, mocker):
        mock_send = mocker.patch("OceanDataStore.cli.cli.send_to_icechunk")
        process_action(_parse("send_to_icechunk", "-vc"))

        kwargs = mock_send.call_args.kwargs
        assert kwargs["file"] == ["data.nc"]
        assert kwargs["bucket"] == "bucket"
        assert kwargs["object_prefix"] == "prefix"
        assert kwargs["append_dim"] == "time_counter"
        assert kwargs["branch"] == "main"
        assert kwargs["variable_commits"] is True
        assert kwargs["dask_cluster_kwargs"] is None
        assert kwargs["icechunk_config"] == DEFAULT_ICECHUNK_CONFIG
        # A copy is passed so the module-level default cannot be modified:
        assert kwargs["icechunk_config"] is not DEFAULT_ICECHUNK_CONFIG

    def test_update_icechunk_ignores_var_commits(self, mocker, caplog):
        mock_update = mocker.patch("OceanDataStore.cli.cli.update_icechunk")
        with caplog.at_level(logging.WARNING):
            process_action(_parse("update_icechunk", "-vc"))

        assert "variable_commits" not in mock_update.call_args.kwargs
        assert "--var-commits flag will be ignored" in caplog.text

    @pytest.mark.parametrize("action", ["send_to_zarr", "update_zarr"])
    def test_zarr_actions_pass_integer_zarr_version(self, mocker, action):
        mock_fn = mocker.patch(f"OceanDataStore.cli.cli.{action}")
        process_action(_parse(action, "-zv", "2"))

        kwargs = mock_fn.call_args.kwargs
        assert kwargs["zarr_version"] == 2
        assert kwargs["client"] is None
        assert "icechunk_config" not in kwargs

    def test_list_action_dest(self, mocker):
        mock_list = mocker.patch("OceanDataStore.cli.cli.list_objects")
        process_action(_parse("list"))
        mock_list.assert_called_once_with(
            dest="bucket/prefix", credentials_file="credentials", profile=None, from_env=False
        )

    def test_list_action_without_filepaths(self, mocker):
        # Documented usage: `ods list --profile jasmin -b bucket_name`
        mock_list = mocker.patch("OceanDataStore.cli.cli.list_objects")
        process_action(create_parser().parse_args(["list", "--profile", "jasmin", "-b", "bucket"]))
        mock_list.assert_called_once_with(dest="bucket", credentials_file=None, profile="jasmin", from_env=False)

    @pytest.mark.parametrize("action", ["send_to_zarr", "update_zarr", "send_to_icechunk", "update_icechunk"])
    def test_send_update_without_filepaths_raises(self, action):
        args = create_parser().parse_args([action, "-c", "credentials", "-b", "bucket", "-p", "prefix"])
        with pytest.raises(ValueError, match="-f/--filepaths is required"):
            process_action(args)

    def test_invalid_zarr_version_rejected(self):
        with pytest.raises(SystemExit):
            _parse("send_to_zarr", "-zv", "4")

    @pytest.mark.parametrize("flag", ["-cm", "--commit-message", "--commit_message"])
    def test_commit_message_flags(self, flag):
        assert _parse("send_to_icechunk", flag, "my message").commit_message == "my message"

    def test_dask_config_missing_key_raises(self, tmp_path):
        config_path = tmp_path / "dask_config.json"
        config_path.write_text(json.dumps({"config_kwargs": {}}))
        with pytest.raises(ValueError, match="cluster_kwargs not found in Dask configuration"):
            process_action(_parse("send_to_zarr", "-dc", str(config_path)))

    def test_credentials_default_to_none(self):
        # No credential flags -> ObjectStoreS3 reads the 'default' profile of ~/.aws/credentials:
        args = create_parser().parse_args(["list", "-b", "bucket"])
        assert args.credentials_file is None
        assert args.profile is None
        assert args.from_env is False

    @pytest.mark.parametrize("action", ["send_to_zarr", "update_zarr", "send_to_icechunk", "update_icechunk"])
    def test_credential_flags_passed_to_action(self, mocker, action):
        mock_fn = mocker.patch(f"OceanDataStore.cli.cli.{action}")
        process_action(_parse(action, "--profile", "jasmin"))

        kwargs = mock_fn.call_args.kwargs
        assert kwargs["credentials_file"] == "credentials"
        assert kwargs["profile"] == "jasmin"
        assert kwargs["from_env"] is False

    def test_from_env_flag(self, mocker):
        mock_fn = mocker.patch("OceanDataStore.cli.cli.send_to_icechunk")
        process_action(create_parser().parse_args(["send_to_icechunk", "-f", "data.nc", "--from-env", "-b", "bucket"]))

        kwargs = mock_fn.call_args.kwargs
        assert kwargs["from_env"] is True
        assert kwargs["credentials_file"] is None
        assert kwargs["profile"] is None
