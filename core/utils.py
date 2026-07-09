import base64

from qgis.PyQt.QtCore import Qt, QBuffer, QCoreApplication, QIODevice
from qgis.PyQt.QtGui import QIcon, QPixmap, QPainter


def tr(string):
    return QCoreApplication.translate("CheckAKea", string)


def icon_to_html(icon, size=16, metrics=None):
    """Render a QIcon as an inline <img> tag for use in QLabel rich text.

    Qt's rich text engine aligns an inline image's top edge with the text
    line's top rather than its visual center, and ignores vertical-align —
    so a same-height icon sits noticeably above the middle of adjacent text.
    Pass the surrounding text's QFontMetrics to pad the image so it renders
    vertically centered against that text's cap height.
    """
    pixmap = icon.pixmap(size, size)
    pad_top = 0
    if metrics is not None:
        pad_top = max(round(metrics.ascent() - (metrics.capHeight() + size) / 2), 0)
    height = size + pad_top

    canvas = QPixmap(size, height)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.drawPixmap(0, pad_top, pixmap)
    painter.end()

    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    canvas.save(buf, "PNG")
    b64 = base64.b64encode(buf.data().data()).decode("ascii")
    return f'<img src="data:image/png;base64,{b64}" width="{size}" height="{height}"/>'


def dim_icon(icon):
    pixmap = icon.pixmap(16, 16)
    result = QPixmap(pixmap.size())
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setOpacity(0.25)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return QIcon(result)
