import sys
from pathlib import Path

# Make core/ importable without being inside the QGIS plugin package
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    # A working QGIS install needs more than the top-level `qgis` package to
    # be found on PYTHONPATH — the compiled extension modules (qgis.core,
    # qgis.gui) can still fail to import with an ABI mismatch (wrong
    # libstdc++, Qt build, or Python version) even when `qgis` itself
    # resolves fine. Import everything the plugin actually uses here so a
    # broken install falls through to the mock stubs below instead of
    # raising something other than ModuleNotFoundError and crashing every
    # test's collection.
    import qgis  # noqa: F401
    from qgis.core import QgsApplication
    from qgis.gui import QgsAttributeTableModel  # noqa: F401
    from qgis.PyQt.QtCore import Qt  # noqa: F401
    from qgis.PyQt.QtGui import QIcon  # noqa: F401
    from qgis.PyQt.QtWidgets import QApplication
except Exception:
    # Stub out QGIS and Qt so unit tests run without a working QGIS install.
    # A partial failure above (e.g. qgis.core importing fine but qgis.gui
    # failing) leaves the successful submodules cached as the *real* module
    # in sys.modules — Python doesn't roll those back — so force-overwrite
    # every entry here rather than setdefault, or we'd end up with a broken
    # hybrid of real and mocked submodules.
    from unittest.mock import MagicMock

    for _mod in [
        "qgis",
        "qgis.core",
        "qgis.gui",
        "qgis.PyQt",
        "qgis.PyQt.QtCore",
        "qgis.PyQt.QtGui",
        "qgis.PyQt.QtWidgets",
        "sip",
    ]:
        sys.modules[_mod] = MagicMock()
else:
    # Real, working QGIS bindings (e.g. `make test-qgis`). Bootstrap a
    # QgsApplication if nothing has already provided one (such as the
    # pytest-qgis plugin) — widget/dialog tests need QGIS's own registries
    # initialized, not just a bare QApplication, or construction can abort
    # the interpreter outright.
    if QApplication.instance() is None:
        _qgs_app = QgsApplication([], False)
        _qgs_app.initQgis()

    import pytest
    from unittest.mock import MagicMock

    @pytest.fixture
    def qgis_iface(qgis_iface):
        """Fill gaps in pytest-qgis's fake QgisInterface.

        pytest-qgis 2.1.0's QgisInterface doesn't implement every real
        QgisInterface method — notably removePluginMenu, removeDockWidget,
        actionPan, vectorLayerTools, and actionIdentify, all of which this
        plugin calls. Requesting the plugin's own `qgis_iface` fixture by
        the same name here overrides it for all tests in this directory.
        """
        for method in (
            "removePluginMenu",
            "removeDockWidget",
            "actionPan",
            "vectorLayerTools",
            "actionIdentify",
        ):
            if not hasattr(qgis_iface, method):
                setattr(qgis_iface, method, MagicMock())
        return qgis_iface
