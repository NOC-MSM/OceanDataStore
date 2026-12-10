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
test_catalog.py

Unit tests for OceanDataCatalog and CatalogSummary.

Authors:
    - Ollie Tooth
"""
from unittest.mock import MagicMock

import numpy as np
import pytest
import xarray as xr

from OceanDataStore.catalog.oceandatacatalog import (
    CatalogSummary,
    apply_bbox,
    apply_time_bounds,
)


# -- Utility Functions -- #
def _nemo_dataset() -> xr.Dataset:
    """
    Create example NEMO-like T-grid with 2-D glamt/gphit = index values (deg)
    & tmaskutil land at (0, 0).
    """
    jj, ii = np.meshgrid(np.arange(3.0), np.arange(3.0), indexing="ij")
    mask = np.ones((3, 3), dtype=bool)
    mask[0, 0] = False
    return xr.Dataset(
        {
            "tos": (["j", "i"], np.arange(9.0).reshape(3, 3)),
            "tmaskutil": (["j", "i"], mask),
        },
        coords={
            "glamt": (["j", "i"], ii, {"standard_name": "longitude"}),
            "gphit": (["j", "i"], jj, {"standard_name": "latitude"}),
        },
    )


# -- Test Classes -- #
class TestCatalogSummaryRepr:
    def test_repr_returns_display_text(self):
        cs = CatalogSummary(display_text="text output", display_html="<html>")
        assert repr(cs) == "text output"

    def test_html_returns_display_html(self):
        cs = CatalogSummary(display_text="text output", display_html="<html>")
        assert cs._repr_html_() == "<html>"


class TestOceanDataCatalogRepr:
    def test_repr_contains_catalog_name(self, catalog_instance):
        r = repr(catalog_instance)
        assert "ods-stac" in r
        assert "OceanDataCatalog" in r

    def test_repr_contains_item_count(self, catalog_instance):
        r = repr(catalog_instance)
        assert "2" in r


class TestOceanDataCatalogSearch:
    def test_search_collection_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'collection' must be a string or None"):
            catalog_instance.search(collection=1234)

    def test_search_dataset_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'dataset_type' must be a string or None"):
            catalog_instance.search(dataset_type=["observation"])

    def test_search_product_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'product_type' must be a string or None"):
            catalog_instance.search(product_type=["timeseries"])

    def test_search_variable_name_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'variable_name' must be a string or None"):
            catalog_instance.search(variable_name=42)

    def test_search_standard_name_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'standard_name' must be a string or None"):
            catalog_instance.search(standard_name=42)

    def test_search_item_name_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'item_name' must be a string or None"):
            catalog_instance.search(item_name=42)

    def test_search_variable_and_standard_name_raises(self, catalog_instance):
        # Use mock catalog to reach variable name | standard name validation:
        with pytest.raises(ValueError, match="Only one of 'variable_name' or 'standard_name' can be specified."):
            catalog_instance.search(
                variable_name="tos", standard_name="sea_surface_temperature"
            )
    def test_search_invalid_collection_raises(self, catalog_instance):
        with pytest.raises(ValueError, match="Collection 'invalid' not found"):
            catalog_instance.search(collection="invalid")


class TestOceanDataCatalogFilterItems:
    def test_filter_no_criteria_returns_all(self, catalog_instance):
        result = catalog_instance._filter_items(items=catalog_instance.Items)
        assert result == catalog_instance.Items

    def test_filter_by_dataset_type_match(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, dataset_type="model"
        )
        assert len(result) == 2

    def test_filter_by_dataset_type_no_match(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, dataset_type="observation"
        )
        assert result == []

    def test_filter_by_product_type_match(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, product_type="timeseries"
        )
        assert len(result) == 1

    def test_filter_by_product_type_no_match(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, product_type="climatology"
        )
        assert result == []

    def test_filter_by_variable(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, variable_name="tos_con"
        )
        assert len(result) == 1
        assert "tos_con" in result[0].properties["variables"]

    def test_filter_by_standard_name(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items,
            standard_name="sea_surface_temperature",
        )
        assert len(result) == 1

    def test_filter_by_item_name(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, item_name="domain"
        )
        assert len(result) == 1
        assert "domain" in result[0].id

    def test_filter_combined_dataset_type_and_variable(self, catalog_instance):
        result = catalog_instance._filter_items(
            items=catalog_instance.Items, dataset_type="model", variable_name="tos_con"
        )
        assert len(result) == 1

    def test_filter_empty_items_list(self, catalog_instance):
        result = catalog_instance._filter_items(items=[], dataset_type="model")
        assert result == []


class TestOceanDataCatalogSummary:
    def test_summary_returns_catalog_summary(self, catalog_instance):
        result = catalog_instance.summary()
        assert isinstance(result, CatalogSummary)

    def test_summary_display_text_contains_item_count(self, catalog_instance):
        result = catalog_instance.summary()
        assert "2" in repr(result)

    def test_summary_contains_collection_id(self, catalog_instance):
        result = catalog_instance.summary()
        assert "noc-npd-era5" in repr(result)

    def test_summary_raises_without_items(self, catalog_instance):
        catalog_instance.Items = None
        with pytest.raises(ValueError, match="No Items returned"):
            catalog_instance.summary()


class TestOceanDataCatalogItemSummary:
    def test_item_summary_type_error(self, catalog_instance):
        with pytest.raises(TypeError, match="'id' must be a string"):
            catalog_instance.item_summary(id=123)

    def test_item_summary_found_in_items(self, catalog_instance):
        result = catalog_instance.item_summary(
            id="noc-npd-era5/npd-eorca1-era5v1/r1i1c1f1/T1y"
        )
        assert isinstance(result, CatalogSummary)

    def test_item_summary_invalid_id_raises(self, catalog_instance, mocker):
        catalog_instance.Items = None
        mocker.patch.object(
            catalog_instance, "_open_item", return_value=None
        )
        with pytest.raises(RuntimeError, match="Item ID 'invalid_id' not found in Catalog."):
            catalog_instance.item_summary(id="invalid_id")


class TestOceanDataCatalogOpenRepo:
    def test_open_repo_invalid_id_type(self, catalog_instance):
        with pytest.raises(TypeError, match="'id' must be a string"):
            catalog_instance.open_repo(id=123)

    def test_open_repo_invalid_id_raises_runtime_error(self, catalog_instance, mocker):
        mocker.patch.object(
            catalog_instance, "_open_item", return_value=None
        )
        with pytest.raises(RuntimeError, match="Item ID 'invalid_id' not found in Catalog."):
            catalog_instance.open_repo(id="invalid_id")

    def test_open_repo_invalid_asset_key(self, catalog_instance, mocker):
        mock_item = MagicMock()
        mock_item.assets = {"icechunk": MagicMock()}
        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)
        with pytest.raises(ValueError, match="key 'invalid_key' not found in Item ID"):
            catalog_instance.open_repo(id="test-id", asset_key="invalid_key")

    def test_open_repo_invalid_asset_type(self, catalog_instance, mocker):
        mock_item = MagicMock()
        mock_asset = MagicMock()
        mock_asset.extra_fields = {
            "bucket": "my-bucket",
            "prefix": "my-prefix",
            "anonymous": True,
            "endpoint_url": "https://example.com",
        }
        mock_asset.to_dict.return_value = {"type": "application/vnd.zarr"}
        mock_item.assets = {"zarr": mock_asset}

        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)

        with pytest.raises(ValueError, match="Item ID 'test-id' asset is not an Icechunk repository."):
            catalog_instance.open_repo(id="test-id")



class TestOceanDataCatalogOpenDataset:
    def test_open_dataset_invalid_id_type(self, catalog_instance):
        with pytest.raises(TypeError, match="'id' must be a string"):
            catalog_instance.open_dataset(id=123)

    def test_open_dataset_invalid_group_type(self, catalog_instance):
        with pytest.raises(TypeError, match="'group' must be a string or None"):
            catalog_instance.open_dataset(id="test-id", group=123)

    def test_open_dataset_invalid_variable_names_type(self, catalog_instance):
        # Validate TypeError before network call:
        with pytest.raises(TypeError, match="'variable_names' must be a list"):
            catalog_instance.open_dataset(id="test-id", variable_names="tos")

    def test_open_dataset_invalid_start_datetime_type(self, catalog_instance):
        with pytest.raises(TypeError, match="'start_datetime' must be a string or None"):
            catalog_instance.open_dataset(id="test-id", start_datetime=2020)

    def test_open_dataset_invalid_end_datetime_type(self, catalog_instance):
        with pytest.raises(TypeError, match="'end_datetime' must be a string or None"):
            catalog_instance.open_dataset(id="test-id", end_datetime=2020)

    def test_open_dataset_invalid_bbox_type(self, catalog_instance):
        # Validate TypeError before network call:
        with pytest.raises(TypeError, match="'bbox' must be a tuple or None"):
            catalog_instance.open_dataset(id="test-id", bbox=[-180.0, -90.0, 180.0, 90.0])

    def test_open_dataset_invalid_bbox_length(self, catalog_instance):
        # Tuple with only 3 elements
        with pytest.raises(TypeError):
            catalog_instance.open_dataset(id="test-id", bbox=(-180.0, -90.0, 180.0))

    def test_open_dataset_invalid_asset_key(self, catalog_instance, mocker):
        mock_item = MagicMock()
        mock_item.assets = {"zarr": MagicMock()}
        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)
        with pytest.raises(ValueError, match="key 'invalid_key' not found in Item ID"):
            catalog_instance.open_dataset(id="test-id", asset_key="invalid_key")

    def test_open_dataset_invalid_id_raises_runtime_error(self, catalog_instance, mocker):
        mocker.patch.object(
            catalog_instance, "_open_item", return_value=None
        )
        with pytest.raises(RuntimeError, match="Item ID 'invalid_id' not found in Catalog."):
            catalog_instance.open_dataset(id="invalid_id")

    def test_open_dataset_invalid_variable_names(self, catalog_instance, mocker):
        mock_item = MagicMock()
        mock_asset = MagicMock()
        mock_asset.extra_fields = {
            "bucket": "my-bucket",
            "prefix": "my-prefix",
            "group": None,
            "anonymous": True,
            "endpoint_url": "https://example.com",
        }
        mock_asset.to_dict.return_value = {"type": "application/vnd.zarr+icechunk"}
        mock_item.assets = {"icechunk": mock_asset}

        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)

        ds = xr.Dataset({"tos": (["time"], np.arange(5, dtype="float32"))})
        mocker.patch.object(catalog_instance, "_open_icechunk_store", return_value=ds)

        with pytest.raises(KeyError, match="not found in dataset"):
            catalog_instance.open_dataset(id="test-id", variable_names=["invalid_variable"])

    def test_open_dataset_zarr_forwards_consolidated_and_group(self, catalog_instance, mocker):
        # Test 'consolidated' is forwarded & Zarr assets default to the asset metadata 'group':
        mock_asset = MagicMock()
        mock_asset.extra_fields = {
            "bucket": "my-bucket",
            "prefix": "my-prefix",
            "endpoint_url": "https://example.com",
            "zarr_format": 3,
            "group": "my-group",
        }
        mock_asset.to_dict.return_value = {"type": "application/vnd.zarr"}
        mock_item = MagicMock()
        mock_item.assets = {"zarr": mock_asset}
        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)
        mock_open_zarr = mocker.patch(
            "OceanDataStore.catalog.oceandatacatalog.xr.open_zarr", return_value=xr.Dataset()
        )

        catalog_instance.open_dataset(id="test-id", consolidated=False)

        kwargs = mock_open_zarr.call_args.kwargs
        assert kwargs["consolidated"] is False
        assert kwargs["group"] == "my-group"

    def test_open_dataset_variable_selection_after_bbox(self, catalog_instance, mocker):
        # Test NEMO bbox masking works when the land-sea mask is not among selected variables:
        mock_asset = MagicMock()
        mock_asset.extra_fields = {
            "bucket": "b", "prefix": "p", "group": None, "anonymous": True, "endpoint_url": "https://example.com",
        }
        mock_asset.to_dict.return_value = {"type": "application/vnd.zarr+icechunk"}
        mock_item = MagicMock()
        mock_item.assets = {"icechunk": mock_asset}
        mocker.patch.object(catalog_instance, "_open_item", return_value=mock_item)
        mocker.patch.object(catalog_instance, "_open_icechunk_store", return_value=_nemo_dataset())

        ds = catalog_instance.open_dataset(id="test-id", variable_names=["tos"], bbox=(0.5, 1.5, 0.5, 1.5))

        assert list(ds.data_vars) == ["tos"]
        assert ds.sizes == {"j": 1, "i": 1}


class TestOceanDataCatalogSearchNested:
    def test_search_nested_collection(self, catalog_instance, mock_catalog):
        # Nested Collections are listed by get_all_collections() but not returned by get_child():
        nested = MagicMock()
        nested.id = "npd-eorca1-era5v1"
        nested.get_items.return_value = []
        mock_catalog.get_all_collections.return_value = [*mock_catalog.get_all_collections.return_value, nested]

        with pytest.raises(ValueError, match="No Items returned"):
            catalog_instance.search(collection="npd-eorca1-era5v1")
        assert catalog_instance.Collection is nested

    def test_search_invalid_names_does_not_change_collection(self, catalog_instance):
        with pytest.raises(ValueError, match="Only one of"):
            catalog_instance.search(collection="noc-npd-era5", variable_name="tos", standard_name="sst")
        assert catalog_instance.Collection is None


class TestApplyBbox:
    @staticmethod
    def _regular(lat):
        return xr.Dataset(
            {"tos": (["latitude", "longitude"], np.zeros((len(lat), 4)))},
            coords={"latitude": lat, "longitude": [0.0, 90.0, 180.0, 270.0]},
        )

    @pytest.mark.parametrize(
        "lat", [[-60.0, -30.0, 0.0, 30.0, 60.0], [60.0, 30.0, 0.0, -30.0, -60.0]], ids=["ascending", "descending"]
    )
    def test_1d_latitude_order(self, lat):
        # Bbox (-40, 40) lat contains exactly [-30, 0, 30] for both orderings (e.g., ERA5 is 90 -> -90):
        ds = apply_bbox(self._regular(lat), bbox=(0.0, 180.0, -40.0, 40.0))
        np.testing.assert_array_equal(np.sort(ds["latitude"].values), [-30.0, 0.0, 30.0])
        np.testing.assert_array_equal(ds["longitude"].values, [0.0, 90.0, 180.0])

    def test_2d_nemo_does_not_mutate_input(self):
        ds_in = _nemo_dataset()
        ds = apply_bbox(ds_in, bbox=(0.0, 1.0, 0.0, 1.0))
        # Land point (0, 0) is masked in the subset but not in the input Dataset:
        assert ds.sizes == {"j": 2, "i": 2}
        assert np.isnan(ds["glamt"].values[0, 0])
        assert not np.isnan(ds_in["glamt"].values).any()


class TestApplyTimeBounds:
    def test_datetime64_subset(self):
        ds = xr.Dataset({"a": ("time", np.arange(4.0))}, coords={"time": np.arange("2000-01-01", "2000-01-05", dtype="datetime64[D]").astype("datetime64[ns]")})
        out = apply_time_bounds(ds, start_datetime="2000-01-02T00:00:00", end_datetime="2000-01-03T00:00:00")
        assert out.sizes["time"] == 2

    def test_cftime_noleap_subset(self):
        times = xr.date_range("2000-02-27", periods=4, freq="D", calendar="noleap", use_cftime=True)
        ds = xr.Dataset({"a": ("time_counter", np.arange(4.0))}, coords={"time_counter": times})
        # No-leap year: 2000-02-28 is followed by 2000-03-01:
        out = apply_time_bounds(ds, start_datetime="2000-02-28T00:00:00", end_datetime="2000-03-01T00:00:00")
        assert out.sizes["time_counter"] == 2

    def test_no_time_dimension_raises(self):
        with pytest.raises(ValueError, match="No time dimension found"):
            apply_time_bounds(xr.Dataset({"a": ("x", np.arange(3.0))}), start_datetime="2000-01-01")

    def test_non_string_raises_type_error(self):
        with pytest.raises(TypeError):
            apply_time_bounds(xr.Dataset(), start_datetime=2000)
