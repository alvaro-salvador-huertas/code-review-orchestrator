"""Paletas y trazos propios. Los iconos solo proceden de esta tabla local."""

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton

DARK = dict(bg="#101319", panel="#181D26", hover="#232B38", field="#11161F",
            line="#303847", ink="#F0F3F8", soft="#AAB5C6", blue="#89B4FF", on="#101B2D",
            active="#A6C8FF", tint="#223553", warn="#F6C77C", bad="#FF9F9D", good="#83E1BD",
            minus="#372329", plus="#16322E", disabled="#8A97A9", press="#334158")
LIGHT = dict(bg="#F4F6FA", panel="#FFFFFF", hover="#EDF1F8", field="#F8FAFD",
             line="#CDD5E0", ink="#182334", soft="#4D5C71", blue="#2159BC", on="#FFFFFF",
             active="#194994", tint="#DFECFF", warn="#895006", bad="#AC3242", good="#006848",
             minus="#FCE6EA", plus="#DBF5EA", disabled="#606D7F", press="#CCD9EB")

PATHS = {
    "up": "M6 15l6-6 6 6", "down": "M6 9l6 6 6-6",
    "left": "M15 6l-6 6 6 6", "right": "M9 6l6 6-6 6", "x": "M6 6l12 12M6 18L18 6",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM15 15l6 6",
    "file": "M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6M9 17h4",
    "copy": "M9 8h11v13H9ZM15 5V3H4v13h2",
    "folder": "M3 19V5h7l2 3h9v3M3 19l3-8h16l-3 8H3Z",
    "play": "M8 5l11 7-11 7ZM22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
    "lock": "M5 10h14v11H5ZM8 10V7a4 4 0 1 1 8 0v3M12 14v3",
    "save": "M12 3v12M7 10l5 5 5-5M4 16v4h16v-4",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
    "moon": "M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z",
    "branch": "M6 4v12M9 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM18 9q0 8-9 9",
    "diff": "M4 3h16v18H4ZM8 9h8M12 6v6M8 16h8",
    "eye": "M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z",
    "alert": "M12 3L1.8 20h20.4ZM12 9v4M12 16v.2",
    "tick": "M4 12l5 5L20 6",
}


def icon(key, dark, tone="ink"):
    color = (DARK if dark else LIGHT)[tone]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48">'
           f'<path d="{PATHS[key]}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
           'stroke-linejoin="round" fill="none"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(QByteArray(svg.encode()), "SVG")
    return QIcon(pixmap)


def label(text="", tone="ink", kind="body", wrap=False):
    result = QLabel()
    result.setTextFormat(Qt.PlainText)
    result.setText(text)
    result.setProperty("tone", tone)
    result.setProperty("kind", kind)
    result.setWordWrap(wrap)
    return result


def set_tone(widget, tone):
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def button(text, callback, glyph="", role="normal", tip=""):
    result = QPushButton(text)
    result.setProperty("role", role)
    result.setProperty("glyph", glyph)
    result.setIconSize(QSize(18, 18))
    result.clicked.connect(callback)
    if tip:
        result.setToolTip(tip)
        result.setAccessibleName(text or tip)
    return result


def theme(window, dark):
    p = DARK if dark else LIGHT
    palette = QPalette()
    for role, tone in (("Window", "bg"), ("WindowText", "ink"), ("Text", "ink"),
                       ("Base", "field"), ("Button", "panel"), ("ButtonText", "ink"),
                       ("Highlight", "blue"), ("HighlightedText", "on"), ("PlaceholderText", "soft"),
                       ("ToolTipBase", "hover"), ("ToolTipText", "ink"), ("Link", "blue")):
        palette.setColor(getattr(QPalette, role), QColor(p[tone]))
    window.setPalette(palette)
    window.setStyleSheet("""
        QWidget {{ color:{ink}; selection-color:{on}; selection-background-color:{blue}; }}
        QMainWindow, QDialog, #canvas {{ background:{bg}; }}
        #panel, #header, #foot {{ background:{panel}; }}
        #header {{ border-bottom:1px solid {line}; }}
        #foot {{ border-top:1px solid {line}; }}
        #card {{ background:{panel}; border:1px solid {line}; border-radius:14px; }}
        #line {{ background:{line}; }}
        QSplitter::handle {{ background:{line}; width:1px; }}
        QSplitter::handle:hover {{ background:{blue}; }}
        QLabel {{ background:transparent; border:none; }}
        QLabel[muted="true"], QLabel[tone="soft"] {{ color:{soft}; }}
        QLabel[tone="warn"] {{ color:{warn}; }}
        QLabel[tone="bad"] {{ color:{bad}; }}
        QLabel[tone="good"] {{ color:{good}; }}
        QLabel[tone="blue"] {{ color:{blue}; }}
        QLabel[kind="hero"] {{ font-size:42px; font-weight:600; }}
        QLabel[kind="title"] {{ font-size:22px; font-weight:600; }}
        QLabel[kind="lead"] {{ font-size:17px; }}
        QLabel[kind="strong"] {{ font-weight:600; }}
        QLabel[kind="small"] {{ font-size:13px; }}
        QLabel[kind="tag"] {{ background:{tint}; color:{blue}; font-weight:600;
                              font-size:12px; padding:4px 9px; border-radius:6px; }}
        QPlainTextEdit#scope {{ font:13px "DejaVu Sans Mono"; }}
        QLabel[kind="code"] {{ font:17px "DejaVu Sans Mono"; }}
        #minus {{ background:{minus}; }} #plus {{ background:{plus}; }}
        QPushButton {{ padding:8px 13px; border:1px solid {line}; background:{panel};
                       border-radius:7px; font-weight:500; }}
        QPushButton[role="ghost"] {{ padding:6px; border-color:transparent; background:transparent; }}
        QPushButton[role="oid"] {{ font:13px "DejaVu Sans Mono"; color:{blue}; padding:5px 8px; }}
        QPushButton:hover {{ background:{hover}; border-color:{line}; }}
        QPushButton:pressed, QPushButton:checked {{ background:{press}; }}
        QPushButton[role="primary"] {{ background:{blue}; color:{on}; font-weight:600;
                                       border-color:{blue}; padding:10px 15px; }}
        QPushButton[role="primary"]:hover {{ background:{active}; border-color:{active}; }}
        QPushButton[role="primary"]:pressed {{ background:{on}; color:{blue}; }}
        QPushButton[role="primary"]:disabled, QPushButton:disabled {{ color:{disabled}; background:{hover}; border-color:{line}; }}
        QLineEdit, QPlainTextEdit#question, QPlainTextEdit#scope {{ border:1px solid {line}; padding:7px; background:{field};
                                             border-radius:7px; }}
        QListWidget {{ border:1px solid transparent; outline:0px; background:{panel}; }}
        QPushButton:focus, QLineEdit:focus, QPlainTextEdit#question:focus, QPlainTextEdit#scope:focus, QListWidget:focus {{
            border:1px solid {blue}; }}
        QPushButton[role="primary"]:focus {{ border:2px solid {ink}; padding:9px 14px; }}
        QTabBar::tab {{ padding:10px 12px; color:{soft}; border-bottom:2px solid transparent; }}
        QTabBar::tab:hover {{ background:{hover}; color:{ink}; }}
        QTabBar::tab:selected {{ border-bottom-color:{blue}; color:{blue}; }}
        QTabBar::tab:selected:focus {{ background:{tint}; }}
        QScrollBar {{ background:transparent; border:none; width:12px; height:12px; }}
        QScrollBar::handle {{ background:{disabled}; border:3px solid {panel}; border-radius:5px;
                              min-width:20px; min-height:20px; }}
        QScrollBar::handle:hover {{ background:{blue}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width:0px; height:0px; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background:none; }}
        QToolTip {{ background:{hover}; color:{ink}; border:1px solid {line}; padding:5px; }}
    """.format(**p))
    for control in window.findChildren(QPushButton):
        glyph = control.property("glyph")
        if glyph:
            primary = control.property("role") == "primary"
            control.setIcon(icon(glyph, dark, "on" if primary else "ink"))
