import importlib.util
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

if isinstance(sys.modules.get("qgis.core"), MagicMock):
    pytest.skip("QGIS not available", allow_module_level=True)

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)

_PLUGIN_DIR = Path(__file__).parent.parent


def _ensure_package():
    """Register the plugin directory as the 'check_a_kea' package.

    check_a_kea.py uses relative imports (from .core.x import ...), so it must
    be loaded as check_a_kea.check_a_kea, not as a top-level module.
    """
    if "check_a_kea" not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            "check_a_kea",
            str(_PLUGIN_DIR / "__init__.py"),
            submodule_search_locations=[str(_PLUGIN_DIR)],
        )
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "check_a_kea"
        sys.modules["check_a_kea"] = mod
        spec.loader.exec_module(mod)


_ensure_package()


def _layer(*validation_values):
    """In-memory point layer with validation and comment fields."""
    layer = QgsVectorLayer(
        "Point?crs=EPSG:4326&field=validation:string&field=comment:string",
        "test_layer",
        "memory",
    )
    provider = layer.dataProvider()
    for val in validation_values:
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0, 0)))
        if val is not None:
            f["validation"] = val
        provider.addFeature(f)
    layer.updateExtents()
    return layer


def _make_plugin(qgis_iface):
    from check_a_kea import classFactory

    plugin = classFactory(qgis_iface)
    plugin.initGui()
    plugin.show_dock()
    return plugin


@pytest.fixture
def plugin_with_layer(qgis_iface):
    """Plugin with dock shown and a 3-feature layer (2 unvalidated, 1 validated).

    Config is overridden with known values so tests are independent of config.json.
    """
    layer = _layer(None, None, "true")
    QgsProject.instance().addMapLayer(layer)
    plugin = _make_plugin(qgis_iface)
    plugin.config.update(
        {
            "layer_id": layer.id(),
            "unvalidated_filter": "validation IS NULL OR validation = ''",
            "shortcuts": {"1": "true", "2": "false", "3": "maybe"},
            "auto_advance": True,
            "auto_advance_delay_ms": 100,
        }
    )
    yield plugin, layer
    plugin.unload()
    QgsProject.instance().removeMapLayer(layer.id())


@pytest.fixture
def started_plugin(plugin_with_layer):
    """plugin_with_layer after start_validation() — session has 2 unvalidated features."""
    plugin, layer = plugin_with_layer
    plugin.start_validation()
    return plugin, layer


# ------------------------------------------------------------------ smoke


def test_initgui_and_unload_do_not_crash(qgis_iface):
    from check_a_kea import classFactory

    plugin = classFactory(qgis_iface)
    plugin.initGui()
    plugin.unload()


def test_show_dock_creates_dock(qgis_iface):
    plugin = _make_plugin(qgis_iface)
    assert plugin.dock is not None
    plugin.unload()


# ------------------------------------------------------------------ start_validation


def test_start_validation_no_layer_shows_error(qgis_iface):
    for lid in list(QgsProject.instance().mapLayers().keys()):
        QgsProject.instance().removeMapLayer(lid)
    plugin = _make_plugin(qgis_iface)
    plugin.start_validation()
    assert "No layer configured" in plugin.status_label.text()
    plugin.unload()


def test_start_validation_missing_field_shows_error(qgis_iface):
    layer = QgsVectorLayer("Point?crs=EPSG:4326&field=other:string", "t", "memory")
    QgsProject.instance().addMapLayer(layer)
    plugin = _make_plugin(qgis_iface)
    plugin.config["layer_id"] = layer.id()
    plugin.start_validation()
    assert "not found in layer" in plugin.status_label.text()
    plugin.unload()
    QgsProject.instance().removeMapLayer(layer.id())


def test_start_validation_creates_session(plugin_with_layer):
    plugin, _ = plugin_with_layer
    plugin.start_validation()
    assert plugin.session is not None


def test_start_validation_respects_unvalidated_filter(plugin_with_layer):
    plugin, _ = plugin_with_layer
    # 3 features: 2 NULL + 1 "true" — default filter excludes "true"
    plugin.start_validation()
    assert len(plugin.session) == 2


def test_start_validation_no_filter_includes_all(plugin_with_layer):
    plugin, _ = plugin_with_layer
    plugin.config["unvalidated_filter"] = ""
    plugin.start_validation()
    assert len(plugin.session) == 3


# ------------------------------------------------------------------ footer / navigation


def test_footer_shows_current_feature_number(started_plugin):
    plugin, _ = started_plugin
    assert "Feature 1 of 2" in plugin.footer_label.text()


def test_current_feature_is_marked_by_selection_only(started_plugin):
    """The current feature is shown by selecting it, so its appearance follows
    the project's selection colour. No separate highlight is drawn over it:
    that overlay had fixed colours and stayed visible even with a fully
    transparent selection colour."""
    from qgis.gui import QgsHighlight

    plugin, layer = started_plugin

    def highlights():
        return [
            item
            for item in plugin.canvas.scene().items()
            if isinstance(item, QgsHighlight)
        ]

    assert layer.selectedFeatureIds() == [plugin.session.current_fid]
    assert highlights() == []

    plugin.next_feature()
    assert layer.selectedFeatureIds() == [plugin.session.current_fid]
    assert highlights() == []


def test_next_feature_advances_footer(started_plugin):
    plugin, _ = started_plugin
    plugin.next_feature()
    assert "Feature 2 of 2" in plugin.footer_label.text()


def test_previous_at_start_is_a_no_op(started_plugin):
    plugin, _ = started_plugin
    plugin.previous_feature()
    assert "Feature 1 of 2" in plugin.footer_label.text()


def test_next_past_end_stays_on_last_feature(started_plugin):
    """The queue no longer clears at the end — it stays on the last feature
    with Next disabled, so edits can still be reviewed/saved (see commit
    c9c1784, "End-of-queue UX: stay on last feature, disable nav buttons")."""
    plugin, _ = started_plugin
    plugin.next_feature()
    plugin.next_feature()  # attempts to step off the end
    assert plugin.session is not None
    assert "Feature 2 of 2" in plugin.footer_label.text()
    assert not plugin.next_button.isEnabled()


# ------------------------------------------------------------------ apply_validation


def test_apply_validation_writes_value(started_plugin):
    plugin, layer = started_plugin
    fid = plugin.session.current_fid
    plugin.apply_validation("1")  # shortcut "1" → "true"
    feature = next(layer.getFeatures(QgsFeatureRequest(fid)))
    assert feature["validation"] == "true"


def test_apply_validation_unknown_key_is_ignored(started_plugin):
    plugin, _ = started_plugin
    original_index = plugin.session.index
    plugin.apply_validation("9")  # not a configured shortcut
    assert plugin.session.index == original_index


def test_apply_validation_sets_waiting_flag(started_plugin):
    plugin, _ = started_plugin
    plugin.apply_validation("1")
    assert plugin.session.waiting_to_advance is True


# ------------------------------------------------------------------ comment


def test_comment_save_writes_to_layer(started_plugin):
    plugin, layer = started_plugin
    fid = plugin.session.current_fid
    plugin.comment_box.setPlainText("test comment")
    plugin.save_comment_for_current_feature()
    feature = next(layer.getFeatures(QgsFeatureRequest(fid)))
    assert feature["comment"] == "test comment"


def test_comment_textchanged_starts_timer(started_plugin):
    plugin, _ = started_plugin
    plugin._comment_save_timer.stop()
    plugin.comment_box.setPlainText("debounced")
    assert plugin._comment_save_timer.isActive()


# ------------------------------------------------------------------ preview table


def test_refresh_attribute_table_distinguishes_null_from_empty_string():
    """Regression test: NULL and empty string used to both render as "",
    making them indistinguishable in the preview panel (and silently
    breaking flash-on-change detection between the two states, since both
    collapsed to the same value). NULL should render as QGIS's configured
    null representation, styled distinctly (italic).

    Builds the plugin directly with a bare mock `iface` rather than going
    through build_dock()/show_dock(), since this only exercises
    refresh_attribute_table() and doesn't need a real main window.
    """
    from types import SimpleNamespace

    from check_a_kea.check_a_kea import CheckAKea
    from core.constants import KEY_DISPLAY_FIELDS

    layer = QgsVectorLayer(
        "Point?crs=EPSG:4326&field=null_field:string&field=empty_field:string",
        "null_test_layer",
        "memory",
    )
    feature = QgsFeature(layer.fields())
    feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0, 0)))
    feature.setAttribute("null_field", None)
    feature.setAttribute("empty_field", "")

    plugin = CheckAKea(MagicMock())
    plugin.attribute_table = plugin._build_attribute_table()
    plugin.session = SimpleNamespace(layer=layer)
    plugin.config[KEY_DISPLAY_FIELDS] = ["null_field", "empty_field"]

    plugin.refresh_attribute_table(feature)

    rows = {
        plugin.attribute_table.item(r, 0).text(): plugin.attribute_table.item(r, 1)
        for r in range(plugin.attribute_table.rowCount())
    }
    null_item = rows["null_field"]
    empty_item = rows["empty_field"]

    assert null_item.text() != empty_item.text()
    assert null_item.text() == QgsApplication.nullRepresentation()
    assert empty_item.text() == ""
    assert null_item.font().italic()
    assert not empty_item.font().italic()
