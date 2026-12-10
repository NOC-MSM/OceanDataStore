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
arg_parser.py

Description:
This module defines the argument parser for the OceanDataStore command
line interface.

Authors:
    - Ollie Tooth
    - Joao Morado
    - Tobias Ferreira
"""

import argparse
import json

from OceanDataStore import __version__


def create_parser() -> argparse.ArgumentParser:
    """
    Create the OceanDataStore command line argument parser.

    Returns
    -------
    argparse.ArgumentParser
        Argument parser for the ``ods`` command line interface.
    """
    parser = argparse.ArgumentParser(
        description=f"OceanDataStore {__version__} command line interface",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    # Send and Update are mutually exclusive operations
    parser.add_argument(
        "action",
        choices=["send_to_zarr", "update_zarr", "send_to_icechunk", "update_icechunk", "list"],
        help="Specify the action: 'send_to_zarr' or 'send_to_icechunk' to send a file(s) to an object store, "
        "'update_zarr' or 'update_icechunk' to update an existing object, or 'list' to list the files in a bucket.",
    )

    # Required arguments for send / update actions (validated in process_action):
    parser.add_argument(
        "-f",
        "--filepaths",
        dest="filepaths",
        help="Paths to the files to send. Required for all actions except 'list'.",
        nargs="+",
        default=None,
    )

    # Object store credentials (default: 'default' profile of ~/.aws/credentials):
    parser.add_argument(
        "-c",
        "--credentials-file",
        dest="credentials_file",
        help="Path to the AWS-style credentials file for the object store. If not provided, "
        "$AWS_SHARED_CREDENTIALS_FILE or ~/.aws/credentials is used.",
        default=None,
    )

    parser.add_argument(
        "--profile",
        dest="profile",
        help="Profile of the credentials file to use. If not provided, the 'default' profile is used.",
        default=None,
    )

    parser.add_argument(
        "--from-env",
        dest="from_env",
        action="store_true",
        help="Read object store credentials from the environment variables AWS_ACCESS_KEY_ID, "
        "AWS_SECRET_ACCESS_KEY and AWS_ENDPOINT_URL instead of a credentials file.",
    )

    # Always required arguments:
    parser.add_argument(
        "-b",
        "--bucket",
        dest="bucket",
        help="Bucket name.",
        required=True,
    )

    # Optional arguments
    parser.add_argument(
        "-p",
        "--prefix",
        dest="object_prefix",
        help="Object prefix.",
        default=None,
    )

    parser.add_argument(
        "-ad",
        "--append-dim",
        dest="append_dim",
        help="Append dimension.",
        default="time_counter",
    )

    parser.add_argument(
        "-v",
        "--variables",
        dest="variables",
        help="Variables to send to store. Default None will send all variables.",
        nargs="+",
        default=None,
    )

    parser.add_argument(
        "-cs",
        "--chunk-strategy",
        dest="chunk_strategy",
        help="Chunk strategy as a JSON string. E.g., '{\"time_counter\": 1, \"x\": 100, \"y\": 100}'",
        type=json.loads,
        default=None,
    )

    parser.add_argument(
        "-dc",
        "--dask-configuration",
        dest="dask_config_json",
        help="Path to the JSON file defining the Dask Local Cluster configuration.",
        default=None,
    )

    parser.add_argument(
        "-gf",
        "--grid-filepath",
        dest="grid_filepath",
        help="File path to model grid file containing domain information.",
        default=None,
    )

    parser.add_argument(
        "-uc",
        "--update-coords",
        dest="update_coords",
        help=(
            "Coordinate dimensions to update as a JSON string. "
            "E.g., '{\"nav_lon\": \"glamt\", \"nav_lat\": \"gphit\"}'"
        ),
        type=json.loads,
        default=None,
    )

    parser.add_argument(
        "-at",
        "--attributes",
        dest="attrs",
        help="Attributes to add to the dataset as a JSON string. E.g., '{\"title\": \"my_dataset\"}'",
        type=json.loads,
        default=None,
    )

    parser.add_argument(
        "-zv",
        "--zarr-version",
        dest="zarr_version",
        help="Zarr version used to create the zarr store. Options are 2 (v2) or 3 (v3).",
        type=int,
        choices=[2, 3],
        default=3,
    )

    parser.add_argument(
        "-br",
        "--branch",
        dest="branch",
        help="Branch of Icechunk repository to commit changes to.",
        default="main",
    )

    parser.add_argument(
        "-cm",
        "--commit-message",
        "--commit_message",  # Retained for backwards compatibility.
        dest="commit_message",
        help="Commit message to be recorded when committing changes to Icechunk repository.",
        default="Add new data to my Icechunk repository",
    )

    parser.add_argument(
        "-vc",
        "--variable-commits",
        dest="var_commits",
        action="store_true",
        help="Send variables to Icechunk repository using independent commits.",
    )

    parser.add_argument(
        "-ic",
        "--icechunk-configuration",
        dest="icechunk_config_json",
        help="Path to the JSON file defining the Icechunk storage and repository configurations.",
        default=None,
    )

    return parser
