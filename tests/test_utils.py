import re
import sys
from unittest.mock import MagicMock

import pytest

if isinstance(sys.modules.get("qgis.core"), MagicMock):
    pytest.skip("QGIS not available", allow_module_level=True)

from qgis.PyQt.QtGui import QFont, QFontMetrics, QIcon, QPixmap  # noqa: E402

from core.utils import icon_to_html  # noqa: E402


def _blank_icon():
    pixmap = QPixmap(16, 16)
    pixmap.fill()
    return QIcon(pixmap)


def _html_height(html):
    return int(re.search(r'height="(\d+)"', html).group(1))


def test_icon_to_html_without_metrics_is_unpadded():
    html = icon_to_html(_blank_icon(), size=16)
    assert _html_height(html) == 16


def test_icon_to_html_pads_for_normal_font_metrics():
    metrics = QFontMetrics(QFont())
    assert _html_height(icon_to_html(_blank_icon(), size=16, metrics=metrics)) >= 16


def test_icon_to_html_padding_never_negative_for_small_font():
    """Regression test: pad_top = ascent - (capHeight + size) / 2 goes
    negative for small fonts (e.g. a 6pt label font gives capHeight=6,
    ascent=9, size=16 -> pad_top=-2). Unclamped, that would produce a
    QPixmap shorter than the icon itself and a negative drawPixmap y-offset,
    silently cropping the icon. Must be clamped to 0."""
    font = QFont()
    font.setPointSize(6)
    metrics = QFontMetrics(font)
    assert round(metrics.ascent() - (metrics.capHeight() + 16) / 2) < 0  # confirms the trap fires

    html = icon_to_html(_blank_icon(), size=16, metrics=metrics)
    assert _html_height(html) >= 16
