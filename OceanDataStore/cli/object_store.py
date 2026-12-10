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
object_store.py

Description:
This module defines the ObjectStoreS3 class, which is a subclass
of the S3FileSystem class from the s3fs library.

Authors:
    - Ollie Tooth
    - Joao Morado
    - Tobias Ferreira
"""

import configparser
import logging
import os
from typing import Any

import icechunk
import s3fs

logger = logging.getLogger(__name__)

# Default Icechunk configuration used when none is provided (e.g., JASMIN Object Store).
DEFAULT_ICECHUNK_CONFIG: dict[str, dict[str, Any]] = {
    "storage_config_kwargs": {"region": "us-east-1", "force_path_style": True},
    "repository_config_kwargs": {},
    "storage_settings_kwargs": {"unsafe_use_conditional_update": False, "unsafe_use_conditional_create": False},
}


class ObjectStoreS3(s3fs.S3FileSystem):
    """
    S3-compatible object store filesystem.

    Parameters
    ----------
    anon : bool, default False
        Whether to use an anonymous connection (public buckets only).
    asynchronous : bool, default False
        Whether to use asynchronous operations (instance to be used inside coroutines).
    credentials_file : str | None, default None
        Filepath to an AWS-style (INI) credentials file. If None, the file
        given by the ``AWS_SHARED_CREDENTIALS_FILE`` environment variable is
        used, otherwise ``~/.aws/credentials``.
    profile : str | None, default None
        Profile (section) of the credentials file to read. If None, the
        ``default`` profile is used.
    from_env : bool, default False
        Whether to read object store credentials from the environment variables
        ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` and ``AWS_ENDPOINT_URL``
        instead of a credentials file.
    *fs_args : Any
        Additional positional arguments passed to ``s3fs.S3FileSystem``.
    **fs_kwargs : Any
        Additional keyword arguments passed to ``s3fs.S3FileSystem``.

    Raises
    ------
    ValueError
        If ``from_env=True`` is combined with ``credentials_file`` or ``profile``.

    Notes
    -----
    Credentials are resolved as follows: if ``from_env=True``, environment
    variables are used; otherwise the ``profile`` (default ``default``) of the
    credentials file is read (see ``load_credentials_file``).
    """

    def __init__(
        self,
        anon: bool = False,
        asynchronous: bool = False,
        credentials_file: str | None = None,
        profile: str | None = None,
        from_env: bool = False,
        *fs_args: Any,
        **fs_kwargs: Any,
    ) -> None:
        self._anon = anon
        self._asynchronous = asynchronous

        # Get object store credentials:
        if from_env:
            if (credentials_file is not None) or (profile is not None):
                raise ValueError(
                    "Object store credentials must be read from either environment variables "
                    "(`from_env=True`) or a credentials file (`credentials_file` / `profile`), not both."
                )
            logger.info("Reading object store credentials from environment variables.")
            self._store_credentials = {
                "access_key_id": os.getenv("AWS_ACCESS_KEY_ID", None),
                "secret_access_key": os.getenv("AWS_SECRET_ACCESS_KEY", None),
                "endpoint_url": os.getenv("AWS_ENDPOINT_URL", None),
            }
        else:
            self._store_credentials = self.load_credentials_file(credentials_file=credentials_file, profile=profile)

        # Configure storage options:
        self._storage_options = self.get_storage_options()

        super().__init__(*fs_args, **self._storage_options, **fs_kwargs)

    @staticmethod
    def load_credentials_file(credentials_file: str | None = None, profile: str | None = None) -> dict[str, str | None]:
        """
        Load object store credentials from an AWS-style (INI) credentials file.

        The credentials file is expected to contain one or more profiles,
        each defining the keys ``aws_access_key_id``, ``aws_secret_access_key``
        and ``endpoint_url``. For example::

            [default]
            aws_access_key_id = <access-key-id>
            aws_secret_access_key = <secret-access-key>
            endpoint_url = https://my-object-store.example

        Note that ``endpoint_url`` is an OceanDataStore convention: AWS tools
        usually read ``endpoint_url`` from ``~/.aws/config`` instead.

        Parameters
        ----------
        credentials_file : str | None, default None
            Filepath to the credentials file. If None, the file given by the
            ``AWS_SHARED_CREDENTIALS_FILE`` environment variable is used,
            otherwise ``~/.aws/credentials``.
        profile : str | None, default None
            Profile (section) of the credentials file to read. If None, the
            ``default`` profile is used.

        Returns
        -------
        dict[str, str | None]
            Dictionary containing the ``access_key_id``, ``secret_access_key``
            and ``endpoint_url`` used to access the object store.

        Raises
        ------
        FileNotFoundError
            If the credentials file does not exist.
        ValueError
            If the credentials file cannot be parsed (e.g., a JSON credentials
            file), the profile does not exist, or the profile does not define
            ``aws_access_key_id`` and ``aws_secret_access_key``.
        """
        if credentials_file is None:
            credentials_file = os.getenv("AWS_SHARED_CREDENTIALS_FILE", os.path.join("~", ".aws", "credentials"))
        credentials_file = os.path.expanduser(credentials_file)
        if profile is None:
            profile = "default"

        if not os.path.isfile(credentials_file):
            raise FileNotFoundError(f"Credentials file not found: {credentials_file}")

        logger.info("Reading object store credentials from profile '%s' in %s", profile, credentials_file)
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read(credentials_file)
        except configparser.Error as e:
            raise ValueError(
                f"Failed to parse credentials file {credentials_file}. Credentials files must use the AWS "
                "(INI) format, e.g. '[default]' followed by 'aws_access_key_id = ...', "
                "'aws_secret_access_key = ...' and 'endpoint_url = ...'. JSON credentials files are no "
                "longer supported from OceanDataStore v0.4.0."
            ) from e

        if not config.has_section(profile):
            raise ValueError(
                f"Profile '{profile}' not found in credentials file {credentials_file}. "
                f"Available profiles: {config.sections()}."
            )
        section = config[profile]

        for key in ["aws_access_key_id", "aws_secret_access_key"]:
            if not section.get(key):
                raise ValueError(f"'{key}' not defined in profile '{profile}' of credentials file {credentials_file}.")
        if not section.get("endpoint_url"):
            logger.warning(
                "'endpoint_url' not defined in profile '%s' of credentials file %s -> value will be set to None.",
                profile,
                credentials_file,
            )
        if section.get("aws_session_token"):
            logger.warning("'aws_session_token' is not supported and will be ignored.")

        return {
            "access_key_id": section["aws_access_key_id"],
            "secret_access_key": section["aws_secret_access_key"],
            "endpoint_url": section.get("endpoint_url") or None,
        }

    def get_storage_options(self, set_async: bool = False) -> dict[str, Any]:
        """
        Get the storage options to access the object store.

        Parameters
        ----------
        set_async : bool, default False
            Whether to return storage options for asynchronous access,
            overriding the ``asynchronous`` option of this instance.

        Returns
        -------
        dict[str, Any]
            Storage options to access the object store (e.g., for
            ``xarray.open_zarr(storage_options=...)``).
        """
        return {
            "anon": self._anon,
            "key": self._store_credentials["access_key_id"],
            "secret": self._store_credentials["secret_access_key"],
            "client_kwargs": {
                "endpoint_url": self._store_credentials["endpoint_url"],
            },
            "config_kwargs": {
                "request_checksum_calculation": "when_required",
                "response_checksum_validation": "when_required",
            },
            "asynchronous": True if set_async else self._asynchronous,
        }

    def create_bucket(self, bucket: str, **kwargs: Any) -> None:
        """
        Create a bucket in the object store.

        If the bucket already exists, this is logged and no error is raised.

        Parameters
        ----------
        bucket : str
            Name of bucket to create.
        **kwargs : Any
            Additional keyword arguments passed to ``S3FileSystem.mkdir()``.
        """
        try:
            self.mkdir(bucket, **kwargs)
        except FileExistsError:
            logger.info("Failed to create bucket %s -> bucket already exists.", bucket)

    def _icechunk_storage_and_config(
        self,
        bucket: str,
        prefix: str,
        storage_config_kwargs: dict[str, Any] | None = None,
        storage_settings_kwargs: dict[str, Any] | None = None,
        repository_config_kwargs: dict[str, Any] | None = None,
    ) -> tuple[icechunk.Storage, icechunk.RepositoryConfig]:
        """
        Define the Icechunk S3 storage and repository configuration.

        Input dictionaries are copied and are not modified.

        Parameters
        ----------
        bucket : str
            Name of bucket containing the Icechunk repository.
        prefix : str
            Prefix within bucket of the Icechunk repository.
        storage_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.s3_storage()``.
        storage_settings_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.StorageSettings()``.
        repository_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.RepositoryConfig()``.

        Returns
        -------
        tuple[icechunk.Storage, icechunk.RepositoryConfig]
            Icechunk S3 storage and repository configuration.
        """
        storage_config_kwargs = dict(storage_config_kwargs or {})
        storage_config_kwargs.setdefault("bucket", bucket)
        storage_config_kwargs.setdefault("prefix", prefix)
        storage_config_kwargs.setdefault("region", "us-east-1")
        storage_config_kwargs.setdefault("force_path_style", True)
        storage_config_kwargs.setdefault("access_key_id", self._store_credentials["access_key_id"])
        storage_config_kwargs.setdefault("secret_access_key", self._store_credentials["secret_access_key"])
        storage_config_kwargs.setdefault("endpoint_url", self._store_credentials["endpoint_url"])

        storage_settings_kwargs = dict(storage_settings_kwargs or {})
        storage_settings_kwargs.setdefault("unsafe_use_conditional_update", False)
        storage_settings_kwargs.setdefault("unsafe_use_conditional_create", False)

        repository_config_kwargs = dict(repository_config_kwargs or {})
        repository_config_kwargs.setdefault("storage", icechunk.StorageSettings(**storage_settings_kwargs))

        storage = icechunk.s3_storage(**storage_config_kwargs)
        repo_config = icechunk.RepositoryConfig(**repository_config_kwargs)

        return storage, repo_config

    def create_icechunk_repo(
        self,
        bucket: str,
        prefix: str,
        storage_config_kwargs: dict[str, Any] | None = None,
        storage_settings_kwargs: dict[str, Any] | None = None,
        repository_config_kwargs: dict[str, Any] | None = None,
        virtual_chunk_containers: icechunk.VirtualChunkContainer | None = None,
    ) -> icechunk.Repository:
        """
        Create a new Icechunk repository in an S3-compatible object store.

        Parameters
        ----------
        bucket : str
            Name of bucket to store Icechunk repository.
        prefix : str
            Prefix within bucket to store Icechunk repository.
        storage_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.s3_storage()``.
            See: https://icechunk.io/en/stable/icechunk-python/storage/.
        storage_settings_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.StorageSettings()``.
            See: https://icechunk.io/en/stable/icechunk-python/configuration/#storage.
        repository_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.RepositoryConfig()``.
            See: https://icechunk.io/en/stable/icechunk-python/configuration/.
        virtual_chunk_containers : icechunk.VirtualChunkContainer | None, default None
            Virtual chunk container to register in the repository configuration.
            See: https://icechunk.io/en/stable/reference/virtual/#icechunk.virtual.VirtualChunkContainer.

        Returns
        -------
        icechunk.Repository
            New Icechunk repository.
        """
        storage, repo_config = self._icechunk_storage_and_config(
            bucket=bucket,
            prefix=prefix,
            storage_config_kwargs=storage_config_kwargs,
            storage_settings_kwargs=storage_settings_kwargs,
            repository_config_kwargs=repository_config_kwargs,
        )
        if virtual_chunk_containers is not None:
            repo_config.set_virtual_chunk_container(virtual_chunk_containers)

        return icechunk.Repository.create(storage=storage, config=repo_config)

    def open_icechunk_repo(
        self,
        bucket: str,
        prefix: str,
        storage_config_kwargs: dict[str, Any] | None = None,
        repository_config_kwargs: dict[str, Any] | None = None,
        storage_settings_kwargs: dict[str, Any] | None = None,
        container_credentials: dict[str, Any] | None = None,
    ) -> icechunk.Repository:
        """
        Open an existing Icechunk repository from an S3-compatible object store.

        Parameters
        ----------
        bucket : str
            Name of bucket containing the Icechunk repository.
        prefix : str
            Prefix within bucket of the Icechunk repository.
        storage_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.s3_storage()``.
            See: https://icechunk.io/en/stable/icechunk-python/storage/.
        repository_config_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.RepositoryConfig()``.
            See: https://icechunk.io/en/stable/icechunk-python/configuration/.
        storage_settings_kwargs : dict[str, Any] | None, default None
            Keyword arguments for ``icechunk.StorageSettings()``.
            See: https://icechunk.io/en/stable/icechunk-python/configuration/#storage.
        container_credentials : dict[str, Any] | None, default None
            Mapping of virtual chunk container URL prefixes to credential objects.
            See: https://icechunk.io/en/stable/reference/#icechunk.Repository.open.

        Returns
        -------
        icechunk.Repository
            Existing Icechunk repository.
        """
        storage, repo_config = self._icechunk_storage_and_config(
            bucket=bucket,
            prefix=prefix,
            storage_config_kwargs=storage_config_kwargs,
            storage_settings_kwargs=storage_settings_kwargs,
            repository_config_kwargs=repository_config_kwargs,
        )

        if container_credentials is None:
            authorize_virtual_chunk_access = None
        else:
            authorize_virtual_chunk_access = icechunk.credentials.containers_credentials(container_credentials)

        return icechunk.Repository.open(
            storage=storage,
            config=repo_config,
            authorize_virtual_chunk_access=authorize_virtual_chunk_access,
        )
