"""Componentes de la portada y del inventario de cambios."""

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QRadialGradient
from PySide6.QtWidgets import (
    QBoxLayout, QFrame, QHBoxLayout, QListWidget, QListWidgetItem,
    QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from ..diff_review.guided import REASONS
from .session import display
from .style import DARK, LIGHT, button, label


def row(parent=None, margins=(0, 0, 0, 0), gap=8):
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return layout


def column(parent=None, margins=(0, 0, 0, 0), gap=8):
    layout = QVBoxLayout(parent)
    layout.setContentsMargins(*margins)
    layout.setSpacing(gap)
    return layout


def frame(name):
    box = QFrame()
    box.setObjectName(name)
    return box


class Welcome(QWidget):
    def __init__(self, choose, reopen, demo, advanced):
        super().__init__()
        outer = column(self, (36, 18, 36, 24))
        self.dark = True
        self.content = QWidget()
        self.content.setMaximumWidth(1100)
        self.columns = row(self.content, gap=48)
        outer.addStretch(1)
        center = row()
        center.addStretch(1)
        center.addWidget(self.content, 20)
        center.addStretch(1)
        outer.addLayout(center)
        outer.addStretch(1)

        intro = column(gap=16)
        self.columns.addLayout(intro, 10)
        headline = column(gap=0)
        self.heading = label("Mira qué código", kind="hero")
        self.highlight = label("compartirías", "blue", "hero")
        headline.addWidget(self.heading)
        headline.addWidget(self.highlight)
        intro.addLayout(headline)
        intro.addWidget(label("Explora el último commit de tu proyecto Git. Prepara "
                              "una vista con tu pregunta, el parche y los archivos completos.", "soft", "lead", True))
        intro.addSpacing(6)
        self.choose = button("Elegir repositorio", choose, "folder", "primary", "Elegir repositorio (Ctrl+O)")
        self.open = button("Abrir vista guardada", reopen, "file", tip="Elegir JSON y repositorio (Ctrl+Mayús+O)")
        self.demo = button("Probar demo", demo, "play", "ghost")
        intro.addWidget(self.choose)
        actions = row()
        actions.addWidget(self.open, 1)
        actions.addWidget(self.demo, 1)
        intro.addLayout(actions)
        self.advanced = button("Demo de 3 archivos · El descuento y el envío", advanced, "play")
        intro.addWidget(self.advanced)

        card = frame("card")
        code = column(card, (1, 1, 1, 1), 0)
        header = row(margins=(22, 18, 22, 18))
        header.addWidget(label("src/informe final.py", kind="strong"))
        header.addStretch()
        header.addWidget(label("Ejemplo", "blue", "tag"))
        code.addLayout(header)
        for bg, coords, text, tone in (
            ("", "      ", "@@ -1,2 +1,2 @@", "blue"),
            ("minus", "1     ", "− subtotal = 1", "bad"),
            ("plus", "    1 ", "+ subtotal = 0", "good"),
        ):
            band = frame(bg)
            line = row(band, (22, 12, 22, 12))
            line.addWidget(label(coords, "soft", "code"))
            line.addWidget(label(text, tone, "code"), 1)
            code.addWidget(band)
        caption = label("¿Cambia el valor inicial del subtotal?", "soft", wrap=True)
        caption.setContentsMargins(22, 20, 22, 20)
        code.addWidget(caption)
        self.card = card
        self.columns.addWidget(card, 11, Qt.AlignVCenter)
        self.narrow = None

    def paintEvent(self, event):
        # Un campo de puntos tenue enmarca el ejemplo sin invadir el texto.
        if self.narrow:
            return
        painter = QPainter(self)
        center = self.card.mapTo(self, self.card.rect().center())
        radius = self.card.width() * 0.94
        color = QColor("#669aff" if self.dark else "#497ad0")
        glow = QRadialGradient(center, radius)
        color.setAlpha(44)
        glow.setColorAt(0, color)
        color.setAlpha(0)
        glow.setColorAt(1, color)
        painter.fillRect(event.rect(), glow)
        for x in range(center.x() - self.card.width() // 2 - 36, self.width(), 18):
            for y in range(0, self.height(), 18):
                delta = ((x - center.x()) ** 2 + (y - center.y()) ** 2) ** 0.5
                color.setAlpha(max(0, int(106 * (1 - delta / radius))))
                painter.fillRect(x, y, 2, 2, color)

    def resizeEvent(self, event):
        narrow = self.width() < 910
        self.card.setVisible(not narrow or self.height() >= 710)
        if narrow != self.narrow:
            self.narrow = narrow
            self.columns.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
            self.columns.setSpacing(22 if narrow else 56)
            self.heading.setText("Mira qué código compartirías" if narrow else "Mira qué código")
            self.highlight.setVisible(not narrow)
            self.content.setMaximumWidth(672 if narrow else 990)
        super().resizeEvent(event)


class FileDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        item = self.parent().item(index.row())
        p = DARK if self.parent().dark else LIGHT
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(option.rect)
        rect = option.rect.adjusted(8, 1, -8, -1)
        active = option.state & QStyle.State_Selected
        section = item.data(Qt.UserRole) is None
        if active or (not section and option.state & QStyle.State_MouseOver):
            painter.setBrush(QColor(p["tint" if active else "hover"]))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(rect, 7, 7)
        font = QFont(option.font)

        def draw(area, text, tone, size=13, bold=False, align=Qt.AlignLeft, elide=Qt.ElideMiddle):
            font.setPixelSize(size)
            font.setWeight(QFont.DemiBold if bold else QFont.Normal)
            painter.setFont(font)
            painter.setPen(QColor(p[tone]))
            painter.drawText(area, align | Qt.AlignVCenter, painter.fontMetrics().elidedText(
                text, elide, area.width()))

        if section:
            draw(rect.adjusted(9, 0, 0, 0), item.text(), "soft", bold=True)
        else:
            name, directory, state, reason = item.data(Qt.UserRole)
            order = item.data(Qt.UserRole + 1)
            box = QRect(rect.x() + 10, rect.y() + 10, 18, 18)
            if reason:
                draw(box, "×", "warn", 18, True, Qt.AlignCenter)
            else:
                painter.setBrush(QColor(p["blue" if order else "field"]))
                painter.setPen(QColor(p["blue" if order else "soft"]))
                painter.drawRoundedRect(box, 4, 4)
                if order:
                    draw(box, str(order), "on", 13, True, Qt.AlignCenter)
            x, width = rect.x() + 39, rect.width() - 48
            draw(QRect(x, rect.y() + 7, width, 22), name, "ink", 14, True)
            info = state + ("   ·   " + directory if directory else "")
            draw(QRect(x, rect.y() + 28, width, 20), info, "soft", elide=Qt.ElideRight)
            if reason:
                draw(QRect(x, rect.y() + 48, width, 20), reason, "warn")
        painter.restore()


class Files(QListWidget):
    edited = Signal()
    limit = Signal()

    def __init__(self):
        super().__init__()
        self.dark = True
        self.chosen = []
        self.editable = False
        self.setItemDelegate(FileDelegate(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setAccessibleName("Cambios. Usa las flechas para navegar y espacio para marcar un archivo.")

    def populate(self, session, selected=()):
        self.clear()
        self.editable = session.origin == "local"
        self.chosen = []
        if session.scope is not None:
            eligible = session.scope["elegibles_por_metadatos"]
            excluded = session.scope["excluidas"]
            groups = [("Elegibles por metadatos", eligible), ("Excluidos", excluded)]
        else:
            included = [{"ruta": f["archivo"], "estado": "añadido" if f["base"] is None else
                         "eliminado" if f["candidato"] is None else "modificado"}
                        for f in session.materials["archivos"]]
            groups = [("Archivos de la vista", included)]
        for title, entries in groups:
            if not entries:
                continue
            heading = QListWidgetItem(f"{title}   {len(entries)}", self)
            heading.setFlags(Qt.NoItemFlags)
            heading.setSizeHint(QSize(0, 32))
            for entry in entries:
                path = entry["ruta"]
                safe = display(path) if path is not None else "hex: " + entry["ruta_bytes_hex"]
                directory, _, name = safe.rpartition("/")
                state = entry["estado"].replace("_", " ").capitalize()
                reason = REASONS[entry["motivo"]].capitalize() if "motivo" in entry else ""
                item = QListWidgetItem(safe, self)
                # Un tooltip que empiece por una etiqueta puede activar RichText.
                item.setToolTip(safe.replace("<", r"\u003c"))
                item.setData(Qt.UserRole, (name, directory, state, reason))
                item.setData(Qt.UserRole + 2, path)
                item.setSizeHint(QSize(0, 76 if reason else 56))
        if selected:
            available = {entry["ruta"] for entry in eligible}
            self.chosen = [path for path in selected if path in available]
        if session.materials:
            self.chosen = [f["archivo"] for f in session.materials["archivos"]]
        self._number()

    def _number(self):
        for i in range(self.count()):
            item = self.item(i)
            data = item.data(Qt.UserRole)
            if not data:
                continue
            path = item.data(Qt.UserRole + 2)
            order = self.chosen.index(path) + 1 if path in self.chosen else 0
            item.setData(Qt.UserRole + 1, order)
            accessible = f"{item.text()}, {data[2]}, " + (data[3] or (
                f"selección {order}" if order else "sin seleccionar"))
            item.setData(Qt.AccessibleTextRole, accessible)

    def toggle(self, item):
        if not self.editable or not item or not item.data(Qt.UserRole) or item.data(Qt.UserRole)[3]:
            return
        path = item.data(Qt.UserRole + 2)
        if path in self.chosen:
            self.chosen.remove(path)
        elif len(self.chosen) == 3:
            self.limit.emit()
            return
        else:
            self.chosen.append(path)
        self._number()
        self.edited.emit()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        pos = event.position().toPoint()
        if event.button() == Qt.LeftButton and pos.x() <= 45:
            self.toggle(self.itemAt(pos))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Space:
            self.toggle(self.currentItem())
        else:
            super().keyPressEvent(event)
