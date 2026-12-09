import sys
from unittest.mock import MagicMock

import pytest

if isinstance(sys.modules.get("qgis.core"), MagicMock):
    pytest.skip("QGIS not available", allow_module_level=True)

from qgis.core import QgsField, QgsProject, QgsVectorLayer  # noqa: E402
from qgis.PyQt.QtCore import QMetaType  # noqa: E402
from qgis.PyQt.QtGui import QIcon  # noqa: E402
from qgis.PyQt.QtWidgets import (  # noqa: E402
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QLineEdit,
    QSpinBox,
)

from core.constants import KEY_LAYER_ID  # noqa: E402
from core.widgets import (  # noqa: E402
    ConfigDialog,
    CheckableComboBox,
    _ADD_FIELD_ALLOWED_TYPES,
    _ADD_FIELD_SENTINEL,
)


@pytest.fixture
def layer():
    lyr = QgsVectorLayer(
        "Point?crs=EPSG:4326&field=validation:string&field=comment:string",
        "test_layer",
        "memory",
    )
    QgsProject.instance().addMapLayer(lyr)
    yield lyr
    QgsProject.instance().removeMapLayer(lyr.id())


def _accept_add_field_dialog(name, type_substring):
    """Monkeypatch QDialog.exec_ to auto-fill and accept the nested "Add field" dialog."""
    orig_exec = QDialog.exec_

    def fake_exec(self):
        if self.windowTitle() == "Add field":
            for child in self.findChildren(QLineEdit):
                child.setText(name)
                break
            for child in self.findChildren(QComboBox):
                for i in range(child.count()):
                    if type_substring.lower() in child.itemText(i).lower():
                        child.setCurrentIndex(i)
                        break
                break
            return QDialog.Accepted
        return orig_exec(self)

    return fake_exec, orig_exec


# ------------------------------------------------------------------ Add field rebuilds shortcuts


def test_add_field_rebuilds_shortcut_widgets_to_match_new_type(layer):
    """Regression test: creating a new Integer field via "Add field..." must
    rebuild the shortcuts table's value widgets to match, the same as picking
    an existing field does. Previously only field *selection* triggered a
    rebuild, so a freshly-added field left stale (usually free-text) widgets
    in place, letting arbitrary values be typed for a typed field."""
    dialog = ConfigDialog({"shortcuts": {"1": "true", "2": "false"}})

    before = dialog._shortcuts_table.cellWidget(0, 1)
    assert isinstance(before.inner_widget(), QLineEdit)

    fake_exec, orig_exec = _accept_add_field_dialog("score", "Whole Number")
    QDialog.exec_ = fake_exec
    try:
        combo = dialog._validation_combo
        add_index = combo.count() - 1
        assert combo.itemData(add_index) == _ADD_FIELD_SENTINEL
        dialog._on_field_combo_activated(
            combo, add_index, "_validation_combo_last", "_validation_warning"
        )
    finally:
        QDialog.exec_ = orig_exec

    assert combo.currentData() == "score"
    after = dialog._shortcuts_table.cellWidget(0, 1)
    assert isinstance(after.inner_widget(), QSpinBox)


# ------------------------------------------------------------------ Add field default type


def _accept_add_field_dialog_with_default_type(name):
    """Like _accept_add_field_dialog, but leaves the Type dropdown untouched."""
    orig_exec = QDialog.exec_

    def fake_exec(self):
        if self.windowTitle() == "Add field":
            for child in self.findChildren(QLineEdit):
                child.setText(name)
                break
            return QDialog.Accepted
        return orig_exec(self)

    return fake_exec, orig_exec


def test_add_field_defaults_to_boolean_for_validation_field(layer):
    """The validation field's "Add field..." dialog preselects Boolean when the
    data source supports it, as the most likely type for a validation flag."""
    dialog = ConfigDialog({KEY_LAYER_ID: layer.id()})

    fake_exec, orig_exec = _accept_add_field_dialog_with_default_type("is_valid")
    QDialog.exec_ = fake_exec
    try:
        combo = dialog._validation_combo
        combo.activated.emit(combo.count() - 1)
    finally:
        QDialog.exec_ = orig_exec

    assert combo.currentData() == "is_valid"
    assert layer.fields().field("is_valid").type() == QMetaType.Bool


def test_add_field_default_falls_back_when_boolean_not_offered(layer):
    """With Boolean filtered out (as for the comment field), the dialog keeps
    the first offered type rather than failing or selecting nothing."""
    dialog = ConfigDialog({KEY_LAYER_ID: layer.id()})

    fake_exec, orig_exec = _accept_add_field_dialog_with_default_type("notes")
    QDialog.exec_ = fake_exec
    try:
        combo = dialog._comment_combo
        combo.activated.emit(combo.count() - 1)
    finally:
        QDialog.exec_ = orig_exec

    assert combo.currentData() == "notes"
    assert layer.fields().field("notes").type() == QMetaType.QString


# ------------------------------------------------------------------ Add field type list


def test_add_field_allowed_types_excludes_types_with_no_shortcut_editor():
    disallowed = {
        QMetaType.QByteArray,
        QMetaType.QVariantMap,
        QMetaType.QVariantList,
        QMetaType.QStringList,
        QMetaType.QTime,
    }
    assert not disallowed & set(_ADD_FIELD_ALLOWED_TYPES)


def test_add_field_allowed_types_is_exactly_the_scalar_types():
    expected = {
        QMetaType.QString,
        QMetaType.Int,
        QMetaType.UInt,
        QMetaType.LongLong,
        QMetaType.ULongLong,
        QMetaType.Double,
        QMetaType.Bool,
        QMetaType.QDate,
        QMetaType.QDateTime,
    }
    assert set(_ADD_FIELD_ALLOWED_TYPES) == expected


def test_prompt_add_field_native_types_filtered_for_memory_layer(layer):
    dialog = ConfigDialog({})
    native_types = [
        nt
        for nt in layer.dataProvider().nativeTypes()
        if nt.mType in _ADD_FIELD_ALLOWED_TYPES
    ]
    type_descs = {nt.mTypeDesc for nt in native_types}
    assert not any("Binary" in d or "Map" in d or "List" in d for d in type_descs)
    assert any("Text" in d for d in type_descs)


# ------------------------------------------------------------------ CheckableComboBox icon leak


def test_add_check_item_does_not_select_first_item():
    """Regression test: adding an item with an icon used to leave currentIndex
    at 0 (Qt's default when the first row is inserted), leaking that item's
    icon into the closed/collapsed combo view even though nothing was
    actually "selected" — this is a multi-check filter list, not a
    single-select combo."""
    combo = CheckableComboBox()
    combo.add_check_item("field_a", icon=QIcon())
    assert combo.currentIndex() == -1

    combo.add_check_item("field_b", checked=True, icon=QIcon())
    assert combo.currentIndex() == -1


# ------------------------------------------------------------------ comment field type restriction


@pytest.fixture
def mixed_type_layer():
    lyr = QgsVectorLayer(
        "Point?crs=EPSG:4326&field=name:string&field=age:int&field=active:bool",
        "mixed_type_layer",
        "memory",
    )
    QgsProject.instance().addMapLayer(lyr)
    yield lyr
    QgsProject.instance().removeMapLayer(lyr.id())


def test_comment_combo_excludes_non_string_fields(mixed_type_layer):
    dialog = ConfigDialog({KEY_LAYER_ID: mixed_type_layer.id()})

    comment_fields = {
        dialog._comment_combo.itemData(i) for i in range(dialog._comment_combo.count())
    }
    assert "name" in comment_fields
    assert "age" not in comment_fields
    assert "active" not in comment_fields

    # The validation combo is unrestricted — same layer, all types offered.
    validation_fields = {
        dialog._validation_combo.itemData(i)
        for i in range(dialog._validation_combo.count())
    }
    assert {"name", "age", "active"} <= validation_fields


def test_add_field_from_comment_combo_only_offers_text_types(mixed_type_layer):
    """Regression test: creating a field via the comment combo's "Add field..."
    must restrict the Type dropdown to text types, the same as the combo's
    own field list — a comment is always written as plain text, so offering
    Integer/Boolean/etc. here would create a field nothing could ever write
    a valid comment into.

    Triggers the real `combo.activated` signal (rather than calling
    _on_field_combo_activated directly) so the test also covers the wiring
    that supplies the comment combo's type_filter in the first place.
    """
    dialog = ConfigDialog({KEY_LAYER_ID: mixed_type_layer.id()})
    captured_types = []

    orig_exec = QDialog.exec_

    def fake_exec(self):
        if self.windowTitle() == "Add field":
            for child in self.findChildren(QComboBox):
                captured_types.extend(
                    child.itemText(i) for i in range(child.count())
                )
                break
            for child in self.findChildren(QLineEdit):
                child.setText("notes")
                break
            return QDialog.Accepted
        return orig_exec(self)

    QDialog.exec_ = fake_exec
    try:
        combo = dialog._comment_combo
        add_index = combo.count() - 1
        assert combo.itemData(add_index) == _ADD_FIELD_SENTINEL
        combo.activated.emit(add_index)
    finally:
        QDialog.exec_ = orig_exec

    assert captured_types
    assert all("text" in t.lower() for t in captured_types)
    assert combo.currentData() == "notes"


# ------------------------------------------------------------------ DateTime shortcut values are UTC


def test_datetime_shortcut_value_tagged_utc():
    """Regression test: DateTime shortcut values are always written as UTC —
    the machine's local timezone has no relation to where the feature
    actually is, so the digits entered are taken literally and tagged UTC
    rather than converted from local time."""
    dialog = ConfigDialog({})
    field = QgsField("observed", QMetaType.QDateTime)

    widget = dialog._make_inner_value_widget("2026-07-09T13:30:00", field)
    assert isinstance(widget, QDateTimeEdit)
    assert dialog._read_value_widget(widget) == "2026-07-09T13:30:00Z"


def test_datetime_shortcut_value_roundtrips_existing_utc_value():
    dialog = ConfigDialog({})
    field = QgsField("observed", QMetaType.QDateTime)

    widget = dialog._make_inner_value_widget("2026-01-01T00:00:00Z", field)
    assert dialog._read_value_widget(widget) == "2026-01-01T00:00:00Z"
