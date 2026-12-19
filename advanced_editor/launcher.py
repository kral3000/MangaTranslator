from __future__ import annotations

import copy
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import traceback
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image
from PyQt6.QtCore import (
    QByteArray,
    QEvent,
    QObject,
    QPointF,
    QRect,
    QRectF,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QImage,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTextCursor,
    QTransform,
)
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QBoxLayout,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QStyle,
    QStyleOptionToolButton,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from advanced_editor.ai_lettering_activity import AiLetteringActivity
from advanced_editor.backend import (
    _build_translation_config,
    detect_and_recognize,
    get_translation_defaults,
    run_inpainting,
    translate_texts,
)
from advanced_editor.job_picker import OpenEditorJobDialog
from advanced_editor.font_picker import FontPicker
from advanced_editor.page_list import EditorPageList
from advanced_editor.standalone import (
    EDITOR_ICON,
    EditorLoadingDialog,
    editor_application,
    register_editor_ui_font,
    run_loading_task,
)
from core.ai_image_region import apply_ai_image_regions
from core.config import DEFAULT_FLUX_KLEIN_PROMPT, DEFAULT_FLUX_KONTEXT_PROMPT
from core.speaker_addon import SPOKEN_TAGS, YAMABUKI, speaker_profile_for, yamabuki_font
from core.editor_package import embed_editor_package, resolve_editor_session_input
from core.editor_session import (
    _apply_original_restore,
    _decode_uploaded_relative_path,
    _read_editor_image,
    _region_is_baseline,
    _region_render_signature,
    _region_text_transform,
    add_region,
    apply_region_tag_font,
    delete_region,
    editor_batch_for_session,
    editor_session_context_label,
    load_session,
    related_edit_session_paths,
    render_session_background,
    render_session_image,
    rerender_session,
    resolve_editor_font_path,
    resolve_region_font_size,
    resolve_tag_font_path,
    save_session,
    set_region_font_size,
    write_editor_json_if_changed,
)
from core.text.font_manager import (
    find_font_variants,
    font_size_multiplier,
    is_default_yoon_font,
    yoon_font_variant,
)
from core.text.text_processing import extract_translation_tag, split_ai_lettering_text, visible_editor_text

DEFAULT_EXPORT_DIRECTORY = Path(r"C:\Users\dongw\Documents\Mana")

SPEECH_BALLOON_REPAIR_PROMPT = (
    "Repair only the masked part of the existing manga speech bubble. First inspect the "
    "intact border immediately before and after the mask and copy its exact local pattern. "
    "If the border is solid and continuous, join its visible ends with one smooth stroke. "
    "If the border is dotted, dashed, or otherwise discontinuous, DO NOT connect the ends "
    "with a continuous stroke; place separate short marks with the same length, thickness, "
    "angle, spacing, curvature, rhythm, and black level as the neighboring marks. If it is "
    "jagged, spiky, wavy, cloud-shaped, or angular, continue the same repeating geometry. "
    "Fill every remaining masked pixel with the surrounding white fill, paper texture, or "
    "screentone. Do not redraw the whole bubble, add text or symbols, invent details, or "
    "alter unmasked artwork. The repair must have no visible seam."
)

TOOLS = {
    "select": "선택/이동",
    "textbox": "텍스트 박스",
    "inpaint_brush": "인페인팅 브러시",
    "inpaint_eraser": "인페인팅 지우개",
    "paint_brush": "그리기 브러시",
    "paint_eraser": "그리기 지우개",
    "restore_brush": "원본 복구 브러시",
    "restore_eraser": "원본 복구 지우개",
    "text_cover_brush": "글씨 덮기 브러시",
    "text_cover_eraser": "글씨 덮기 지우개",
}

TOOL_RAIL_LABELS = {
    "select": "선택",
    "textbox": "텍스트 박스",
    "inpaint_brush": "인페인팅 브러시",
    "inpaint_eraser": "인페인팅 마스크 지우개",
    "paint_brush": "그리기 브러시",
    "paint_eraser": "그리기 지우개",
    "restore_brush": "원본 복구 브러시",
    "restore_eraser": "원본 복구 지우개",
    "text_cover_brush": "글씨 덮기 브러시",
    "text_cover_eraser": "글씨 덮기 지우개",
}

EDITOR_ICON_PATHS = {
    "select": '<path d="M5 3l11 10-6 1 3 6-3 1-3-6-4 4z"/>',
    "textbox": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 8h8M12 8v8M9 16h6"/>',
    "brush": '<path d="M14 4l6 6-9 9H5v-6z"/><path d="M4 20c2 0 3-1 3-3"/>',
    "eraser": '<path d="M13 4l7 7-8 8H7l-4-4z"/><path d="M9 19h11"/>',
    "restore": '<path d="M4 8V3m0 0h5M4 3l4 4"/><path d="M5 13a8 8 0 1 0 2-7"/>',
    "undo": '<path d="M8.2 8A8 8 0 1 1 4 15.5" stroke-width="2.4"/><path d="M8.5 2L2 8l6.5 6z" fill="currentColor" stroke="none"/>',
    "redo": '<path d="M15.8 8A8 8 0 1 0 20 15.5" stroke-width="2.4"/><path d="M15.5 2L22 8l-6.5 6z" fill="currentColor" stroke="none"/>',
    "history": '<circle cx="12" cy="12" r="9"/><path d="M12 7v6l4 2"/>',
    "bulk_format": '<path d="M3 18L8 5h2l5 13M5 13h8"/><path d="M16 8h5M19 5l3 3-3 3M21 16h-5M18 13l-3 3 3 3"/>',
    "save": '<path d="M4 3h13l3 3v15H4z"/><path d="M8 3v6h8V3M8 21v-7h8v7"/>',
    "export": '<path d="M14 3h7v7M21 3l-10 10"/><path d="M18 14v7H3V6h7"/>',
    "images": '<rect x="3" y="5" width="14" height="14" rx="2"/><path d="M7 9h.01M4 16l4-4 3 3 2-2 4 4"/><path d="M7 2h14v14"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "duplicate": '<rect x="8" y="8" width="12" height="12" rx="1"/><path d="M16 8V4H4v12h4"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M7 7l1 14h8l1-14M10 11v6M14 11v6"/>',
    "refresh": '<path d="M20 7V3l-3 3a8 8 0 1 0 2 9"/>',
    "folder": '<path d="M3 6h7l2 2h9v12H3z"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "palette": '<path d="M12 3a9 9 0 0 0 0 18h2a2 2 0 0 0 0-4h-1a2 2 0 0 1 0-4h4a4 4 0 0 0 4-4c0-4-4-6-9-6z"/><path d="M7 10h.01M9 6h.01M14 6h.01M18 9h.01"/>',
    "swap_colors": '<path d="M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4"/>',
    "brush_circle": '<circle cx="12" cy="12" r="7"/>',
    "brush_square": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "bold": '<path d="M7 4h6a4 4 0 0 1 0 8H7zM7 12h7a4 4 0 0 1 0 8H7z"/>',
    "italic": '<path d="M10 4h8M6 20h8M14 4L10 20"/>',
    "bold_italic": '<path d="M3 5h5a3 3 0 0 1 0 6H3zM3 11h5.5a3 3 0 0 1 0 6H3z"/><path d="M16 5h5M13 19h5M19 5l-3 14"/>',
    "hand": '<path d="M7 12V7a2 2 0 0 1 4 0v3-5a2 2 0 0 1 4 0v5-3a2 2 0 0 1 4 0v7c0 5-3 7-7 7-3 0-5-2-7-5l-2-3a2 2 0 0 1 4-2z"/>',
    "fit": '<path d="M8 3H3v5M16 3h5v5M8 21H3v-5M16 21h5v-5"/>',
    "reset": '<path d="M4 8V3m0 0h5M4 3l4 4"/><path d="M5 13a8 8 0 1 0 2-7"/>',
    "minus": '<path d="M5 12h14"/>',
    "check": '<path d="M5 12l4 4L19 6"/>',
    "clear": '<path d="M6 6l12 12M18 6L6 18"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M16 16l5 5"/>',
    "align_left": '<path d="M4 6h16M4 10h11M4 14h16M4 18h9"/>',
    "align_center": '<path d="M4 6h16M7 10h10M4 14h16M8 18h8"/>',
    "align_right": '<path d="M4 6h16M9 10h11M4 14h16M11 18h9"/>',
    "render_region": '<path d="M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.5"/>',
    "vertical_text": '<path d="M5 5h8M9 5v10M6 15h6"/><path d="M18 5v14M15 16l3 3 3-3"/>',
    "inpaint_brush": '<path d="M13 5l6 6-8 8H5v-6zM4 20c2 0 3-1 3-3"/><path d="M18 3v3M16.5 4.5h3"/>',
    "inpaint_eraser": '<path d="M12 5l7 7-7 7H7l-4-4zM9 19h10"/><path d="M18 3v3M16.5 4.5h3"/>',
    "paint_brush": '<path d="M15 4l5 5-9 10H5v-6zM4 20c2 0 3-1 3-3"/><path d="M15 4l-2 2 5 5 2-2"/>',
    "paint_eraser": '<path d="M13 4l7 7-8 8H7l-4-4zM9 19h11"/>',
    "restore_brush": '<path d="M12 10l7-7 3 3-7 7z"/><path d="M12 10l3 3-5 6H5v-5zM4 21c3 0 4-1 4-3"/><path d="M5 2v4M3 4h4"/><circle cx="9" cy="3" r=".8" fill="currentColor" stroke="none"/>',
    "restore_eraser": '<path d="M13 7l7 7-6 6H8l-5-5 8-8zM9 20h11"/><path d="M6 2v4M4 4h4"/><circle cx="10" cy="3" r=".8" fill="currentColor" stroke="none"/>',
    "text_cover_brush": '<path d="M3 4h10M8 4v8M3 12h6"/><path d="M12 14l6-9 4 3-6 9-6 2zM12 14l4 3M3 21h13"/>',
    "text_cover_eraser": '<path d="M3 4h10M8 4v8M3 12h6"/><path d="M13 10l8 7-5 5h-6l-5-4zM10 22h11"/>',
    "chevron_up": '<path d="M7 15l5-5 5 5"/>',
    "chevron_down": '<path d="M7 9l5 5 5-5"/>',
    "action": '<path d="M5 12h14M14 6l6 6-6 6"/>',
}


def _editor_icon(name: str, color: str = "#e5e7eb") -> QIcon:
    paths = EDITOR_ICON_PATHS.get(name, EDITOR_ICON_PATHS["select"])
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" '
        f'color="{color}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round">{paths}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


class ResizableTextEdit(QTextEdit):
    """Compact text edit with a browser-style vertical resize corner."""

    heightChanged = pyqtSignal(int)
    _GRIP_SIZE = 16
    _MAX_HEIGHT = 240

    def __init__(self, height: int, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._resize_start_y: Optional[int] = None
        self._resize_start_height = height
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setFixedHeight(height)
        self.setToolTip(
            "오른쪽 아래 모서리를 끌어 입력 상자 높이를 조절할 수 있습니다."
        )

    def _over_resize_grip(self, event: QMouseEvent) -> bool:
        position = event.position()
        return (
            position.x() >= self.viewport().width() - self._GRIP_SIZE
            and position.y() >= self.viewport().height() - self._GRIP_SIZE
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._over_resize_grip(
            event
        ):
            self._resize_start_y = int(event.globalPosition().y())
            self._resize_start_height = self.height()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._resize_start_y is not None:
            delta = int(event.globalPosition().y()) - self._resize_start_y
            self.setFixedHeight(
                max(52, min(self._MAX_HEIGHT, self._resize_start_height + delta))
            )
            event.accept()
            return
        cursor = (
            Qt.CursorShape.SizeFDiagCursor
            if self._over_resize_grip(event)
            else Qt.CursorShape.IBeamCursor
        )
        self.viewport().setCursor(cursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._resize_start_y is not None:
            self._resize_start_y = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        old_height = event.oldSize().height()
        super().resizeEvent(event)
        if old_height >= 0 and old_height != event.size().height():
            self.heightChanged.emit(event.size().height())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        painter.setPen(QPen(QColor("#475569"), 1))
        right = self.viewport().width() - 4
        bottom = self.viewport().height() - 4
        for offset in (4, 8, 12):
            painter.drawLine(right - offset, bottom, right, bottom - offset)


class MetricValueField(QFrame):
    def __init__(self, spin: QAbstractSpinBox, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("MetricValueField")
        self.setToolTip("휠로 조절")
        self.spin = spin

    def wheelEvent(self, event) -> None:
        if self.spin.isEnabled():
            self.spin.wheelEvent(event)
        else:
            event.ignore()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:
            self.wheelEvent(event)
            return event.isAccepted()
        return super().eventFilter(watched, event)


class CanvasToolbar(QWidget):
    def __init__(self, zoom_controls, ai_controls, parent):
        super().__init__(parent)
        self.setObjectName("ZoomBar")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.bar_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.bar_layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.bar_layout.setContentsMargins(9, 5, 10, 5)
        self.bar_layout.setSpacing(5)
        self.bar_layout.addWidget(zoom_controls, 1)
        self.bar_layout.addWidget(ai_controls, 0, Qt.AlignmentFlag.AlignRight)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        layout = self.bar_layout
        margins = layout.contentsMargins()
        available = event.size().width() - margins.left() - margins.right()
        row_minimum = (
            layout.itemAt(0).minimumSize().width()
            + layout.spacing()
            + layout.itemAt(1).minimumSize().width()
        )
        layout.setDirection(
            QBoxLayout.Direction.LeftToRight if available >= row_minimum
            else QBoxLayout.Direction.TopToBottom
        )

    def minimumSizeHint(self) -> QSize:
        layout = self.bar_layout
        margins = layout.contentsMargins()
        width = max(layout.itemAt(index).minimumSize().width() for index in (0, 1))
        return QSize(width + margins.left() + margins.right(), layout.minimumSize().height())


class TranslationRerollButton(QToolButton):
    """Keep native split-button behavior with the canvas toolbar styling."""

    def paintEvent(self, event) -> None:
        del event
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        menu_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_ToolButton, option,
            QStyle.SubControl.SC_ToolButtonMenu, self)
        opened = bool(self.menu() and self.menu().isVisible())
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        border = "#babdff" if enabled and (opened or self.hasFocus()) else "#686ea8" if hovered else "#4b526f"
        background = "#474b79" if self.isDown() and enabled else "#414967" if hovered else "#343951" if enabled else "#2a3043"
        ink = "#e4ebf1" if enabled else "#9aabbb"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        path = QPainterPath()
        path.addRoundedRect(outer, 4, 4)
        painter.fillPath(path, QColor(background))
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(menu_rect, QColor("#474b79" if opened else background))
        painter.restore()
        painter.setPen(QPen(QColor(border), 1))
        painter.drawPath(path)
        painter.setPen(QPen(QColor("#4b526f"), 1))
        painter.drawLine(QPointF(menu_rect.left(), 1), QPointF(menu_rect.left(), self.height() - 2))
        painter.setPen(QColor(ink))
        painter.drawText(QRectF(1, 0, menu_rect.left() - 2, self.height()), Qt.AlignmentFlag.AlignCenter, self.text())
        center = QRectF(menu_rect).center()
        _editor_icon("chevron_up" if opened else "chevron_down", ink).paint(
            painter, int(center.x() - 6), int(center.y() - 6), 12, 12)


class ModernComboBox(QComboBox):
    """Platform-independent combo field with a centered line chevron."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        searchable: bool = False,
    ):
        super().__init__(parent)
        self._popup_open = False
        self._searchable = searchable
        self._search_mode = False
        self._search_start_index = -1
        self.setMinimumHeight(34)
        if searchable:
            self.setEditable(True)
            self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            self.setMaxVisibleItems(18)
            self.view().setMinimumWidth(320)
            popup_item_style = (
                "QAbstractItemView::item { min-height: 22px; padding: 2px 8px; }"
            )
            self.view().setStyleSheet(popup_item_style)
            self.view().setVerticalScrollMode(
                QAbstractItemView.ScrollMode.ScrollPerPixel
            )
            editor = self.lineEdit()
            editor.setPlaceholderText("글꼴 검색...")
            editor.setReadOnly(True)
            editor.installEventFilter(self)
            editor.setStyleSheet(
                "QLineEdit { background: transparent; border: 0; "
                "padding: 0 4px; color: #1c2335; }"
            )
            self._search_action = editor.addAction(
                _editor_icon("search", "#475569"),
                QLineEdit.ActionPosition.TrailingPosition,
            )
            self._search_action.setToolTip("글꼴 검색")
            self._search_action.triggered.connect(self._begin_search)
            completer = self.completer()
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            completer.setMaxVisibleItems(18)
            completer.popup().setMinimumWidth(320)
            completer.popup().setStyleSheet(popup_item_style)
            completer.activated.connect(
                lambda _text: QTimer.singleShot(0, self._finish_search)
            )

    def _begin_search(self) -> None:
        if not self._searchable:
            return
        self._search_mode = True
        self._search_start_index = self.currentIndex()
        editor = self.lineEdit()
        editor.setReadOnly(False)
        editor.setFocus()
        editor.selectAll()
        self.completer().complete()

    def _finish_search(self, restore: bool = False) -> None:
        if not self._searchable:
            return
        if restore and self.currentIndex() < 0 and self._search_start_index >= 0:
            blocker = QSignalBlocker(self)
            self.setCurrentIndex(self._search_start_index)
            del blocker
        self._search_mode = False
        self._search_start_index = -1
        self.lineEdit().setReadOnly(True)
        self.update()

    def _finish_search_if_idle(self) -> None:
        if not self._popup_open and not self.completer().popup().isVisible():
            self._finish_search(restore=True)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if self._searchable and watched is self.lineEdit():
            if event.type() == QEvent.Type.MouseButtonPress and not self._search_mode:
                self.showPopup()
                return True
            if event.type() == QEvent.Type.FocusOut and self._search_mode:
                QTimer.singleShot(0, self._finish_search_if_idle)
        return super().eventFilter(watched, event)

    def showPopup(self) -> None:
        self._popup_open = True
        self.update()
        super().showPopup()
        if self._search_mode:
            self.lineEdit().selectAll()

    def hidePopup(self) -> None:
        super().hidePopup()
        self._popup_open = False
        if self._search_mode:
            self._finish_search(restore=self.currentIndex() < 0)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        inspector_field = bool(self.property("inspectorField"))
        radius = 4.0 if inspector_field else 6.0
        path = QPainterPath()
        path.addRoundedRect(outer, radius, radius)

        if not self.isEnabled():
            field_color = QColor("#f1f5f9")
            button_color = QColor("#e2e8f0")
            text_color = QColor("#94a3b8")
            border_color = QColor("#d9deea")
        else:
            field_color = QColor("#ffffff")
            button_color = QColor(
                "#e5e7ff" if self._popup_open or self.underMouse() else "#f3f5f9"
            )
            text_color = QColor("#1c2335")
            border_color = QColor(
                "#554fd1"
                if self.hasFocus()
                or (self.isEditable() and self.lineEdit().hasFocus())
                or self._popup_open
                else "#94a3b8"
                if self.underMouse()
                else "#cbd2df"
            )

        painter.fillPath(path, field_color)
        button_left = outer.right() - 28.0
        if not inspector_field:
            painter.save()
            painter.setClipPath(path)
            painter.fillRect(
                QRectF(button_left, outer.top(), 28.5, outer.height()), button_color
            )
            painter.restore()
        painter.setPen(QPen(border_color, 1))
        painter.drawPath(path)
        if not inspector_field:
            painter.setPen(QPen(QColor("#d9deea"), 1))
            painter.drawLine(
                QPointF(button_left, outer.top() + 1),
                QPointF(button_left, outer.bottom() - 1),
            )

        if not self.isEditable():
            text_rect = QRectF(
                outer.left() + 8,
                outer.top(),
                max(0.0, button_left - outer.left() - 16),
                outer.height(),
            )
            text = self.fontMetrics().elidedText(
                self.currentText(),
                Qt.TextElideMode.ElideRight,
                max(0, int(text_rect.width())),
            )
            painter.setPen(text_color)
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                text,
            )

        center_x = button_left + 14.0
        center_y = outer.center().y()
        direction = -1.0 if self._popup_open else 1.0
        painter.setPen(
            QPen(
                QColor("#475569" if self.isEnabled() else "#94a3b8"),
                1.8,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.drawLine(
            QPointF(center_x - 4, center_y - 2 * direction),
            QPointF(center_x, center_y + 2 * direction),
        )
        painter.drawLine(
            QPointF(center_x, center_y + 2 * direction),
            QPointF(center_x + 4, center_y - 2 * direction),
        )


class FontGridComboBox(ModernComboBox):
    def showPopup(self) -> None:
        if not hasattr(self, "font_picker"):
            self.font_picker = FontPicker(self)
        self._popup_open = True
        self.update()
        self.font_picker.open()

    def hidePopup(self) -> None:
        if hasattr(self, "font_picker") and self.font_picker.isVisible():
            self.font_picker.hide()
        super().hidePopup()


class AutoHideStatusLabel(QLabel):
    def setText(self, text: str) -> None:
        super().setText(text)
        self.setVisible(bool(str(text or "").strip()))


class TaskSignals(QObject):
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)


REGION_TYPE_LABELS = {
    "speech_bubble": "말풍선",
    "outside_text": "말풍선 밖 텍스트",
    "added_text": "추가한 텍스트",
    "region": "영역",
}


def _preview_needs_layers(session):
    return any(region.get("ai_image") for region in session.get("regions", [])) or Path(
        session.get("restore_mask_path") or ""
    ).is_file() or Path(session.get("text_cover_mask_path") or "").is_file()


def _read_session_base(session, warnings) -> Image.Image:
    candidates = (
        ("inpainted_image_path", "인페인팅 결과"),
        ("base_image_path", "편집용 배경 이미지"),
        ("rendered_snapshot_path", "보존된 번역 결과"),
        ("translated_image_path", "번역 결과"),
        ("original_snapshot_path", "보존된 원본"),
        ("source_image_path", "원본 이미지"),
    )
    for key, label in candidates:
        value = session.get(key)
        if value and Path(value).exists():
            if key not in {"base_image_path", "inpainted_image_path"}:
                warnings.append(f"편집용 배경 이미지가 없어 {label}을 사용합니다.")
            with Image.open(value) as image:
                return image.convert("RGBA")
    raise FileNotFoundError(
        "편집에 필요한 이미지 파일을 찾을 수 없습니다. 편집 세션을 다시 만들어 주세요."
    )


@dataclass
class _PreparedEditorPage:
    path: Path
    session: dict
    batch: Optional[dict]
    related_paths: list[Path]
    base: Image.Image
    warnings: list[str]
    layered_preview: Optional[tuple[Image.Image, list[str]]]


def _prepare_editor_page(path: Path, *, find_related: bool = True) -> _PreparedEditorPage:
    session = load_session(path)
    batch = editor_batch_for_session(path.resolve()) if find_related else None
    related_paths = []
    if find_related:
        related_paths = (
            batch["paths"] if batch else related_edit_session_paths(path, session, include_batch=False)
        )
    warnings = []
    base = _read_session_base(session, warnings)
    preview = render_session_image(session) if _preview_needs_layers(session) else None
    return _PreparedEditorPage(path, session, batch, related_paths, base, warnings, preview)


def _pil_to_qimage(image: Image.Image) -> QImage:
    rgba = image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimage = QImage(data, rgba.width, rgba.height, QImage.Format.Format_RGBA8888)
    return qimage.copy()


def _load_rgba(path: Any, size: Optional[tuple[int, int]] = None) -> Image.Image:
    image = Image.open(path).convert("RGBA")
    if size and image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def _load_mask(path: Any, size: tuple[int, int]) -> np.ndarray:
    if path and Path(path).exists():
        mask = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if mask is not None:
            mask = np.asarray(mask)
            if mask.ndim > 2:
                mask = mask[..., 0]
            if mask.shape[:2] != (size[1], size[0]):
                mask = cv2.resize(mask, size, interpolation=cv2.INTER_NEAREST)
                if mask.ndim > 2:
                    mask = mask[..., 0]
            return np.where(mask > 0, 255, 0).astype(np.uint8)
    return np.zeros((size[1], size[0]), dtype=np.uint8)


def _save_mask(path: Path, mask: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = np.asarray(mask)
    if normalized.ndim > 2:
        normalized = normalized[..., 0]
    cv2.imwrite(str(path), np.where(normalized > 0, 255, 0).astype(np.uint8))


def _overlay_to_array(path: Any, size: tuple[int, int]) -> np.ndarray:
    if path and Path(path).exists():
        image = _load_rgba(path, size)
        return np.asarray(image, dtype=np.uint8).copy()
    return np.zeros((size[1], size[0], 4), dtype=np.uint8)


def _array_to_overlay_image(overlay: np.ndarray) -> Image.Image:
    return Image.fromarray(overlay.astype(np.uint8, copy=False), mode="RGBA")


def _bbox(region: dict[str, Any]) -> list[float]:
    values = region.get("bbox") or [0, 0, 1, 1]
    try:
        x1, y1, x2, y2 = [float(v) for v in values[:4]]
    except Exception:
        return [0.0, 0.0, 1.0, 1.0]
    return [x1, y1, max(x1 + 1.0, x2), max(y1 + 1.0, y2)]


def _rgb_from_hex(
    value: str, fallback: tuple[int, int, int] = (0, 0, 0)
) -> tuple[int, int, int]:
    text = str(value or "").strip()
    if text.startswith("#") and len(text) == 7:
        try:
            return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)
        except ValueError:
            return fallback
    return fallback


def _hex_from_qcolor(color: QColor) -> str:
    return f"#{color.red():02x}{color.green():02x}{color.blue():02x}"


EDITOR_SETTINGS_FILE = (
    Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")))
    / "MangaTranslator"
    / "advanced_editor_settings.json"
)
SUPPORTED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
SUPPORTED_FONT_SUFFIXES = {".ttf", ".otf", ".ttc"}
FONT_STYLE_ORDER = {
    "Thin": 100,
    "Hairline": 110,
    "Extra Light": 200,
    "Ultra Light": 210,
    "Light": 300,
    "Book": 350,
    "Regular": 400,
    "Normal": 410,
    "Roman": 420,
    "Medium": 500,
    "Semi Bold": 600,
    "Demi Bold": 610,
    "Bold": 700,
    "Extra Bold": 800,
    "Ultra Bold": 810,
    "Black": 900,
    "Heavy": 910,
}
FONT_STYLE_SUFFIXES = (
    ("Extra Bold Italic", r"(?:extra|ultra)[ _-]*bold[ _-]*(?:italic|oblique)"),
    ("Semi Bold Italic", r"(?:semi|demi)[ _-]*bold[ _-]*(?:italic|oblique)"),
    ("Bold Italic", r"bold[ _-]*(?:italic|oblique)"),
    ("Extra Light Italic", r"(?:extra|ultra)[ _-]*light[ _-]*(?:italic|oblique)"),
    ("Light Italic", r"light[ _-]*(?:italic|oblique)"),
    ("Medium Italic", r"medium[ _-]*(?:italic|oblique)"),
    ("Regular Italic", r"(?:regular|normal|roman)[ _-]*(?:italic|oblique)"),
    ("Italic", r"(?:italic|oblique|slanted|inclined)"),
    ("Extra Bold", r"(?:extra|ultra)[ _-]*bold"),
    ("Semi Bold", r"(?:semi|demi)[ _-]*bold"),
    ("Extra Light", r"(?:extra|ultra)[ _-]*light"),
    ("Thin", r"(?:thin|hairline)"),
    ("Light", r"light"),
    ("Medium", r"medium"),
    ("Bold", r"bold"),
    ("Black", r"(?:black|heavy)"),
    ("Regular", r"(?:regular|normal|roman|book)"),
)


def _font_name_record(font: TTFont, name_ids: tuple[int, ...]) -> str:
    try:
        names = list(font["name"].names)
    except Exception:
        return ""
    for name_id in name_ids:
        records = [record for record in names if record.nameID == name_id]
        records.sort(
            key=lambda record: (
                record.platformID != 3,
                record.langID not in {0x0409, 0},
            )
        )
        for record in records:
            try:
                value = record.toUnicode().strip()
            except Exception:
                continue
            if value:
                return value
    return ""


def _split_font_filename(stem: str) -> tuple[str, str]:
    original = str(stem or "").strip()
    numbered = yoon_font_variant(original)
    if numbered:
        return numbered
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", original)
    spaced = re.sub(r"[_-]+", " ", spaced)
    spaced = re.sub(r"\s+", " ", spaced).strip()
    for style, pattern in FONT_STYLE_SUFFIXES:
        match = re.search(rf"(?:\s|^){pattern}\s*$", spaced, flags=re.IGNORECASE)
        if match:
            family = spaced[: match.start()].strip(" _-")
            return family or original, style
        compact_match = re.search(rf"{pattern}$", original, flags=re.IGNORECASE)
        if compact_match and compact_match.start() > 0:
            family = original[: compact_match.start()].strip(" _-")
            return family or original, style
    short_hangul_style = {
        "b": "Bold",
        "m": "Medium",
        "l": "Light",
        "r": "Regular",
    }
    if len(original) > 1 and "가" <= original[-2] <= "힣":
        style = short_hangul_style.get(original[-1].casefold())
        if style:
            return original[:-1].strip(" _-"), style
    if (
        len(original) > 1
        and original[-1].casefold() == "b"
        and (original[-2].islower() or original[-2] in " _-")
    ):
        return original[:-1].strip(" _-"), "Bold"
    short_regular = re.search(r"(?:[-_]|(?<=[a-z]))(?:b?rg|r)$", original)
    if short_regular:
        family = original[: short_regular.start()].strip(" _-")
        if family:
            return family, "Regular"
    return spaced or original, "Regular"


def _normalized_font_style(value: str, filename_style: str) -> str:
    text = re.sub(r"[_-]+", " ", str(value or "")).strip()
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    text = re.sub(r"\s+", " ", text)
    lowered = text.casefold()
    italic = any(token in lowered for token in ("italic", "oblique", "slanted"))
    weight = "Regular"
    weight_patterns = (
        ("Extra Bold", ("extra bold", "extrabold", "ultra bold", "ultrabold")),
        ("Semi Bold", ("semi bold", "semibold", "demi bold", "demibold")),
        ("Extra Light", ("extra light", "extralight", "ultra light", "ultralight")),
        ("Thin", ("thin", "hairline")),
        ("Light", ("light",)),
        ("Medium", ("medium",)),
        ("Bold", ("bold",)),
        ("Black", ("black", "heavy")),
        ("Book", ("book",)),
        ("Regular", ("regular", "normal", "roman")),
    )
    for label, tokens in weight_patterns:
        if any(token in lowered for token in tokens):
            weight = label
            break
    if weight == "Regular" and filename_style not in {"", "Regular"}:
        return filename_style
    if italic:
        return "Italic" if weight == "Regular" else f"{weight} Italic"
    if (
        text
        and weight == "Regular"
        and lowered
        not in {
            "regular",
            "normal",
            "roman",
        }
    ):
        return text
    return weight


def _decoded_font_metadata_name(value: str) -> str:
    text = str(value or "").strip()
    if "\ufffd" in text:
        return ""
    try:
        repaired = text.encode("latin-1").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
    return repaired if any("가" <= char <= "힣" for char in repaired) else text


def _font_descriptor(path: Path, fonts_root: Path) -> dict[str, str]:
    filename_family, filename_style = _split_font_filename(path.stem)
    family = ""
    style = ""
    try:
        font = TTFont(path, fontNumber=0, lazy=True)
        try:
            family = _font_name_record(font, (16, 1))
            style = _font_name_record(font, (17, 2))
        finally:
            font.close()
    except Exception:
        pass
    family = _decoded_font_metadata_name(family)
    style = _decoded_font_metadata_name(style)
    if filename_style != "Regular" and family.casefold() in {
        f"{filename_family}{suffix}".casefold() for suffix in ("b", "m", "l")
    }:
        family = filename_family
    if any("가" <= char <= "힣" for char in filename_family) and not any(
        "가" <= char <= "힣" for char in family
    ):
        family = filename_family
    family = re.sub(r"\s+", " ", family).strip() or filename_family
    style = _normalized_font_style(style, filename_style)
    if yoon_font_variant(path):
        family, style = filename_family, filename_style
    try:
        relative = str(path.resolve().relative_to(fonts_root.resolve()))
    except Exception:
        relative = path.name
    family_key = "".join(char for char in family.casefold() if char.isalnum())
    return {
        "family": family,
        "family_key": family_key or path.stem.casefold(),
        "style": style or "Regular",
        "path": str(path.resolve()),
        "relative": relative,
    }


def _font_style_sort_key(style: str) -> tuple[int, int, str]:
    text = str(style or "Regular")
    base = re.sub(r"\s+(?:Italic|Oblique)$", "", text, flags=re.IGNORECASE)
    italic = int(bool(re.search(r"(?:Italic|Oblique)$", text, flags=re.IGNORECASE)))
    weight = int(base) if base in {"320", "330", "340", "350", "360"} else FONT_STYLE_ORDER.get(base, 1000)
    return weight, italic, text.casefold()


def _apply_region_format_adjustments(
    session: dict[str, Any],
    region: dict[str, Any],
    region_number: int,
    *,
    font_path: str,
    font_size_delta: int = 0,
    line_spacing_delta: float = 0.0,
    padding_delta: float = 0.0,
    outline_delta: float = 0.0,
) -> bool:
    """Apply one bulk-format replacement while preserving untouched fields."""
    if region.get("ai_image"):
        return False
    render = region.setdefault("render", {})
    changed = False
    if font_path and (
        region.get("font_manual") is not True
        or os.path.normcase(str(render.get("font_dir") or "")) != os.path.normcase(font_path)
    ):
        render["font_dir"] = font_path
        region["font_manual"] = True
        changed = True

    if font_size_delta:
        current_size = resolve_region_font_size(session, region, region_number)
        target_size = max(1, min(999, current_size + int(font_size_delta)))
        if target_size != current_size:
            set_region_font_size(region, target_size)
            changed = True

    if line_spacing_delta:
        spacing_key = (
            "vertical_line_spacing_mult"
            if region.get("vertical_stack", False)
            and render.get("vertical_line_spacing_mult") is not None
            else "line_spacing_mult"
        )
        current_spacing = float(render.get(spacing_key) or 1.0)
        target_spacing = round(
            max(0.2, min(4.0, current_spacing + float(line_spacing_delta))), 3
        )
        if target_spacing != current_spacing:
            for key in (
                "line_spacing_mult",
                "emphasis_line_spacing_mult",
                "vertical_line_spacing_mult",
                "vertical_emphasis_line_spacing_mult",
            ):
                render[key] = target_spacing
            changed = True

    for key, delta, default, maximum in (
        ("padding_pixels", padding_delta, 5.0, 80.0),
        ("outline_width", outline_delta, 0.0, 20.0),
    ):
        if not delta:
            continue
        current = float(render.get(key) if render.get(key) is not None else default)
        target = round(max(0.0, min(maximum, current + float(delta))), 3)
        if target != current:
            render[key] = target
            changed = True
    return changed


def _is_temporary_upload_path(path: Any) -> bool:
    try:
        resolved = Path(str(path or "")).resolve()
    except Exception:
        return False
    lowered_parts = {part.lower() for part in resolved.parts}
    if "gradio" in lowered_parts:
        return True
    return resolved.name.startswith("__MT_RELATIVE_PATH__")


def _load_editor_settings() -> dict[str, Any]:
    try:
        if EDITOR_SETTINGS_FILE.is_file():
            with open(EDITOR_SETTINGS_FILE, "r", encoding="utf-8") as file:
                loaded = json.load(file)
            if isinstance(loaded, dict):
                return loaded
    except Exception:
        pass
    return {}


def _save_editor_settings(settings: dict[str, Any]) -> None:
    try:
        write_editor_json_if_changed(EDITOR_SETTINGS_FILE, settings)
    except Exception:
        pass


class EditorCanvas(QWidget):
    BRUSH_CURSOR_COLORS = {
        "inpaint": (178, 206, 232),
        "restore": (229, 194, 167),
        "paint": (255, 255, 255),
        "text_cover": (178, 178, 178),
    }

    def __init__(self, window: "AdvancedEditorWindow"):
        super().__init__()
        self.window = window
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(480, 480)
        self.scale = 1.0
        self.offset = QPointF(0.0, 0.0)
        self.pan_offset = QPointF(0.0, 0.0)
        self.pan_drag_start: Optional[QPointF] = None
        self.pan_drag_origin = QPointF(0.0, 0.0)
        self.tool = "select"
        self.drag_mode: Optional[str] = None
        self.drag_start_image = QPointF()
        self.drag_start_view = QPointF()
        self.drag_start_bbox: Optional[list[float]] = None
        self.drag_has_moved = False
        self.drag_history_pushed = False
        self.stroke_points: list[tuple[int, int]] = []
        self.hover_image_pos: Optional[QPointF] = None
        self.textbox_start: Optional[QPointF] = None
        self.textbox_current: Optional[QPointF] = None
        self._mask_overlay_cache: dict[
            tuple[int, ...], tuple[tuple[Any, ...], Optional[QImage]]
        ] = {}

    def sizeHint(self) -> QSize:
        return QSize(900, 900)

    def keyPressEvent(self, event) -> None:
        if self.tool in {"inpaint_brush", "restore_brush"} and self.stroke_points:
            x, y = self.stroke_points[-1]
            width, height = self.window.image_size
            endpoint = {
                Qt.Key.Key_Left: (0, y),
                Qt.Key.Key_Right: (width - 1, y),
                Qt.Key.Key_Up: (x, 0),
                Qt.Key.Key_Down: (x, height - 1),
            }.get(event.key())
            if endpoint is not None and not event.modifiers() & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.MetaModifier
            ):
                if not event.isAutoRepeat() and endpoint != (x, y):
                    # Return to the physical brush position to avoid a diagonal on the next mouse move.
                    self.stroke_points.extend([endpoint, (x, y)])
                    self.update()
                event.accept()
                return
        if self.window.handle_editor_key_event(event):
            return
        super().keyPressEvent(event)

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self.drag_mode = None
        self.pan_drag_start = None
        self.stroke_points = []
        self.textbox_start = None
        self.textbox_current = None
        if tool == "pan":
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()
        self.update()

    def _base_fit_scale(self) -> float:
        image = self.window.display_image
        if image is None:
            return 1.0
        margin = 28.0
        available_w = max(1.0, self.width() - margin * 2)
        available_h = max(1.0, self.height() - margin * 2)
        return max(
            0.0001,
            min(available_w / image.width, available_h / image.height),
        )

    def _constrain_pan(self, base_offset: QPointF) -> None:
        image = self.window.display_image
        if image is None:
            self.pan_offset = QPointF(0.0, 0.0)
            self.offset = QPointF(0.0, 0.0)
            self.window.update_canvas_scrollbars(0, 0, 0, 0)
            return
        margin = 28.0
        draw_w = image.width * self.scale
        draw_h = image.height * self.scale
        desired_x = base_offset.x() + self.pan_offset.x()
        desired_y = base_offset.y() + self.pan_offset.y()
        if draw_w <= self.width() - margin * 2:
            final_x = (self.width() - draw_w) / 2.0
        else:
            final_x = max(
                self.width() - draw_w - margin,
                min(margin, desired_x),
            )
        if draw_h <= self.height() - margin * 2:
            final_y = (self.height() - draw_h) / 2.0
        else:
            final_y = max(
                self.height() - draw_h - margin,
                min(margin, desired_y),
            )
        self.offset = QPointF(final_x, final_y)
        self.pan_offset = QPointF(
            final_x - base_offset.x(),
            final_y - base_offset.y(),
        )
        horizontal_max = max(
            0,
            int(round(draw_w - self.width() + margin * 2.0)),
        )
        vertical_max = max(
            0,
            int(round(draw_h - self.height() + margin * 2.0)),
        )
        horizontal_value = (
            max(0, min(horizontal_max, int(round(margin - final_x))))
            if horizontal_max
            else 0
        )
        vertical_value = (
            max(0, min(vertical_max, int(round(margin - final_y))))
            if vertical_max
            else 0
        )
        self.window.update_canvas_scrollbars(
            horizontal_max,
            horizontal_value,
            vertical_max,
            vertical_value,
        )

    def set_scroll_position(
        self,
        horizontal_value: Optional[int] = None,
        vertical_value: Optional[int] = None,
    ) -> None:
        image = self.window.display_image
        if image is None:
            return
        self._fit_transform()
        margin = 28.0
        draw_w = image.width * self.scale
        draw_h = image.height * self.scale
        base_offset = QPointF(
            (self.width() - draw_w) / 2.0,
            (self.height() - draw_h) / 2.0,
        )
        desired_x = self.offset.x()
        desired_y = self.offset.y()
        if horizontal_value is not None and draw_w > self.width() - margin * 2:
            desired_x = margin - float(horizontal_value)
        if vertical_value is not None and draw_h > self.height() - margin * 2:
            desired_y = margin - float(vertical_value)
        self.pan_offset = QPointF(
            desired_x - base_offset.x(),
            desired_y - base_offset.y(),
        )
        self._constrain_pan(base_offset)
        self.update()

    def _fit_transform(self) -> None:
        image = self.window.display_image
        if image is None:
            self.scale = 1.0
            self.offset = QPointF(0.0, 0.0)
            self.pan_offset = QPointF(0.0, 0.0)
            self.window.update_zoom_display(self.scale)
            return
        fit_scale = self._base_fit_scale()
        self.scale = max(
            0.02,
            min(8.0, fit_scale * self.window.zoom_factor),
        )
        self.window.zoom_factor = self.scale / fit_scale
        draw_w = image.width * self.scale
        draw_h = image.height * self.scale
        base_offset = QPointF(
            (self.width() - draw_w) / 2.0,
            (self.height() - draw_h) / 2.0,
        )
        self._constrain_pan(base_offset)
        self.window.update_zoom_display(self.scale)

    @staticmethod
    def _smooth_image_transform_for_scale(scale: float) -> bool:
        return float(scale) < 1.0

    def _draw_display_image(self, painter: QPainter, image: Image.Image) -> None:
        qimage = self.window.display_qimage
        if qimage is None:
            qimage = _pil_to_qimage(image)
            self.window.display_qimage = qimage
        target = QRectF(
            self.offset.x(),
            self.offset.y(),
            image.width * self.scale,
            image.height * self.scale,
        )
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform,
            self._smooth_image_transform_for_scale(self.scale),
        )
        painter.drawImage(target, qimage)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

    def reset_view(self) -> None:
        self.window.zoom_factor = 1.0
        self.pan_offset = QPointF(0.0, 0.0)
        self._fit_transform()
        self.update()

    def set_absolute_scale(
        self, scale: float, anchor: Optional[QPointF] = None
    ) -> None:
        self._fit_transform()
        target_scale = max(0.02, min(8.0, float(scale)))
        current_scale = max(0.0001, self.scale)
        self.zoom_at(
            anchor or QPointF(self.width() / 2.0, self.height() / 2.0),
            target_scale / current_scale,
        )

    def zoom_at(self, view_pos: QPointF, factor: float) -> None:
        image = self.window.display_image
        if image is None or factor <= 0:
            return
        self._fit_transform()
        image_rect = QRectF(
            self.offset.x(),
            self.offset.y(),
            image.width * self.scale,
            image.height * self.scale,
        )
        anchor = QPointF(view_pos)
        if not image_rect.contains(anchor):
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        image_x = (anchor.x() - self.offset.x()) / max(self.scale, 0.0001)
        image_y = (anchor.y() - self.offset.y()) / max(self.scale, 0.0001)
        fit_scale = self._base_fit_scale()
        target_scale = max(0.02, min(8.0, self.scale * factor))
        self.window.zoom_factor = target_scale / fit_scale
        draw_w = image.width * target_scale
        draw_h = image.height * target_scale
        base_offset = QPointF(
            (self.width() - draw_w) / 2.0,
            (self.height() - draw_h) / 2.0,
        )
        self.scale = target_scale
        self.pan_offset = QPointF(
            anchor.x() - image_x * target_scale - base_offset.x(),
            anchor.y() - image_y * target_scale - base_offset.y(),
        )
        self._constrain_pan(base_offset)
        self.window.update_zoom_display(self.scale)
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_transform()

    def wheelEvent(self, event) -> None:
        angle = event.angleDelta()
        alt_pressed = event.modifiers() & Qt.KeyboardModifier.AltModifier
        delta = angle.y()
        if alt_pressed and delta == 0:
            # Qt on Windows reports Alt + vertical wheel on the horizontal axis.
            delta = angle.x()
        if delta == 0:
            event.ignore()
            return
        if alt_pressed:
            spin = self.window.brush_size_spin
            previous_size = spin.value()
            steps = max(1, abs(delta) // 120)
            spin.stepBy(4 * steps if delta > 0 else -4 * steps)
            if spin.value() != previous_size:
                self.window._store_brush_settings()
            event.accept()
            return
        steps = delta / 120.0
        self.zoom_at(QPointF(event.position()), 1.2**steps)
        event.accept()

    def image_to_view(self, point: QPointF) -> QPointF:
        return QPointF(
            point.x() * self.scale + self.offset.x(),
            point.y() * self.scale + self.offset.y(),
        )

    def view_to_image(self, point: QPointF) -> QPointF:
        image = self.window.display_image
        x = (point.x() - self.offset.x()) / self.scale
        y = (point.y() - self.offset.y()) / self.scale
        if image is not None:
            x = max(0.0, min(float(image.width - 1), x))
            y = max(0.0, min(float(image.height - 1), y))
        return QPointF(x, y)

    def _region_rect_view(self, region: dict[str, Any]) -> QRectF:
        x1, y1, x2, y2 = _bbox(region)
        top_left = self.image_to_view(QPointF(x1, y1))
        bottom_right = self.image_to_view(QPointF(x2, y2))
        return QRectF(top_left, bottom_right).normalized()

    @staticmethod
    def _handle_rects(rect: QRectF) -> dict[str, QRectF]:
        size = 7.0
        gap = 2.0
        positions = {
            "nw": (rect.left() - gap - size, rect.top() - gap - size),
            "ne": (rect.right() + gap, rect.top() - gap - size),
            "sw": (rect.left() - gap - size, rect.bottom() + gap),
            "se": (rect.right() + gap, rect.bottom() + gap),
        }
        return {key: QRectF(x, y, size, size) for key, (x, y) in positions.items()}

    def _hit_test(self, pos: QPointF) -> tuple[Optional[int], Optional[str]]:
        selected_index = self.window.selected_index
        if selected_index is not None:
            region = self.window.region_at(selected_index)
            if region is not None and not region.get("ai_image"):
                rect = self._region_rect_view(region)
                for key, handle_rect in self._handle_rects(rect).items():
                    if handle_rect.adjusted(-3, -3, 3, 3).contains(pos):
                        return selected_index, key

        for index in reversed(range(len(self.window.session.get("regions", [])))):
            region = self.window.region_at(index)
            if region is not None and self._region_rect_view(region).contains(pos):
                return index, None if region.get("ai_image") else "move"
        return None, None

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.fillRect(self.rect(), QColor("#202225"))
        self._fit_transform()

        image = self.window.display_image
        if image is None:
            painter.setPen(QColor("#dddddd"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "편집 세션을 불러오지 못했습니다",
            )
            return

        self._draw_display_image(painter, image)

        if self.window.show_inpaint_mask_checkbox.isChecked():
            self._draw_inpaint_mask(painter)
        if (
            hasattr(self.window, "show_restore_mask_checkbox")
            and self.window.show_restore_mask_checkbox.isChecked()
        ):
            self._draw_restore_mask(painter)

        self._draw_regions(painter)
        self._draw_stroke_preview(painter)
        self._draw_brush_cursor(painter)
        self._draw_textbox_preview(painter)

    def _preview_text(self, region: dict[str, Any]) -> str:
        text = visible_editor_text(str(region.get("translation") or "")).strip()
        _tag, text = extract_translation_tag(text)
        text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
        return text.replace("\\n", "\n")

    def _draw_fast_text_preview(self, painter: QPainter) -> None:
        for region in self.window.fast_preview_regions():
            rect = self._region_rect_view(region)
            self.window.draw_region_fast_text(painter, region, rect, self.scale)

    def _draw_inpaint_mask(self, painter: QPainter) -> None:
        self._draw_mask_overlay(
            painter,
            self.window.session.get("inpaint_mask_path"),
            [0, 190, 255, 105],
        )

    def _draw_restore_mask(self, painter: QPainter) -> None:
        self._draw_mask_overlay(
            painter,
            self.window.session.get("restore_mask_path"),
            [255, 145, 0, 115],
        )

    def _draw_mask_overlay(
        self,
        painter: QPainter,
        mask_path: Any,
        color_rgba: list[int],
    ) -> None:
        overlay = self._mask_overlay_qimage(mask_path, color_rgba)
        if overlay is None:
            return

        target = QRectF(
            self.offset.x(),
            self.offset.y(),
            overlay.width() * self.scale,
            overlay.height() * self.scale,
        )
        painter.drawImage(target, overlay)

    def _mask_overlay_qimage(
        self, mask_path: Any, color_rgba: list[int]
    ) -> Optional[QImage]:
        if not mask_path:
            return
        path = Path(mask_path)
        try:
            stat = path.stat()
        except OSError:
            return None

        color_key = tuple(int(value) for value in color_rgba)
        token = (
            str(path.resolve()),
            stat.st_mtime_ns,
            stat.st_size,
            self.window.image_size,
        )
        cached = self._mask_overlay_cache.get(color_key)
        if cached is not None and cached[0] == token:
            return cached[1]

        mask = _load_mask(path, self.window.image_size)
        if not np.any(mask):
            self._mask_overlay_cache[color_key] = (token, None)
            return None
        rgba = np.zeros((mask.shape[0], mask.shape[1], 4), dtype=np.uint8)
        rgba[mask > 0] = color_rgba
        overlay = _pil_to_qimage(Image.fromarray(rgba))
        self._mask_overlay_cache[color_key] = (token, overlay)
        return overlay

    def clear_mask_overlay_cache(self) -> None:
        self._mask_overlay_cache.clear()

    @staticmethod
    def _region_badge_rect(
        region_rect: QRectF, badge_width: float, badge_height: float
    ) -> QRectF:
        return QRectF(
            region_rect.left(),
            region_rect.top() - badge_height + 1.0,
            badge_width,
            badge_height,
        )

    def _draw_regions(self, painter: QPainter) -> None:
        regions = list(self.window.session.get("regions", []))
        region_rects = [self._region_rect_view(region) for region in regions]
        region_styles: list[tuple[QColor, bool]] = []
        for index, (region, rect) in enumerate(zip(regions, region_rects)):
            selected = index == self.window.selected_index
            if not region.get("enabled", True):
                color = QColor(150, 150, 150, 190)
            elif selected:
                color = QColor(33, 150, 243, 235)
            else:
                color = QColor(255, 193, 7, 185)
            region_styles.append((color, selected))
            painter.setPen(QPen(color, 2 if selected else 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(rect)
            if selected and not region.get("ai_image"):
                painter.setBrush(QColor(33, 150, 243))
                painter.setPen(QPen(QColor(255, 255, 255), 1))
                for handle in self._handle_rects(rect).values():
                    painter.drawRect(handle)

        painter.setFont(QFont("Arial", 8, QFont.Weight.Bold))
        metrics = painter.fontMetrics()
        for index, rect in enumerate(region_rects):
            label = str(index + 1)
            badge_width = max(17.0, float(metrics.horizontalAdvance(label) + 8))
            badge_height = 14.0
            badge_rect = self._region_badge_rect(rect, badge_width, badge_height)
            color, selected = region_styles[index]
            painter.setBrush(QColor(23, 32, 51, 235 if selected else 210))
            painter.setPen(QPen(color, 1))
            painter.drawRect(badge_rect)
            painter.setPen(QColor(255, 255, 255))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, label)

    def _draw_stroke_preview(self, painter: QPainter) -> None:
        if len(self.stroke_points) == 0:
            return
        brush_size = self.window.brush_size_for_tool(self.tool)
        if self.tool == "paint_brush":
            color = QColor(self.window.paint_color)
            color.setAlpha(210)
        elif self.tool == "paint_eraser":
            color = QColor(0, 200, 255, 150)
        elif self.tool == "inpaint_brush":
            color = QColor(0, 190, 255, 175)
        elif self.tool == "inpaint_eraser":
            color = QColor(255, 255, 255, 145)
        elif self.tool in {"restore_brush", "text_cover_brush"}:
            color = QColor(76, 217, 100, 190)
        elif self.tool in {"restore_eraser", "text_cover_eraser"}:
            color = QColor(255, 214, 10, 180)
        else:
            color = QColor(0, 150, 255, 150)
        square_brush = self.window.brush_shape == "square"
        painter.setPen(
            QPen(
                color,
                max(1.0, brush_size * self.scale),
                Qt.PenStyle.SolidLine,
                (Qt.PenCapStyle.SquareCap if square_brush else Qt.PenCapStyle.RoundCap),
                (
                    Qt.PenJoinStyle.MiterJoin
                    if square_brush
                    else Qt.PenJoinStyle.RoundJoin
                ),
            )
        )
        points = [self.image_to_view(QPointF(x, y)) for x, y in self.stroke_points]
        if len(points) == 1:
            r = max(1.0, brush_size * self.scale / 2.0)
            if square_brush:
                painter.drawRect(
                    QRectF(points[0].x() - r, points[0].y() - r, r * 2, r * 2)
                )
            else:
                painter.drawEllipse(points[0], r, r)
        else:
            for i in range(1, len(points)):
                painter.drawLine(points[i - 1], points[i])

    def _draw_brush_cursor(self, painter: QPainter) -> None:
        if self.hover_image_pos is None:
            return
        family, _, action = self.tool.rpartition("_")
        color = self.BRUSH_CURSOR_COLORS.get(family)
        if color is None or action not in {"brush", "eraser"}:
            return
        center = self.image_to_view(self.hover_image_pos)
        brush_size = self.window.brush_size_for_tool(self.tool)
        radius = max(2.0, brush_size * self.scale / 2.0)
        cursor_rect = QRectF(
            center.x() - radius,
            center.y() - radius,
            radius * 2,
            radius * 2,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 210), 3.0))
        if self.window.brush_shape == "square":
            painter.drawRect(cursor_rect)
        else:
            painter.drawEllipse(center, radius, radius)
        painter.setPen(QPen(QColor(*color, 235), 1.0))
        if self.window.brush_shape == "square":
            painter.drawRect(cursor_rect)
        else:
            painter.drawEllipse(center, radius, radius)

    def _draw_textbox_preview(self, painter: QPainter) -> None:
        if self.textbox_start is None or self.textbox_current is None:
            return
        p1 = self.image_to_view(self.textbox_start)
        p2 = self.image_to_view(self.textbox_current)
        rect = QRectF(p1, p2).normalized()
        painter.setPen(QPen(QColor(76, 175, 80), 2, Qt.PenStyle.DashLine))
        painter.drawRect(rect)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self.tool == "pan"
        ):
            self.pan_drag_start = QPointF(event.position())
            self.pan_drag_origin = QPointF(self.pan_offset)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        image_pos = self.view_to_image(QPointF(event.position()))
        self.hover_image_pos = image_pos
        if self.tool == "select":
            index, mode = self._hit_test(QPointF(event.position()))
            self.window.set_selected_index(index)
            self.drag_mode = mode
            self.drag_start_image = image_pos
            self.drag_start_view = QPointF(event.position())
            self.drag_has_moved = False
            self.drag_history_pushed = False
            region = self.window.selected_region()
            self.drag_start_bbox = _bbox(region) if region is not None else None
            self.update()
            return
        if self.tool == "textbox":
            self.textbox_start = image_pos
            self.textbox_current = image_pos
            self.update()
            return
        if self.tool in {
            "inpaint_brush",
            "inpaint_eraser",
            "paint_brush",
            "paint_eraser",
            "restore_brush",
            "restore_eraser",
            "text_cover_brush",
            "text_cover_eraser",
        }:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.stroke_points = [
                (int(round(image_pos.x())), int(round(image_pos.y())))
            ]
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.pan_drag_start is not None:
            movement = QPointF(event.position()) - self.pan_drag_start
            self.pan_offset = self.pan_drag_origin + movement
            self._fit_transform()
            self.update()
            event.accept()
            return
        image_pos = self.view_to_image(QPointF(event.position()))
        self.hover_image_pos = image_pos
        if (
            self.drag_mode
            and self.drag_start_bbox is not None
            and self.tool == "select"
        ):
            movement = QPointF(event.position()) - self.drag_start_view
            if (
                not self.drag_has_moved
                and (abs(movement.x()) + abs(movement.y())) < 4.0
            ):
                return
            if not self.drag_has_moved:
                self.drag_has_moved = True
                if self.drag_mode in {"move", "nw", "ne", "sw", "se"}:
                    label = (
                        "텍스트 박스 이동"
                        if self.drag_mode == "move"
                        else "텍스트 박스 크기 조절"
                    )
                    self.window._push_history(label)
                    self.drag_history_pushed = True
            self.window.update_selected_bbox_from_drag(
                self.drag_mode, self.drag_start_bbox, self.drag_start_image, image_pos
            )
            self.update()
            return
        if self.textbox_start is not None:
            self.textbox_current = image_pos
            self.update()
            return
        if self.stroke_points and self.tool in {
            "inpaint_brush",
            "inpaint_eraser",
            "paint_brush",
            "paint_eraser",
            "restore_brush",
            "restore_eraser",
            "text_cover_brush",
            "text_cover_eraser",
        }:
            point = (int(round(image_pos.x())), int(round(image_pos.y())))
            if point != self.stroke_points[-1]:
                self.stroke_points.append(point)
                self.update()
            return
        if self.tool in {
            "inpaint_brush",
            "inpaint_eraser",
            "paint_brush",
            "paint_eraser",
            "restore_brush",
            "restore_eraser",
            "text_cover_brush",
            "text_cover_eraser",
        }:
            self.update()

    def leaveEvent(self, event) -> None:
        self.hover_image_pos = None
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() in {Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton}
            and self.pan_drag_start is not None
        ):
            self.pan_drag_start = None
            if self.tool == "pan":
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()
            event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.drag_mode:
            self.window.commit_region_form(mark_dirty=self.drag_has_moved)
            self.drag_mode = None
            self.drag_start_bbox = None
            self.drag_has_moved = False
            self.drag_history_pushed = False
            return
        if self.textbox_start is not None and self.textbox_current is not None:
            self.window.create_textbox_from_drag(self.textbox_start, self.textbox_current)
            self.textbox_start = None
            self.textbox_current = None
            self.update()
            return
        if self.stroke_points:
            points = list(self.stroke_points)
            self.stroke_points = []
            self.window.apply_stroke(self.tool, points)
            self.update()


# THESIS: 캔버스를 중심에 두고 편집 도구와 설정을 왼쪽 한 방향으로 모은다.
# OWN-WORLD: 잉크색 작업 막대, 밝은 설정지, 파란색 선택 상태, 장식 없는 Qt 기본 조작어.
# STORY: 사용자는 도구를 고르고 같은 쪽에서 값을 조정한 뒤 중앙 결과를 즉시 확인한다.
# FIRST VIEWPORT: 얇은 왼쪽 도구 레일, 설정 패널, 넓은 중앙 캔버스, 최소 상단 작업 표시줄.
# FORM: Tubik/Ribbet식 데스크톱 편집기 표준 구조, canon:tubik-left-editor.
# FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, and DESIGN.md
class AdvancedEditorWindow(QMainWindow):
    def __init__(
        self,
        session_path: str,
        *,
        prepared: Optional[_PreparedEditorPage] = None,
        font_descriptors: Optional[list[dict[str, str]]] = None,
    ):
        super().__init__()
        if prepared is None:
            prepared = _prepare_editor_page(Path(session_path))
        self.session_path = prepared.path
        self.session = prepared.session
        self.editor_batch = prepared.batch
        self.related_session_paths = prepared.related_paths
        self.editor_settings = _load_editor_settings()
        self.help_widgets: list[QWidget] = []
        self._dirty_region_ids: set[str] = {
            str(region_id)
            for region_id in self.session.get("editor_dirty_region_ids", []) or []
            if str(region_id)
        }
        self.session["editor_dirty_region_ids"] = sorted(self._dirty_region_ids)
        self.startup_warnings = prepared.warnings
        self.base_image = prepared.base
        self.display_image = self.base_image.copy()
        self.display_qimage: Optional[QImage] = _pil_to_qimage(self.display_image)
        self.image_size = self.base_image.size
        self.zoom_factor = 1.0
        self.displaying_rendered_result = False
        self._start_maximized = False
        self.selected_index: Optional[int] = 0 if self.session.get("regions") else None
        brush_settings = self.editor_settings.get("brush", {})
        if not isinstance(brush_settings, dict):
            brush_settings = {}
        try:
            saved_brush_size = int(brush_settings.get("size", 30))
        except (TypeError, ValueError):
            saved_brush_size = 30
        try:
            saved_paint_brush_size = int(
                brush_settings.get("paint_size", saved_brush_size)
            )
        except (TypeError, ValueError):
            saved_paint_brush_size = saved_brush_size
        try:
            saved_mask_brush_size = int(
                brush_settings.get("mask_size", saved_brush_size)
            )
        except (TypeError, ValueError):
            saved_mask_brush_size = saved_brush_size
        self.paint_brush_size = max(1, min(200, saved_paint_brush_size))
        self.mask_brush_size = max(1, min(200, saved_mask_brush_size))
        saved_paint_color = QColor(str(brush_settings.get("color", "#ffffff")))
        self.paint_color = (
            saved_paint_color.name() if saved_paint_color.isValid() else "#ffffff"
        )
        saved_custom_color = QColor(str(brush_settings.get("custom_color", "#808080")))
        self.custom_paint_color = (
            saved_custom_color.name() if saved_custom_color.isValid() else "#808080"
        )
        saved_brush_shape = str(brush_settings.get("shape", "circle"))
        self.brush_shape = (
            saved_brush_shape if saved_brush_shape in {"circle", "square"} else "circle"
        )
        self.history: list[dict[str, Any]] = []
        self.redo_stack: list[dict[str, Any]] = []
        self._syncing = False
        self._switching_session = False
        self._syncing_canvas_scrollbars = False
        self._font_family_cache: dict[str, str] = {}
        self._font_style_cache: dict[str, str] = {}
        self._font_catalog: dict[str, dict[str, Any]] = {}
        self._font_path_index: dict[str, tuple[str, str]] = {}
        self._startup_font_descriptors = font_descriptors
        self._font_change_requested = False
        self._task_signals: list[TaskSignals] = []
        self._ai_sfx_draft = None
        self._translation_reroll_draft = None
        from advanced_editor.ai_jobs import AiJobQueue
        self._ai_session_paths = set()
        self._ai_jobs = AiJobQueue(self, self.editor_settings.get("ai_sfx_concurrency", 2))
        self._ai_previews = {}
        self._ai_jobs.changed.connect(self._sync_ai_sfx_controls)
        self._ai_jobs.completed.connect(self._ai_job_finished)
        self._ai_sfx_timer = QTimer(self)
        self._ai_sfx_timer.setInterval(1000)
        self._ai_sfx_timer.timeout.connect(self._sync_ai_sfx_controls)
        self._background_job_count = 0
        self._export_running = False
        self._inpainting_running = False
        self._inpainting_elapsed_seconds = 0
        self._preview_request_serial = 0
        self._preview_running = False
        self._preview_pending = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self.refresh_exact_preview)
        self._translation_history_active = False
        self._translation_history_timer = QTimer(self)
        self._translation_history_timer.setSingleShot(True)
        self._translation_history_timer.setInterval(800)
        self._translation_history_timer.timeout.connect(
            lambda: setattr(self, "_translation_history_active", False)
        )
        self._save_toast_timer = QTimer(self)
        self._save_toast_timer.setSingleShot(True)
        self._save_toast_timer.setInterval(2400)
        self._save_toast_timer.timeout.connect(self._hide_save_toast)

        self.setWindowTitle(f"MangaTranslator 고급 편집기 - {self.session_path.name}")
        self.setMinimumSize(1200 if len(self.related_session_paths) > 1 else 1120, 680)
        self._build_ui()
        self.apply_editor_preset(1, persist=False, show_status=False)
        self._fit_initial_window()
        layout = self._saved_section("window_layout")
        geometry = layout.get("geometry")
        if isinstance(geometry, str) and self.restoreGeometry(QByteArray.fromHex(geometry.encode())):
            self._start_maximized = self.isMaximized()
        splitter = layout.get(self._splitter_layout_key())
        if isinstance(splitter, str):
            self.splitter.restoreState(QByteArray.fromHex(splitter.encode()))
        if prepared.layered_preview is None:
            self.reload_display_image()
        else:
            self._show_background_image(prepared.layered_preview[0])
        self.refresh_region_list()
        self.load_selected_region_to_form()
        recovery_warning = str(self.session.get("asset_recovery_warning") or "").strip()
        if recovery_warning:
            self.startup_warnings.append(recovery_warning)
        if self.startup_warnings:
            self.status_label.setText("\n".join(self.startup_warnings))

    def _splitter_layout_key(self) -> str:
        return "without_page_list" if self.session_panel.isHidden() else "with_page_list"

    def _fit_initial_window(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            self.resize(1480, 920)
            if hasattr(self, "splitter"):
                if len(self.related_session_paths) > 1:
                    self.splitter.setSizes([410, 860, 210])
                else:
                    self.splitter.setSizes([410, 1070, 0])
            return
        available = screen.availableGeometry()
        minimum_width = 1200 if len(self.related_session_paths) > 1 else 1120
        width = min(1680, max(minimum_width, int(available.width() * 0.96)))
        height = min(1040, max(680, int(available.height() * 0.94)))
        width = min(width, available.width())
        height = min(height, available.height())
        self.resize(width, height)
        if hasattr(self, "splitter"):
            inspector_width = min(450, max(360, int(width * 0.25)))
            list_width = 210 if len(self.related_session_paths) > 1 else 0
            self.splitter.setSizes(
                [
                    inspector_width,
                    max(480, width - inspector_width - list_width),
                    list_width,
                ]
            )
        self.move(
            available.x() + max(0, (available.width() - width) // 2),
            available.y() + max(0, (available.height() - height) // 2),
        )
        self._start_maximized = available.width() < 1280 or available.height() < 760

    def _load_base_image(self) -> Image.Image:
        return _read_session_base(self.session, self.startup_warnings)

    def _load_ocr_image(self) -> Image.Image:
        for key in (
            "original_snapshot_path",
            "source_image_path",
            "rendered_snapshot_path",
            "translated_image_path",
            "base_image_path",
        ):
            value = self.session.get(key)
            if value and Path(value).is_file():
                image = Image.open(value).convert("RGBA")
                if image.size != self.image_size:
                    image = image.resize(self.image_size, Image.Resampling.LANCZOS)
                return image
        return self._load_base_image().copy()

    def _build_ui(self) -> None:
        self._apply_theme()

        tool_toolbar = QToolBar("편집 도구", self)
        tool_toolbar.setObjectName("ToolRail")
        tool_toolbar.setMovable(False)
        tool_toolbar.setFloatable(False)
        tool_toolbar.setAllowedAreas(Qt.ToolBarArea.LeftToolBarArea)
        tool_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tool_toolbar.setIconSize(QSize(20, 20))
        tool_toolbar.setFixedWidth(200)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, tool_toolbar)
        self.tool_toolbar = tool_toolbar

        self.tool_actions: dict[str, QAction] = {}
        tool_icons = {
            "select": "select",
            "textbox": "textbox",
            "inpaint_brush": "inpaint_brush",
            "inpaint_eraser": "inpaint_eraser",
            "paint_brush": "paint_brush",
            "paint_eraser": "paint_eraser",
            "restore_brush": "restore_brush",
            "restore_eraser": "restore_eraser",
            "text_cover_brush": "text_cover_brush",
            "text_cover_eraser": "text_cover_eraser",
        }
        tool_groups = (
            ("기본", ("select", "textbox")),
            ("인페인팅", ("inpaint_brush", "inpaint_eraser")),
            ("원본 복구", ("restore_brush", "restore_eraser")),
            ("그리기", ("paint_brush", "paint_eraser")),
            ("글씨 덮기", ("text_cover_brush", "text_cover_eraser")),
        )
        tool_shortcuts = {
            "select": "Ctrl+1",
            "inpaint_brush": "Ctrl+2",
            "inpaint_eraser": "Shift+2",
            "restore_brush": "Ctrl+3",
            "restore_eraser": "Shift+3",
            "paint_brush": "Ctrl+4",
            "paint_eraser": "Shift+4",
            "text_cover_brush": "Ctrl+5",
            "text_cover_eraser": "Shift+5",
        }
        for group_index, (group_label, tool_keys) in enumerate(tool_groups):
            if group_index:
                divider = QFrame(tool_toolbar)
                divider.setObjectName("ToolRailDivider")
                divider.setFixedHeight(1)
                tool_toolbar.addWidget(divider)
            section_label = QLabel(group_label, tool_toolbar)
            section_label.setObjectName("ToolRailSection")
            tool_toolbar.addWidget(section_label)
            for key in tool_keys:
                action = QAction(
                    _editor_icon(tool_icons[key]), TOOL_RAIL_LABELS[key], self
                )
                action.setToolTip({
                    "inpaint_brush": "마우스 왼쪽 버튼을 누른 채 방향키를 누르면 현재 위치에서 이미지 끝까지 직선으로 칠합니다.",
                    "text_cover_brush": "텍스트 위에 원본 그림을 올려 칠한 부분의 글씨를 가립니다.",
                    "text_cover_eraser": "글씨 덮기 마스크를 지워 텍스트를 다시 표시합니다.",
                }.get(key, TOOLS[key]))
                if key in tool_shortcuts:
                    shortcut = QKeySequence(tool_shortcuts[key])
                    action.setShortcut(shortcut)
                    action.setToolTip(f"{action.toolTip()} ({shortcut.toString()})")
                action.setCheckable(True)
                action.triggered.connect(
                    lambda checked=False, tool=key: self.set_tool(tool)
                )
                self.tool_actions[key] = action
                tool_toolbar.addAction(action)
                tool_button = tool_toolbar.widgetForAction(action)
                if isinstance(tool_button, QToolButton):
                    tool_button.setFixedSize(182, 38)
        self.tool_actions["select"].setChecked(True)

        action_toolbar = QToolBar("작업", self)
        action_toolbar.setObjectName("TopBar")
        action_toolbar.setMovable(False)
        action_toolbar.setFloatable(False)
        action_toolbar.setAllowedAreas(Qt.ToolBarArea.TopToolBarArea)
        action_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        action_toolbar.setIconSize(QSize(18, 18))
        action_toolbar.setMinimumHeight(50)
        action_toolbar.setMaximumHeight(50)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, action_toolbar)
        self.action_toolbar = action_toolbar

        self.undo_action = QAction(_editor_icon("undo"), "실행 취소", self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.triggered.connect(self.undo)
        action_toolbar.addAction(self.undo_action)
        self.redo_action = QAction(_editor_icon("redo"), "다시 실행", self)
        self.redo_action.setShortcut(QKeySequence("Ctrl+Shift+Z"))
        self.redo_action.triggered.connect(self.redo)
        action_toolbar.addAction(self.redo_action)

        self.history_menu = QMenu(self)
        self.history_button = QToolButton(self)
        self.history_button.setText("작업 기록")
        self.history_button.setIcon(_editor_icon("history"))
        self.history_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.history_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.history_button.setMenu(self.history_menu)
        action_toolbar.addWidget(self.history_button)

        self.duplicate_action = QAction(_editor_icon("duplicate"), "복제", self)
        self.duplicate_action.setShortcut(QKeySequence("Ctrl+D"))
        self.duplicate_action.setToolTip("선택한 텍스트 박스 복제 (Ctrl+D)")
        self.duplicate_action.setEnabled(self.selected_region() is not None)
        self.duplicate_action.triggered.connect(self.duplicate_selected_region)
        action_toolbar.addAction(self.duplicate_action)

        self.bulk_format_action = QAction(
            _editor_icon("bulk_format"), "일괄 서식", self
        )
        self.bulk_format_action.setShortcut(QKeySequence("Ctrl+H"))
        self.bulk_format_action.setToolTip(
            "폰트 교체와 크기·간격 상대 조정을 여러 텍스트 영역에 적용 (Ctrl+H)"
        )
        self.bulk_format_action.triggered.connect(self.show_bulk_format_dialog)
        action_toolbar.addAction(self.bulk_format_action)
        action_toolbar.addSeparator()

        brush_label = QLabel("인페인트·복구 크기")
        brush_label.setObjectName("TopBarLabel")
        action_toolbar.addWidget(brush_label)
        self.brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.brush_slider.setObjectName("TopBarBrushSlider")
        self.brush_slider.setRange(1, 200)
        self.brush_slider.setValue(self.mask_brush_size)
        self.brush_slider.setFixedWidth(120)
        self.brush_slider.valueChanged.connect(self._on_brush_size_changed)
        self.brush_slider.sliderReleased.connect(self._store_brush_settings)
        action_toolbar.addWidget(self.brush_slider)
        self.brush_size_spin = QSpinBox()
        self.brush_size_spin.setObjectName("TopBarMetricSpin")
        self.brush_size_spin.setRange(1, 200)
        self.brush_size_spin.setSuffix(" px")
        self.brush_size_spin.setValue(self.mask_brush_size)
        self.brush_size_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.brush_size_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.brush_size_spin.valueChanged.connect(self.brush_slider.setValue)
        self.brush_slider.valueChanged.connect(self.brush_size_spin.setValue)
        self.brush_size_spin.editingFinished.connect(self._store_brush_settings)
        brush_size_field = QWidget(self)
        brush_size_field.setObjectName("TopBarMetricField")
        brush_size_field.setFixedSize(82, 30)
        brush_size_layout = QHBoxLayout(brush_size_field)
        brush_size_layout.setContentsMargins(1, 1, 1, 1)
        brush_size_layout.setSpacing(0)
        brush_size_layout.addWidget(self.brush_size_spin, 1)
        brush_size_stepper = QWidget(brush_size_field)
        brush_size_stepper.setObjectName("TopBarMetricStepper")
        brush_size_stepper.setFixedSize(16, 28)
        brush_size_stepper_layout = QVBoxLayout(brush_size_stepper)
        brush_size_stepper_layout.setContentsMargins(0, 0, 0, 0)
        brush_size_stepper_layout.setSpacing(0)
        for icon_name, role, tooltip, callback in (
            ("chevron_up", "up", "브러시 크기 증가", self.brush_size_spin.stepUp),
            (
                "chevron_down",
                "down",
                "브러시 크기 감소",
                self.brush_size_spin.stepDown,
            ),
        ):
            button = QToolButton(brush_size_stepper)
            button.setObjectName("TopBarMetricStepButton")
            button.setProperty("stepRole", role)
            button.setFixedSize(16, 14)
            button.setIcon(_editor_icon(icon_name, "#b9cbdc"))
            button.setIconSize(QSize(10, 10))
            button.setToolTip(tooltip)
            button.clicked.connect(callback)
            button.clicked.connect(self._store_brush_settings)
            brush_size_stepper_layout.addWidget(button)
        brush_size_layout.addWidget(brush_size_stepper)
        action_toolbar.addWidget(brush_size_field)

        brush_shape_label = QLabel("브러시 모양", self)
        brush_shape_label.setObjectName("TopBarSecondaryLabel")
        self.brush_shape_label_action = action_toolbar.addWidget(brush_shape_label)
        brush_shape_control = QWidget(self)
        brush_shape_control.setObjectName("TopBarBrushShape")
        brush_shape_control.setFixedSize(64, 30)
        brush_shape_layout = QHBoxLayout(brush_shape_control)
        brush_shape_layout.setContentsMargins(1, 1, 1, 1)
        brush_shape_layout.setSpacing(0)
        self.brush_shape_group = QButtonGroup(self)
        self.brush_shape_group.setExclusive(True)
        self.brush_shape_buttons: dict[str, QToolButton] = {}
        for shape, label, icon_name in (
            ("circle", "원형 브러시", "brush_circle"),
            ("square", "사각형 브러시", "brush_square"),
        ):
            button = QToolButton(brush_shape_control)
            button.setObjectName("TopBarBrushShapeButton")
            button.setCheckable(True)
            button.setChecked(self.brush_shape == shape)
            button.setFixedSize(31, 28)
            button.setIcon(_editor_icon(icon_name, "#cbd5e1"))
            button.setIconSize(QSize(16, 16))
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.clicked.connect(
                lambda _checked=False, value=shape: self._set_brush_shape(value)
            )
            self.brush_shape_group.addButton(button)
            self.brush_shape_buttons[shape] = button
            brush_shape_layout.addWidget(button)
        action_toolbar.addWidget(brush_shape_control)

        self.paint_color_toolbar_button = QToolButton(self)
        self.paint_color_toolbar_button.setText("브러시 색")
        self.paint_color_toolbar_button.setProperty("colorLabel", "브러시 색")
        self.paint_color_toolbar_button.setIcon(_editor_icon("palette"))
        self.paint_color_toolbar_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.paint_color_toolbar_button.clicked.connect(self.choose_paint_color)
        self._set_color_button(self.paint_color_toolbar_button, self.paint_color)
        self.paint_color_toolbar_button.setVisible(False)
        action_toolbar.addWidget(self.paint_color_toolbar_button)

        self.session_panel_action = QAction(
            _editor_icon("images"),
            f"이미지 목록 {len(self.related_session_paths)}",
            self,
        )
        self.session_panel_action.setCheckable(True)
        self.session_panel_action.setChecked(True)
        self.session_panel_action.setVisible(bool(self.editor_batch) or len(self.related_session_paths) > 1)
        self.session_panel_action.setToolTip("오른쪽 이미지 목록 표시/숨기기")
        self.session_panel_action.triggered.connect(self._set_session_panel_visible)
        action_toolbar.addAction(self.session_panel_action)

        self.ai_lettering_activity = AiLetteringActivity(self)
        action_toolbar.addWidget(self.ai_lettering_activity)

        self.render_status_widget = QWidget(self)
        self.render_status_widget.setObjectName("RenderStatus")
        self.render_status_widget.setFixedHeight(30)
        self.render_status_widget.setMinimumWidth(112)
        render_status_layout = QHBoxLayout(self.render_status_widget)
        render_status_layout.setContentsMargins(10, 0, 10, 0)
        render_status_layout.setSpacing(7)
        self.render_status_dot = QFrame(self.render_status_widget)
        self.render_status_dot.setObjectName("RenderStatusDot")
        self.render_status_dot.setFixedSize(8, 8)
        render_status_layout.addWidget(self.render_status_dot)
        self.render_status_label = QLabel("", self.render_status_widget)
        self.render_status_label.setObjectName("RenderStatusLabel")
        render_status_layout.addWidget(self.render_status_label)
        action_toolbar.addWidget(self.render_status_widget)
        self._set_render_status("ready")

        self.render_action = QAction(_editor_icon("save"), "저장", self)
        self.render_action.setShortcut(QKeySequence("Ctrl+S"))
        self.render_action.setToolTip("현재 세션의 번역 결과 갱신 (Ctrl+S)")
        self.render_action.triggered.connect(self.render_and_save)
        action_toolbar.addAction(self.render_action)

        self.plain_render_action = QAction(_editor_icon("export"), "출력", self)
        self.plain_render_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.plain_render_action.setToolTip(
            "범위와 새 저장 위치를 골라 내보내기 (Ctrl+Shift+S)"
        )
        self.plain_render_action.triggered.connect(self.save_plain_rendered_image)
        self.export_menu = QMenu(self)
        self.export_current_action = self.export_menu.addAction("현재 이미지 내보내기…")
        self.export_selected_action = self.export_menu.addAction(
            "선택한 이미지 내보내기…"
        )
        self.export_all_action = self.export_menu.addAction("묶음 전체 내보내기…")
        self.export_current_action.triggered.connect(self.save_plain_rendered_image)
        self.export_selected_action.triggered.connect(self.export_selected_images)
        self.export_all_action.triggered.connect(self.export_all_images)
        self.export_menu.aboutToShow.connect(self._refresh_export_menu)
        save_button = action_toolbar.widgetForAction(self.render_action)
        if save_button is not None:
            save_button.setProperty("toolbarRole", "primary")
        open_job = QAction(_editor_icon("images"), "작업", self)
        open_job.setShortcut(QKeySequence.StandardKey.Open)
        open_job.setToolTip("저장된 편집 작업 열기 (Ctrl+O)")
        open_job.triggered.connect(self._open_editor_job)
        self.addActions([open_job, self.plain_render_action])
        actions_group = QWidget(action_toolbar)
        actions_layout = QHBoxLayout(actions_group)
        actions_layout.setContentsMargins(3, 0, 0, 0)
        actions_layout.setSpacing(2)
        for action in (open_job, self.plain_render_action):
            button = QToolButton(actions_group)
            button.setDefaultAction(action)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIconSize(QSize(15, 15))
            button.setProperty("toolbarRole", "secondary")
            if action is self.plain_render_action:
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
                button.setMenu(self.export_menu)
            actions_layout.addWidget(button)
        action_toolbar.addWidget(actions_group)

        central = QWidget(self)
        central.setObjectName("CentralSurface")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        root.addWidget(self.splitter)

        self.splitter.addWidget(self._build_side_panel())

        canvas_panel = QWidget(self)
        canvas_panel.setObjectName("CanvasPanel")
        canvas_layout = QVBoxLayout(canvas_panel)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.setSpacing(0)
        zoom_controls = QWidget(canvas_panel)
        zoom_controls.setObjectName("ZoomControls")
        zoom_controls.setFixedHeight(30)
        zoom_layout = QHBoxLayout(zoom_controls)
        zoom_layout.setContentsMargins(0, 0, 0, 0)
        zoom_layout.setSpacing(5)

        self.pan_tool_button = QPushButton("화면 이동")
        self.pan_tool_button.setCheckable(True)
        self.pan_tool_button.setToolTip(
            "선택한 뒤 이미지 위에서 왼쪽 마우스로 드래그해 화면을 이동합니다."
        )
        self.pan_tool_button.clicked.connect(lambda: self.set_tool("pan"))
        zoom_layout.addWidget(self.pan_tool_button)

        zoom_out_button = QPushButton(_editor_icon("minus", "#e4ebf1"), "")
        zoom_out_button.setProperty("preserveIcon", True)
        zoom_out_button.setAccessibleName("축소")
        zoom_out_button.setIconSize(QSize(16, 16))
        zoom_out_button.setFixedSize(34, 30)
        zoom_out_button.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out_button.setToolTip("축소 (마우스 휠 아래)")
        zoom_out_button.clicked.connect(self.zoom_out)
        zoom_layout.addWidget(zoom_out_button)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setMinimumWidth(46)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setToolTip(
            "현재 표시 배율입니다. 휠로 확대/축소하고 화면 이동 도구 또는 스크롤바로 이동합니다."
        )
        zoom_layout.addWidget(self.zoom_label)

        zoom_in_button = QPushButton(_editor_icon("add", "#e4ebf1"), "")
        zoom_in_button.setProperty("preserveIcon", True)
        zoom_in_button.setAccessibleName("확대")
        zoom_in_button.setIconSize(QSize(16, 16))
        zoom_in_button.setFixedSize(34, 30)
        zoom_in_button.setShortcut(QKeySequence("Ctrl+="))
        zoom_in_button.setToolTip("확대 (마우스 휠 위)")
        zoom_in_button.clicked.connect(self.zoom_in)
        zoom_layout.addWidget(zoom_in_button)

        fit_button = QPushButton("맞춤")
        fit_button.setToolTip("이미지 전체가 캔버스에 보이도록 맞춥니다.")
        fit_button.clicked.connect(self.zoom_fit)
        zoom_layout.addWidget(fit_button)

        actual_size_button = QPushButton("100%")
        actual_size_button.setToolTip("이미지 1픽셀을 화면 1픽셀 크기로 표시합니다.")
        actual_size_button.clicked.connect(self.zoom_actual_size)
        zoom_layout.addWidget(actual_size_button)
        zoom_layout.addStretch(1)
        from advanced_editor.ai_job_feedback import AiJobFeedback

        ai_controls = QWidget(canvas_panel)
        ai_controls.setFixedHeight(30)
        ai_layout = QHBoxLayout(ai_controls)
        ai_layout.setContentsMargins(0, 0, 0, 0)
        ai_layout.setSpacing(5)
        ai_layout.addWidget(self._build_ai_sfx_actions(ai_controls))
        self.ai_job_feedback = AiJobFeedback(
            ai_controls,
            chevron_icon=_editor_icon("chevron_down", "#cbd5e1"),
            result_icon=_editor_icon("render_region", "#e4ebf1"),
        )
        self.ai_job_feedback.jobStopRequested.connect(self._ai_jobs.cancel)
        self.ai_job_feedback.jobResultRequested.connect(self._open_ai_job_result)
        self.ai_job_feedback.resultRequested.connect(self._open_ai_job_result)
        self.ai_job_feedback.concurrencyChanged.connect(self._set_ai_concurrency)
        self.ai_job_feedback.historyRequested.connect(self._show_lettering_history)
        self.ai_job_feedback.clearRequested.connect(self._ai_jobs.clear_finished)
        ai_layout.addWidget(self.ai_job_feedback)
        self.ai_lettering_activity.align_above(ai_controls)

        canvas_layout.addWidget(CanvasToolbar(zoom_controls, ai_controls, canvas_panel))
        canvas_view = QWidget(canvas_panel)
        canvas_grid = QGridLayout(canvas_view)
        canvas_grid.setContentsMargins(0, 0, 0, 0)
        canvas_grid.setSpacing(0)

        self.canvas = EditorCanvas(self)
        self.canvas_vertical_scrollbar = QScrollBar(Qt.Orientation.Vertical)
        self.canvas_vertical_scrollbar.setObjectName("CanvasScrollBar")
        self.canvas_vertical_scrollbar.setSingleStep(40)
        self.canvas_vertical_scrollbar.setPageStep(300)
        self.canvas_vertical_scrollbar.valueChanged.connect(
            self._on_canvas_vertical_scroll
        )
        self.canvas_horizontal_scrollbar = QScrollBar(Qt.Orientation.Horizontal)
        self.canvas_horizontal_scrollbar.setObjectName("CanvasScrollBar")
        self.canvas_horizontal_scrollbar.setSingleStep(40)
        self.canvas_horizontal_scrollbar.setPageStep(300)
        self.canvas_horizontal_scrollbar.valueChanged.connect(
            self._on_canvas_horizontal_scroll
        )
        scroll_corner = QWidget(canvas_view)
        scroll_corner.setObjectName("ScrollCorner")
        scroll_corner.setFixedSize(
            self.canvas_vertical_scrollbar.sizeHint().width(),
            self.canvas_horizontal_scrollbar.sizeHint().height(),
        )

        canvas_grid.addWidget(self.canvas, 0, 0)
        canvas_grid.addWidget(self.canvas_vertical_scrollbar, 0, 1)
        canvas_grid.addWidget(self.canvas_horizontal_scrollbar, 1, 0)
        canvas_grid.addWidget(scroll_corner, 1, 1)
        canvas_grid.setRowStretch(0, 1)
        canvas_grid.setColumnStretch(0, 1)
        canvas_layout.addWidget(canvas_view, 1)
        self.splitter.addWidget(canvas_panel)
        self.session_panel = self._build_session_panel()
        self.splitter.addWidget(self.session_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self._apply_button_icons(central)
        self._refresh_history_menu()
        self._sync_tool_context("select")

    def _apply_theme(self) -> None:
        register_editor_ui_font()
        self.setStyleSheet(
            """
            QMainWindow {
                background: #f3f5f9;
            }
            QWidget {
                color: #1c2335;
                font-family: "KoPubWorldDotum_Pro", "Noto Sans KR", "Malgun Gothic", "Segoe UI";
                font-size: 13px;
                font-weight: 500;
            }
            QWidget#CentralSurface {
                background: #f3f5f9;
            }
            QToolBar#TopBar {
                border: 0;
                background: #1b1e30;
                border-bottom: 1px solid #383d55;
                spacing: 4px;
                padding: 6px 11px;
            }
            QToolBar#TopBar::separator {
                width: 1px;
                background: #454c68;
                margin: 8px 6px;
            }
            QToolBar#TopBar QToolButton {
                background: transparent;
                border: 1px solid transparent;
                min-height: 22px;
                color: #e4ebf1;
                border-radius: 4px;
                padding: 5px 8px;
            }
            QToolBar#TopBar QToolButton:hover {
                background: #31374e;
                border-color: transparent;
            }
            QToolBar#TopBar QToolButton:disabled {
                color: #64748b;
                background: transparent;
                border-color: transparent;
            }
            QToolBar#TopBar QToolButton[toolbarRole="primary"] {
                color: #ffffff;
                font-weight: 700;
                background: #5b55d9;
                border-color: #7771ee;
                border-radius: 4px;
                padding-left: 12px;
                padding-right: 12px;
            }
            QToolBar#TopBar QToolButton[toolbarRole="primary"]:hover {
                background: #6963e9;
                border-color: #b2adff;
            }
            QToolBar#TopBar QToolButton[toolbarRole="secondary"] {
                background: transparent;
                border-color: transparent;
                padding: 5px 8px;
            }
            QToolBar#TopBar QToolButton[toolbarRole="secondary"]:hover {
                background: #31374e;
                border-color: transparent;
            }
            QToolBar#TopBar QLabel#TopBarLabel {
                color: #e5e7eb;
                background: transparent;
                padding-left: 4px;
            }
            QToolBar#TopBar QLabel#TopBarSecondaryLabel {
                color: #94a3b8;
                background: transparent;
                padding-left: 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QToolBar#TopBar QWidget#TopBarSpacer {
                background: transparent;
                border: 0;
            }
            QToolBar#TopBar QWidget#RenderStatus {
                background: #202e3a;
                border: 1px solid #384957;
                border-radius: 4px;
                margin-right: 3px;
            }
            QToolBar#TopBar QLabel#RenderStatusLabel {
                color: #cbd5e1;
                background: transparent;
                border: 0;
                font-size: 12px;
                font-weight: 600;
            }
            QToolBar#TopBar QFrame#RenderStatusDot {
                background: #22c55e;
                border: 0;
                border-radius: 4px;
            }
            QToolBar#TopBar QFrame#RenderStatusDot[renderState="pending"] {
                background: #f59e0b;
            }
            QToolBar#TopBar QFrame#RenderStatusDot[renderState="running"] {
                background: #928ff6;
            }
            QToolBar#TopBar QFrame#RenderStatusDot[renderState="error"] {
                background: #f87171;
            }
            QToolBar#TopBar QWidget#TopBarMetricField {
                background: #273642;
                border: 1px solid #465865;
                border-radius: 4px;
            }
            QToolBar#TopBar QWidget#TopBarBrushShape {
                background: #263542;
                border: 1px solid transparent;
                border-radius: 4px;
            }
            QToolBar#TopBar QToolButton#TopBarBrushShapeButton {
                min-width: 0;
                max-width: 31px;
                min-height: 0;
                max-height: 28px;
                padding: 0;
                border: 0;
                background: transparent;
                border-radius: 3px;
            }
            QToolBar#TopBar QToolButton#TopBarBrushShapeButton:hover {
                background: #273449;
            }
            QToolBar#TopBar QToolButton#TopBarBrushShapeButton:checked {
                background: #474b79;
            }
            QToolBar#TopBar QSpinBox#TopBarMetricSpin {
                min-height: 0;
                padding: 2px 5px;
                border: 0;
                color: #eff5f9;
                background: #273642;
                border-radius: 3px 0 0 3px;
            }
            QToolBar#TopBar QWidget#TopBarMetricStepper {
                border-left: 1px solid #d9deea;
                border-top-right-radius: 5px;
                border-bottom-right-radius: 5px;
                background: #273642;
                border: 0;
                border-radius: 0;
            }
            QToolBar#TopBar QToolButton#TopBarMetricStepButton {
                min-width: 0;
                max-width: 16px;
                min-height: 0;
                max-height: 14px;
                padding: 0;
                background: transparent;
                border: 0;
                border-radius: 0;
            }
            QToolBar#TopBar QToolButton#TopBarMetricStepButton:hover {
                background: #3d5264;
            }
            QToolBar#TopBar QToolButton#TopBarMetricStepButton[stepRole="up"] {
                border-bottom: 0;
            }
            QToolBar#TopBar QSlider::groove:horizontal {
                height: 4px;
                background: #475569;
                border-radius: 2px;
            }
            QToolBar#TopBar QSlider::sub-page:horizontal {
                background: #928ff6;
                border-radius: 2px;
            }
            QToolBar#TopBar QSlider::handle:horizontal {
                width: 14px;
                margin: -5px 0;
                background: #ffffff;
                border: 2px solid #554fd1;
                border-radius: 7px;
            }
            QToolBar#ToolRail {
                border: 0;
                background: #202436;
                border-right: 1px solid #383d55;
                spacing: 2px;
                padding: 8px 9px;
            }
            QToolBar#ToolRail QLabel#ToolRailSection {
                background: transparent;
                font-size: 12px;
                color: #b3b9d1;
                padding: 8px 8px 3px;
                font-weight: 500;
            }
            QToolBar#ToolRail QFrame#ToolRailDivider {
                border: 0;
                background: #383d55;
                margin: 0 8px;
            }
            QToolBar#ToolRail QToolButton {
                color: #d5dee5;
                background: transparent;
                border: 1px solid transparent;
                min-height: 34px;
                max-height: 34px;
                padding: 0 5px;
                font-size: 14px;
                font-weight: 500;
                text-align: left;
                border-radius: 4px;
                padding-left: 7px;
            }
            QToolBar#ToolRail QToolButton:hover {
                color: #f4f8fa;
                background: #31374e;
                border-color: transparent;
            }
            QToolBar#ToolRail QToolButton:checked {
                background: #504ac0;
                border-color: #7672e2;
                color: #f6fbff;
            }
            QToolBar#ToolRail QToolButton:focus,
            QToolBar#TopBar QToolButton:focus {
                border-color: #babdff;
            }
            QWidget#InspectorShell,
            QScrollArea#InspectorScroll,
            QWidget#InspectorPanel {
                background: #f3f5f9;
            }
            QWidget#InspectorShell {
                border-right: 1px solid #d9deea;
            }
            QScrollArea#InspectorScroll {
                border: 0;
            }
            QScrollArea#InspectorScroll QScrollBar::handle:vertical:disabled {
                background: transparent;
            }
            QTabWidget#InspectorSections::pane {
                border: 0;
                border-top: 1px solid #d9deea;
                border-radius: 0;
                padding: 0;
            }
            QLabel#CompactSectionLabel, QLabel#ColorSectionLabel {
                color: #1c2335;
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#CompactSectionLabel {
                padding-top: 3px;
                border-top: 1px solid #e1e6ed;
            }
            QLabel#FontPreviewLabel {
                background: #f3f5f8;
                color: #1c2335;
                border: 0;
                border-radius: 4px;
                padding: 1px 6px;
            }
            QWidget#MetricField, QWidget#TextStyleControl {
                background: #eef0f7;
                border-radius: 4px;
            }
            QLabel#MetricGroupLabel {
                color: #27364a;
                font-size: 13px;
                font-weight: 600;
                background: transparent;
            }
            QToolButton#MetricGroupAction, QToolButton#SwapTextColors {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
                padding: 2px;
            }
            QToolButton#MetricGroupAction:hover, QToolButton#SwapTextColors:hover {
                background: #e8eef5;
                border-color: #d9deea;
            }
            QToolButton#SwapTextColors:focus {
                border-color: #554fd1;
            }
            QLabel#MetricFieldLabel {
                color: #425269;
                font-size: 12px;
                font-weight: 500;
            }
            QWidget#TextLayoutPage QTextEdit {
                font-size: 14px;
                border-radius: 4px;
                padding: 3px 8px;
            }
            QWidget#TextLayoutPage QTextEdit#InspectorSourceText {
                background: #f3f5f8;
                border-color: transparent;
            }
            QWidget#TextLayoutPage QTextEdit#InspectorSourceText:focus {
                border-color: #554fd1;
            }
            QWidget#TextLayoutPage QPushButton {
                min-height: 18px;
                padding: 3px 7px;
                border-radius: 4px;
            }
            QWidget#TextLayoutPage QPushButton#TextColorSwatch,
            QWidget#TextLayoutPage QPushButton[inspectorAction="true"],
            QWidget#TextLayoutPage QPushButton[formatRole="toggle"] {
                background: transparent;
                border-color: transparent;
            }
            QWidget#TextLayoutPage QPushButton#TextColorSwatch {
                padding: 3px 4px;
                text-align: left;
            }
            QWidget#TextLayoutPage QPushButton#TextColorSwatch:hover,
            QWidget#TextLayoutPage QPushButton[inspectorAction="true"]:hover,
            QWidget#TextLayoutPage QPushButton[formatRole="toggle"]:hover {
                background: #e6edf6;
            }
            QWidget#TextLayoutPage QPushButton#TextColorSwatch:focus,
            QWidget#TextLayoutPage QPushButton[inspectorAction="true"]:focus,
            QWidget#TextLayoutPage QPushButton[formatRole="toggle"]:focus {
                border-color: #554fd1;
            }
            QWidget#TextLayoutPage QPushButton[formatRole="toggle"]:checked {
                background: #e5e7ff;
                color: #4841c0;
                font-weight: 700;
            }
            QWidget#TextLayoutPage QPushButton[regionAction="true"] {
                background: #f7f9fc;
                border-color: #d3dde8;
            }
            QWidget#TextLayoutPage QPushButton[regionAction="true"]:hover {
                background: #edf3f9;
                border-color: #a5b8ce;
            }
            QWidget#TextLayoutPage QPushButton[regionAction="true"]:pressed {
                background: #dce8f6;
            }
            QWidget#TextLayoutPage QPushButton[regionAction="true"]:focus {
                border-color: #655ed8;
            }
            QWidget#TextLayoutPage QPushButton#DeleteRegionButton {
                color: #88464e;
                background: #fcf4f5;
                border-color: #ead5d8;
            }
            QWidget#TextLayoutPage QPushButton#DeleteRegionButton:hover {
                background: #faeef0;
                border-color: #dfb8be;
            }
            QWidget#TextLayoutPage QPushButton#DeleteRegionButton:pressed {
                background: #f3e2e5;
            }
            QWidget#TextLayoutPage QPushButton#DeleteRegionButton:focus {
                border-color: #655ed8;
            }
            QWidget#TextLayoutPage QComboBox,
            QWidget#TextLayoutPage QSpinBox,
            QWidget#TextLayoutPage QDoubleSpinBox {
                min-height: 18px;
                padding: 3px 6px;
            }
            QWidget#TextLayoutPage QSpinBox,
            QWidget#TextLayoutPage QDoubleSpinBox {
                background: #f8fafc;
                padding-left: 8px;
                padding-right: 8px;
            }
            QFrame#MetricValueField {
                background: #ffffff;
                border: 1px solid #d5daea;
                border-radius: 4px;
            }
            QFrame#MetricValueField:enabled:hover {
                background: #efefff;
                border-color: #8d88db;
            }
            QFrame#MetricValueField:disabled {
                background: #f4f7fa;
                border-color: #e1e7ed;
            }
            QFrame#MetricValueField QSpinBox,
            QFrame#MetricValueField QDoubleSpinBox {
                background: transparent;
                border: 0;
                border-radius: 3px;
                min-height: 18px;
                padding: 0 3px;
            }
            QFrame#MetricValueField QSpinBox:focus,
            QFrame#MetricValueField QDoubleSpinBox:focus {
                background: #efefff;
            }
            QToolButton#MetricStepButton {
                background: transparent;
                border: 0;
                border-radius: 0;
                padding: 0;
            }
            QToolButton#MetricStepButton:hover, QToolButton#MetricStepButton:focus {
                background: #e5e7ff;
            }
            QPushButton#OptionToggle {
                min-height: 24px;
                padding: 2px 8px;
                color: #475569;
                background: #eef0f7;
                border: 1px solid transparent;
                border-radius: 4px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#OptionToggle:hover {
                color: #1e3a8a;
                background: #e6edf6;
            }
            QPushButton#OptionToggle:checked {
                color: #4841c0;
                background: #e5e7ff;
                font-weight: 700;
            }
            QPushButton#OptionToggle:focus {
                border-color: #554fd1;
            }
            QWidget#AlignmentControl {
                background: #eef0f7;
                border-radius: 4px;
            }
            QToolButton#AlignmentButton {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
                min-width: 27px;
                min-height: 25px;
                padding: 1px 3px;
            }
            QToolButton#AlignmentButton:hover {
                background: #eff0ff;
                border-color: #a9afff;
            }
            QToolButton#AlignmentButton:checked {
                background: #e5e7ff;
            }
            QToolButton#AlignmentButton:focus {
                border-color: #554fd1;
            }
            QWidget#CanvasPanel {
                background: #1a1d29;
            }
            QSplitter::handle {
                background: #d9deea;
            }
            QSplitter::handle:hover {
                background: #928ff6;
            }
            QWidget#ZoomBar {
                background: #272b40;
                border-bottom: 1px solid #383d55;
            }
            QWidget#ZoomBar QLabel {
                background: transparent;
                color: #e6eef5;
                font-weight: 600;
            }
            QWidget#ZoomBar QPushButton {
                min-height: 20px;
                color: #e4ebf1;
                background: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
                padding: 4px 8px;
            }
            QWidget#ZoomControls QPushButton { padding-left: 5px; padding-right: 5px; }
            QWidget#ZoomBar QPushButton:hover {
                background: #414967;
                border-color: transparent;
            }
            QWidget#ZoomBar QPushButton:checked {
                color: #ffffff;
                background: #474b79;
                border-color: #686ea8;
            }
            QScrollBar#CanvasScrollBar:vertical {
                width: 12px;
                background: #252f3a;
            }
            QScrollBar#CanvasScrollBar:horizontal {
                height: 12px;
                background: #252f3a;
            }
            QScrollBar#CanvasScrollBar::handle:vertical {
                min-height: 36px;
                border-radius: 3px;
                background: #647587;
                margin: 2px 4px;
            }
            QScrollBar#CanvasScrollBar::handle:horizontal {
                min-width: 36px;
                border-radius: 3px;
                background: #647587;
                margin: 4px 2px;
            }
            QScrollBar#CanvasScrollBar::handle:hover,
            QScrollBar#CanvasScrollBar::handle:pressed {
                background: #bfcbc7;
            }
            QWidget#ScrollCorner {
                background: #252d35;
            }
            QScrollArea {
                border: 0;
                background: #f3f5f9;
            }
            QLabel {
                color: #334155;
                font-weight: 500;
            }
            QLabel#SectionTitle,
            QLabel#PanelTitle {
                color: #1c2335;
                font-size: 14px;
                font-weight: 700;
                padding-top: 3px;
                padding-bottom: 6px;
                border-bottom: 1px solid #d9deea;
            }
            QDialog#BulkFormatDialog {
                background: #f3f5f9;
            }
            QDialog#BulkFormatDialog QLabel#BulkFormatHint {
                color: #475569;
                padding-bottom: 4px;
            }
            QDialog#BulkFormatDialog QLabel#BulkFormatSummary {
                color: #1e3a8a;
                background: #eef6ff;
                border: 1px solid #bfdbfe;
                border-radius: 6px;
                padding: 8px 10px;
            }
            QTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background: #ffffff;
                color: #1c2335;
                border: 1px solid #cbd2df;
                border-radius: 6px;
                min-height: 20px;
                padding: 6px 8px;
                selection-background-color: #bfdbfe;
            }
            QTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border: 1px solid #554fd1;
            }
            QPushButton {
                background: #ffffff;
                color: #1c2335;
                border: 1px solid #cbd2df;
                border-radius: 6px;
                min-height: 20px;
                padding: 7px 10px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #eff0ff;
                border-color: #928ff6;
            }
            QPushButton:pressed {
                background: #e5e7ff;
            }
            QPushButton:focus {
                border: 1px solid #554fd1;
            }
            QPushButton:disabled {
                background: #edf1f6;
                border-color: #d9deea;
                color: #94a3b8;
            }
            QWidget#AiSfxActions QPushButton {
                min-height: 0;
                padding: 0 4px;
                background: #343951;
                border: 1px solid #4b526f;
                font-weight: 500;
            }
            QWidget#AiSfxActions QPushButton:hover {
                background: #414967;
                border-color: #686ea8;
            }
            QWidget#AiSfxActions QPushButton:pressed { background: #474b79; }
            QWidget#AiSfxActions QPushButton:disabled {
                background: #2a3043;
                border-color: #4b526f;
                color: #9aabbb;
            }
            QWidget#AiSfxActions QPushButton:focus { border-color: #babdff; }
            QDialog#BulkFormatDialog QPushButton[dialogRole="primary"] {
                color: #ffffff;
                background: #554fd1;
                border-color: #554fd1;
            }
            QDialog#BulkFormatDialog QPushButton[dialogRole="primary"]:hover {
                background: #4841c0;
                border-color: #928ff6;
            }
            QWidget#InpaintPromptPresets {
                background: #edf1f6;
                border: 1px solid #cbd2df;
                border-radius: 7px;
            }
            QWidget#InpaintPromptPresets QPushButton#InpaintPromptPreset {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 5px;
                min-height: 24px;
                padding: 5px 9px;
                color: #475569;
            }
            QWidget#InpaintPromptPresets QPushButton#InpaintPromptPreset:hover {
                background: #eff0ff;
                border-color: #a9afff;
                color: #1e3a8a;
            }
            QWidget#InpaintPromptPresets QPushButton#InpaintPromptPreset:checked {
                background: #e5e7ff;
                border-color: #928ff6;
                color: #4841c0;
                font-weight: 700;
            }
            QTabWidget::pane {
                border: 1px solid #d9deea;
                border-radius: 8px;
                background: #ffffff;
                margin-top: -1px;
                padding: 2px;
            }
            QTabBar::tab {
                background: transparent;
                color: #64748b;
                border: 1px solid transparent;
                border-bottom: 2px solid transparent;
                padding: 7px 9px;
                margin-right: 1px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
            }
            QTabBar::tab:hover {
                color: #4841c0;
                background: #eff0ff;
            }
            QTabBar::tab:selected {
                background: transparent;
                color: #4841c0;
                border-color: transparent;
                border-bottom-color: #554fd1;
                font-weight: 700;
            }
            QCheckBox {
                spacing: 8px;
                color: #1f2937;
                min-height: 22px;
            }
            QSlider::groove:horizontal {
                height: 6px;
                background: #cbd5e1;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                width: 16px;
                margin: -5px 0;
                border-radius: 8px;
                background: #554fd1;
            }
            QLabel#StatusLabel {
                font-weight: 500;
                color: #44566b;
                background: #eff1f8;
                border: 0;
                border-top: 1px solid #dce4ed;
                border-radius: 0;
                margin: 0;
                padding: 7px 13px;
            }
            QFrame#InpaintProgressPanel {
                background: #f8fafc;
                border: 1px solid #d9deea;
                border-radius: 7px;
            }
            QFrame#InpaintProgressPanel QLabel {
                background: transparent;
                border: 0;
            }
            QLabel#InpaintProgressState {
                color: #4841c0;
                font-size: 12px;
                font-weight: 700;
            }
            QLabel#InpaintProgressDetail {
                color: #64748b;
                font-size: 12px;
                font-weight: 400;
            }
            QProgressBar#InpaintProgressBar {
                background: #e2e8f0;
                border: 0;
                border-radius: 3px;
                min-height: 6px;
                max-height: 6px;
            }
            QProgressBar#InpaintProgressBar::chunk {
                background: #554fd1;
                border-radius: 3px;
            }
            QLabel#HelpLabel {
                background: transparent;
                color: #59647a;
                border: 0;
                padding: 2px 0 5px;
                font-size: 13px;
                font-weight: 500;
            }
            QPushButton#RunInpaint:enabled {
                background: #554fd1;
                color: #ffffff;
                border-color: #4841c0;
            }
            QPushButton#RunInpaint:enabled:hover { background: #4541b9; }
            QPushButton#RunInpaint:enabled:pressed { background: #373299; }
            QPushButton#RunInpaint:focus { border-color: #171440; }
            QPushButton#ResetInpaint:enabled { color: #994545; }
            QWidget#SessionPanel {
                background: #f9faff;
                border-left: 1px solid #d9deea;
            }
            QLabel#SessionSelectionLabel {
                color: #475569;
                font-size: 12px;
                font-weight: 500;
            }
            QWidget#SessionPanel QPushButton {
                min-height: 18px;
                padding: 4px 2px;
                font-size: 12px;
                color: #324860;
                background: transparent;
                border: 1px solid transparent;
                border-radius: 4px;
            }
            QListWidget {
                background: #ffffff;
                color: #334155;
                border: 1px solid #d9deea;
                border-radius: 7px;
                outline: 0;
                padding: 4px;
            }
            QListWidget::item {
                min-height: 26px;
                padding: 6px 8px;
                border-radius: 5px;
            }
            QListWidget::item:hover {
                background: #eff0ff;
            }
            QListWidget::item:selected {
                background: #e5e7ff;
                color: #4841c0;
                font-weight: 700;
            }
            QListWidget::item:selected:active,
            QListWidget::item:selected:!active {
                background: #e5e7ff;
                color: #4841c0;
            }
            QMenu {
                background: #ffffff;
                color: #1c2335;
                border: 1px solid #cbd2df;
                padding: 5px;
            }
            QMenu::item {
                padding: 7px 24px 7px 10px;
                border-radius: 5px;
            }
            QMenu::item:selected {
                background: #eff0ff;
                color: #4841c0;
            }
            QToolTip {
                background: #1c2335;
                color: #ffffff;
                border: 1px solid #464c65;
                padding: 6px 8px;
            }
            QFrame#SaveToast {
                background: #1c2335;
                border: 1px solid #464c65;
                border-radius: 8px;
            }
            QFrame#SaveToast QLabel {
                background: transparent;
                border: 0;
            }
            QLabel#SaveToastText {
                color: #ffffff;
                font-size: 13px;
                font-weight: 600;
            }
            QProgressDialog#ExportProgressDialog {
                background: #f8fafc;
                color: #1c2335;
                border: 1px solid #cbd2df;
            }
            QProgressDialog#ExportProgressDialog QLabel {
                color: #334155;
                font-size: 13px;
                font-weight: 600;
                padding: 4px 2px;
            }
            QProgressBar#ExportProgressBar {
                background: #e2e8f0;
                border: 0;
                border-radius: 4px;
                min-height: 8px;
                max-height: 8px;
                color: transparent;
            }
            QProgressBar#ExportProgressBar::chunk {
                background: #554fd1;
                border-radius: 4px;
            }
            QScrollBar:vertical {
                width: 10px;
                background: transparent;
            }
            QScrollBar:horizontal {
                height: 10px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                min-height: 32px;
                background: #a0a9bf;
                margin: 2px;
                border-radius: 3px;
            }
            QScrollBar::handle:horizontal {
                min-width: 32px;
                background: #a0a9bf;
                margin: 2px;
                border-radius: 3px;
            }
            QScrollBar::handle:hover, QScrollBar::handle:pressed {
                background: #68748d;
            }
            QScrollBar::add-line, QScrollBar::sub-line {
                height: 0;
                width: 0;
                border: 0;
            }
            QScrollBar::add-page, QScrollBar::sub-page {
                background: transparent;
            }
            QToolBar#ToolRail QToolButton:focus {
                border-color: #babdff;
            }
            QWidget#ZoomBar QPushButton:focus {
                border-color: #babdff;
            }
            QWidget#InspectorShell, QScrollArea#InspectorScroll, QWidget#InspectorPanel {
                background: #f4f7fa;
            }
            QWidget#SessionPanel QLabel#PanelTitle {
                color: #24364a;
                border: 0;
                padding-bottom: 2px;
            }
            QWidget#SessionPanel QLabel#SessionSelectionLabel {
                color: #526379;
            }
            QWidget#SessionPanel QPushButton:hover {
                background: #edeefd;
                border-color: transparent;
            }
            QWidget#SessionPanel QPushButton:focus {
                border-color: #655ed8;
            }
            QWidget#SessionPanel QPushButton#RefreshPages, QToolButton#PageListMode {
                padding: 0;
                background: #fbfdff;
                border: 1px solid #d7e0e9;
                border-radius: 4px;
            }
            QWidget#SessionPanel QPushButton#RefreshPages:hover, QToolButton#PageListMode:hover {
                background: #edf3f9;
            }
            QToolButton#PageListMode:checked {
                background: #e5e7ff;
                border-color: #9c98e2;
            }
            QWidget#SessionPanel QPushButton#RefreshPages:focus, QToolButton#PageListMode:focus {
                border-color: #655ed8;
            }
            QWidget#SessionPanel QListWidget {
                background: transparent;
                border: 0;
                border-top: 1px solid #d9deea;
                border-radius: 0;
                padding: 3px 0;
            }
            """
        )
        self.setStyleSheet(
            self.styleSheet()
            + """
            QComboBox QAbstractItemView {
                background: #ffffff;
                color: #1c2335;
                border: 1px solid #a3ada9;
                border-radius: 6px;
                outline: 0;
                padding: 4px;
                selection-background-color: #e5e7ff;
                selection-color: #4841c0;
            }
            """
        )

    def _help_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("HelpLabel")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.help_widgets.append(label)
        return label

    def _position_save_toast(self) -> None:
        if not hasattr(self, "save_toast"):
            return
        margin = 18
        self.save_toast.move(
            max(margin, self.width() - self.save_toast.width() - margin),
            max(margin, self.height() - self.save_toast.height() - margin),
        )

    def _show_save_toast(self, text: str) -> None:
        if not hasattr(self, "save_toast"):
            self.save_toast = QFrame(self)
            self.save_toast.setObjectName("SaveToast")
            toast_layout = QHBoxLayout(self.save_toast)
            toast_layout.setContentsMargins(12, 9, 14, 9)
            toast_layout.setSpacing(8)
            icon_label = QLabel(self.save_toast)
            icon_label.setPixmap(_editor_icon("save", "#ffffff").pixmap(18, 18))
            toast_layout.addWidget(icon_label)
            self.save_toast_text = QLabel(self.save_toast)
            self.save_toast_text.setObjectName("SaveToastText")
            toast_layout.addWidget(self.save_toast_text)
        self.save_toast_text.setText(text)
        self.save_toast.adjustSize()
        self._position_save_toast()
        self.save_toast.raise_()
        self.save_toast.show()
        self._save_toast_timer.start()

    def _hide_save_toast(self) -> None:
        if hasattr(self, "save_toast"):
            self.save_toast.hide()

    @staticmethod
    def _button_icon_name(text: str) -> str:
        label = str(text or "").strip()
        rules = (
            (("전체 선택",), "check"),
            (("선택 해제",), "clear"),
            (("편집 정보 제거", "내보내기"), "export"),
            (("새로고침",), "refresh"),
            (("초기화", "되돌리기"), "reset"),
            (("지우개",), "eraser"),
            (("삭제", "지우기", "비우기"), "trash"),
            (("추가", "+"), "add"),
            (("찾기", "폴더", "경로"), "folder"),
            (("저장",), "save"),
            (("OCR", "번역", "검출", "실행", "적용"), "play"),
            (("색",), "palette"),
            (("굵",), "bold"),
            (("기울",), "italic"),
            (("화면 이동",), "hand"),
            (("맞춤", "100%"), "fit"),
            (("-",), "minus"),
        )
        for keywords, icon_name in rules:
            if any(keyword == label or keyword in label for keyword in keywords):
                return icon_name
        return "action"

    def _apply_button_icons(self, root: QWidget) -> None:
        for button in root.findChildren(QPushButton):
            if button.property("preserveIcon"):
                continue
            if button.property("noAutoIcon"):
                button.setIcon(QIcon())
                continue
            color = (
                "#f8fafc"
                if button.parentWidget()
                and button.parentWidget().objectName() == "ZoomControls"
                else "#172033"
            )
            button.setIcon(_editor_icon(self._button_icon_name(button.text()), color))
            button.setIconSize(QSize(17, 17))

    @staticmethod
    def _set_color_button(button: QPushButton, value: str) -> None:
        color = QColor(value)
        foreground = "#ffffff" if color.lightness() < 140 else "#172033"
        label = str(button.property("colorLabel") or button.text())
        compact = bool(button.property("noAutoIcon"))
        gap = " " if compact else "  "
        button.setText(f"{label}{gap}{color.name().upper()}")
        button.setAccessibleName(f"{label}, 현재 색상 {color.name().upper()}")
        if compact:
            swatch = QPixmap(14, 14)
            swatch.fill(Qt.GlobalColor.transparent)
            painter = QPainter(swatch)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(color)
            painter.setPen(QColor("#a7b1bf"))
            painter.drawRoundedRect(QRectF(1.5, 1.5, 11, 11), 2, 2)
            painter.end()
            button.setIcon(QIcon(swatch))
            button.setIconSize(QSize(14, 14))
            return
        button.setStyleSheet(
            f"background: {color.name()}; color: {foreground}; "
            f"border-color: {foreground};"
        )
        button.setIcon(_editor_icon("palette", foreground))

    def _apply_help_visibility(self) -> None:
        visible = bool(
            not hasattr(self, "show_help_checkbox")
            or self.show_help_checkbox.isChecked()
        )
        for widget in self.help_widgets:
            widget.setVisible(visible)
        if hasattr(self, "inpaint_method_combo"):
            self._update_inpaint_option_visibility()

    def _on_show_help_changed(self, *_args) -> None:
        self._apply_help_visibility()
        if self._syncing:
            return
        self.editor_settings["show_help"] = self.show_help_checkbox.isChecked()
        _save_editor_settings(self.editor_settings)
        self._store_editor_controls()

    def _saved_section(self, name: str) -> dict[str, Any]:
        value = self.editor_settings.get(name, {})
        return dict(value) if isinstance(value, dict) else {}

    def _remember_settings(self, name: str, values: dict[str, Any]) -> None:
        stored = dict(values)
        stored.pop("huggingface_token", None)
        stored.pop("api_key_override", None)
        self.editor_settings[name] = stored
        _save_editor_settings(self.editor_settings)

    def _editor_setting_value(self, key: str, default: Any) -> Any:
        editor = self._saved_section("editor")
        if key in editor:
            return editor[key]
        if key == "show_help":
            return self.editor_settings.get("show_help", default)
        return default

    def _editor_ui_settings(self) -> dict[str, Any]:
        return {
            "show_help": bool(
                self.show_help_checkbox.isChecked()
                if hasattr(self, "show_help_checkbox")
                else self._editor_setting_value("show_help", True)
            ),
            "show_inpaint_mask": bool(
                self.show_inpaint_mask_checkbox.isChecked()
                if hasattr(self, "show_inpaint_mask_checkbox")
                else self._editor_setting_value("show_inpaint_mask", True)
            ),
            "show_restore_mask": bool(
                self.show_restore_mask_checkbox.isChecked()
                if hasattr(self, "show_restore_mask_checkbox")
                else self._editor_setting_value("show_restore_mask", True)
            ),
        }

    def _saved_output_settings(self) -> dict[str, Any]:
        output = self.editor_settings.get("output", {})
        return dict(output) if isinstance(output, dict) else {}

    def _initial_custom_output_path(self) -> str:
        saved = self._saved_output_settings()
        if "custom_output_path" in saved:
            return str(saved.get("custom_output_path") or "").strip()
        return str(self.session.get("custom_output_path") or "").strip()

    def _initial_overwrite_source_on_save(self) -> bool:
        saved = self._saved_output_settings()
        if "overwrite_source_on_save" in saved:
            return bool(saved.get("overwrite_source_on_save"))
        return bool(self.session.get("overwrite_source_on_save", False))

    def _restore_output_widgets_from_saved_settings(self) -> None:
        if hasattr(self, "output_path_edit"):
            self.output_path_edit.setText(self._initial_custom_output_path())
        if hasattr(self, "overwrite_source_checkbox"):
            self.overwrite_source_checkbox.setChecked(
                self._initial_overwrite_source_on_save()
            )

    def _store_editor_controls(self, *_args) -> None:
        if self._syncing:
            return
        settings = self._editor_ui_settings()
        self.editor_settings["editor"] = settings
        self.editor_settings["show_help"] = settings["show_help"]
        _save_editor_settings(self.editor_settings)
        if hasattr(self, "canvas"):
            self.canvas.update()

    def _mark_region_dirty(self, region: Optional[dict[str, Any]] = None) -> None:
        target = region or self.selected_region()
        if target is None:
            return
        region_id = str(target.get("id") or "")
        if not region_id:
            return
        self._dirty_region_ids.add(region_id)
        self.session["editor_dirty_region_ids"] = sorted(self._dirty_region_ids)

    def _session_display_name(
        self, path: Path, collection_root: Optional[Path] = None
    ) -> str:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            display_path = str(data.get("source_display_path") or "").strip()
            if display_path:
                return display_path
            for key in ("translated_image_path", "source_image_path"):
                value = data.get(key)
                if value:
                    image_path = Path(str(value))
                    if collection_root is not None:
                        try:
                            return str(
                                image_path.resolve().relative_to(collection_root)
                            )
                        except Exception:
                            pass
                    return image_path.name
        except Exception:
            pass
        name = path.stem
        return name[: -len("_edit_session")] if name.endswith("_edit_session") else name

    def _build_session_panel(self) -> QWidget:
        panel = QWidget(self)
        panel.setObjectName("SessionPanel")
        panel.setMinimumWidth(190)
        panel.setMaximumWidth(280)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = QLabel("이미지 목록")
        title.setObjectName("PanelTitle")
        title_row.addWidget(title, 1)
        self.session_refresh_button = QPushButton()
        self.session_refresh_button.setObjectName("RefreshPages")
        self.session_refresh_button.setAccessibleName("이미지 목록 새로고침")
        self.session_refresh_button.setIcon(_editor_icon("refresh", "#405871"))
        self.session_refresh_button.setIconSize(QSize(16, 16))
        self.session_refresh_button.setProperty("preserveIcon", True)
        self.session_refresh_button.setFixedSize(28, 28)
        self.session_refresh_button.setToolTip("새로고침 · 편집 중인 페이지를 유지하고 완료된 이미지를 추가합니다.")
        self.session_refresh_button.clicked.connect(self._refresh_batch_pages)
        title_row.addWidget(self.session_refresh_button)
        view_button = QToolButton(panel)
        view_button.setObjectName("PageListMode")
        view_button.setIcon(_editor_icon("images", "#405871"))
        view_button.setIconSize(QSize(15, 15))
        view_button.setFixedSize(28, 28)
        view_button.setCheckable(True)
        view_button.setAccessibleName("썸네일 보기")
        view_button.setToolTip("썸네일 보기")
        title_row.addWidget(view_button)
        layout.addLayout(title_row)

        self.session_selection_label = QLabel("")
        self.session_selection_label.setObjectName("SessionSelectionLabel")
        layout.addWidget(self.session_selection_label)

        selection_actions = QHBoxLayout()
        selection_actions.setSpacing(6)
        select_all_button = QPushButton("전체 선택")
        select_all_button.clicked.connect(self.session_list_select_all)
        clear_selection_button = QPushButton("선택 해제")
        clear_selection_button.clicked.connect(self.session_list_clear_selection)
        selection_actions.addWidget(select_all_button)
        selection_actions.addWidget(clear_selection_button)
        layout.addLayout(selection_actions)

        self.session_list = EditorPageList(_editor_icon("check", "#315f93"))
        self.session_list.setAccessibleName("페이지 이미지 목록")
        view_button.toggled.connect(self.session_list.set_thumbnails)
        view_button.toggled.connect(
            lambda checked: view_button.setToolTip("번호 목록 보기" if checked else "썸네일 보기")
        )
        self.session_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.session_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.session_list.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.session_list.currentRowChanged.connect(self._on_session_list_changed)
        self.session_list.itemSelectionChanged.connect(
            self._update_session_selection_summary
        )
        layout.addWidget(self.session_list, 1)
        self._populate_session_list()
        panel.setVisible(bool(self.editor_batch) or len(self.related_session_paths) > 1)
        return panel

    def _refresh_batch_pages(self) -> None:
        batch = editor_batch_for_session(self.session_path.resolve())
        if batch is None:
            return
        self.editor_batch = batch
        if batch["paths"] != self.related_session_paths:
            self.related_session_paths = batch["paths"]
            self._populate_session_list(preserve_selection=True)
        else:
            self._update_session_selection_summary()

    def _populate_session_list(self, *, preserve_selection: bool = False) -> None:
        selected = {
            item.data(Qt.ItemDataRole.UserRole) for item in self.session_list.selectedItems()
        } if preserve_selection else set()
        try:
            collection_root = Path(
                os.path.commonpath(
                    [str(path.parent.resolve()) for path in self.related_session_paths]
                )
            )
        except Exception:
            collection_root = None
        self.session_list.blockSignals(True)
        try:
            self.session_list.clear()
            for index, path in enumerate(self.related_session_paths, start=1):
                display_path = self._session_display_name(path, collection_root)
                file_name = Path(display_path.replace("\\", "/")).name
                item = QListWidgetItem(file_name or f"{index}페이지")
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                item.setToolTip(item.text())
                self.session_list.addItem(item)
        finally:
            self.session_list.blockSignals(False)
        self._set_session_list_current(self.session_path)
        if selected:
            self.session_list.blockSignals(True)
            try:
                for row in range(self.session_list.count()):
                    item = self.session_list.item(row)
                    item.setSelected(item.data(Qt.ItemDataRole.UserRole) in selected)
            finally:
                self.session_list.blockSignals(False)
        count = len(self.related_session_paths)
        show_list = bool(self.editor_batch) or count > 1
        self.session_panel_action.setText(f"이미지 목록 {count}")
        self.session_panel_action.setVisible(show_list)
        self.session_refresh_button.setVisible(bool(self.editor_batch))
        self._set_session_panel_visible(show_list and self.session_panel_action.isChecked())
        self._update_session_selection_summary()

    def _set_session_panel_visible(self, visible: bool) -> None:
        if hasattr(self, "session_panel"):
            self.session_panel.setVisible(visible)

    def session_list_select_all(self) -> None:
        if hasattr(self, "session_list"):
            self.session_list.selectAll()

    def session_list_clear_selection(self) -> None:
        if not hasattr(self, "session_list"):
            return
        current = self.session_list.currentItem()
        self.session_list.clearSelection()
        if current is not None:
            current.setSelected(True)

    def _update_session_selection_summary(self) -> None:
        if not hasattr(self, "session_selection_label"):
            return
        current_row = self.session_list.currentRow()
        current_text = str(current_row + 1) if current_row >= 0 else "-"
        selected_count = len(self.session_list.selectedItems())
        summary = f"현재 {current_text} / {self.session_list.count()} · 선택 {selected_count}장"
        if self.editor_batch and self.editor_batch["active"]:
            summary = f"번역 중 · 편집 가능 {self.session_list.count()} / {len(self.editor_batch['expected'])}장\n{summary}"
        context = editor_session_context_label(self.session)
        self.session_selection_label.setText(
            f"{summary}\n{context}" if context else summary
        )

    def _set_session_list_current(
        self, path: Path, *, preserve_selection: bool = False
    ) -> None:
        if not hasattr(self, "session_list"):
            return
        selected = {
            str(item.data(Qt.ItemDataRole.UserRole) or "")
            for item in self.session_list.selectedItems()
        }
        target = str(path.resolve()).casefold()
        self.session_list.blockSignals(True)
        try:
            for row in range(self.session_list.count()):
                item = self.session_list.item(row)
                value = str(item.data(Qt.ItemDataRole.UserRole) or "")
                if str(Path(value).resolve()).casefold() == target:
                    self.session_list.setCurrentRow(row)
                    break
            if preserve_selection:
                for row in range(self.session_list.count()):
                    item = self.session_list.item(row)
                    if str(item.data(Qt.ItemDataRole.UserRole) or "") in selected:
                        item.setSelected(True)
        finally:
            self.session_list.blockSignals(False)

    def _on_session_list_changed(self, row: int) -> None:
        if self._switching_session or row < 0:
            return
        item = self.session_list.item(row)
        if item is None:
            return
        target = Path(str(item.data(Qt.ItemDataRole.UserRole) or "")).resolve()
        if target == self.session_path.resolve():
            return
        if self._background_job_count > 0 or self._inpainting_running:
            self._set_session_list_current(self.session_path, preserve_selection=True)
            QMessageBox.information(
                self,
                "작업 진행 중",
                "OCR, 번역 또는 인페인팅 작업이 끝난 뒤 다른 이미지를 선택해 주세요.",
            )
            return
        self._switch_editor_session(target)

    def _open_editor_job(self) -> None:
        if self._background_job_count or self._inpainting_running or self._export_running:
            QMessageBox.information(self, "작업 진행 중", "현재 작업이 끝난 뒤 다른 편집 작업을 열어 주세요.")
            return
        dialog = OpenEditorJobDialog(self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            target = dialog.session_path.resolve()
            if target != self.session_path.resolve():
                loading = EditorLoadingDialog(parent=self)
                loading.set_message("편집 작업을 여는 중…", "페이지와 미리보기 준비 중")
                find_related = target not in self.related_session_paths
                loading.show()
                try:
                    prepared = run_loading_task(
                        lambda: _prepare_editor_page(target, find_related=find_related)
                    )
                except Exception as exc:
                    loading.hide()
                    QMessageBox.critical(self, "이미지 전환 실패", str(exc))
                    return
                else:
                    self._switch_editor_session(target, prepared=prepared)
                finally:
                    loading.hide()
                    loading.deleteLater()
            if getattr(dialog, "draft", None) and self.session_path.resolve() == target:
                self._preview_history_draft(dialog.draft)
        finally:
            dialog.deleteLater()

    def _switch_editor_session(
        self, target: Path, *, prepared: Optional[_PreparedEditorPage] = None
    ) -> None:
        previous = self.session_path
        previous_group = self.related_session_paths
        switching_group = target not in previous_group
        previous_batch = self.editor_batch if switching_group else None
        self._switching_session = True
        try:
            self.commit_region_form(mark_dirty=False)
            self._persist_editor_control_settings()
            self._persist_output_settings()
            save_session(self.session_path, self.session)

            self._preview_timer.stop()
            self._preview_request_serial += 1
            self.session_path = target
            self.session = prepared.session if prepared else load_session(target)
            if switching_group:
                if prepared:
                    self.editor_batch = prepared.batch
                    self.related_session_paths = prepared.related_paths
                else:
                    self.editor_batch = editor_batch_for_session(target)
                    self.related_session_paths = (
                        self.editor_batch["paths"] if self.editor_batch else
                        related_edit_session_paths(target, self.session, include_batch=False)
                    )
            self._dirty_region_ids = {
                str(region_id)
                for region_id in self.session.get("editor_dirty_region_ids", []) or []
                if str(region_id)
            }
            self.session["editor_dirty_region_ids"] = sorted(self._dirty_region_ids)
            self.startup_warnings = prepared.warnings if prepared else []
            self.base_image = prepared.base if prepared else self._load_base_image()
            self.display_image = self.base_image.copy()
            self.display_qimage = _pil_to_qimage(self.display_image)
            self.image_size = self.base_image.size
            self.displaying_rendered_result = False
            self.selected_index = 0 if self.session.get("regions") else None
            self.zoom_factor = 1.0
            self.canvas.pan_offset = QPointF(0.0, 0.0)
            self.history.clear()
            self.redo_stack.clear()

            self._restore_output_widgets_from_saved_settings()
            self.refresh_region_list()
            self.load_selected_region_to_form()
            if switching_group:
                self._populate_session_list()
                _write_lifecycle_log(f"launch started session={target}")
            elif hasattr(self, "session_selection_label"):
                self._set_session_list_current(target, preserve_selection=True)
                self._update_session_selection_summary()
            self._refresh_history_menu()
            self.setWindowTitle(
                f"MangaTranslator 고급 편집기 - {self.session_path.name}"
            )
            if prepared and prepared.layered_preview is not None:
                self._show_layered_page_preview(*prepared.layered_preview)
            else:
                self.reload_page_preview()
            self.status_label.setText(
                f"편집 이미지를 전환했습니다: {self._session_display_name(target)}"
            )
            self.canvas.setFocus()
        except Exception as exc:
            try:
                self.session_path = previous
                self.related_session_paths = previous_group
                if switching_group:
                    self.editor_batch = previous_batch
                self.session = load_session(previous)
                self._dirty_region_ids = {
                    str(region_id)
                    for region_id in self.session.get("editor_dirty_region_ids", [])
                    or []
                    if str(region_id)
                }
                self.startup_warnings = []
                self.base_image = self._load_base_image()
                self.display_image = self.base_image.copy()
                self.display_qimage = _pil_to_qimage(self.display_image)
                self.image_size = self.base_image.size
                self.selected_index = 0 if self.session.get("regions") else None
                self.reload_display_image()
                self.refresh_region_list()
                self.load_selected_region_to_form()
                self._restore_output_widgets_from_saved_settings()
            except Exception:
                pass
            finally:
                if switching_group:
                    self._populate_session_list()
                else:
                    self._set_session_list_current(previous)
            QMessageBox.critical(self, "이미지 전환 실패", str(exc))
        finally:
            self._switching_session = False

    def _build_side_panel(self) -> QWidget:
        panel = QWidget(self)
        panel.setObjectName("InspectorPanel")
        self.inspector_panel = panel
        panel.setMinimumWidth(340)
        panel.setMaximumWidth(450)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)

        self.inspector_sections = QTabWidget(panel)
        self.inspector_sections.setObjectName("InspectorSections")

        region_page = QWidget()
        region_page.setObjectName("TextLayoutPage")
        region_layout = QVBoxLayout(region_page)
        region_layout.setContentsMargins(9, 7, 9, 5)
        region_layout.setSpacing(4)
        region_layout.addWidget(QLabel("텍스트 영역"))
        region_selector_row = QHBoxLayout()
        region_selector_row.setSpacing(6)
        self.region_combo = ModernComboBox()
        self.region_combo.setProperty("inspectorField", True)
        self.region_combo.currentIndexChanged.connect(self._on_region_combo_changed)
        self.region_combo.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        self.speaker_action = QAction("화자 지정", self.region_combo)
        self.speaker_action.setCheckable(True)
        self.speaker_action.setVisible(False)
        self.speaker_action.triggered.connect(self._set_work_speaker)
        self.region_combo.addAction(self.speaker_action)
        region_selector_row.addWidget(self.region_combo, 1)
        add_button = QPushButton("추가")
        add_button.clicked.connect(self.add_text_region)
        delete_button = QPushButton("삭제")
        delete_button.setObjectName("DeleteRegionButton")
        delete_button.setProperty("preserveIcon", True)
        delete_button.setIcon(_editor_icon("trash", "#88464e"))
        delete_button.setIconSize(QSize(17, 17))
        delete_button.clicked.connect(self.delete_selected_region)
        for button in (add_button, delete_button):
            button.setProperty("regionAction", True)
        add_button.setFixedWidth(76)
        delete_button.setFixedWidth(76)
        region_selector_row.addWidget(add_button)
        region_selector_row.addWidget(delete_button)
        region_layout.addLayout(region_selector_row)

        self.source_edit = ResizableTextEdit(52)
        self.source_edit.setObjectName("InspectorSourceText")
        self.source_edit.setReadOnly(True)
        region_layout.addWidget(QLabel("원문"))
        region_layout.addWidget(self.source_edit)

        self.translation_label = QLabel("편집할 텍스트")
        region_layout.addWidget(self.translation_label)
        self.translation_edit = ResizableTextEdit(54)
        self.translation_edit.textChanged.connect(self._on_translation_text_changed)
        for editor in (self.source_edit, self.translation_edit):
            editor.heightChanged.connect(
                lambda _height: self._sync_inspector_page_size(
                    self.inspector_sections.currentIndex()
                )
            )
        region_layout.addWidget(self.translation_edit)

        style_control = QWidget(region_page)
        style_control.setObjectName("TextStyleControl")
        style_row = QHBoxLayout(style_control)
        style_row.setContentsMargins(2, 1, 2, 1)
        style_row.setSpacing(2)
        self.text_style_buttons: dict[str, QPushButton] = {}
        for marker, label, tooltip, icon_name in (
            ("**", "굵게", "선택한 텍스트를 굵게 표시합니다.", "bold"),
            ("*", "기울임", "선택한 텍스트를 기울임으로 표시합니다.", "italic"),
            (
                "***",
                "굵게+기울임",
                "선택한 텍스트를 굵게+기울임으로 표시합니다.",
                "bold_italic",
            ),
        ):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setProperty("formatRole", "toggle")
            button.setProperty("preserveIcon", True)
            button.setIcon(_editor_icon(icon_name, "#334155"))
            button.setIconSize(QSize(16, 16))
            button.setToolTip(tooltip)
            button.clicked.connect(
                lambda checked=False, value=marker: self.wrap_translation_selection(
                    value
                )
            )
            self.text_style_buttons[marker] = button
            style_row.addWidget(button)
        region_layout.addWidget(style_control)
        self.translation_edit.textChanged.connect(self._sync_text_style_buttons)
        self.translation_edit.selectionChanged.connect(self._sync_text_style_buttons)

        options_row = QHBoxLayout()
        self.region_options_row = options_row
        options_row.setSpacing(5)
        options_row.addWidget(QLabel("정렬"))
        self.alignment_control = QWidget(region_page)
        self.alignment_control.setObjectName("AlignmentControl")
        alignment_layout = QHBoxLayout(self.alignment_control)
        alignment_layout.setContentsMargins(2, 2, 2, 2)
        alignment_layout.setSpacing(1)
        self.alignment_group = QButtonGroup(self)
        self.alignment_group.setExclusive(True)
        self.alignment_buttons: dict[str, QToolButton] = {}
        for key, label, icon_name in (
            ("left", "왼쪽 정렬", "align_left"),
            ("center", "가운데 정렬", "align_center"),
            ("right", "오른쪽 정렬", "align_right"),
        ):
            button = QToolButton(self.alignment_control)
            button.setObjectName("AlignmentButton")
            button.setCheckable(True)
            button.setIcon(_editor_icon(icon_name, "#334155"))
            button.setIconSize(QSize(18, 18))
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.clicked.connect(self.commit_region_form)
            self.alignment_group.addButton(button)
            self.alignment_buttons[key] = button
            alignment_layout.addWidget(button)
        self.alignment_buttons["center"].setChecked(True)
        options_row.addWidget(self.alignment_control)

        self.enabled_checkbox = QPushButton(
            _editor_icon("render_region", "#475569"), "영역 렌더링"
        )
        self.vertical_checkbox = QPushButton(
            _editor_icon("vertical_text", "#475569"), "세로쓰기"
        )
        for button in (self.enabled_checkbox, self.vertical_checkbox):
            button.setObjectName("OptionToggle")
            button.setCheckable(True)
            button.setProperty("preserveIcon", True)
            button.setIconSize(QSize(15, 15))
        option_width = max(
            self.enabled_checkbox.sizeHint().width(),
            self.vertical_checkbox.sizeHint().width(),
        )
        self.enabled_checkbox.setFixedWidth(option_width)
        self.vertical_checkbox.setFixedWidth(option_width)
        self.enabled_checkbox.setToolTip(
            "선택한 텍스트 영역을 결과 이미지에 렌더링합니다."
        )
        self.vertical_checkbox.setToolTip("선택한 영역의 글자를 세로로 배치합니다.")
        self.enabled_checkbox.toggled.connect(self.commit_region_form)
        self.vertical_checkbox.toggled.connect(self.commit_region_form)
        options_row.addWidget(self.enabled_checkbox, 1)
        options_row.addWidget(self.vertical_checkbox, 1)
        region_layout.addLayout(options_row)

        font_label = QLabel("글꼴")
        font_label.setObjectName("CompactSectionLabel")
        region_layout.addWidget(font_label)
        metrics_layout = QVBoxLayout()
        metrics_layout.setSpacing(4)
        self.x_spin = self._spin(0, 99999)
        self.y_spin = self._spin(0, 99999)
        self.w_spin = self._spin(1, 99999)
        self.h_spin = self._spin(1, 99999)
        self.font_size_spin = self._spin(1, 999)
        self.font_size_spin.setToolTip(
            "번역 결과에 실제 사용된 글자 크기를 유지합니다. "
            "값을 변경하면 자동 맞춤 없이 지정한 크기로 렌더링하며, "
            "박스에 들어가지 않는 큰 글자는 박스 바깥까지 표시합니다."
        )
        self.rotation_spin = self._double_spin(-180.0, 180.0)
        self.transform_scale_x_spin = self._double_spin(10.0, 400.0)
        self.transform_scale_y_spin = self._double_spin(10.0, 400.0)
        self.transform_skew_spin = self._double_spin(-60.0, 60.0)
        self.transform_perspective_spin = self._double_spin(-80.0, 80.0)
        self.line_spacing_spin = self._double_spin(0.2, 4.0)
        self.padding_spin = self._double_spin(0.0, 80.0)
        self.stroke_width_spin = self._double_spin(0.0, 20.0)
        for spin in (
            self.x_spin,
            self.y_spin,
            self.w_spin,
            self.h_spin,
            self.font_size_spin,
            self.rotation_spin,
            self.transform_scale_x_spin,
            self.transform_scale_y_spin,
            self.transform_skew_spin,
            self.transform_perspective_spin,
            self.line_spacing_spin,
            self.padding_spin,
            self.stroke_width_spin,
        ):
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignRight)
            spin.setKeyboardTracking(False)
            spin.setMinimumWidth(0)
            spin.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.rotation_spin.setSuffix("°")
        self.rotation_spin.setSingleStep(1.0)
        self.rotation_spin.setMinimumWidth(49)
        for spin in (self.transform_scale_x_spin, self.transform_scale_y_spin):
            spin.setSuffix(" %")
            spin.setSingleStep(5.0)
        self.transform_skew_spin.setSuffix("°")
        self.transform_skew_spin.setSingleStep(1.0)
        self.transform_perspective_spin.setSuffix(" %")
        self.transform_perspective_spin.setSingleStep(5.0)
        self.line_spacing_spin.setSingleStep(0.1)
        self.padding_spin.setSingleStep(0.5)
        self.stroke_width_spin.setSingleStep(0.5)
        metric_groups = (
            (
                "글자 효과",
                "크기 · 행간 · 외곽선",
                (
                    ("크기", self.font_size_spin),
                    ("간격", self.line_spacing_spin),
                    ("외곽선", self.stroke_width_spin),
                ),
            ),
            (
                "위치 · 변형",
                "좌표와 각도",
                (
                    ("X", self.x_spin),
                    ("Y", self.y_spin),
                    ("회전", self.rotation_spin),
                ),
            ),
            (
                "텍스트 비율",
                "선택 상자만",
                (
                    ("가로", self.transform_scale_x_spin),
                    ("세로", self.transform_scale_y_spin),
                ),
            ),
            (
                "효과음 왜곡",
                "편집 가능 유지",
                (
                    ("기울기", self.transform_skew_spin),
                    ("원근", self.transform_perspective_spin),
                ),
            ),
            (
                "영역",
                "박스 크기와 안쪽 여백",
                (
                    ("너비", self.w_spin),
                    ("높이", self.h_spin),
                    ("여백", self.padding_spin),
                ),
            ),
        )
        self.metric_value_fields = []
        for group_label, group_hint, fields in metric_groups:
            group_widget = QWidget(region_page)
            group_widget.setToolTip(group_hint)
            group_layout = QVBoxLayout(group_widget)
            group_layout.setContentsMargins(0, 2, 0, 2)
            group_layout.setSpacing(2)
            group_header = QHBoxLayout()
            group_header.setContentsMargins(2, 0, 2, 0)
            label = QLabel(group_label, group_widget)
            label.setObjectName("MetricGroupLabel")
            group_header.addWidget(label)
            group_header.addStretch(1)
            if group_label == "효과음 왜곡":
                self.transform_reset_button = QToolButton(group_widget)
                self.transform_reset_button.setObjectName("MetricGroupAction")
                self.transform_reset_button.setIcon(_editor_icon("reset", "#64748b"))
                self.transform_reset_button.setIconSize(QSize(12, 12))
                self.transform_reset_button.setFixedSize(20, 18)
                self.transform_reset_button.setToolTip("선택한 텍스트 왜곡 초기화")
                self.transform_reset_button.setAccessibleName("텍스트 왜곡 초기화")
                self.transform_reset_button.clicked.connect(
                    self.reset_selected_text_transform
                )
                group_header.addWidget(self.transform_reset_button)
            group_layout.addLayout(group_header)

            row_widget = QWidget(group_widget)
            row_widget.setFixedHeight(28)
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            for field_label, spin in fields:
                field = QWidget(row_widget)
                field.setObjectName("MetricField")
                field_layout = QHBoxLayout(field)
                field_layout.setContentsMargins(6, 2, 3, 2)
                field_layout.setSpacing(7)
                label = QLabel(field_label, field)
                label.setObjectName("MetricFieldLabel")
                field_layout.addWidget(label)
                spin.setPrefix("")
                spin.setAccessibleName(field_label)
                spin.setToolTip(f"{field_label} · 휠로 조절")
                value_field = MetricValueField(spin, field)
                self.metric_value_fields.append(value_field)
                value_layout = QHBoxLayout(value_field)
                value_layout.setContentsMargins(1, 1, 2, 1)
                value_layout.setSpacing(0)
                value_layout.addWidget(spin, 1)
                stepper = QWidget(value_field)
                stepper.setFixedSize(14, 22)
                stepper.installEventFilter(value_field)
                stepper_layout = QVBoxLayout(stepper)
                stepper_layout.setContentsMargins(0, 0, 0, 0)
                stepper_layout.setSpacing(0)
                for icon_name, tooltip, callback in (
                    ("chevron_up", f"{field_label} 증가", spin.stepUp),
                    (
                        "chevron_down",
                        f"{field_label} 감소",
                        spin.stepDown,
                    ),
                ):
                    button = QToolButton(stepper)
                    button.setObjectName("MetricStepButton")
                    button.setFixedSize(14, 11)
                    button.setIcon(_editor_icon(icon_name, "#334155"))
                    button.setIconSize(QSize(10, 10))
                    button.setToolTip(tooltip)
                    button.installEventFilter(value_field)
                    button.clicked.connect(callback)
                    stepper_layout.addWidget(button)
                value_layout.addWidget(stepper)
                field_layout.addWidget(value_field, 1)
                row_layout.addWidget(field, 1)
            group_layout.addWidget(row_widget)
            metrics_layout.addWidget(group_widget)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("글꼴 가족"))
        self.font_family_combo = FontGridComboBox()
        self.font_family_combo.setProperty("inspectorField", True)
        self.font_family_combo.setMinimumContentsLength(18)
        self.font_family_combo.setAccessibleName("글꼴 가족 검색")
        self.font_family_combo.setToolTip(
            "넓은 폰트 메뉴에서 검색하고 용도 태그로 골라보세요. 마우스 휠로 목록을 이동합니다."
        )
        self.font_family_combo.currentIndexChanged.connect(self._on_font_family_changed)
        self.font_family_combo.setContextMenuPolicy(Qt.ContextMenuPolicy.ActionsContextMenu)
        tag_font_action = QAction("태그 기본 글꼴 사용", self.font_family_combo)
        tag_font_action.triggered.connect(self.use_selected_tag_font)
        self.font_family_combo.addAction(tag_font_action)
        self.font_family_combo.setToolTip(
            self.font_family_combo.toolTip() + " 우클릭: 태그 기본 글꼴 사용."
        )
        font_row.addWidget(self.font_family_combo, 1)
        refresh_fonts_button = QPushButton("새로고침")
        refresh_fonts_button.setProperty("inspectorAction", True)
        refresh_fonts_button.clicked.connect(self.populate_font_combo)
        font_row.addWidget(refresh_fonts_button)
        region_layout.addLayout(font_row)

        font_style_row = QHBoxLayout()
        font_style_row.addWidget(QLabel("굵기/스타일"))
        self.font_style_combo = ModernComboBox()
        self.font_style_combo.setProperty("inspectorField", True)
        self.font_style_combo.setMinimumContentsLength(18)
        self.font_style_combo.setToolTip(
            "선택한 글꼴 가족에서 Regular, Light, Bold, Italic 등의 파일을 고릅니다."
        )
        self.font_style_combo.currentIndexChanged.connect(self._on_font_style_changed)
        font_style_row.addWidget(self.font_style_combo, 1)
        region_layout.addLayout(font_style_row)
        self.font_preview_label = QLabel("가나다라마바사 ABC 123  ! ? . , …")
        self.font_preview_label.setObjectName("FontPreviewLabel")
        self.font_preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.font_preview_label.setMinimumHeight(30)
        self.font_preview_label.setToolTip("현재 선택한 글꼴 미리보기")
        region_layout.addWidget(self.font_preview_label)
        self.populate_font_combo()

        metrics_label = QLabel("세부 조정")
        metrics_label.setObjectName("CompactSectionLabel")
        region_layout.addWidget(metrics_label)
        region_layout.addLayout(metrics_layout)

        color_row = QHBoxLayout()
        color_row.setSpacing(5)
        color_label = QLabel("색상")
        color_label.setObjectName("ColorSectionLabel")
        color_row.addWidget(color_label)
        self.swap_text_colors_button = QToolButton(region_page)
        self.swap_text_colors_button.setObjectName("SwapTextColors")
        self.swap_text_colors_button.setIcon(_editor_icon("swap_colors", "#475569"))
        self.swap_text_colors_button.setIconSize(QSize(15, 15))
        self.swap_text_colors_button.setFixedSize(24, 24)
        self.swap_text_colors_button.setToolTip("글자 색과 외곽선 색 바꾸기")
        self.swap_text_colors_button.setAccessibleName("글자 색과 외곽선 색 바꾸기")
        self.swap_text_colors_button.clicked.connect(self.swap_selected_text_colors)
        color_row.addWidget(self.swap_text_colors_button)
        self.font_color_button = QPushButton("글자")
        self.font_color_button.setObjectName("TextColorSwatch")
        self.font_color_button.setProperty("colorLabel", "글자")
        self.font_color_button.setProperty("noAutoIcon", True)
        self.font_color_button.setToolTip("글자 색 선택")
        self.font_color_button.clicked.connect(self.choose_font_color)
        self.stroke_color_button = QPushButton("외곽선")
        self.stroke_color_button.setObjectName("TextColorSwatch")
        self.stroke_color_button.setProperty("colorLabel", "외곽선")
        self.stroke_color_button.setProperty("noAutoIcon", True)
        self.stroke_color_button.setToolTip("외곽선 색 선택")
        self.stroke_color_button.clicked.connect(self.choose_stroke_color)
        color_row.addWidget(self.font_color_button, 1)
        color_row.addWidget(self.stroke_color_button, 1)
        region_layout.addLayout(color_row)
        region_layout.addStretch(1)
        self.inspector_sections.addTab(region_page, "텍스트 · 배치")

        settings_page = QWidget()
        settings_layout = QVBoxLayout(settings_page)
        settings_layout.setContentsMargins(8, 10, 8, 12)
        self.settings_tabs = QTabWidget()
        self.settings_tabs.setObjectName("InspectorTabs")
        self.settings_tabs.addTab(self._build_ocr_tab(), "OCR")
        self.settings_tabs.addTab(self._build_inpaint_tab(), "인페인팅")
        self.settings_tabs.addTab(self._build_translation_tab(), "번역")
        self.settings_tabs.addTab(self._build_brush_tab(), "브러시")
        self.settings_tabs.addTab(self._build_editor_settings_tab(), "편집기 설정")
        settings_layout.addWidget(self.settings_tabs)
        self.inspector_sections.addTab(settings_page, "도구 설정")
        self.inspector_sections.currentChanged.connect(self._sync_inspector_page_size)
        layout.addWidget(self.inspector_sections, 1)
        self._sync_inspector_page_size(0)

        self.status_label = AutoHideStatusLabel("")
        self.status_label.setObjectName("StatusLabel")
        self.status_label.setWordWrap(True)
        self.status_label.setVisible(False)

        scroll = QScrollArea()
        scroll.setObjectName("InspectorScroll")
        scroll.setMinimumWidth(360)
        scroll.setMaximumWidth(470)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scroll.setWidget(panel)

        shell = QWidget(self)
        shell.setObjectName("InspectorShell")
        shell.setMinimumWidth(360)
        shell.setMaximumWidth(470)
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(scroll, 1)
        shell_layout.addWidget(self.status_label)
        self._apply_help_visibility()
        return shell

    def _build_ai_sfx_actions(self, parent: QWidget) -> QWidget:
        actions = QWidget(parent)
        actions.setObjectName("AiSfxActions")
        actions.setFixedHeight(30)
        layout = QHBoxLayout(actions)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.ai_sfx_button = QPushButton(_editor_icon("inpaint_brush", "#e4ebf1"), "AI 식자")
        self.ai_sfx_button.setAccessibleName("선택 영역 AI 효과음 식자 생성")
        self.ai_sfx_button.setToolTip(
            "편집할 텍스트를 식자합니다. 맨 앞에 [AI: 연출 지시]를 넣을 수 있고, "
            "문구를 비워두면 원문에서 문구를 정합니다."
        )
        self.ai_sfx_button.clicked.connect(self.start_ai_sfx_generation)
        self.translation_reroll_button = TranslationRerollButton()
        self.translation_reroll_button.setObjectName("TranslationRerollButton")
        self.translation_reroll_button.setText("재번역")
        self.translation_reroll_button.setAccessibleName("선택 영역 재번역과 말투 선택")
        self.translation_reroll_button.setToolTip("원문으로 다시 번역합니다. 오른쪽 메뉴에서 경상도 사투리나 직접 요청을 선택하세요.")
        self.translation_reroll_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        reroll_menu = QMenu(self.translation_reroll_button)
        reroll_menu.setObjectName("TranslationRerollMenu")
        reroll_menu.setStyleSheet("""
            QMenu { background: #ffffff; color: #172033; border: 1px solid #cdd2d1;
                    padding: 4px; min-width: 174px; }
            QMenu::item { min-height: 24px; padding: 4px 10px; margin: 1px 0; border-radius: 5px; }
            QMenu::item:selected { background: #e5e7ff; color: #4841c0; }
            QMenu::separator { height: 1px; background: #e2e8f0; margin: 5px 8px; }
        """)
        reroll_menu.aboutToShow.connect(self.translation_reroll_button.update)
        reroll_menu.aboutToHide.connect(self.translation_reroll_button.update)
        reroll_menu.addAction("자연스럽게 재번역", lambda: self.start_translation_reroll("natural"))
        reroll_menu.addAction("경상도 사투리", lambda: self.start_translation_reroll("gyeongsang"))
        reroll_menu.addSeparator()
        reroll_menu.addAction("요청해서 재번역…", self.request_translation_reroll)
        self.translation_reroll_button.setMenu(reroll_menu)
        self.translation_reroll_button.clicked.connect(self.open_translation_reroll)
        self.translation_reroll_button.setFixedSize(80, 30)
        self.translation_reroll_button.setStyleSheet("""
            QToolButton { border: 0; padding: 0; font-weight: 500; }
            QToolButton::menu-button { width: 16px; border: 0; }
        """)
        self.ai_sfx_button.setProperty("preserveIcon", True)
        self.ai_sfx_button.setIconSize(QSize(13, 13))
        self.ai_sfx_button.setFixedSize(74, 30)
        layout.addWidget(self.ai_sfx_button)
        layout.addWidget(self.translation_reroll_button)
        return actions

    def _build_ocr_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(9)
        saved = self._saved_section("ocr")
        saved.update(self.session.get("ocr_settings", {}) or {})

        self.auto_ocr_checkbox = QCheckBox("텍스트 박스를 그리면 자동 OCR")
        self.auto_ocr_checkbox.setChecked(bool(saved.get("auto_ocr", True)))
        layout.addWidget(self.auto_ocr_checkbox)

        layout.addWidget(QLabel("박스 검출 방식"))
        self.detector_combo = ModernComboBox()
        self.detector_combo.addItem("기본값 - DBNet+ResNet34", "default")
        self.detector_combo.addItem("YOLO 1 말풍선 (내장)", "yolo_1")
        self.detector_combo.addItem("YOLO 2 말풍선 (내장)", "yolo_2")
        self.detector_combo.addItem("OSB 외부 텍스트 (내장)", "osb")
        layout.addWidget(self.detector_combo)
        layout.addWidget(
            self._help_label(
                "기본값은 DBNet+ResNet34입니다.\n"
                "말풍선 안과 밖의 텍스트를 모두 검출할 수 있는 범용 모델입니다.\n"
                "YOLO 1 / YOLO 2 / OSB는 프로그램 내장 검출 모델이며, YOLO 1과 YOLO 2는 "
                "말풍선 안 텍스트, OSB는 말풍선 밖 텍스트 검출에 적합합니다.\n"
                "처음 실행 시 모델 로딩 또는 다운로드가 진행될 수 있습니다.\n"
                "텍스트 박스가 감지되지 않는다면 다른 모델로 변경해보세요."
            )
        )

        detector_row = QHBoxLayout()
        detector_row.addWidget(QLabel("민감도"))
        self.detector_confidence_spin = QDoubleSpinBox()
        self.detector_confidence_spin.setRange(0.01, 0.99)
        self.detector_confidence_spin.setSingleStep(0.05)
        self.detector_confidence_spin.setDecimals(2)
        self.detector_confidence_spin.setValue(
            float(saved.get("detector_confidence", 0.30))
        )
        detector_row.addWidget(self.detector_confidence_spin)
        layout.addLayout(detector_row)
        layout.addWidget(
            self._help_label(
                "민감도 값을 낮추면 더 많은 영역을 감지하지만 오검출이 늘어날 수 있습니다.\n"
                "값을 높이면 확실한 영역만 감지하지만 일부 텍스트가 누락될 수 있습니다.\n"
                "기본값 DBNet+ResNet34와 YOLO 1 / YOLO 2 / OSB에 모두 적용됩니다."
            )
        )

        self.merge_detected_boxes_checkbox = QCheckBox("선택 영역 안 검출 결과 합치기")
        self.merge_detected_boxes_checkbox.setChecked(
            bool(saved.get("merge_detected_boxes", True))
        )
        layout.addWidget(self.merge_detected_boxes_checkbox)
        layout.addWidget(
            self._help_label(
                "켜면 크게 드래그한 선택 영역 안에서 DBNet+ResNet34가 여러 조각으로 검출한 텍스트를 "
                "하나의 큰 텍스트 박스로 합칩니다.\n"
                "말풍선 하나를 크게 잡고 한 번에 OCR/수정하고 싶을 때 권장합니다. "
                "여러 말풍선을 한 번에 잡은 경우에는 하나로 합쳐질 수 있으니 꺼 주세요."
            )
        )

        layout.addWidget(QLabel("OCR 모델"))
        self.ocr_model_combo = ModernComboBox()
        self.ocr_model_combo.addItem("MOCR", "manga_ocr")
        self.ocr_model_combo.addItem("48px OCR", "48px")
        self.ocr_model_combo.addItem("LLM OCR", "llm_ocr")
        layout.addWidget(self.ocr_model_combo)
        layout.addWidget(
            self._help_label(
                "MOCR과 48px는 범용적으로 사용되는 로컬 OCR입니다.\n"
                "LLM OCR은 WebUI 번역 탭에 저장된 번역 제공자, 모델, API 키와 언어 설정을 "
                "그대로 사용합니다."
            )
        )

        threshold_row = QHBoxLayout()
        threshold_row.addWidget(QLabel("OCR 임계값"))
        self.ocr_threshold_spin = QDoubleSpinBox()
        self.ocr_threshold_spin.setRange(0.0, 1.0)
        self.ocr_threshold_spin.setSingleStep(0.05)
        self.ocr_threshold_spin.setDecimals(2)
        self.ocr_threshold_spin.setValue(float(saved.get("ocr_threshold", 0.30)))
        threshold_row.addWidget(self.ocr_threshold_spin)
        layout.addLayout(threshold_row)
        layout.addWidget(
            self._help_label(
                "OCR 임계값은 이미지에서 글자로 인식할 기준값입니다.\n"
                "값을 낮추면 작은 글자까지 잘 잡지만 오탐이 늘어날 수 있고, 값을 높이면 확실한 "
                "글자만 잡지만 누락이 생길 수 있습니다.\n"
                "MOCR과 48px OCR에서만 적용됩니다."
            )
        )

        ocr_button = QPushButton("선택 영역 OCR 실행")
        ocr_button.clicked.connect(self.run_ocr_for_selected_region)
        layout.addWidget(ocr_button)
        layout.addStretch(1)
        self._set_combo_data(self.detector_combo, saved.get("detector", "default"))
        self._set_combo_data(self.ocr_model_combo, saved.get("ocr_model", "manga_ocr"))
        self.auto_ocr_checkbox.stateChanged.connect(self._store_ocr_controls)
        self.detector_combo.currentIndexChanged.connect(self._store_ocr_controls)
        self.detector_confidence_spin.valueChanged.connect(self._store_ocr_controls)
        self.merge_detected_boxes_checkbox.stateChanged.connect(
            self._store_ocr_controls
        )
        self.ocr_model_combo.currentIndexChanged.connect(self._store_ocr_controls)
        self.ocr_threshold_spin.valueChanged.connect(self._store_ocr_controls)
        return tab

    def _build_inpaint_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(9)
        saved = self._saved_section("inpaint")
        saved.update(self.session.get("inpaint_settings", {}) or {})
        try:
            from ui import settings_manager

            webui_settings = settings_manager.get_saved_settings()
        except Exception:
            webui_settings = {}
        self._inpaint_option_widgets: dict[str, list[QWidget]] = {}

        def hint(text: str) -> QLabel:
            return self._help_label(text)

        def option_row(group: str, label: str, widget: QWidget) -> QWidget:
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(QLabel(label))
            row.addWidget(widget, 1)
            self._inpaint_option_widgets.setdefault(group, []).append(row_widget)
            layout.addWidget(row_widget)
            return row_widget

        def option_widget(group: str, widget: QWidget) -> QWidget:
            self._inpaint_option_widgets.setdefault(group, []).append(widget)
            layout.addWidget(widget)
            return widget

        layout.addWidget(QLabel("인페인팅 방식"))
        self.inpaint_method_combo = ModernComboBox()
        self.inpaint_method_combo.addItem("OpenCV", "opencv")
        self.inpaint_method_combo.addItem("LAMA Large", "lama_large")
        self.inpaint_method_combo.addItem("Flux.2 Klein 4B", "flux_klein_4b")
        self.inpaint_method_combo.addItem("Flux.2 Klein 9B", "flux_klein_9b")
        self.inpaint_method_combo.addItem("Flux.1 Kontext (12B)", "flux_kontext")
        layout.addWidget(self.inpaint_method_combo)
        self.inpaint_method_help = hint("")
        layout.addWidget(self.inpaint_method_help)

        self.inpaint_device_combo = ModernComboBox()
        self.inpaint_device_combo.addItem("자동", "auto")
        self.inpaint_device_combo.addItem("CPU", "cpu")
        self.inpaint_device_combo.addItem("CUDA", "cuda")
        option_row("model_device", "연산 장치", self.inpaint_device_combo)

        self.inpaint_seed_spin = self._standalone_spin(
            -1,
            2147483647,
            int(saved.get("seed", webui_settings.get("outside_text_seed", -1))),
        )
        self.inpaint_steps_spin = self._standalone_spin(
            1,
            50,
            int(
                saved.get(
                    "steps",
                    webui_settings.get("outside_text_flux_num_inference_steps", 4),
                )
            ),
        )
        self.inpainting_size_spin = self._standalone_spin(
            256, 4096, int(saved.get("inpainting_size", 1024)), step=256
        )
        option_row("flux", "시드", self.inpaint_seed_spin)
        option_widget(
            "flux", hint("Flux 시드입니다. -1은 매번 랜덤 시드를 사용합니다.")
        )
        option_row("flux", "추론 단계", self.inpaint_steps_spin)
        option_widget(
            "flux",
            hint(
                "Flux 추론 단계입니다. 값이 낮을수록 빠르고 높을수록 더 오래 걸립니다.\n"
                "Klein은 4를 권장합니다. Kontext는 6-15를 권장합니다."
            ),
        )
        option_row("model_size", "처리 크기", self.inpainting_size_spin)

        prompt_widget = QWidget()
        prompt_layout = QVBoxLayout(prompt_widget)
        prompt_layout.setContentsMargins(0, 0, 0, 0)
        prompt_layout.setSpacing(6)
        default_prompt = (
            str(
                webui_settings.get("outside_text_flux_kontext_prompt")
                or DEFAULT_FLUX_KONTEXT_PROMPT
            )
            if str(saved.get("method") or "") == "flux_kontext"
            else str(
                webui_settings.get("outside_text_flux_klein_prompt")
                or DEFAULT_FLUX_KLEIN_PROMPT
            )
        )
        self.inpaint_prompt_presets = {
            "일반 인페인트": default_prompt,
            "말풍선 복구": SPEECH_BALLOON_REPAIR_PROMPT,
        }
        prompt_layout.addWidget(QLabel("작업 프리셋"))
        preset_widget = QWidget()
        preset_widget.setObjectName("InpaintPromptPresets")
        preset_layout = QHBoxLayout(preset_widget)
        preset_layout.setContentsMargins(3, 3, 3, 3)
        preset_layout.setSpacing(3)
        self.inpaint_prompt_preset_buttons: dict[str, QPushButton] = {}
        preset_details = (
            (
                "일반 인페인트",
                "inpaint_brush",
                "일반적인 마스크 영역을 주변 배경에 맞춰 복원합니다.",
            ),
            (
                "말풍선 복구",
                "restore_brush",
                "끊기거나 뚫린 말풍선 윤곽과 내부 결을 주변에 맞춰 복원합니다.",
            ),
        )
        for name, icon_name, tooltip in preset_details:
            button = QPushButton(name)
            button.setObjectName("InpaintPromptPreset")
            button.setCheckable(True)
            button.setProperty("preserveIcon", True)
            button.setIcon(_editor_icon(icon_name, "#334155"))
            button.setIconSize(QSize(17, 17))
            button.setToolTip(tooltip)
            button.setAccessibleName(f"인페인팅 프롬프트: {name}")
            button.clicked.connect(
                lambda _checked=False, preset_name=name: (
                    self._apply_inpaint_prompt_preset(preset_name)
                )
            )
            self.inpaint_prompt_preset_buttons[name] = button
            preset_layout.addWidget(button, 1)
        prompt_layout.addWidget(preset_widget)
        prompt_layout.addWidget(QLabel("프롬프트"))
        self.inpaint_prompt_edit = QTextEdit()
        self.inpaint_prompt_edit.setMinimumHeight(72)
        self.inpaint_prompt_edit.setPlainText(
            str(saved.get("prompt") or default_prompt)
        )
        self.inpaint_prompt_edit.textChanged.connect(
            self._sync_inpaint_prompt_preset_buttons
        )
        prompt_layout.addWidget(self.inpaint_prompt_edit)
        self._sync_inpaint_prompt_preset_buttons()
        option_widget("flux", prompt_widget)

        self.hf_token_edit = QLineEdit(
            str(
                saved.get("huggingface_token")
                or webui_settings.get("outside_text_huggingface_token")
                or ""
            )
        )
        self.hf_token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        option_row("flux", "Hugging Face 토큰", self.hf_token_edit)

        self.low_vram_checkbox = QCheckBox("저 VRAM 모드")
        self.low_vram_checkbox.setChecked(
            bool(
                saved.get(
                    "low_vram", webui_settings.get("outside_text_flux_low_vram", True)
                )
            )
        )
        self.luminance_checkbox = QCheckBox("휘도 보정")
        self.luminance_checkbox.setChecked(
            bool(
                saved.get(
                    "luminance_correction",
                    webui_settings.get("outside_text_flux_luminance_correction", True),
                )
            )
        )
        self.upscale_crop_checkbox = QCheckBox("작은 영역 확대 처리")
        self.upscale_crop_checkbox.setChecked(
            bool(
                saved.get(
                    "upscale_small_crops",
                    webui_settings.get("outside_text_flux_upscale_small_crops", True),
                )
            )
        )
        self.strict_clip_checkbox = QCheckBox("마스크 밖 합성 차단")
        self.strict_clip_checkbox.setChecked(
            bool(saved.get("strict_mask_clipping", True))
        )
        self.force_torch_checkbox = QCheckBox("LAMA에서 PyTorch 강제 사용")
        self.force_torch_checkbox.setChecked(bool(saved.get("force_torch", False)))
        option_widget("flux", self.low_vram_checkbox)
        option_widget("flux_klein", self.luminance_checkbox)
        option_widget("flux_klein", self.upscale_crop_checkbox)
        option_widget("lama", self.force_torch_checkbox)

        self.lama_precision_combo = ModernComboBox()
        self.lama_precision_combo.addItem("BF16", "bf16")
        self.lama_precision_combo.addItem("FP16", "fp16")
        self.lama_precision_combo.addItem("FP32", "fp32")
        option_row("lama", "LAMA 정밀도", self.lama_precision_combo)

        self.kontext_backend_combo = ModernComboBox()
        self.kontext_backend_combo.addItem("SDNQ", "sdnq")
        self.kontext_backend_combo.addItem("Nunchaku", "nunchaku")
        option_row("flux_kontext", "Flux Kontext 백엔드", self.kontext_backend_combo)

        self.residual_threshold_spin = QDoubleSpinBox()
        self.residual_threshold_spin.setRange(0.01, 1.0)
        self.residual_threshold_spin.setDecimals(2)
        self.residual_threshold_spin.setSingleStep(0.05)
        self.residual_threshold_spin.setValue(
            float(
                saved.get(
                    "residual_diff_threshold",
                    webui_settings.get(
                        "outside_text_flux_residual_diff_threshold", 0.15
                    ),
                )
            )
        )
        option_row("flux_kontext", "잔차 차이 임계값", self.residual_threshold_spin)

        self.opencv_radius_spin = QDoubleSpinBox()
        self.opencv_radius_spin.setRange(1.0, 30.0)
        self.opencv_radius_spin.setValue(float(saved.get("opencv_radius", 3.0)))
        option_row("opencv", "OpenCV 반경", self.opencv_radius_spin)
        self.opencv_algorithm_combo = ModernComboBox()
        self.opencv_algorithm_combo.addItem("Telea", "telea")
        self.opencv_algorithm_combo.addItem("Navier-Stokes", "ns")
        option_row("opencv", "OpenCV 알고리즘", self.opencv_algorithm_combo)

        self.auto_inpaint_checkbox = QCheckBox("인페인팅 브러시 후 자동 실행")
        self.auto_inpaint_checkbox.setChecked(
            bool(saved.get("auto_run_after_brush", False))
        )
        layout.addWidget(self.auto_inpaint_checkbox)
        layout.addWidget(
            hint(
                "켜면 인페인팅 브러시 획을 놓을 때 현재 마스크로 인페인팅을 자동 실행합니다. "
                "마스크 지우개를 사용할 때는 자동 실행하지 않습니다."
            )
        )

        progress_panel = QFrame()
        progress_panel.setObjectName("InpaintProgressPanel")
        progress_layout = QVBoxLayout(progress_panel)
        progress_layout.setContentsMargins(10, 9, 10, 9)
        progress_layout.setSpacing(6)
        progress_header = QHBoxLayout()
        progress_header.addWidget(QLabel("진행 상황"))
        progress_header.addStretch(1)
        self.inpaint_progress_state = QLabel("대기 중")
        self.inpaint_progress_state.setObjectName("InpaintProgressState")
        progress_header.addWidget(self.inpaint_progress_state)
        progress_layout.addLayout(progress_header)
        self.inpaint_progress_bar = QProgressBar()
        self.inpaint_progress_bar.setObjectName("InpaintProgressBar")
        self.inpaint_progress_bar.setRange(0, 100)
        self.inpaint_progress_bar.setValue(0)
        self.inpaint_progress_bar.setTextVisible(False)
        progress_layout.addWidget(self.inpaint_progress_bar)
        self.inpaint_progress_detail = QLabel(
            "마스크를 칠한 뒤 실행하면 여기에 처리 상태가 표시됩니다."
        )
        self.inpaint_progress_detail.setObjectName("InpaintProgressDetail")
        self.inpaint_progress_detail.setWordWrap(True)
        progress_layout.addWidget(self.inpaint_progress_detail)
        layout.addWidget(progress_panel)

        self.inpaint_progress_timer = QTimer(self)
        self.inpaint_progress_timer.setInterval(1000)
        self.inpaint_progress_timer.timeout.connect(self._update_inpainting_elapsed)

        self.inpaint_run_button = QPushButton("브러시 마스크 인페인팅 실행")
        self.inpaint_run_button.setObjectName("RunInpaint")
        self.inpaint_run_button.setProperty("preserveIcon", True)
        self.inpaint_run_button.setIcon(_editor_icon("play", "#ffffff"))
        self.inpaint_run_button.clicked.connect(self.run_inpainting_task)
        clear_mask_button = QPushButton("브러시 마스크 지우기")
        clear_mask_button.clicked.connect(self.clear_inpaint_mask)
        reset_button = QPushButton("인페인팅 결과 초기화")
        reset_button.setObjectName("ResetInpaint")
        reset_button.clicked.connect(self.reset_inpainting_result)
        layout.addWidget(self.inpaint_run_button)
        layout.addWidget(clear_mask_button)
        layout.addWidget(reset_button)
        layout.addStretch(1)

        self._set_combo_data(
            self.inpaint_method_combo,
            saved.get(
                "method", webui_settings.get("outside_text_inpainting_method", "opencv")
            ),
        )
        self._set_combo_data(self.inpaint_device_combo, saved.get("device", "auto"))
        self._set_combo_data(
            self.kontext_backend_combo,
            saved.get(
                "kontext_backend",
                webui_settings.get("outside_text_kontext_backend", "sdnq"),
            ),
        )
        self._set_combo_data(
            self.opencv_algorithm_combo, saved.get("opencv_algorithm", "telea")
        )
        self._set_combo_data(self.lama_precision_combo, saved.get("precision", "bf16"))
        self.inpaint_method_combo.currentIndexChanged.connect(
            self._update_inpaint_option_visibility
        )
        self.auto_inpaint_checkbox.stateChanged.connect(self._store_inpaint_controls)
        self._update_inpaint_option_visibility()
        return tab

    def _apply_inpaint_prompt_preset(self, name: str) -> None:
        prompt = self.inpaint_prompt_presets.get(name)
        if prompt is None:
            return
        self.inpaint_prompt_edit.setPlainText(prompt)
        self._sync_inpaint_prompt_preset_buttons()
        self._store_inpaint_controls()
        self.status_label.setText(f"{name} 프롬프트를 적용했습니다.")

    def _sync_inpaint_prompt_preset_buttons(self) -> None:
        current = self.inpaint_prompt_edit.toPlainText().strip()
        for name, button in self.inpaint_prompt_preset_buttons.items():
            button.setChecked(current == self.inpaint_prompt_presets[name].strip())

    def _update_inpaint_option_visibility(self, *_args) -> None:
        method = str(self.inpaint_method_combo.currentData() or "opencv")
        method_help = {
            "opencv": (
                "빠른 기본 복원 방식입니다. 하얀색이나 검은색처럼 단순한 단일 배경에 "
                "사용하는 것을 권장합니다."
            ),
            "lama_large": (
                "가볍고 빠른 중간 수준의 복원 방식입니다. 복잡한 배경에서는 세부 묘사 "
                "품질이 떨어질 수 있습니다."
            ),
            "flux_klein_4b": (
                "고품질 생성형 복원 방식입니다. Flux 계열 중 비교적 가볍지만 고사양 "
                "그래픽카드를 권장합니다."
            ),
            "flux_klein_9b": (
                "Klein 4B보다 큰 고품질 생성형 복원 모델입니다. 더 많은 VRAM과 처리 시간이 "
                "필요합니다."
            ),
            "flux_kontext": (
                "가장 큰 Flux 생성형 복원 방식입니다. 복잡한 배경 복원에 적합하며 고사양 "
                "그래픽카드가 필요합니다."
            ),
        }
        self.inpaint_method_help.setText(method_help.get(method, ""))
        visible_groups = {"opencv"}
        if method == "lama_large":
            visible_groups = {"lama", "model_device", "model_size"}
        elif method in {"flux_klein_4b", "flux_klein_9b"}:
            visible_groups = {"flux", "flux_klein", "model_device"}
        elif method == "flux_kontext":
            visible_groups = {"flux", "flux_kontext", "model_device"}
        for group, widgets in getattr(self, "_inpaint_option_widgets", {}).items():
            show = group in visible_groups
            for widget in widgets:
                if widget.objectName() == "HelpLabel":
                    help_visible = bool(
                        not hasattr(self, "show_help_checkbox")
                        or self.show_help_checkbox.isChecked()
                    )
                    widget.setVisible(show and help_visible)
                else:
                    widget.setVisible(show)

    def _build_translation_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(9)
        defaults = get_translation_defaults()
        saved = self._saved_section("translation")
        saved.update(self.session.get("editor_translation_settings", {}) or {})

        layout.addWidget(QLabel("WebUI 번역 설정"))
        layout.addWidget(
            self._help_label(
                "편집기 번역은 WebUI 번역 탭에 저장된 번역 제공자, 모델, API 키, 원문 언어와 "
                "번역 언어 설정을 그대로 사용합니다.\n"
                "LLM OCR도 동일한 WebUI 번역 탭 설정을 사용합니다.\n"
                "WebUI에서 설정을 변경하면 번역 또는 LLM OCR 실행 시 최신 저장값을 다시 읽습니다."
            )
        )
        summary = QLabel(
            f"현재 저장값: {defaults.get('provider') or '-'} / "
            f"{defaults.get('model_name') or '-'}\n"
            f"{defaults.get('input_language') or '-'} → "
            f"{defaults.get('output_language') or '-'}"
        )
        summary.setWordWrap(True)
        layout.addWidget(summary)

        self.editor_translation_source_combo = ModernComboBox()
        self.editor_translation_source_combo.addItem("원문 사용", "source")
        self.editor_translation_source_combo.addItem(
            "현재 편집 텍스트 사용", "translation"
        )
        source_row = QHBoxLayout()
        source_row.addWidget(QLabel("입력"))
        source_row.addWidget(self.editor_translation_source_combo, 1)
        layout.addLayout(source_row)

        selected_button = QPushButton("선택 영역 번역")
        selected_button.clicked.connect(self.run_translate_selected_region)
        all_button = QPushButton("전체 영역 번역")
        all_button.clicked.connect(self.run_translate_all_regions)
        layout.addWidget(selected_button)
        layout.addWidget(all_button)
        layout.addStretch(1)

        self._set_combo_data(
            self.editor_translation_source_combo,
            saved.get("input_source") or "source",
        )
        self.editor_translation_source_combo.currentIndexChanged.connect(
            self._store_translation_controls
        )
        return tab

    def _build_editor_settings_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(9)

        self.show_help_checkbox = QCheckBox("설명 보기")
        self.show_help_checkbox.setChecked(
            bool(self._editor_setting_value("show_help", True))
        )
        self.show_help_checkbox.stateChanged.connect(self._on_show_help_changed)
        layout.addWidget(self.show_help_checkbox)

        self.show_inpaint_mask_checkbox = QCheckBox("인페인팅 마스크 표시")
        self.show_inpaint_mask_checkbox.setChecked(
            bool(self._editor_setting_value("show_inpaint_mask", True))
        )
        self.show_inpaint_mask_checkbox.stateChanged.connect(
            self._store_editor_controls
        )
        layout.addWidget(self.show_inpaint_mask_checkbox)

        self.show_restore_mask_checkbox = QCheckBox("원본 복구 마스크 표시")
        self.show_restore_mask_checkbox.setChecked(
            bool(self._editor_setting_value("show_restore_mask", True))
        )
        self.show_restore_mask_checkbox.stateChanged.connect(
            self._store_editor_controls
        )
        layout.addWidget(self.show_restore_mask_checkbox)
        clear_restore_button = QPushButton("원본 복구 마스크 전체 지우기")
        clear_restore_button.setToolTip(
            "현재 이미지에서 원본 복구 브러시로 칠한 부분을 모두 지웁니다. 실행취소할 수 있습니다."
        )
        clear_restore_button.clicked.connect(self.clear_restore_mask)
        layout.addWidget(clear_restore_button)
        clear_cover_button = QPushButton("글씨 덮기 전체 지우기")
        clear_cover_button.setToolTip("원본 그림으로 글씨를 덮은 부분을 모두 지웁니다. 실행 취소할 수 있습니다.")
        clear_cover_button.clicked.connect(lambda: self.clear_restore_mask(text_cover=True))
        layout.addWidget(clear_cover_button)
        layout.addWidget(self._help_label("글씨 덮기는 텍스트 위에 원본 그림을 올립니다.\n왼쪽의 글씨 덮기 지우개로 부분 취소할 수 있습니다."))

        layout.addWidget(
            self._help_label(
                "편집기 설정값은 자동 저장됩니다.\n"
                "프리셋1은 편집기를 열 때 자동으로 불러오는 기본 프리셋입니다.\n"
                "프리셋1도 다른 프리셋과 똑같이 원하는 값으로 다시 저장할 수 있습니다.\n"
                "프리셋1~5는 OCR, 인페인팅과 편집기 옵션 값을 "
                "바꾼 뒤 해당 줄의 현재값 저장 버튼을 누르면 저장됩니다."
            )
        )

        layout.addWidget(QLabel("프리셋"))
        for preset_id in self._editor_presets().keys():
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 0, 0, 0)
            button = QPushButton(f"프리셋{preset_id}")
            button.clicked.connect(
                lambda _checked=False, value=preset_id: self.apply_editor_preset(value)
            )
            row.addWidget(button, 1)
            save_button = QPushButton("현재값 저장")
            save_button.clicked.connect(
                lambda _checked=False, value=preset_id: self.save_current_as_preset(
                    value
                )
            )
            row.addWidget(save_button, 1)
            layout.addWidget(row_widget)

        settings_path = QLabel(f"설정 저장 위치\n{EDITOR_SETTINGS_FILE}")
        settings_path.setWordWrap(True)
        settings_path.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(settings_path)

        layout.addStretch(1)
        return tab

    def _build_brush_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(9)

        size_row = QHBoxLayout()
        size_row.setSpacing(8)
        size_row.addWidget(QLabel("그리기 브러시 크기"))
        self.paint_brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.paint_brush_slider.setRange(1, 200)
        self.paint_brush_slider.setValue(self.paint_brush_size)
        self.paint_brush_slider.setAccessibleName("그리기 브러시 크기 슬라이더")
        size_row.addWidget(self.paint_brush_slider, 1)
        self.paint_brush_size_spin = self._standalone_spin(
            1, 200, self.paint_brush_size
        )
        self.paint_brush_size_spin.setSuffix(" px")
        self.paint_brush_size_spin.setFixedWidth(72)
        self.paint_brush_size_spin.setAccessibleName("그리기 브러시 크기")
        self.paint_brush_slider.valueChanged.connect(
            self.paint_brush_size_spin.setValue
        )
        self.paint_brush_size_spin.valueChanged.connect(
            self.paint_brush_slider.setValue
        )
        self.paint_brush_size_spin.valueChanged.connect(
            self._on_paint_brush_size_changed
        )
        self.paint_brush_slider.sliderReleased.connect(self._store_brush_settings)
        self.paint_brush_size_spin.editingFinished.connect(
            self._store_brush_settings
        )
        size_row.addWidget(self.paint_brush_size_spin, 1)
        layout.addLayout(size_row)

        color_label = QLabel("그리기 색상")
        color_label.setObjectName("CompactSectionLabel")
        layout.addWidget(color_label)

        self.paint_color_button = QPushButton()
        self.paint_color_button.setProperty("colorLabel", "현재 색상")
        self.paint_color_button.clicked.connect(self.choose_paint_color)
        self._set_color_button(self.paint_color_button, self.paint_color)
        layout.addWidget(self.paint_color_button)

        quick_colors = QHBoxLayout()
        quick_colors.setSpacing(6)
        for label, color in (("흰색", "#ffffff"), ("검정", "#000000")):
            button = QPushButton(label)
            button.setProperty("noAutoIcon", True)
            foreground = "#ffffff" if QColor(color).lightness() < 140 else "#172033"
            button.setAccessibleName(f"브러시 색상 {label}")
            button.setStyleSheet(
                f"background: {color}; color: {foreground}; border: 1px solid #64748b;"
            )
            button.clicked.connect(
                lambda _checked=False, value=color: self._set_paint_color(value)
            )
            quick_colors.addWidget(button, 1)
        self.custom_paint_color_button = QPushButton()
        self.custom_paint_color_button.setProperty("noAutoIcon", True)
        self.custom_paint_color_button.setToolTip(
            "마지막으로 직접 고른 색을 다시 사용합니다"
        )
        self.custom_paint_color_button.clicked.connect(
            lambda: self._set_paint_color(self.custom_paint_color)
        )
        self._sync_custom_paint_color_button()
        quick_colors.addWidget(self.custom_paint_color_button, 1)
        layout.addLayout(quick_colors)

        clear_paint_button = QPushButton("그리기 전체 지우기")
        clear_paint_button.setToolTip(
            "현재 이미지에 그린 브러시 레이어만 모두 지웁니다. 실행취소할 수 있습니다."
        )
        clear_paint_button.clicked.connect(self.clear_paint_overlay)
        layout.addWidget(clear_paint_button)

        layout.addWidget(
            self._help_label(
                "이 크기는 그리기 브러시와 그리기 지우개에만 적용됩니다. 사용자 색상은 색 선택 창에서 "
                "마지막으로 고른 색을 기억합니다. 그리기 브러시는 선택한 색을 별도 레이어에 칠합니다. "
                "그리기 지우개는 이 레이어만 지우며 원본 이미지는 손상시키지 않습니다."
            )
        )
        layout.addStretch(1)
        return tab

    def _default_editor_presets(self) -> dict[int, dict[str, Any]]:
        return {
            1: {
                "auto_ocr": True,
                "detector": "default",
                "detector_confidence": 0.30,
                "merge_detected_boxes": True,
                "ocr_model": "manga_ocr",
                "ocr_threshold": 0.30,
                "inpaint_method": "opencv",
                "inpaint_steps": 4,
                "inpaint_seed": -1,
                "auto_run_after_brush": False,
                "show_inpaint_mask": True,
                "show_restore_mask": True,
            },
            2: {
                "auto_ocr": True,
                "detector": "default",
                "detector_confidence": 0.20,
                "merge_detected_boxes": True,
                "ocr_model": "48px",
                "ocr_threshold": 0.20,
                "inpaint_method": "opencv",
                "inpaint_steps": 4,
                "inpaint_seed": -1,
                "auto_run_after_brush": False,
                "show_inpaint_mask": True,
                "show_restore_mask": True,
            },
            3: {
                "auto_ocr": True,
                "detector": "yolo_2",
                "detector_confidence": 0.45,
                "merge_detected_boxes": False,
                "ocr_model": "manga_ocr",
                "ocr_threshold": 0.30,
                "inpaint_method": "lama_large",
                "inpaint_steps": 4,
                "inpaint_seed": -1,
                "auto_run_after_brush": False,
                "show_inpaint_mask": True,
                "show_restore_mask": True,
            },
            4: {
                "auto_ocr": True,
                "detector": "osb",
                "detector_confidence": 0.55,
                "merge_detected_boxes": False,
                "ocr_model": "llm_ocr",
                "ocr_threshold": 0.35,
                "inpaint_method": "flux_klein_4b",
                "inpaint_steps": 4,
                "inpaint_seed": -1,
                "auto_run_after_brush": False,
                "show_inpaint_mask": True,
                "show_restore_mask": True,
            },
            5: {
                "auto_ocr": True,
                "detector": "default",
                "detector_confidence": 0.25,
                "merge_detected_boxes": True,
                "ocr_model": "llm_ocr",
                "ocr_threshold": 0.30,
                "inpaint_method": "flux_kontext",
                "inpaint_steps": 8,
                "inpaint_seed": -1,
                "auto_run_after_brush": False,
                "show_inpaint_mask": True,
                "show_restore_mask": True,
            },
        }

    def _editor_presets(self) -> dict[int, dict[str, Any]]:
        presets = copy.deepcopy(self._default_editor_presets())
        stored = self.editor_settings.get("presets", {})
        output_fallback = {
            "custom_output_path": self._initial_custom_output_path(),
            "overwrite_source_on_save": self._initial_overwrite_source_on_save(),
        }
        if isinstance(stored, dict):
            for preset_id in range(1, 6):
                value = stored.get(str(preset_id), stored.get(preset_id))
                if isinstance(value, dict):
                    presets[preset_id].update(value)
        for preset in presets.values():
            for key, value in output_fallback.items():
                preset.setdefault(key, value)
        return presets

    def _current_preset_settings(self) -> dict[str, Any]:
        settings: dict[str, Any] = {}
        if hasattr(self, "auto_ocr_checkbox"):
            settings["auto_ocr"] = self.auto_ocr_checkbox.isChecked()
        if hasattr(self, "detector_combo"):
            settings["detector"] = self.detector_combo.currentData()
        if hasattr(self, "detector_confidence_spin"):
            settings["detector_confidence"] = float(
                self.detector_confidence_spin.value()
            )
        if hasattr(self, "merge_detected_boxes_checkbox"):
            settings["merge_detected_boxes"] = (
                self.merge_detected_boxes_checkbox.isChecked()
            )
        if hasattr(self, "ocr_model_combo"):
            settings["ocr_model"] = self.ocr_model_combo.currentData()
        if hasattr(self, "ocr_threshold_spin"):
            settings["ocr_threshold"] = float(self.ocr_threshold_spin.value())
        if hasattr(self, "inpaint_method_combo"):
            settings["inpaint_method"] = self.inpaint_method_combo.currentData()
        if hasattr(self, "inpaint_device_combo"):
            settings["inpaint_device"] = self.inpaint_device_combo.currentData()
        if hasattr(self, "inpaint_seed_spin"):
            settings["inpaint_seed"] = int(self.inpaint_seed_spin.value())
        if hasattr(self, "inpaint_steps_spin"):
            settings["inpaint_steps"] = int(self.inpaint_steps_spin.value())
        if hasattr(self, "auto_inpaint_checkbox"):
            settings["auto_run_after_brush"] = self.auto_inpaint_checkbox.isChecked()
        if hasattr(self, "inpainting_size_spin"):
            settings["inpainting_size"] = int(self.inpainting_size_spin.value())
        if hasattr(self, "inpaint_prompt_edit"):
            settings["inpaint_prompt"] = self.inpaint_prompt_edit.toPlainText().strip()
        if hasattr(self, "low_vram_checkbox"):
            settings["low_vram"] = self.low_vram_checkbox.isChecked()
        if hasattr(self, "luminance_checkbox"):
            settings["luminance_correction"] = self.luminance_checkbox.isChecked()
        if hasattr(self, "upscale_crop_checkbox"):
            settings["upscale_small_crops"] = self.upscale_crop_checkbox.isChecked()
        if hasattr(self, "strict_clip_checkbox"):
            settings["strict_mask_clipping"] = self.strict_clip_checkbox.isChecked()
        if hasattr(self, "force_torch_checkbox"):
            settings["force_torch"] = self.force_torch_checkbox.isChecked()
        if hasattr(self, "lama_precision_combo"):
            settings["precision"] = self.lama_precision_combo.currentData()
        if hasattr(self, "kontext_backend_combo"):
            settings["kontext_backend"] = self.kontext_backend_combo.currentData()
        if hasattr(self, "residual_threshold_spin"):
            settings["residual_diff_threshold"] = float(
                self.residual_threshold_spin.value()
            )
        if hasattr(self, "opencv_radius_spin"):
            settings["opencv_radius"] = float(self.opencv_radius_spin.value())
        if hasattr(self, "opencv_algorithm_combo"):
            settings["opencv_algorithm"] = self.opencv_algorithm_combo.currentData()
        if hasattr(self, "editor_translation_source_combo"):
            settings["translation_input_source"] = (
                self.editor_translation_source_combo.currentData()
            )
        if hasattr(self, "output_path_edit"):
            settings["custom_output_path"] = self.output_path_edit.text().strip()
        if hasattr(self, "overwrite_source_checkbox"):
            settings["overwrite_source_on_save"] = (
                self.overwrite_source_checkbox.isChecked()
            )
        settings.update(self._editor_ui_settings())
        return settings

    def apply_editor_preset(
        self,
        preset_id: int,
        *,
        persist: bool = True,
        show_status: bool = True,
    ) -> None:
        preset = self._editor_presets().get(int(preset_id))
        if not preset:
            return
        previous_syncing = self._syncing
        self._syncing = True
        try:
            if hasattr(self, "auto_ocr_checkbox"):
                self.auto_ocr_checkbox.setChecked(bool(preset["auto_ocr"]))
            if hasattr(self, "detector_combo"):
                self._set_combo_data(self.detector_combo, preset["detector"])
            if hasattr(self, "detector_confidence_spin"):
                self.detector_confidence_spin.setValue(
                    float(preset["detector_confidence"])
                )
            if hasattr(self, "merge_detected_boxes_checkbox"):
                self.merge_detected_boxes_checkbox.setChecked(
                    bool(preset.get("merge_detected_boxes", True))
                )
            if hasattr(self, "ocr_model_combo"):
                self._set_combo_data(self.ocr_model_combo, preset["ocr_model"])
            if hasattr(self, "ocr_threshold_spin"):
                self.ocr_threshold_spin.setValue(float(preset["ocr_threshold"]))
            if hasattr(self, "inpaint_method_combo"):
                self._set_combo_data(
                    self.inpaint_method_combo, preset["inpaint_method"]
                )
            if hasattr(self, "inpaint_device_combo") and "inpaint_device" in preset:
                self._set_combo_data(
                    self.inpaint_device_combo, preset["inpaint_device"]
                )
            if hasattr(self, "inpaint_steps_spin"):
                self.inpaint_steps_spin.setValue(int(preset["inpaint_steps"]))
            if hasattr(self, "inpaint_seed_spin"):
                self.inpaint_seed_spin.setValue(int(preset["inpaint_seed"]))
            if (
                hasattr(self, "auto_inpaint_checkbox")
                and "auto_run_after_brush" in preset
            ):
                self.auto_inpaint_checkbox.setChecked(
                    bool(preset["auto_run_after_brush"])
                )
            if hasattr(self, "inpainting_size_spin") and "inpainting_size" in preset:
                self.inpainting_size_spin.setValue(int(preset["inpainting_size"]))
            if hasattr(self, "inpaint_prompt_edit") and "inpaint_prompt" in preset:
                self.inpaint_prompt_edit.setPlainText(
                    str(preset["inpaint_prompt"] or "")
                )
            if hasattr(self, "low_vram_checkbox") and "low_vram" in preset:
                self.low_vram_checkbox.setChecked(bool(preset["low_vram"]))
            if hasattr(self, "luminance_checkbox") and "luminance_correction" in preset:
                self.luminance_checkbox.setChecked(bool(preset["luminance_correction"]))
            if (
                hasattr(self, "upscale_crop_checkbox")
                and "upscale_small_crops" in preset
            ):
                self.upscale_crop_checkbox.setChecked(
                    bool(preset["upscale_small_crops"])
                )
            if (
                hasattr(self, "strict_clip_checkbox")
                and "strict_mask_clipping" in preset
            ):
                self.strict_clip_checkbox.setChecked(
                    bool(preset["strict_mask_clipping"])
                )
            if hasattr(self, "force_torch_checkbox") and "force_torch" in preset:
                self.force_torch_checkbox.setChecked(bool(preset["force_torch"]))
            if hasattr(self, "lama_precision_combo") and "precision" in preset:
                self._set_combo_data(self.lama_precision_combo, preset["precision"])
            if hasattr(self, "kontext_backend_combo") and "kontext_backend" in preset:
                self._set_combo_data(
                    self.kontext_backend_combo, preset["kontext_backend"]
                )
            if (
                hasattr(self, "residual_threshold_spin")
                and "residual_diff_threshold" in preset
            ):
                self.residual_threshold_spin.setValue(
                    float(preset["residual_diff_threshold"])
                )
            if hasattr(self, "opencv_radius_spin") and "opencv_radius" in preset:
                self.opencv_radius_spin.setValue(float(preset["opencv_radius"]))
            if hasattr(self, "opencv_algorithm_combo") and "opencv_algorithm" in preset:
                self._set_combo_data(
                    self.opencv_algorithm_combo, preset["opencv_algorithm"]
                )
            if (
                hasattr(self, "editor_translation_source_combo")
                and "translation_input_source" in preset
            ):
                self._set_combo_data(
                    self.editor_translation_source_combo,
                    preset["translation_input_source"],
                )
            if hasattr(self, "show_help_checkbox") and "show_help" in preset:
                self.show_help_checkbox.setChecked(bool(preset["show_help"]))
            if hasattr(self, "show_inpaint_mask_checkbox"):
                self.show_inpaint_mask_checkbox.setChecked(
                    bool(preset["show_inpaint_mask"])
                )
            if hasattr(self, "show_restore_mask_checkbox"):
                self.show_restore_mask_checkbox.setChecked(
                    bool(preset.get("show_restore_mask", True))
                )
            if hasattr(self, "output_path_edit") and "custom_output_path" in preset:
                self.output_path_edit.setText(str(preset["custom_output_path"] or ""))
            if (
                hasattr(self, "overwrite_source_checkbox")
                and "overwrite_source_on_save" in preset
            ):
                self.overwrite_source_checkbox.setChecked(
                    bool(preset["overwrite_source_on_save"])
                )
        finally:
            self._syncing = previous_syncing
        self._apply_help_visibility()
        self._update_inpaint_option_visibility()
        if persist:
            self._persist_editor_control_settings()
            self._persist_output_settings()
            save_session(self.session_path, self.session)
        if show_status:
            self.status_label.setText(f"프리셋{preset_id} 설정을 적용했습니다.")
        self.canvas.update()

    def save_current_as_preset(self, preset_id: int) -> None:
        preset_id = int(preset_id)
        if preset_id not in range(1, 6):
            return
        presets = self.editor_settings.setdefault("presets", {})
        if not isinstance(presets, dict):
            presets = {}
            self.editor_settings["presets"] = presets
        presets[str(preset_id)] = self._current_preset_settings()
        self._persist_editor_control_settings()
        self._persist_output_settings()
        _save_editor_settings(self.editor_settings)
        save_session(self.session_path, self.session)
        self.status_label.setText(f"현재 설정값을 프리셋{preset_id}에 저장했습니다.")

    @staticmethod
    def _standalone_spin(
        minimum: int, maximum: int, value: int, *, step: int = 1
    ) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setValue(max(minimum, min(maximum, value)))
        return spin

    @staticmethod
    def _set_combo_data(combo: QComboBox, value: Any) -> None:
        index = combo.findData(value)
        if index < 0 and value:
            try:
                target = os.path.normcase(str(Path(str(value)).resolve()))
                for item_index in range(combo.count()):
                    data = combo.itemData(item_index)
                    if (
                        data
                        and os.path.normcase(str(Path(str(data)).resolve())) == target
                    ):
                        index = item_index
                        break
            except Exception:
                pass
        if index >= 0:
            combo.setCurrentIndex(index)

    @staticmethod
    def _preferred_font_file(paths: list[Path]) -> Optional[Path]:
        if not paths:
            return None

        def score(path: Path) -> tuple[int, int, str]:
            _family, style = _split_font_filename(path.stem)
            style_score = _font_style_sort_key(style)
            regular_priority = 0 if style in {"Regular", "Normal", "Roman"} or is_default_yoon_font(path) else 1
            return regular_priority, style_score[0], path.name.casefold()

        return sorted(paths, key=score)[0]

    @staticmethod
    def _font_files_under(path: Path) -> list[Path]:
        try:
            if any(part.casefold() == "_backup" for part in path.parts):
                return []
            if path.is_file() and path.suffix.lower() in SUPPORTED_FONT_SUFFIXES:
                return [path.resolve()]
            if path.is_dir():
                return sorted(
                    (
                        item.resolve()
                        for item in path.rglob("*")
                        if item.is_file()
                        and item.suffix.lower() in SUPPORTED_FONT_SUFFIXES
                        and all(part.casefold() != "_backup" for part in item.parts)
                    ),
                    key=lambda item: str(item).casefold(),
                )
        except Exception:
            pass
        return []

    def _default_font_choice(self) -> str:
        fonts_root = Path(__file__).resolve().parents[1] / "fonts"
        try:
            from ui import settings_manager

            saved_settings = settings_manager.get_saved_settings()
        except Exception:
            saved_settings = {}
        for key in (
            "font_pack",
            "batch_font_pack",
            "outside_text_osb_font_pack",
            "outside_text_osb_emphasis_font_pack",
        ):
            value = str(saved_settings.get(key) or "").strip()
            if not value:
                continue
            candidates = []
            candidate = Path(value)
            candidates.append(candidate)
            if not candidate.is_absolute():
                candidates.append(fonts_root / value)
            for path in candidates:
                selected = self._preferred_font_file(self._font_files_under(path))
                if selected is not None:
                    return str(selected)

        preferred = (
            fonts_root / "나눔고딕",
            fonts_root / "Nanum_Gothic",
            fonts_root / "Gowun_Dodum",
            fonts_root / "Noto_Serif_KR",
            fonts_root / "Komika Hand",
        )
        for path in preferred:
            selected = self._preferred_font_file(self._font_files_under(path))
            if selected is not None:
                return str(selected)
        selected = self._preferred_font_file(self._font_files_under(fonts_root))
        if selected is not None:
            return str(selected)
        return ""

    def _font_combo_target(self, value: Any) -> str:
        text = resolve_editor_font_path(value)
        if text:
            try:
                path = Path(text)
                if not path.is_absolute():
                    path = (Path(__file__).resolve().parents[1] / path).resolve()
                if "_backup" in (part.casefold() for part in path.parts):
                    font = self._font_file_for_render({"font_dir": str(path)})
                    return str(font) if font else self._default_font_choice()
                if path.is_file() and path.suffix.lower() in SUPPORTED_FONT_SUFFIXES:
                    return str(path.resolve())
                if path.is_dir():
                    selected = self._preferred_font_file(self._font_files_under(path))
                    if selected is not None:
                        return str(selected)
            except Exception:
                pass
        return self._default_font_choice()

    def _spin(self, minimum: int, maximum: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.valueChanged.connect(self.commit_region_form)
        return spin

    def _double_spin(self, minimum: float, maximum: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(1)
        spin.valueChanged.connect(self.commit_region_form)
        return spin

    def _register_font_descriptor(self, descriptor: dict[str, str]) -> None:
        path = str(descriptor.get("path") or "")
        family_key = str(descriptor.get("family_key") or "")
        if not path or not family_key:
            return
        normalized_path = os.path.normcase(str(Path(path).resolve()))
        if normalized_path in self._font_path_index:
            return
        family = self._font_catalog.setdefault(
            family_key,
            {
                "label": descriptor.get("family") or Path(path).stem,
                "items": [],
            },
        )
        family["items"].append(descriptor)
        self._font_path_index[normalized_path] = (family_key, path)

    def _rebuild_font_catalog(self, extra_target: Any = "") -> None:
        fonts_root = (Path(__file__).resolve().parents[1] / "fonts").resolve()
        self._font_catalog = {}
        self._font_path_index = {}
        descriptors = getattr(self, "_startup_font_descriptors", None)
        if descriptors is None:
            descriptors = (
                _font_descriptor(path, fonts_root) for path in self._font_files_under(fonts_root)
            )
        else:
            self._startup_font_descriptors = None
        for descriptor in descriptors:
            self._register_font_descriptor(descriptor)

        target = self._font_combo_target(extra_target)
        if target:
            target_path = Path(target)
            normalized = os.path.normcase(str(target_path.resolve()))
            if (
                normalized not in self._font_path_index
                and all(part.casefold() != "_backup" for part in target_path.parts)
                and target_path.is_file()
                and target_path.suffix.lower() in SUPPORTED_FONT_SUFFIXES
            ):
                self._register_font_descriptor(
                    _font_descriptor(target_path, fonts_root)
                )

        for family in self._font_catalog.values():
            family["items"].sort(
                key=lambda item: (
                    _font_style_sort_key(str(item.get("style") or "Regular")),
                    str(item.get("relative") or "").casefold(),
                )
            )

    def _populate_font_style_combo(
        self,
        family_key: Any,
        preferred_path: Any = "",
    ) -> str:
        family = self._font_catalog.get(str(family_key or ""), {})
        items = list(family.get("items") or [])
        preferred = self._font_combo_target(preferred_path) if preferred_path else ""
        normalized_preferred = (
            os.path.normcase(str(Path(preferred).resolve())) if preferred else ""
        )
        style_counts: dict[str, int] = {}
        for item in items:
            style_key = str(item.get("style") or "Regular").casefold()
            style_counts[style_key] = style_counts.get(style_key, 0) + 1

        selected_index = -1
        self.font_style_combo.blockSignals(True)
        try:
            self.font_style_combo.clear()
            for index, item in enumerate(items):
                style = str(item.get("style") or "Regular")
                label = style
                if style_counts.get(style.casefold(), 0) > 1:
                    label = f"{style} · {Path(str(item.get('path') or '')).name}"
                path = str(item.get("path") or "")
                self.font_style_combo.addItem(label, path)
                self.font_style_combo.setItemData(
                    index,
                    str(item.get("relative") or path),
                    Qt.ItemDataRole.ToolTipRole,
                )
                if (
                    normalized_preferred
                    and os.path.normcase(str(Path(path).resolve()))
                    == normalized_preferred
                ):
                    selected_index = index
            if selected_index < 0 and items:
                selected_index = min(
                    range(len(items)),
                    key=lambda index: (
                        0
                        if str(items[index].get("style") or "")
                        in {"Regular", "Normal", "Roman"}
                        or is_default_yoon_font(str(items[index].get("path") or ""))
                        else 1,
                        _font_style_sort_key(
                            str(items[index].get("style") or "Regular")
                        ),
                    ),
                )
            if selected_index >= 0:
                self.font_style_combo.setCurrentIndex(selected_index)
                self._update_font_preview()
                return str(self.font_style_combo.currentData() or "")
        finally:
            self.font_style_combo.blockSignals(False)
        self._update_font_preview()
        return ""

    def _select_font_target(self, value: Any) -> str:
        target = self._font_combo_target(value)
        if not target:
            self.font_style_combo.clear()
            return ""
        if "_backup" in (part.casefold() for part in Path(target).parts):
            with (
                QSignalBlocker(self.font_family_combo),
                QSignalBlocker(self.font_style_combo),
            ):
                self.font_family_combo.setCurrentIndex(-1)
                self.font_style_combo.clear()
            self._update_font_preview(target)
            return target
        normalized = os.path.normcase(str(Path(target).resolve()))
        indexed = self._font_path_index.get(normalized)
        if indexed is None:
            return ""
        family_key, indexed_path = indexed
        family_index = self.font_family_combo.findData(family_key)
        family_blocker = QSignalBlocker(self.font_family_combo)
        style_blocker = QSignalBlocker(self.font_style_combo)
        try:
            if family_index >= 0:
                self.font_family_combo.setCurrentIndex(family_index)
            return self._populate_font_style_combo(family_key, indexed_path)
        finally:
            del style_blocker
            del family_blocker

    def use_selected_tag_font(self) -> None:
        region = self.selected_region()
        if region is None or region.get("ai_image"):
            return
        from ui import settings_manager

        styles = settings_manager.get_saved_settings().get("tag_styles") or {}
        tag = region.get("render_tag")
        target = yamabuki_font({**region, "font_manual": False}, tag) or resolve_tag_font_path(tag, styles)
        if target is None:
            self.status_label.setText("이 태그의 기본 글꼴이 없거나 파일을 찾을 수 없습니다.")
            return
        self._push_history("태그 기본 글꼴 적용")
        region["font_manual"] = False
        region.setdefault("render", {})["font_dir"] = target
        self._mark_region_dirty(region)
        save_session(self.session_path, self.session)
        self.load_selected_region_to_form()
        self.schedule_exact_preview()
        self.status_label.setText(f"{region.get('render_tag')} 태그의 기본 글꼴을 적용했습니다.")

    def _work_speaker_for_region(self, region):
        if (
            region
            and region.get("type") == "speech_bubble"
            and not region.get("ai_image")
            and region.get("render_tag") in SPOKEN_TAGS
        ):
            return speaker_profile_for(self.session.get("editor_character_profile_name"))
        return None

    def _set_work_speaker(self, enabled) -> None:
        region = self.selected_region()
        speaker = self._work_speaker_for_region(region)
        if speaker is None:
            return
        history = f"{speaker.label} 화자 지정"
        self._push_history(history if enabled else f"{history} 해제")
        previous_font = yamabuki_font(region, region.get("render_tag"))
        if enabled:
            region["speaker_id"] = speaker.id
        else:
            region.pop("speaker_id", None)
        if speaker.id == YAMABUKI and region.get("font_manual") is False:
            from ui import settings_manager

            styles = settings_manager.get_saved_settings().get("tag_styles") or {}
            updated = apply_region_tag_font(region, styles)
            if not enabled and not updated and previous_font == region.get("render", {}).get("font_dir"):
                default_font = self._default_font_choice()
                if default_font:
                    region["render"]["font_dir"] = default_font
        self._mark_region_dirty(region)
        save_session(self.session_path, self.session)
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.schedule_exact_preview()

    def _on_font_family_changed(self, *_args) -> None:
        family_key = self.font_family_combo.currentData()
        if not family_key:
            return
        self._populate_font_style_combo(family_key)
        if not self._syncing:
            self._font_change_requested = True
            self.commit_region_form()

    def _on_font_style_changed(self, *_args) -> None:
        self._update_font_preview()
        if not self._syncing:
            self._font_change_requested = True
            self.commit_region_form()

    def _update_font_preview(self, path: str = "") -> None:
        if not hasattr(self, "font_preview_label"):
            return
        path = path or str(self.font_style_combo.currentData() or "")
        if not path or not Path(path).is_file():
            self.font_preview_label.setFont(QFont("Segoe UI", 13))
            self.font_preview_label.setStyleSheet(
                'font-family: "Segoe UI"; font-size: 13pt;'
            )
            self.font_preview_label.setToolTip("현재 선택한 글꼴 미리보기")
            return
        region = {"render": {"font_dir": path}}
        family = self._qfont_family_for_region(region)
        style = self._qfont_style_for_region(region, family)
        preview_size = max(1, round(15 * font_size_multiplier(path)))
        font = (
            QFontDatabase.font(family, style, preview_size)
            if style
            else QFont(family, preview_size)
        )
        font.setPointSize(preview_size)
        self.font_preview_label.setFont(font)
        safe_family = family.replace("\\", "\\\\").replace('"', '\\"')
        self.font_preview_label.setStyleSheet(
            f'font-family: "{safe_family}"; font-size: {preview_size}pt;'
        )
        self.font_preview_label.setToolTip(Path(path).name)

    def populate_font_combo(self) -> None:
        current = (
            self.font_style_combo.currentData() if self.font_style_combo.count() else ""
        )
        region = self.selected_region()
        if not current and region is not None:
            current = region.get("render", {}).get("font_dir", "")
        self._rebuild_font_catalog(current)

        self.font_family_combo.blockSignals(True)
        try:
            self.font_family_combo.clear()
            families = sorted(
                self._font_catalog.items(),
                key=lambda item: str(item[1].get("label") or "").casefold(),
            )
            for family_key, family in families:
                count = len(family.get("items") or [])
                self.font_family_combo.addItem(
                    f"{family.get('label') or family_key} ({count})",
                    family_key,
                )
            selected = self._select_font_target(current)
            if not selected and families:
                self.font_family_combo.setCurrentIndex(0)
                self._populate_font_style_combo(families[0][0])
        finally:
            self.font_family_combo.blockSignals(False)

    def _font_catalog_entry_for_region(
        self, region: dict[str, Any]
    ) -> Optional[tuple[str, dict[str, str]]]:
        target = self._font_combo_target(region.get("render", {}).get("font_dir", ""))
        if not target:
            return None
        indexed = self._font_path_index.get(
            os.path.normcase(str(Path(target).resolve()))
        )
        if indexed is None:
            return None
        family_key, indexed_path = indexed
        normalized = os.path.normcase(str(Path(indexed_path).resolve()))
        for item in self._font_catalog.get(family_key, {}).get("items", []):
            if (
                os.path.normcase(str(Path(str(item.get("path") or "")).resolve()))
                == normalized
            ):
                return family_key, item
        return None

    def show_bulk_format_dialog(self) -> None:
        if self._background_job_count > 0 or self._inpainting_running:
            QMessageBox.information(
                self,
                "작업 진행 중",
                "현재 작업이 끝난 뒤 일괄 서식을 적용해 주세요.",
            )
            return
        self.commit_region_form(mark_dirty=False)
        try:
            save_session(self.session_path, self.session)
        except Exception as exc:
            QMessageBox.critical(self, "세션 저장 실패", str(exc))
            return
        current_font = ""
        selected = self.selected_region()
        if selected is not None:
            current_font = str(selected.get("render", {}).get("font_dir") or "")
        self._rebuild_font_catalog(current_font)
        families = sorted(
            self._font_catalog.items(),
            key=lambda item: str(item[1].get("label") or "").casefold(),
        )
        if not families:
            QMessageBox.information(self, "글꼴 없음", "사용 가능한 글꼴이 없습니다.")
            return

        dialog = QDialog(self)
        dialog.setObjectName("BulkFormatDialog")
        dialog.setWindowTitle("폰트 및 서식 일괄 변경")
        dialog.setModal(True)
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        hint = QLabel(
            "선택한 적용 범위의 텍스트 영역에서 조건과 일치하는 항목만 변경합니다."
        )
        hint.setObjectName("BulkFormatHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        apply_all_images = QCheckBox(
            f"묶음 전체 이미지에 동시 적용 ({len(self.related_session_paths)}장)",
            dialog,
        )
        apply_all_images.setObjectName("BulkFormatAllImages")
        apply_all_images.setEnabled(len(self.related_session_paths) > 1)
        apply_all_images.setToolTip(
            "체크하면 현재 편집기 묶음에 연결된 모든 이미지에 같은 변경을 적용합니다."
        )
        layout.addWidget(apply_all_images)

        find_title = QLabel("찾을 서식")
        find_title.setObjectName("SectionTitle")
        layout.addWidget(find_title)
        find_grid = QGridLayout()
        find_grid.setHorizontalSpacing(10)
        find_grid.setVerticalSpacing(8)
        source_family = FontGridComboBox(dialog)
        source_style = ModernComboBox(dialog)
        find_grid.addWidget(QLabel("글꼴 가족"), 0, 0)
        find_grid.addWidget(source_family, 0, 1)
        find_grid.addWidget(QLabel("굵기/스타일"), 1, 0)
        find_grid.addWidget(source_style, 1, 1)
        find_grid.setColumnStretch(1, 1)
        layout.addLayout(find_grid)

        change_title = QLabel("바꿀 서식")
        change_title.setObjectName("SectionTitle")
        layout.addWidget(change_title)
        change_grid = QGridLayout()
        change_grid.setHorizontalSpacing(10)
        change_grid.setVerticalSpacing(8)
        target_family = FontGridComboBox(dialog)
        target_style = ModernComboBox(dialog)
        change_grid.addWidget(QLabel("글꼴 가족"), 0, 0)
        change_grid.addWidget(target_family, 0, 1)
        change_grid.addWidget(QLabel("굵기/스타일"), 1, 0)
        change_grid.addWidget(target_style, 1, 1)
        change_grid.setColumnStretch(1, 1)
        layout.addLayout(change_grid)

        for family_key, family in families:
            label = str(family.get("label") or family_key)
            count = len(family.get("items") or [])
            source_family.addItem(f"{label} ({count})", family_key)
            target_family.addItem(f"{label} ({count})", family_key)

        current_entry = (
            self._font_catalog_entry_for_region(selected)
            if selected is not None
            else None
        )
        initial_family_key = current_entry[0] if current_entry else families[0][0]
        source_index = source_family.findData(initial_family_key)
        target_index = target_family.findData(initial_family_key)
        source_family.setCurrentIndex(max(0, source_index))
        target_family.setCurrentIndex(max(0, target_index))

        adjust_title = QLabel("상대 조정")
        adjust_title.setObjectName("SectionTitle")
        layout.addWidget(adjust_title)
        adjust_grid = QGridLayout()
        adjust_grid.setHorizontalSpacing(10)
        adjust_grid.setVerticalSpacing(8)

        font_size_delta = QSpinBox(dialog)
        font_size_delta.setRange(-998, 998)
        font_size_delta.setSuffix(" px")
        line_spacing_delta = QDoubleSpinBox(dialog)
        line_spacing_delta.setRange(-3.8, 3.8)
        line_spacing_delta.setDecimals(1)
        line_spacing_delta.setSingleStep(0.1)
        padding_delta = QDoubleSpinBox(dialog)
        padding_delta.setRange(-80.0, 80.0)
        padding_delta.setDecimals(1)
        padding_delta.setSingleStep(0.5)
        padding_delta.setSuffix(" px")
        outline_delta = QDoubleSpinBox(dialog)
        outline_delta.setRange(-20.0, 20.0)
        outline_delta.setDecimals(1)
        outline_delta.setSingleStep(0.5)
        outline_delta.setSuffix(" px")
        for spin in (
            font_size_delta,
            line_spacing_delta,
            padding_delta,
            outline_delta,
        ):
            spin.setAlignment(Qt.AlignmentFlag.AlignRight)

            def update_sign(value: float, control=spin) -> None:
                control.setPrefix("+" if value > 0 else "")

            spin.valueChanged.connect(update_sign)

        adjust_grid.addWidget(QLabel("글자 크기"), 0, 0)
        adjust_grid.addWidget(font_size_delta, 0, 1)
        adjust_grid.addWidget(QLabel("줄 간격"), 0, 2)
        adjust_grid.addWidget(line_spacing_delta, 0, 3)
        adjust_grid.addWidget(QLabel("영역 여백"), 1, 0)
        adjust_grid.addWidget(padding_delta, 1, 1)
        adjust_grid.addWidget(QLabel("외곽선"), 1, 2)
        adjust_grid.addWidget(outline_delta, 1, 3)
        adjust_grid.setColumnStretch(1, 1)
        adjust_grid.setColumnStretch(3, 1)
        layout.addLayout(adjust_grid)

        summary = QLabel("")
        summary.setObjectName("BulkFormatSummary")
        layout.addWidget(summary)

        def populate_source_styles() -> None:
            family = self._font_catalog.get(str(source_family.currentData() or ""), {})
            previous = str(source_style.currentData() or "")
            blocker = QSignalBlocker(source_style)
            source_style.clear()
            source_style.addItem("전체 굵기/스타일", "")
            seen: set[str] = set()
            for item in family.get("items", []):
                style = str(item.get("style") or "Regular")
                key = style.casefold()
                if key not in seen:
                    seen.add(key)
                    source_style.addItem(style, style)
            index = source_style.findData(previous)
            source_style.setCurrentIndex(max(0, index))
            del blocker

        def populate_target_styles() -> None:
            family = self._font_catalog.get(str(target_family.currentData() or ""), {})
            blocker = QSignalBlocker(target_style)
            target_style.clear()
            target_style.addItem("가능하면 기존 굵기 유지", "")
            style_counts: dict[str, int] = {}
            for item in family.get("items", []):
                key = str(item.get("style") or "Regular").casefold()
                style_counts[key] = style_counts.get(key, 0) + 1
            for item in family.get("items", []):
                style = str(item.get("style") or "Regular")
                label = style
                if style_counts.get(style.casefold(), 0) > 1:
                    label = f"{style} · {Path(str(item.get('path') or '')).name}"
                target_style.addItem(label, str(item.get("path") or ""))
            target_style.setCurrentIndex(0)
            del blocker

        current_session_key = os.path.normcase(str(self.session_path.resolve()))
        cached_sessions: dict[str, dict[str, Any]] = {
            current_session_key: self.session
        }

        def target_sessions() -> tuple[
            list[tuple[Path, dict[str, Any]]], list[tuple[Path, Exception]]
        ]:
            paths = (
                self.related_session_paths
                if apply_all_images.isChecked()
                else [self.session_path]
            )
            sessions: list[tuple[Path, dict[str, Any]]] = []
            errors: list[tuple[Path, Exception]] = []
            for path in paths:
                resolved = Path(path).resolve()
                key = os.path.normcase(str(resolved))
                try:
                    session = cached_sessions.get(key)
                    if session is None:
                        session = load_session(resolved)
                        cached_sessions[key] = session
                    sessions.append((resolved, session))
                except Exception as exc:
                    errors.append((resolved, exc))
            return sessions, errors

        def matching_regions(
            session: dict[str, Any],
        ) -> list[tuple[int, dict[str, Any], dict[str, str]]]:
            family_key = str(source_family.currentData() or "")
            style_filter = str(source_style.currentData() or "").casefold()
            matches = []
            for index, region in enumerate(session.get("regions", [])):
                entry = self._font_catalog_entry_for_region(region)
                if entry is None or entry[0] != family_key:
                    continue
                item = entry[1]
                if (
                    style_filter
                    and str(item.get("style") or "Regular").casefold() != style_filter
                ):
                    continue
                matches.append((index, region, item))
            return matches

        def matched_sessions() -> tuple[
            list[
                tuple[
                    Path,
                    dict[str, Any],
                    list[tuple[int, dict[str, Any], dict[str, str]]],
                ]
            ],
            list[tuple[Path, Exception]],
        ]:
            sessions, errors = target_sessions()
            return [
                (path, session, matching_regions(session))
                for path, session in sessions
            ], errors

        def update_summary() -> None:
            sessions, errors = matched_sessions()
            count = sum(len(matches) for _path, _session, matches in sessions)
            if apply_all_images.isChecked():
                matched_image_count = sum(bool(matches) for _p, _s, matches in sessions)
                text = (
                    f"전체 {len(self.related_session_paths)}장 중 "
                    f"{matched_image_count}개 이미지 · {count}개 텍스트 영역이 일치합니다."
                )
            else:
                text = f"현재 이미지에서 {count}개 텍스트 영역이 일치합니다."
            if errors:
                text += f" · {len(errors)}개 세션 읽기 실패"
            summary.setText(text)

        source_family.currentIndexChanged.connect(
            lambda _index: (populate_source_styles(), update_summary())
        )
        source_style.currentIndexChanged.connect(lambda _index: update_summary())
        apply_all_images.toggled.connect(lambda _checked: update_summary())
        target_family.currentIndexChanged.connect(
            lambda _index: populate_target_styles()
        )
        populate_source_styles()
        populate_target_styles()
        update_summary()

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        cancel_button = QPushButton("취소", dialog)
        apply_button = QPushButton("일괄 적용", dialog)
        apply_button.setProperty("dialogRole", "primary")
        cancel_button.clicked.connect(dialog.reject)

        def accept_if_matched() -> None:
            sessions, errors = matched_sessions()
            if errors:
                QMessageBox.critical(
                    dialog,
                    "세션 읽기 실패",
                    "묶음 전체를 읽지 못해 적용을 중단했습니다.\n"
                    + "\n".join(f"{path.name}: {error}" for path, error in errors[:5]),
                )
                return
            if not any(matches for _path, _session, matches in sessions):
                QMessageBox.information(
                    dialog,
                    "일치 항목 없음",
                    "선택한 글꼴과 일치하는 텍스트 영역이 없습니다.",
                )
                return
            dialog.accept()

        apply_button.clicked.connect(accept_if_matched)
        button_row.addWidget(cancel_button)
        button_row.addWidget(apply_button)
        layout.addLayout(button_row)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        sessions, errors = matched_sessions()
        if errors:
            QMessageBox.critical(
                self,
                "세션 읽기 실패",
                "묶음 전체를 읽지 못해 적용을 중단했습니다.",
            )
            return
        target_items = list(
            self._font_catalog.get(str(target_family.currentData() or ""), {}).get(
                "items", []
            )
        )
        forced_target_path = str(target_style.currentData() or "")
        prepared_sessions: list[tuple[Path, dict[str, Any], set[str]]] = []
        changed_count = 0
        for path, session, matches in sessions:
            prepared = copy.deepcopy(session)
            dirty_ids = {
                str(region_id)
                for region_id in prepared.get("editor_dirty_region_ids", []) or []
                if str(region_id)
            }
            session_changed = False
            for index, _region, source_item in matches:
                target_item = None
                if forced_target_path:
                    target_item = next(
                        (
                            item
                            for item in target_items
                            if os.path.normcase(str(item.get("path") or ""))
                            == os.path.normcase(forced_target_path)
                        ),
                        None,
                    )
                else:
                    source_style_name = str(source_item.get("style") or "Regular")
                    target_item = next(
                        (
                            item
                            for item in target_items
                            if str(item.get("style") or "Regular").casefold()
                            == source_style_name.casefold()
                        ),
                        None,
                    )
                if target_item is None and target_items:
                    target_item = min(
                        target_items,
                        key=lambda item: (
                            0 if is_default_yoon_font(str(item.get("path") or "")) else 1,
                            _font_style_sort_key(str(item.get("style") or "Regular")),
                        ),
                    )
                if target_item is None:
                    continue
                region = prepared.get("regions", [])[index]
                changed = _apply_region_format_adjustments(
                    prepared,
                    region,
                    index + 1,
                    font_path=str(target_item.get("path") or ""),
                    font_size_delta=font_size_delta.value(),
                    line_spacing_delta=line_spacing_delta.value(),
                    padding_delta=padding_delta.value(),
                    outline_delta=outline_delta.value(),
                )
                if not changed:
                    continue
                session_changed = True
                changed_count += 1
                region_id = str(region.get("id") or "")
                if region_id:
                    dirty_ids.add(region_id)
            if session_changed:
                prepared["editor_dirty_region_ids"] = sorted(dirty_ids)
                prepared_sessions.append((path, prepared, dirty_ids))

        if changed_count == 0:
            QMessageBox.information(
                self,
                "변경 사항 없음",
                "선택한 조건과 조정값으로 달라지는 항목이 없습니다.",
            )
            return

        all_images = apply_all_images.isChecked()
        history_label = "묶음 일괄 서식 변경" if all_images else "일괄 서식 변경"
        try:
            self._push_history(
                history_label,
                include_related_sessions=all_images,
            )
        except Exception as exc:
            QMessageBox.critical(self, "일괄 서식 실패", str(exc))
            return
        before_state = self.history[-1]
        try:
            for path, prepared, _dirty_ids in prepared_sessions:
                save_session(path, prepared)
        except Exception as exc:
            self.history.pop()
            try:
                self._restore_state(before_state)
            except Exception as restore_exc:
                exc = RuntimeError(f"{exc}\n변경 복구도 실패했습니다: {restore_exc}")
            self._refresh_history_menu()
            QMessageBox.critical(self, "일괄 서식 실패", str(exc))
            return

        for path, prepared, dirty_ids in prepared_sessions:
            if os.path.normcase(str(path.resolve())) == current_session_key:
                self.session = prepared
                self._dirty_region_ids = dirty_ids
                break
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.reload_page_preview()
        self.status_label.setText(
            f"일괄 서식 변경 완료: {len(prepared_sessions)}개 이미지 · "
            f"{changed_count}개 영역"
        )

    def update_zoom_display(self, scale: float) -> None:
        if hasattr(self, "zoom_label"):
            percent = max(2, min(800, int(round(float(scale) * 100.0))))
            text = f"{percent}%"
            if self.zoom_label.text() != text:
                self.zoom_label.setText(text)

    def update_canvas_scrollbars(
        self,
        horizontal_max: int,
        horizontal_value: int,
        vertical_max: int,
        vertical_value: int,
    ) -> None:
        if not hasattr(self, "canvas_horizontal_scrollbar"):
            return
        self._syncing_canvas_scrollbars = True
        try:
            horizontal = self.canvas_horizontal_scrollbar
            vertical = self.canvas_vertical_scrollbar
            horizontal.blockSignals(True)
            vertical.blockSignals(True)
            try:
                horizontal.setRange(0, max(0, int(horizontal_max)))
                horizontal.setPageStep(max(1, self.canvas.width()))
                horizontal.setValue(
                    max(0, min(horizontal.maximum(), int(horizontal_value)))
                )
                vertical.setRange(0, max(0, int(vertical_max)))
                vertical.setPageStep(max(1, self.canvas.height()))
                vertical.setValue(max(0, min(vertical.maximum(), int(vertical_value))))
                horizontal.setEnabled(horizontal.maximum() > 0)
                vertical.setEnabled(vertical.maximum() > 0)
            finally:
                horizontal.blockSignals(False)
                vertical.blockSignals(False)
        finally:
            self._syncing_canvas_scrollbars = False

    def _on_canvas_horizontal_scroll(self, value: int) -> None:
        if self._syncing_canvas_scrollbars or not hasattr(self, "canvas"):
            return
        self.canvas.set_scroll_position(horizontal_value=value)

    def _on_canvas_vertical_scroll(self, value: int) -> None:
        if self._syncing_canvas_scrollbars or not hasattr(self, "canvas"):
            return
        self.canvas.set_scroll_position(vertical_value=value)

    def zoom_in(self) -> None:
        if hasattr(self, "canvas"):
            self.canvas.zoom_at(
                QPointF(self.canvas.width() / 2.0, self.canvas.height() / 2.0),
                1.2,
            )

    def zoom_out(self) -> None:
        if hasattr(self, "canvas"):
            self.canvas.zoom_at(
                QPointF(self.canvas.width() / 2.0, self.canvas.height() / 2.0),
                1.0 / 1.2,
            )

    def zoom_fit(self) -> None:
        if hasattr(self, "canvas"):
            self.canvas.reset_view()

    def zoom_actual_size(self) -> None:
        if hasattr(self, "canvas"):
            self.canvas.set_absolute_scale(1.0)

    def _sync_tool_context(self, tool: str) -> None:
        if not hasattr(self, "inspector_sections"):
            return
        contexts = {
            "select": (0, None),
            "textbox": (0, 0),
            "inpaint_brush": (1, 1),
            "inpaint_eraser": (1, 1),
            "paint_brush": (1, 3),
            "paint_eraser": (1, 3),
            "restore_brush": (1, 4),
            "restore_eraser": (1, 4),
            "text_cover_brush": (1, 4),
            "text_cover_eraser": (1, 4),
            "pan": (None, None),
        }
        section_index, settings_index = contexts.get(tool, (None, None))
        if section_index is not None:
            self.inspector_sections.setCurrentIndex(section_index)
        if settings_index is not None:
            self.settings_tabs.setCurrentIndex(settings_index)
        self.paint_color_toolbar_button.setVisible(tool == "paint_brush")

    def _sync_inspector_page_size(self, index: int) -> None:
        self.inspector_sections.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred,
        )
        current_page = self.inspector_sections.widget(index)
        if current_page is not None:
            current_page.updateGeometry()
            tab_bar = self.inspector_sections.tabBar()
            tab_height = tab_bar.sizeHint().height() if not tab_bar.isHidden() else 0
            self.inspector_sections.setMinimumHeight(
                current_page.sizeHint().height() + tab_height + 4
            )
            margins = self.inspector_panel.layout().contentsMargins()
            self.inspector_panel.setMinimumHeight(
                self.inspector_sections.minimumHeight()
                + margins.top()
                + margins.bottom()
            )
        self.inspector_sections.updateGeometry()

    def set_tool(self, tool: str) -> None:
        for key, action in self.tool_actions.items():
            action.setChecked(key == tool)
        if hasattr(self, "pan_tool_button"):
            self.pan_tool_button.blockSignals(True)
            self.pan_tool_button.setChecked(tool == "pan")
            self.pan_tool_button.blockSignals(False)
        self.canvas.set_tool(tool)
        self._sync_tool_context(tool)
        tool_label = "화면 이동" if tool == "pan" else TOOLS.get(tool, tool)
        if tool == "pan":
            self.status_label.setText(
                "화면 이동: 이미지 위에서 왼쪽 마우스로 드래그하거나 스크롤바를 사용하세요."
            )
        else:
            self.status_label.setText(f"선택한 도구: {tool_label}")

    def _set_render_status(self, state: str) -> None:
        label, tooltip = {
            "pending": (
                "렌더 대기",
                "변경 사항이 정밀 미리보기에 반영되기를 기다리고 있습니다.",
            ),
            "running": (
                "렌더링 중",
                "현재 변경 사항을 실제 출력과 같은 방식으로 렌더링하고 있습니다.",
            ),
            "error": (
                "렌더 실패",
                "정밀 미리보기에 실패했습니다. 아래 상태 메시지를 확인하세요.",
            ),
            "ready": (
                "렌더 최신",
                "현재 화면에 최신 정밀 렌더링 결과가 반영되었습니다.",
            ),
        }.get(state, ("렌더 상태", "정밀 미리보기 상태입니다."))
        self.render_status_label.setText(label)
        self.render_status_widget.setToolTip(tooltip)
        self.render_status_dot.setProperty("renderState", state)
        self.render_status_dot.style().unpolish(self.render_status_dot)
        self.render_status_dot.style().polish(self.render_status_dot)
        self.render_status_dot.update()

    def schedule_exact_preview(self) -> None:
        self._preview_request_serial += 1
        self._set_render_status("pending")
        if self._preview_running:
            self._preview_pending = True
        self._preview_timer.start()

    def refresh_exact_preview(self) -> None:
        if self._preview_running:
            self._preview_pending = True
            return
        request_serial = self._preview_request_serial
        preview_session = copy.deepcopy(self.session)
        signals = TaskSignals()
        self._task_signals.append(signals)
        self._preview_running = True
        self._preview_pending = False
        self._set_render_status("running")

        def _finish_preview() -> None:
            self._preview_running = False
            if signals in self._task_signals:
                self._task_signals.remove(signals)
            if getattr(self, "_completed_preview_serial", None) == self._preview_request_serial:
                return
            if self._preview_pending or request_serial != self._preview_request_serial:
                self._preview_pending = False
                self._set_render_status("pending")
                self._preview_timer.start(40)

        def _success(result: object) -> None:
            try:
                image, errors = result
                if request_serial != self._preview_request_serial:
                    return
                self.displaying_rendered_result = True
                self.display_image = image.convert("RGBA")
                self.display_qimage = _pil_to_qimage(self.display_image)
                self.image_size = self.display_image.size
                self.canvas.update()
                self._set_render_status("ready")
                if errors:
                    self.status_label.setText(
                        "일부 영역 미리보기 렌더링 경고:\n" + "\n".join(errors[:3])
                    )
            finally:
                _finish_preview()

        def _failure(message: str) -> None:
            try:
                if request_serial == self._preview_request_serial:
                    self._set_render_status("error")
                    self.status_label.setText(
                        "미리보기 렌더링 실패:\n" + message.splitlines()[-1]
                    )
            finally:
                _finish_preview()

        signals.finished.connect(_success)
        signals.failed.connect(_failure)

        def _worker() -> None:
            try:
                signals.finished.emit(render_session_image(preview_session))
            except Exception:
                signals.failed.emit(traceback.format_exc())

        threading.Thread(target=_worker, daemon=True).start()

    def _run_background(
        self,
        task,
        on_success,
        *,
        working_message: str,
        on_failure=None,
        on_progress=None,
    ) -> None:
        signals = TaskSignals()
        self._task_signals.append(signals)
        self._background_job_count += 1
        if hasattr(self, "session_list"):
            self.session_list.setEnabled(False)
        signals.finished.connect(on_success)
        if on_progress is not None:
            signals.progress.connect(on_progress)
        if on_failure is not None:
            signals.failed.connect(on_failure)
        signals.failed.connect(
            lambda message: QMessageBox.critical(self, "작업 실패", message)
        )
        signals.failed.connect(lambda message: self.status_label.setText(message))

        def _cleanup(*_args) -> None:
            if signals in self._task_signals:
                self._task_signals.remove(signals)
            self._background_job_count = max(0, self._background_job_count - 1)
            if hasattr(self, "session_list"):
                self.session_list.setEnabled(self._background_job_count == 0)

        signals.finished.connect(_cleanup)
        signals.failed.connect(_cleanup)
        self.status_label.setText(working_message)

        def _worker() -> None:
            try:
                result = (
                    task(signals.progress.emit) if on_progress is not None else task()
                )
                signals.finished.emit(result)
            except Exception:
                signals.failed.emit(traceback.format_exc())

        threading.Thread(target=_worker, daemon=True).start()

    def _on_brush_size_changed(self, value: int) -> None:
        self.mask_brush_size = int(value)
        self.canvas.update()

    def _on_paint_brush_size_changed(self, value: int) -> None:
        self.paint_brush_size = int(value)
        self.canvas.update()

    def brush_size_for_tool(self, tool: str) -> int:
        return (
            self.paint_brush_size
            if tool in {"paint_brush", "paint_eraser"}
            else self.mask_brush_size
        )

    def _on_region_combo_changed(self, index: int) -> None:
        if self._syncing:
            return
        if index < 0:
            self.set_selected_index(None)
        else:
            self.set_selected_index(index)

    def region_at(self, index: Optional[int]) -> Optional[dict[str, Any]]:
        if index is None:
            return None
        regions = self.session.get("regions", [])
        if 0 <= index < len(regions):
            return regions[index]
        return None

    def selected_region(self) -> Optional[dict[str, Any]]:
        return self.region_at(self.selected_index)

    @staticmethod
    def _region_effective_vertical_stack(region: dict[str, Any]) -> bool:
        orientation = str(region.get("resolved_orientation") or "").lower()
        if orientation in {"vertical", "horizontal"}:
            return orientation == "vertical"
        if bool(region.get("vertical_stack", False)):
            return True
        baseline = region.get("render_baseline")
        if isinstance(baseline, dict):
            return str(baseline.get("resolved_orientation") or "").lower() == "vertical"
        return False

    def set_selected_index(self, index: Optional[int]) -> None:
        self.selected_index = index
        self._syncing = True
        try:
            self.region_combo.setCurrentIndex(index if index is not None else -1)
        finally:
            self._syncing = False
        self.load_selected_region_to_form()
        self.canvas.update()

    def keyPressEvent(self, event) -> None:
        if self.handle_editor_key_event(event):
            return
        super().keyPressEvent(event)

    def handle_editor_key_event(self, event) -> bool:
        if (
            event.key() == Qt.Key.Key_Space
            and self.focusWidget() is self.canvas
            and self.canvas.tool == "inpaint_brush"
        ):
            modifiers = event.modifiers()
            if modifiers in (
                Qt.KeyboardModifier.NoModifier,
                Qt.KeyboardModifier.ShiftModifier,
            ):
                if not event.isAutoRepeat() and not self.canvas.stroke_points:
                    if modifiers == Qt.KeyboardModifier.ShiftModifier:
                        self.clear_inpaint_mask()
                    else:
                        self.run_inpainting_task()
                event.accept()
                return True

        if event.key() in {Qt.Key.Key_Delete, Qt.Key.Key_Backspace}:
            focus = self.focusWidget()
            if isinstance(focus, (QTextEdit, QLineEdit)):
                return False
            if (
                focus is self.canvas
                and self.canvas.tool == "select"
                and self.selected_region() is not None
            ):
                self.delete_selected_region()
                event.accept()
                return True

        arrow_deltas = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        if (
            event.key() in arrow_deltas
            and self.focusWidget() is self.canvas
            and self.canvas.tool == "select"
            and self.selected_region() is not None
            and not (
                event.modifiers()
                & (
                    Qt.KeyboardModifier.ControlModifier
                    | Qt.KeyboardModifier.AltModifier
                )
            )
        ):
            dx, dy = arrow_deltas[event.key()]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self.move_selected_region(dx * step, dy * step)
            event.accept()
            return True
        return False

    def move_selected_region(self, dx: float, dy: float) -> None:
        region = self.selected_region()
        if region is None or region.get("ai_image"):
            return
        self._push_history("텍스트 박스 이동")
        x1, y1, x2, y2 = _bbox(region)
        box_width = x2 - x1
        box_height = y2 - y1
        image_width, image_height = self.image_size
        new_x1 = max(0.0, min(float(image_width) - box_width, x1 + float(dx)))
        new_y1 = max(0.0, min(float(image_height) - box_height, y1 + float(dy)))
        region["bbox"] = [
            new_x1,
            new_y1,
            new_x1 + box_width,
            new_y1 + box_height,
        ]
        self._mark_region_dirty(region)
        self.load_selected_region_to_form()
        self.canvas.update()
        self.schedule_exact_preview()
        self.status_label.setText(
            f"텍스트 박스를 이동했습니다: X {int(round(new_x1))}, Y {int(round(new_y1))}"
        )

    @staticmethod
    def _ai_sfx_region_stamp(region):
        return (str(region.get("id")), tuple(region.get("bbox") or []),
                str(region.get("source_text") or ""), str(region.get("translation") or ""),
                (region.get("ai_image") or {}).get("id"), region.get("ai_sfx_wording"))

    @staticmethod
    def _translation_reroll_stamp(region):
        return (str(region.get("id")), str(region.get("source_text") or ""),
                str(region.get("translation") or ""), bool(region.get("ai_image")),
                region.get("speaker_id"))

    def _ai_job_metadata(self, kind, region):
        stamp = self._ai_sfx_region_stamp if kind == "sfx" else self._translation_reroll_stamp
        page = Path(self.session.get("source_image_path") or self.session_path).stem
        return {"session_path": str(self.session_path.resolve()), "stamp": stamp(region),
                "region_index": self.selected_index,
                "target": f"{'AI 식자' if kind == 'sfx' else '재번역'} · {page} · {self.selected_index + 1}번 영역"}

    def _selected_ai_draft(self, kind):
        region = self.selected_region()
        if not region:
            return None
        stamp = self._ai_sfx_region_stamp if kind == "sfx" else self._translation_reroll_stamp
        for job in reversed(list(self._ai_jobs.jobs.values())):
            if (job["kind"] == kind and job["state"] in {"ready", "stale"}
                    and job["session_path"] == str(self.session_path.resolve())
                    and job["stamp"] == stamp(region)):
                return job.get("draft")
        return None

    def _ai_sfx_draft_is_current(self, draft=None):
        from advanced_editor.ai_jobs import artwork_digest

        draft = draft or self._ai_sfx_draft
        region = self.selected_region()
        if not (draft and region and str(self.session_path.resolve()) == draft["session_path"]
                and self._ai_sfx_region_stamp(region) == draft["stamp"]):
            return False
        if "background_box" in draft:
            return artwork_digest(render_session_background(self.session), draft["background_box"]) == draft["background_digest"]
        return draft.get("preview_serial", self._preview_request_serial) == self._preview_request_serial

    def _translation_reroll_draft_is_current(self, draft=None):
        draft = draft or self._translation_reroll_draft
        region = self.selected_region()
        return bool(draft and region and not region.get("ai_image")
            and str(self.session_path.resolve()) == draft["session_path"]
            and self._translation_reroll_stamp(region) == draft["stamp"])

    def _sync_ai_sfx_controls(self):
        if not hasattr(self, "ai_sfx_button"):
            return
        region = self.selected_region()
        image_region = bool(region and region.get("ai_image"))
        idle = not self._inpainting_running and not self._export_running
        self.ai_sfx_button.setEnabled(bool(region and idle and not self._ai_jobs.active_for(
            "sfx", self._ai_job_metadata("sfx", region))))
        self.translation_reroll_button.setEnabled(bool(region and not image_region and idle
            and str(region.get("source_text") or "").strip() and not self._ai_jobs.active_for(
                "translation", self._ai_job_metadata("translation", region))))
        self.enabled_checkbox.setText("식자 표시" if image_region else "영역 렌더링")
        self.enabled_checkbox.setToolTip("켜면 AI 식자 결과, 끄면 일본어 원본을 표시합니다." if image_region
                                       else "선택한 텍스트 영역을 결과 이미지에 렌더링합니다.")
        pending = any(job["state"] in {"queued", "running"} for job in self._ai_jobs.jobs.values())
        if pending and not self._ai_sfx_timer.isActive():
            self._ai_sfx_timer.start()
        elif not pending:
            self._ai_sfx_timer.stop()
        if hasattr(self, "ai_job_feedback"):
            self.ai_lettering_activity.set_active(any(
                job["kind"] == "sfx" and job["state"] == "running"
                for job in self._ai_jobs.jobs.values()
            ))
            ready = image_region or self._selected_ai_draft("sfx") or self._selected_ai_draft("translation")
            self.ai_job_feedback.set_jobs(self._ai_jobs.jobs, self._ai_jobs.concurrency, ready=bool(ready))

    def _show_lettering_history(self):
        from advanced_editor.storage_dialog import StorageDialog

        self.ai_job_feedback.popup.hide()
        dialog = StorageDialog(self, editor=self, history=True)
        dialog.exec()
        if (dialog.draft or dialog.open_path) and (self._inpainting_running or self._export_running or self._background_job_count):
            QMessageBox.information(self, "작업 진행 중", "진행 중인 편집이 끝나면 기록을 다시 열어 주세요.")
            return
        if dialog.draft:
            self._preview_history_draft(dialog.draft)
        elif dialog.open_path and dialog.open_path != self.session_path:
            self._switch_editor_session(dialog.open_path)

    def _preview_history_draft(self, draft):
        from advanced_editor.ai_sfx_preview import SfxPreviewDialog

        current = self._focus_ai_job_target(draft, "sfx") and self._ai_sfx_draft_is_current(draft)
        patch = dict(draft["patch"])
        if not current:
            patch["warning"] = "영역·문구·배경이 달라져 비교만 할 수 있습니다."
        dialog = SfxPreviewDialog(patch, (lambda: self._apply_ai_sfx_draft(draft)) if current else None, self)
        dialog.exec()

    def _set_ai_concurrency(self, value):
        self.editor_settings["ai_sfx_concurrency"] = int(value)
        _save_editor_settings(self.editor_settings)
        self._ai_jobs.set_concurrency(value)

    def _submit_ai_job(self, kind, metadata, run):
        if not self._ai_jobs.submit(kind, metadata, run):
            return False
        page = metadata["session_path"]
        if page not in self._ai_session_paths:
            _write_lifecycle_log(f"AI job uses session={page}")
            self._ai_session_paths.add(page)
        return True

    def _ai_job_finished(self, job_id):
        job = self._ai_jobs.jobs[job_id]
        if job["state"] != "ready":
            return
        result = job["result"]
        draft = {key: job[key] for key in ("job_id", "session_path", "stamp", "region_index",
                 "target", "style", "request", "current", "background_box", "background_digest") if key in job}
        if job["kind"] == "translation":
            text, _ = self._clean_editor_translation(result.get("text") or "")
            if not text.strip():
                job["state"], job["stage"] = "error", "번역 응답에 적용할 문장이 없습니다."
                return
            draft.update(result, text=text)
        else:
            draft["patch"] = result["patch"]
        job["draft"] = draft

    def _focus_ai_job_target(self, draft, kind):
        self.commit_region_form(mark_dirty=False)
        target = Path(draft["session_path"])
        if self.session_path.resolve() != target.resolve():
            self._switch_editor_session(target)
            if self.session_path.resolve() != target.resolve():
                return False
        stamp = self._ai_sfx_region_stamp if kind == "sfx" else self._translation_reroll_stamp
        regions = self.session.get("regions", [])
        matches = [index for index, region in enumerate(regions) if stamp(region) == draft["stamp"]]
        index = draft.get("region_index")
        if index not in matches:
            index = matches[0] if len(matches) == 1 else None
        if index is None and draft.get("job_id"):
            applied = self._ai_jobs.jobs.get(draft["job_id"], {}).get("applied_stamp")
            matches = [i for i, region in enumerate(regions) if applied and stamp(region) == applied]
            index = matches[0] if len(matches) == 1 else None
        if index is None and kind == "sfx":
            image_id = ((draft.get("patch") or {}).get("ai_image") or {}).get("id")
            matches = [i for i, region in enumerate(regions)
                       if image_id and (region.get("ai_image") or {}).get("id") == image_id]
            index = matches[0] if len(matches) == 1 else None
        if index is None:
            return False
        self.set_selected_index(index)
        return True

    def _open_ai_job_result(self, job_id=None):
        if job_id is None:
            for kind in ("sfx", "translation"):
                draft = self._selected_ai_draft(kind)
                if draft:
                    return self._open_ai_job_result(draft["job_id"])
            if (self.selected_region() or {}).get("ai_image"):
                self.show_ai_sfx_preview()
            else:
                self.ai_job_feedback._show_popup()
            return
        job = self._ai_jobs.jobs.get(job_id)
        if not job:
            return
        self.ai_job_feedback.popup.hide()
        preview = self._ai_previews.get(job_id)
        if preview is not None:
            try:
                if preview.isVisible():
                    preview.raise_()
                    preview.activateWindow()
                    return
            except RuntimeError:
                self._ai_previews.pop(job_id, None)
        result = job.get("result") or {}
        if result.get("error") and not result.get("failure_preview"):
            dialog = QDialog(self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.setWindowTitle("AI 작업 · 오류 확인")
            dialog.resize(520, 240)
            layout = QVBoxLayout(dialog)
            label = QLabel(job["target"])
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label)
            details = QTextEdit()
            details.setReadOnly(True)
            details.setPlainText(result["error"])
            layout.addWidget(details, 1)
            close = QPushButton("닫기")
            close.clicked.connect(dialog.close)
            layout.addWidget(close)
        elif result.get("failure_preview"):
            from advanced_editor.ai_sfx_preview import SfxPreviewDialog
            dialog = SfxPreviewDialog(result["failure_preview"], None, self)
        else:
            draft = job.get("draft")
            if not draft:
                return
            focused = self._focus_ai_job_target(draft, job["kind"])
            current = focused and (self._ai_sfx_draft_is_current(draft) if job["kind"] == "sfx"
                                   else self._translation_reroll_draft_is_current(draft))
            if job["state"] != "applied" or current:
                job["state"] = "ready" if current else "stale"
                job["stage"] = "결과 준비됨 · 비교 후 적용" if current else "요청 후 영역·배경이 바뀌었습니다. 결과 확인만 가능합니다."
            if job["kind"] == "sfx":
                from advanced_editor.ai_sfx_preview import SfxPreviewDialog
                patch = dict(draft["patch"])
                if not current:
                    patch["warning"] = job["stage"]
                dialog = SfxPreviewDialog(patch, (lambda: self._apply_ai_sfx_draft(draft)) if current else None, self)
                self._ai_sfx_draft = draft
            else:
                from advanced_editor.translation_reroll_preview import (
                    TranslationRerollPreview,
                )
                view = {**draft, "readonly_reason": "" if current else job["stage"]}
                dialog = TranslationRerollPreview(view,
                    (lambda value: self._apply_translation_reroll(draft, value)) if current else None,
                    (lambda: self._retry_ai_job(draft, "translation")) if focused else None, self)
                self._translation_reroll_draft = draft
        dialog.setWindowTitle(job["target"] + " · 결과 확인")
        self._ai_previews[job_id] = dialog
        dialog.show()
        self._sync_ai_sfx_controls()

    def _retry_ai_job(self, draft, kind):
        if not self._focus_ai_job_target(draft, kind):
            return False
        if kind == "sfx":
            return self.start_ai_sfx_generation()
        return self.start_translation_reroll(draft["style"], request=draft.get("request", ""))

    def open_translation_reroll(self):
        self.start_translation_reroll("natural")

    def request_translation_reroll(self):
        request, accepted = QInputDialog.getMultiLineText(
            self, "재번역 요청", "원하는 말투나 장면의 뉘앙스를 알려 주세요.\n예: 난처해서 얼버무리는 느낌으로, 존댓말은 유지해 줘")
        if accepted and request.strip():
            self.start_translation_reroll("request", request=request.strip())

    def start_translation_reroll(self, style="natural", *, request=""):
        if self._inpainting_running or self._export_running:
            return False
        self.commit_region_form(mark_dirty=False)
        region = self.selected_region()
        if not region or region.get("ai_image") or not str(region.get("source_text") or "").strip():
            self.status_label.setText("원문이 있는 텍스트 영역을 선택해 주세요. 원문이 없으면 OCR을 먼저 실행해 주세요.")
            return False
        from advanced_editor.translation_reroll import reroll_translation

        current = visible_editor_text(str(region.get("translation") or ""))
        metadata = {**self._ai_job_metadata("translation", region), "style": style, "request": request, "current": current}
        context = [{"source": str(item.get("source_text") or "")[:600],
                    "translation": visible_editor_text(str(item.get("translation") or ""))[:600]}
                   for item in self.session.get("regions", [])[max(0, self.selected_index - 2):self.selected_index + 3]
                   if item is not region and not item.get("ai_image") and item.get("source_text")]
        source, tag = str(region["source_text"]), str(region.get("render_tag") or "")
        translation_config = _build_translation_config({}, reroll=True)
        speaker_id = region.get("speaker_id")
        speaker = self._work_speaker_for_region(region) if speaker_id else None
        speaker_direction = speaker.voice if speaker and speaker_id == speaker.id else ""

        def run(cancel, progress):
            progress("번역 응답 대기")
            return reroll_translation(
                source, current, translation_config,
                style=style, request=request, context=context, tag=tag,
                speaker_direction=speaker_direction,
            )

        return self._submit_ai_job("translation", metadata, run)

    def _apply_translation_reroll(self, draft, value):
        if draft.get("job_id"):
            self._focus_ai_job_target(draft, "translation")
        if not value.strip() or not self._translation_reroll_draft_is_current(draft):
            self.status_label.setText("원문이나 현재 번역이 바뀌었습니다. 현재 영역에서 다시 제안받아 주세요.")
            return False
        self._apply_editor_translations([self.selected_index], [value],
            settings=dict(self.session.get("editor_translation_settings") or {}))
        if self._translation_reroll_draft is draft:
            self._translation_reroll_draft = None
        if draft.get("job_id"):
            self._ai_jobs.jobs[draft["job_id"]]["applied_stamp"] = self._translation_reroll_stamp(self.selected_region())
            self._ai_jobs.mark_applied(draft["job_id"])
        self._sync_ai_sfx_controls()
        self.status_label.setText("새 번역을 적용하고 저장했습니다. 실행 취소로 이전 문장으로 돌아갈 수 있습니다.")
        return True

    def _on_ai_sfx_wording_changed(self):
        if self._syncing:
            return
        region = self.selected_region()
        if region is None:
            return
        value = self.translation_edit.toPlainText()
        if region.get("ai_sfx_wording") == value:
            return
        if not self._translation_history_active:
            self._push_history("AI 식자 문구 수정")
            self._translation_history_active = True
        self._translation_history_timer.start()
        region["ai_sfx_wording"] = value
        save_session(self.session_path, self.session)
        self._sync_ai_sfx_controls()

    def start_ai_sfx_generation(self):
        if self._inpainting_running or self._export_running:
            return False
        self.commit_region_form(mark_dirty=False)
        region = self.selected_region()
        if region is None:
            return False
        if not region.get("ai_image"):
            wording = self.translation_edit.toPlainText()
            region["ai_sfx_wording"] = "" if wording == "새 텍스트" else wording
            save_session(self.session_path, self.session)
        from advanced_editor.lettering_history import attempt_directory, save_record
        from utils.endpoints.codex_image import GenerationCancelled
        from advanced_editor.ai_jobs import artwork_digest
        from advanced_editor.ai_sfx import generate_sfx_patch

        metadata = self._ai_job_metadata("sfx", region)
        if self._ai_jobs.active_for("sfx", metadata):
            return False
        assets = Path(self.session.get("assets_dir") or self.session_path.with_name(self.session_path.stem + "_assets"))
        directory = attempt_directory(self.session_path, assets)
        session_copy, region_copy = copy.deepcopy(self.session), copy.deepcopy(region)
        current_page = render_session_background(session_copy)
        metadata["background_box"] = [round(v) for v in region["bbox"]]
        metadata["background_digest"] = artwork_digest(current_page, metadata["background_box"])

        def run(cancel, progress):
            save_record(directory, metadata, "running")
            try:
                patch = generate_sfx_patch(session_copy, region_copy, directory, cancel,
                                           progress, current_page=current_page)
            except Exception as exc:
                save_record(directory, metadata, "cancelled" if isinstance(exc, GenerationCancelled) else "failed", error=str(exc))
                raise
            save_record(directory, metadata, "ready", patch=patch)
            return {"patch": patch}

        return self._submit_ai_job("sfx", metadata, run)

    def show_ai_sfx_preview(self):
        region = self.selected_region()
        if region and region.get("ai_image"):
            from advanced_editor.ai_sfx_preview import SfxPreviewDialog
            SfxPreviewDialog(region, None, self).show()

    def _apply_ai_sfx_draft(self, draft):
        if draft.get("job_id"):
            self._focus_ai_job_target(draft, "sfx")
        if not self._ai_sfx_draft_is_current(draft):
            self.status_label.setText("생성 후 영역·문구·영역 배경이 바뀌었습니다. 현재 영역으로 다시 생성해 주세요.")
            return False
        region = self.selected_region()
        patch = {k: copy.deepcopy(v) for k, v in draft["patch"].items() if k != "warning"}
        if self.session.get("assets_dir"):
            from advanced_editor.lettering_history import preserve_applied_files
            try:
                patch = preserve_applied_files(patch, Path(self.session["assets_dir"]))
            except (KeyError, OSError, ValueError) as exc:
                self.status_label.setText(f"식자 파일을 저장할 수 없습니다. {exc}")
                return False
        self._push_history("AI 효과음 식자 적용")
        for key in ("ai_background_path", "ai_lettering_path", "ai_erase_mask_path"):
            if key not in patch:
                region.pop(key, None)
        region.update(patch)
        region["enabled"] = True
        self._mark_region_dirty(region)
        save_session(self.session_path, self.session)
        if self._ai_sfx_draft is draft:
            self._ai_sfx_draft = None
        if draft.get("job_id"):
            self._ai_jobs.mark_applied(draft["job_id"])
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.reload_page_preview()
        self._sync_ai_sfx_controls()
        self.status_label.setText("AI 식자를 적용하고 저장했습니다. ‘식자 표시’를 끄면 원본이 표시됩니다.")
        return True

    def _on_translation_text_changed(self) -> None:
        if self.selected_region() and self.selected_region().get("ai_image"):
            self._on_ai_sfx_wording_changed()
            return
        if not self._syncing:
            if not self._translation_history_active:
                self._push_history("텍스트 수정")
                self._translation_history_active = True
            self._translation_history_timer.start()
        self.commit_region_form()

    def refresh_region_list(self) -> None:
        self._syncing = True
        try:
            self.region_combo.clear()
            for index, region in enumerate(self.session.get("regions", []), start=1):
                applied_wording = (region.get("ai_image") or {}).get("wording")
                text = (applied_wording or visible_editor_text(str(region.get("translation") or "")))
                text = text.replace("\n", " ").strip()
                if len(text) > 34:
                    text = text[:34] + "..."
                region_type = str(region.get("type") or "region")
                type_label = "AI 식자" if region.get("ai_image") else REGION_TYPE_LABELS.get(region_type, region_type)
                speaker = self._work_speaker_for_region(region)
                if speaker and region.get("speaker_id") == speaker.id:
                    type_label = speaker.label
                self.region_combo.addItem(
                    f"{index}. {type_label} | {text or '(비어 있음)'}"
                )
            if self.selected_index is not None:
                self.region_combo.setCurrentIndex(self.selected_index)
        finally:
            self._syncing = False

    def load_selected_region_to_form(self) -> None:
        region = self.selected_region()
        speaker = self._work_speaker_for_region(region)
        self.speaker_action.setVisible(speaker is not None)
        self.speaker_action.setChecked(bool(speaker and region.get("speaker_id") == speaker.id))
        if speaker:
            self.speaker_action.setText(f"화자 · {speaker.name}")
        self.region_combo.setToolTip(
            f"우클릭하여 {speaker.label} 화자를 지정하거나 해제할 수 있습니다." if speaker else ""
        )
        if hasattr(self, "duplicate_action"):
            self.duplicate_action.setEnabled(region is not None and not region.get("ai_image"))
        self._syncing = True
        self._font_change_requested = False
        try:
            enabled = region is not None and not region.get("ai_image")
            for widget in (
                self.translation_edit,
                self.source_edit,
                self.enabled_checkbox,
                self.vertical_checkbox,
                *self.metric_value_fields,
                self.transform_reset_button,
                self.swap_text_colors_button,
                self.font_color_button,
                self.stroke_color_button,
                self.font_family_combo,
                self.font_style_combo,
                self.alignment_control,
                *self.text_style_buttons.values(),
            ):
                widget.setEnabled(enabled)
            self.enabled_checkbox.setEnabled(region is not None)
            self.translation_edit.setEnabled(region is not None)
            self.translation_label.setText("다음 생성에 사용할 문구" if region and region.get("ai_image") else "편집할 텍스트")
            self.translation_edit.setToolTip("문구만 바꾸면 현재 이미지는 유지됩니다. 재생성 후 새 결과를 적용해 주세요." if region and region.get("ai_image")
                                             else "오른쪽 아래 모서리를 끌어 입력 상자 높이를 조절할 수 있습니다.")
            self._sync_ai_sfx_controls()
            if region is None:
                self.source_edit.setPlainText("")
                self.translation_edit.setPlainText("")
                return
            x1, y1, x2, y2 = _bbox(region)
            render = region.setdefault("render", {})
            self.source_edit.setPlainText(str(region.get("source_text") or ""))
            wording = region.get("ai_sfx_wording", region.get("translation")) if region.get("ai_image") else region.get("translation")
            self.translation_edit.setPlainText(str(wording or ""))
            self.enabled_checkbox.setChecked(bool(region.get("enabled", True)))
            if region.get("ai_image"):
                return
            self.vertical_checkbox.setChecked(
                self._region_effective_vertical_stack(region)
            )
            self.x_spin.setValue(int(round(x1)))
            self.y_spin.setValue(int(round(y1)))
            self.w_spin.setValue(max(1, int(round(x2 - x1))))
            self.h_spin.setValue(max(1, int(round(y2 - y1))))
            font_size = resolve_region_font_size(
                self.session,
                region,
                (self.selected_index or 0) + 1,
            )
            self.font_size_spin.setValue(font_size)
            self.rotation_spin.setValue(float(region.get("rotation_deg") or 0.0))
            scale_x, scale_y, skew_deg, perspective_y = _region_text_transform(region)
            self.transform_scale_x_spin.setValue(scale_x * 100.0)
            self.transform_scale_y_spin.setValue(scale_y * 100.0)
            self.transform_skew_spin.setValue(skew_deg)
            self.transform_perspective_spin.setValue(perspective_y * 100.0)
            spacing_value = (
                render.get("vertical_line_spacing_mult")
                if region.get("vertical_stack", False)
                and render.get("vertical_line_spacing_mult") is not None
                else render.get("line_spacing_mult")
            )
            self.line_spacing_spin.setValue(float(spacing_value or 1.0))
            self.padding_spin.setValue(float(render.get("padding_pixels") or 5.0))
            self.stroke_width_spin.setValue(float(render.get("outline_width") or 0.0))
            self._set_color_button(
                self.font_color_button, region.get("font_color") or "#000000"
            )
            self._set_color_button(
                self.stroke_color_button, _hex_from_qcolor(self._region_outline_color(region))
            )
            font_target = self._font_combo_target(render.get("font_dir") or "")
            self._select_font_target(font_target)
            self._set_alignment(render.get("text_alignment") or "center")
        finally:
            self._syncing = False

    def _set_alignment(self, value: str) -> None:
        self.alignment_buttons.get(value, self.alignment_buttons["center"]).setChecked(
            True
        )

    def _current_alignment(self) -> str:
        for value, button in self.alignment_buttons.items():
            if button.isChecked():
                return value
        return "center"

    def commit_region_form(self, *_args, mark_dirty: bool = True) -> None:
        if self._syncing:
            return
        region = self.selected_region()
        if region is None:
            return
        if region.get("ai_image"):
            enabled = self.enabled_checkbox.isChecked()
            if region.get("enabled", True) != enabled:
                self._push_history("AI 식자 켜기·끄기")
                region["enabled"] = enabled
                self._mark_region_dirty(region)
                save_session(self.session_path, self.session)
                self.reload_page_preview()
                self._sync_ai_sfx_controls()
            return
        x = float(self.x_spin.value())
        y = float(self.y_spin.value())
        w = float(self.w_spin.value())
        h = float(self.h_spin.value())
        region["translation"] = self.translation_edit.toPlainText()
        region["enabled"] = self.enabled_checkbox.isChecked()
        region["vertical_stack"] = self.vertical_checkbox.isChecked()
        region["resolved_orientation"] = (
            "vertical" if region["vertical_stack"] else "horizontal"
        )
        region["bbox"] = [x, y, x + w, y + h]
        region["rotation_deg"] = float(self.rotation_spin.value())
        render = region.setdefault("render", {})
        for key, value, default in (
            ("transform_scale_x", self.transform_scale_x_spin.value() / 100.0, 1.0),
            ("transform_scale_y", self.transform_scale_y_spin.value() / 100.0, 1.0),
            ("transform_skew_x_deg", self.transform_skew_spin.value(), 0.0),
            (
                "transform_perspective_y",
                self.transform_perspective_spin.value() / 100.0,
                0.0,
            ),
        ):
            if abs(float(value) - default) < 1e-6:
                render.pop(key, None)
            else:
                render[key] = float(value)
        set_region_font_size(region, int(self.font_size_spin.value()))
        line_spacing = float(self.line_spacing_spin.value())
        render["line_spacing_mult"] = line_spacing
        render["emphasis_line_spacing_mult"] = line_spacing
        render["vertical_line_spacing_mult"] = line_spacing
        render["vertical_emphasis_line_spacing_mult"] = line_spacing
        render["padding_pixels"] = float(self.padding_spin.value())
        render["outline_width"] = float(self.stroke_width_spin.value())
        render["text_alignment"] = self._current_alignment()
        if region["vertical_stack"]:
            render["auto_vertical_text"] = False
            render["compare_forced_vertical_layout"] = False
        else:
            render["auto_vertical_text"] = False
        selected_font = str(self.font_style_combo.currentData() or "")
        if self._font_change_requested and selected_font:
            render["font_dir"] = str(selected_font)
            region["font_manual"] = True
        self._font_change_requested = False
        if mark_dirty:
            self._mark_region_dirty(region)
        self.schedule_exact_preview()

    def reset_selected_text_transform(self) -> None:
        region = self.selected_region()
        if region is None:
            return
        self._push_history("텍스트 왜곡 초기화")
        render = region.setdefault("render", {})
        for key in (
            "transform_scale_x",
            "transform_scale_y",
            "transform_skew_x_deg",
            "transform_perspective_y",
        ):
            render.pop(key, None)
        self._mark_region_dirty(region)
        self.load_selected_region_to_form()
        self.canvas.update()
        self.schedule_exact_preview()

    def update_selected_bbox_from_drag(
        self,
        mode: str,
        start_bbox: list[float],
        start_point: QPointF,
        current_point: QPointF,
    ) -> None:
        region = self.selected_region()
        if region is None or region.get("ai_image"):
            return
        x1, y1, x2, y2 = start_bbox
        dx = current_point.x() - start_point.x()
        dy = current_point.y() - start_point.y()
        width, height = self.image_size
        if mode == "move":
            box_width = min(float(width), max(1.0, x2 - x1))
            box_height = min(float(height), max(1.0, y2 - y1))
            new_x1 = max(0.0, min(float(width) - box_width, x1 + dx))
            new_y1 = max(0.0, min(float(height) - box_height, y1 + dy))
            new_box = [
                new_x1,
                new_y1,
                new_x1 + box_width,
                new_y1 + box_height,
            ]
        else:
            new_box = [x1, y1, x2, y2]
            if "w" in mode:
                new_box[0] = min(x2 - 1, x1 + dx)
            if "e" in mode:
                new_box[2] = max(x1 + 1, x2 + dx)
            if "n" in mode:
                new_box[1] = min(y2 - 1, y1 + dy)
            if "s" in mode:
                new_box[3] = max(y1 + 1, y2 + dy)
            new_box[0] = max(0.0, min(float(width - 1), new_box[0]))
            new_box[1] = max(0.0, min(float(height - 1), new_box[1]))
            new_box[2] = max(new_box[0] + 1.0, min(float(width), new_box[2]))
            new_box[3] = max(new_box[1] + 1.0, min(float(height), new_box[3]))
        region["bbox"] = new_box
        self._mark_region_dirty(region)
        self.load_selected_region_to_form()

    def add_text_region(self) -> None:
        self._push_history("텍스트 영역 추가")
        self.commit_region_form(mark_dirty=False)
        save_session(self.session_path, self.session)
        session, region_id, _preview = add_region(self.session_path)
        self.session = session
        self.selected_index = max(0, len(self.session.get("regions", [])) - 1)
        self._mark_region_dirty(self.selected_region())
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.canvas.update()
        self.status_label.setText("텍스트 영역을 추가했습니다.")

    def duplicate_selected_region(self) -> None:
        if self.selected_region() is None or self.selected_region().get("ai_image"):
            return
        self.commit_region_form(mark_dirty=False)
        source = self.selected_region()
        if source is None:
            return
        self._push_history("텍스트 박스 복제")
        regions = self.session.setdefault("regions", [])
        existing_ids = {str(region.get("id") or "") for region in regions}
        next_number = len(regions) + 1
        while f"r{next_number:03d}" in existing_ids:
            next_number += 1

        duplicate = copy.deepcopy(source)
        duplicate.pop("render_baseline", None)
        for key in list(duplicate):
            if str(key).startswith("_editor_"):
                duplicate.pop(key, None)
        x1, y1, x2, y2 = _bbox(source)
        box_width, box_height = x2 - x1, y2 - y1
        image_width, image_height = self.image_size
        offset = 16.0
        new_x = x1 + offset if x2 + offset <= image_width else max(0.0, x1 - offset)
        new_y = y1 + offset if y2 + offset <= image_height else max(0.0, y1 - offset)
        duplicate.update(
            {
                "id": f"r{next_number:03d}",
                "label": f"{len(regions) + 1}. 복제한 텍스트",
                "bbox": [new_x, new_y, new_x + box_width, new_y + box_height],
                "original_bbox": [
                    new_x,
                    new_y,
                    new_x + box_width,
                    new_y + box_height,
                ],
                "mask_path": None,
                "use_mask": False,
            }
        )
        regions.append(duplicate)
        self.selected_index = len(regions) - 1
        self._mark_region_dirty(duplicate)
        save_session(self.session_path, self.session)
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.canvas.update()
        self.schedule_exact_preview()
        self.status_label.setText("텍스트 박스를 복제했습니다. (Ctrl+D)")

    def create_textbox_from_drag(self, start: QPointF, end: QPointF) -> None:
        x1, x2 = sorted([start.x(), end.x()])
        y1, y2 = sorted([start.y(), end.y()])
        if x2 - x1 < 8 or y2 - y1 < 8:
            return
        self.add_text_region()
        region = self.selected_region()
        if region is None:
            return
        region["bbox"] = [float(x1), float(y1), float(x2), float(y2)]
        region["translation"] = "새 텍스트"
        self._mark_region_dirty(region)
        self.load_selected_region_to_form()
        save_session(self.session_path, self.session)
        self.schedule_exact_preview()
        if self.auto_ocr_checkbox.isChecked():
            self.run_ocr_for_roi(region["bbox"], replace_selected=True)

    def _ocr_settings(self) -> dict[str, Any]:
        settings = {
            "auto_ocr": self.auto_ocr_checkbox.isChecked(),
            "detector": self.detector_combo.currentData(),
            "detector_confidence": float(self.detector_confidence_spin.value()),
            "merge_detected_boxes": (
                self.merge_detected_boxes_checkbox.isChecked()
                if hasattr(self, "merge_detected_boxes_checkbox")
                else True
            ),
            "ocr_model": self.ocr_model_combo.currentData(),
            "ocr_threshold": float(self.ocr_threshold_spin.value()),
            "huggingface_token": (
                self.hf_token_edit.text().strip()
                if hasattr(self, "hf_token_edit")
                else ""
            ),
        }
        self.session["ocr_settings"] = settings
        self._remember_settings("ocr", settings)
        return settings

    def _store_ocr_controls(self, *_args) -> None:
        if not self._syncing:
            self._ocr_settings()

    def run_ocr_for_selected_region(self) -> None:
        region = self.selected_region()
        if region and region.get("ai_image"):
            self.status_label.setText("AI 식자는 이미지 영역입니다. 새 텍스트 영역을 추가해 OCR을 실행해 주세요.")
            return
        if region is None:
            QMessageBox.warning(
                self, "OCR", "OCR을 실행할 텍스트 영역을 선택해 주세요."
            )
            return
        self.run_ocr_for_roi(_bbox(region), replace_selected=True)

    def run_ocr_for_roi(self, roi: list[float], *, replace_selected: bool) -> None:
        if replace_selected and self.selected_region() and self.selected_region().get("ai_image"):
            return
        settings = self._ocr_settings()
        image = self._load_ocr_image()
        selected_index = self.selected_index

        def _task():
            return detect_and_recognize(image, list(roi), settings)

        def _success(results: list[dict[str, Any]]) -> None:
            if not results:
                self.status_label.setText(
                    "선택한 범위에서 텍스트를 찾지 못했습니다. 민감도나 OCR 임계값을 낮춰 보세요."
                )
                return
            self._push_history("OCR 결과 적용")
            regions = self.session.setdefault("regions", [])
            target_index = (
                selected_index
                if replace_selected
                and selected_index is not None
                and 0 <= selected_index < len(regions)
                else None
            )
            if target_index is not None and regions[target_index].get("ai_image"):
                self.status_label.setText("선택 영역이 이미지 식자로 바뀌어 OCR 결과를 적용하지 않았습니다.")
                return
            template = (
                copy.deepcopy(regions[target_index])
                if target_index is not None
                else copy.deepcopy(regions[-1])
                if regions
                else {"render": {}}
            )
            inserted_indices = []
            for key in list(template):
                if str(key).startswith("ai_"):
                    template.pop(key, None)
            for result_index, result in enumerate(results):
                if result_index == 0 and target_index is not None:
                    region = regions[target_index]
                    index = target_index
                else:
                    region = copy.deepcopy(template)
                    region.pop("render_baseline", None)
                    for key in list(region):
                        if str(key).startswith("_editor_"):
                            region.pop(key, None)
                    region["id"] = (
                        f"ocr_{datetime.now().strftime('%H%M%S%f')}_{result_index}"
                    )
                    region["type"] = "added_text"
                    regions.append(region)
                    index = len(regions) - 1
                text = str(result.get("text") or "").strip()
                region["bbox"] = [float(v) for v in result["bbox"]]
                region["source_text"] = text
                region["translation"] = text
                region["enabled"] = True
                region["ocr_confidence"] = float(result.get("confidence") or 0.0)
                self._mark_region_dirty(region)
                inserted_indices.append(index)
            self.selected_index = inserted_indices[0]
            save_session(self.session_path, self.session)
            self.refresh_region_list()
            self.load_selected_region_to_form()
            self.schedule_exact_preview()
            self.status_label.setText(
                f"OCR을 완료했습니다. 인식 영역: {len(results)}개"
            )

        self._run_background(
            _task,
            _success,
            working_message="텍스트 검출과 OCR을 실행 중입니다. 최초 실행은 모델 다운로드로 시간이 걸릴 수 있습니다.",
        )

    def _translation_settings(self) -> dict[str, Any]:
        settings = {
            "input_source": self.editor_translation_source_combo.currentData()
            or "source",
        }
        self.session["editor_translation_settings"] = dict(settings)
        self._remember_settings("translation", settings)
        return settings

    def _store_translation_controls(self, *_args) -> None:
        if not self._syncing:
            self._translation_settings()

    def _region_translation_input(
        self, region: dict[str, Any], input_source: str
    ) -> str:
        if input_source == "translation":
            return visible_editor_text(str(region.get("translation") or "")).strip()
        source_text = str(region.get("source_text") or "").strip()
        if source_text:
            return source_text
        return visible_editor_text(str(region.get("translation") or "")).strip()

    @staticmethod
    def _clean_editor_translation(text: str) -> tuple[str, str]:
        cleaned = str(text or "").strip()
        if "||" in cleaned:
            cleaned = cleaned.rsplit("||", 1)[1].strip()
        tag, content = extract_translation_tag(cleaned)
        return (content.strip() if content.strip() else cleaned, tag or "")

    def _apply_editor_translations(
        self,
        indexes: list[int],
        translations: list[str],
        *,
        settings: dict[str, Any],
    ) -> None:
        self._push_history("번역 결과 적용")
        regions = self.session.get("regions", [])
        from ui import settings_manager

        tag_styles = settings_manager.get_saved_settings().get("tag_styles") or {}
        for index, translated in zip(indexes, translations):
            if not (0 <= index < len(regions)):
                continue
            if regions[index].get("ai_image"):
                continue
            text, tag = self._clean_editor_translation(translated)
            instruction, _wording = split_ai_lettering_text(str(regions[index].get("translation") or ""))
            if instruction is not None:
                text = f"[AI: {instruction}] {text}"
            regions[index]["translation"] = text
            if tag:
                regions[index]["render_tag"] = tag
            apply_region_tag_font(regions[index], tag_styles)
            self._mark_region_dirty(regions[index])
        self.session["editor_translation_settings"] = {
            key: value for key, value in settings.items() if key != "api_key_override"
        }
        save_session(self.session_path, self.session)
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.schedule_exact_preview()
        self.status_label.setText(f"번역을 적용했습니다. 영역: {len(indexes)}개")

    def run_translate_selected_region(self) -> None:
        self.commit_region_form(mark_dirty=False)
        region = self.selected_region()
        if region and region.get("ai_image"):
            self.status_label.setText("AI 식자는 이미지 영역입니다. 문구를 바꾸려면 다시 생성해 주세요.")
            return
        if region is None or self.selected_index is None:
            QMessageBox.warning(self, "번역", "번역할 텍스트 영역을 선택해 주세요.")
            return
        settings = self._translation_settings()
        source_text = self._region_translation_input(
            region,
            str(settings.get("input_source") or "source"),
        )
        if not source_text:
            QMessageBox.warning(self, "번역", "선택 영역에 번역할 텍스트가 없습니다.")
            return
        selected_index = self.selected_index

        def _task():
            return translate_texts([source_text], settings)

        def _success(results: list[str]) -> None:
            self._apply_editor_translations(
                [selected_index], results, settings=settings
            )

        self._run_background(
            _task,
            _success,
            working_message="선택 영역을 번역 중입니다.",
        )

    def run_translate_all_regions(self) -> None:
        self.commit_region_form(mark_dirty=False)
        settings = self._translation_settings()
        input_source = str(settings.get("input_source") or "source")
        indexes: list[int] = []
        texts: list[str] = []
        for index, region in enumerate(self.session.get("regions", [])):
            if region.get("ai_image"):
                continue
            text = self._region_translation_input(region, input_source)
            if text:
                indexes.append(index)
                texts.append(text)
        if not texts:
            QMessageBox.warning(self, "번역", "번역할 텍스트가 있는 영역이 없습니다.")
            return

        def _task():
            return translate_texts(texts, settings)

        def _success(results: list[str]) -> None:
            self._apply_editor_translations(indexes, results, settings=settings)

        self._run_background(
            _task,
            _success,
            working_message=f"전체 텍스트 영역 {len(texts)}개를 번역 중입니다.",
        )

    def delete_selected_region(self) -> None:
        region = self.selected_region()
        if region is None:
            return
        self._push_history("텍스트 영역 삭제")
        if region.get("ai_image"):
            assets = Path(self.session.get("assets_dir") or self.session_path.with_name(self.session_path.stem + "_assets"))
            assets.mkdir(parents=True, exist_ok=True)
            overlay_path = Path(self.session.get("paint_overlay_path") or assets / "paint_overlay.png")
            overlay = (_load_rgba(overlay_path, self.image_size) if overlay_path.is_file()
                       else Image.new("RGBA", self.image_size))
            original_layer = apply_ai_image_regions(
                Image.new("RGBA", self.image_size), {"regions": [{**region, "enabled": False}]})
            overlay.alpha_composite(original_layer)
            overlay.save(overlay_path)
            self.session["paint_overlay_path"] = str(overlay_path.resolve())
        try:
            erase_box = self._fast_erase_bbox(region, self.image_size)
            self.session.setdefault("deleted_region_bboxes", []).append(list(erase_box))
        except Exception:
            pass
        save_session(self.session_path, self.session)
        session, next_id, _preview = delete_region(self.session_path, region.get("id"))
        self.session = session
        self._dirty_region_ids.discard(str(region.get("id") or ""))
        self.session["editor_dirty_region_ids"] = sorted(self._dirty_region_ids)
        save_session(self.session_path, self.session)
        if next_id is None:
            self.selected_index = None
        else:
            ids = [item.get("id") for item in self.session.get("regions", [])]
            self.selected_index = ids.index(next_id) if next_id in ids else 0
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.canvas.update()
        self.schedule_exact_preview()
        self.status_label.setText("선택한 영역을 삭제했습니다.")

    def choose_font_color(self) -> None:
        region = self.selected_region()
        if region is None:
            return
        current = QColor(region.get("font_color") or "#000000")
        color = QColorDialog.getColor(current, self, "글자 색 선택")
        if not color.isValid():
            return
        self._push_history("글자 색 변경")
        value = _hex_from_qcolor(color)
        region["font_color"] = value
        region["text_color_rgb"] = list(_rgb_from_hex(value))
        self._mark_region_dirty(region)
        self._set_color_button(self.font_color_button, value)
        self.schedule_exact_preview()

    @staticmethod
    def _region_outline_color(region: dict[str, Any]) -> QColor:
        outline_rgb = region.get("render", {}).get("outline_color_rgb")
        if isinstance(outline_rgb, (list, tuple)) and len(outline_rgb) >= 3:
            return QColor(*(int(channel) for channel in outline_rgb[:3]))
        return QColor("#ffffff")

    def choose_stroke_color(self) -> None:
        region = self.selected_region()
        if region is None:
            return
        color = QColorDialog.getColor(self._region_outline_color(region), self, "외곽선 색 선택")
        if not color.isValid():
            return
        self._push_history("외곽선 색 변경")
        render = region.setdefault("render", {})
        value = _hex_from_qcolor(color)
        render["outline_color_rgb"] = list(_rgb_from_hex(value, (255, 255, 255)))
        if float(render.get("outline_width") or 0.0) <= 0.0:
            render["outline_width"] = 1.0
            self.stroke_width_spin.setValue(1.0)
        self._mark_region_dirty(region)
        self._set_color_button(self.stroke_color_button, value)
        self.schedule_exact_preview()

    def swap_selected_text_colors(self) -> None:
        region = self.selected_region()
        if region is None or region.get("ai_image"):
            return
        fill = QColor(region.get("font_color") or "#000000")
        outline = self._region_outline_color(region)
        if fill == outline:
            return
        self._push_history("글자·외곽선 색상 교환")
        fill_hex, outline_hex = _hex_from_qcolor(fill), _hex_from_qcolor(outline)
        region["font_color"] = outline_hex
        region["text_color_rgb"] = list(_rgb_from_hex(outline_hex))
        region.setdefault("render", {})["outline_color_rgb"] = list(_rgb_from_hex(fill_hex))
        self._mark_region_dirty(region)
        self._set_color_button(self.font_color_button, outline_hex)
        self._set_color_button(self.stroke_color_button, fill_hex)
        self.schedule_exact_preview()

    def wrap_translation_selection(self, marker: str) -> None:
        region = self.selected_region()
        if region is None:
            return
        marker = str(marker)
        if marker not in {"*", "**", "***"}:
            return
        self._push_history("텍스트 강조 변경")
        cursor = self.translation_edit.textCursor()
        raw_text = self.translation_edit.toPlainText()
        text = visible_editor_text(raw_text)
        prefix = raw_text[:len(raw_text) - len(text)]
        if cursor.hasSelection():
            selection_end = cursor.selectionEnd()
            selection_start = max(cursor.selectionStart(), len(prefix.encode("utf-16-le")) // 2)
            if selection_start >= selection_end:
                return
            cursor.setPosition(selection_start)
            cursor.setPosition(selection_end, QTextCursor.MoveMode.KeepAnchor)
            selected = cursor.selectedText().replace("\u2029", "\n")
            if (
                len(selected) >= len(marker) * 2
                and selected.startswith(marker)
                and selected.endswith(marker)
            ):
                replacement = selected[len(marker) : -len(marker)]
            else:
                replacement = f"{marker}{selected}{marker}"
            cursor.insertText(replacement)
            cursor.setPosition(selection_start)
            cursor.setPosition(
                selection_start + len(replacement.encode("utf-16-le")) // 2,
                QTextCursor.MoveMode.KeepAnchor,
            )
            self.translation_edit.setTextCursor(cursor)
            self._sync_text_style_buttons()
            return
        if text.strip():
            if (
                len(text) >= len(marker) * 2
                and text.startswith(marker)
                and text.endswith(marker)
            ):
                text = text[len(marker) : -len(marker)]
            else:
                text = f"{marker}{text}{marker}"
            self.translation_edit.setPlainText(prefix + text)
            return
        if prefix:
            return
        cursor.insertText(marker + marker)
        cursor.movePosition(
            QTextCursor.MoveOperation.Left,
            QTextCursor.MoveMode.MoveAnchor,
            len(marker),
        )
        self.translation_edit.setTextCursor(cursor)

    @staticmethod
    def _text_style_marker(text: str) -> str:
        value = str(text or "").strip()
        for marker in ("***", "**", "*"):
            if (
                len(value) > len(marker) * 2
                and value.startswith(marker)
                and value.endswith(marker)
            ):
                return marker
        return ""

    def _sync_text_style_buttons(self) -> None:
        if not hasattr(self, "text_style_buttons"):
            return
        cursor = self.translation_edit.textCursor()
        target = (
            cursor.selectedText().replace("\u2029", "\n")
            if cursor.hasSelection()
            else self.translation_edit.toPlainText()
        )
        active_marker = self._text_style_marker(visible_editor_text(target))
        for marker, button in self.text_style_buttons.items():
            button.blockSignals(True)
            button.setChecked(marker == active_marker)
            button.blockSignals(False)

    def choose_paint_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.paint_color), self, "브러시 색 선택")
        if not color.isValid():
            return
        self._set_paint_color(_hex_from_qcolor(color), remember_custom=True)

    def _set_paint_color(self, value: str, *, remember_custom: bool = False) -> None:
        color = QColor(str(value))
        if not color.isValid():
            return
        self.paint_color = color.name()
        if remember_custom:
            self.custom_paint_color = self.paint_color
        self._set_color_button(self.paint_color_toolbar_button, self.paint_color)
        if hasattr(self, "paint_color_button"):
            self._set_color_button(self.paint_color_button, self.paint_color)
        if hasattr(self, "custom_paint_color_button"):
            self._sync_custom_paint_color_button()
        self._store_brush_settings()
        self.canvas.update()

    def _sync_custom_paint_color_button(self) -> None:
        color = QColor(self.custom_paint_color)
        foreground = "#ffffff" if color.lightness() < 140 else "#172033"
        self.custom_paint_color_button.setText("사용자 색")
        self.custom_paint_color_button.setToolTip(
            f"마지막으로 직접 고른 색 {color.name().upper()}"
        )
        self.custom_paint_color_button.setAccessibleName(
            f"저장된 사용자 브러시 색상 {color.name().upper()}"
        )
        self.custom_paint_color_button.setStyleSheet(
            f"background: {color.name()}; color: {foreground}; "
            "border: 1px solid #64748b;"
        )

    def _set_brush_shape(self, value: str) -> None:
        if value not in {"circle", "square"}:
            return
        self.brush_shape = value
        for shape, button in self.brush_shape_buttons.items():
            button.setChecked(shape == value)
        self._store_brush_settings()
        self.canvas.update()

    def _store_brush_settings(self, *_args) -> None:
        self.editor_settings["brush"] = {
            "size": int(self.mask_brush_size),
            "paint_size": int(self.paint_brush_size),
            "mask_size": int(self.mask_brush_size),
            "color": self.paint_color,
            "custom_color": self.custom_paint_color,
            "shape": self.brush_shape,
        }
        _save_editor_settings(self.editor_settings)

    def apply_stroke(self, tool: str, points: list[tuple[int, int]]) -> None:
        if not points:
            return
        stroke_labels = {
            "inpaint_brush": "인페인팅 브러시",
            "inpaint_eraser": "인페인팅 마스크 지우개",
            "paint_brush": "그리기 브러시",
            "paint_eraser": "그리기 지우개",
            "restore_brush": "원본 복구 브러시",
            "restore_eraser": "원본 복구 지우개",
            "text_cover_brush": "글씨 덮기",
            "text_cover_eraser": "글씨 덮기 지우기",
        }
        self._push_history(stroke_labels.get(tool, "브러시 편집"))
        try:
            if tool in {"inpaint_brush", "inpaint_eraser"}:
                self._apply_inpaint_mask_stroke(tool, points)
            elif tool in {"restore_brush", "restore_eraser", "text_cover_brush", "text_cover_eraser"}:
                self._apply_restore_mask_stroke(tool, points)
            else:
                self._apply_paint_stroke(tool, points)
        except Exception as exc:
            QMessageBox.warning(self, "브러시 작업 실패", str(exc))
            return
        self.save_current_session(push_history=False)
        layered = any(region.get("ai_image") for region in self.session.get("regions", [])) or any(
            Path(self.session.get(key) or "").is_file()
            for key in ("restore_mask_path", "text_cover_mask_path")
        )
        if layered:
            # Keep the last complete frame while the existing worker composes the new one.
            self.canvas.clear_mask_overlay_cache()
            self.canvas.update()
            self.schedule_exact_preview()
            self._preview_timer.start(0)
        else:
            self.reload_display_image()
            if tool in {"paint_brush", "paint_eraser", "restore_brush", "restore_eraser", "text_cover_brush", "text_cover_eraser"}:
                self.schedule_exact_preview()
        if (
            tool == "inpaint_brush"
            and hasattr(self, "auto_inpaint_checkbox")
            and self.auto_inpaint_checkbox.isChecked()
        ):
            self.status_label.setText(
                "인페인팅 브러시 마스크를 수정했습니다. 자동 인페인팅을 실행합니다."
            )
            QTimer.singleShot(120, self.run_inpainting_task)

    def _stroke_mask(
        self, points: list[tuple[int, int]], brush_size: Optional[int] = None
    ) -> np.ndarray:
        width, height = self.image_size
        stroke = np.zeros((height, width), dtype=np.uint8)
        size = max(1, int(brush_size if brush_size is not None else self.brush_size))
        if size <= 1:
            if len(points) == 1:
                x, y = points[0]
                if 0 <= x < width and 0 <= y < height:
                    stroke[y, x] = 255
            else:
                for start, end in zip(points, points[1:]):
                    cv2.line(stroke, start, end, 255, thickness=1, lineType=cv2.LINE_8)
            return stroke
        radius = max(1, int(round(size / 2)))
        thickness = max(1, int(round(size)))
        if self.brush_shape == "square":
            half = max(1, int(round(size / 2)))

            def stamp_square(point: tuple[int, int]) -> None:
                x, y = point
                cv2.rectangle(
                    stroke,
                    (x - half, y - half),
                    (x + half, y + half),
                    255,
                    thickness=-1,
                    lineType=cv2.LINE_8,
                )

            if len(points) == 1:
                stamp_square(points[0])
            else:
                for start, end in zip(points, points[1:]):
                    dx, dy = end[0] - start[0], end[1] - start[1]
                    steps = max(1, max(abs(dx), abs(dy)) // max(1, half))
                    for step in range(steps + 1):
                        ratio = step / steps
                        stamp_square(
                            (
                                round(start[0] + dx * ratio),
                                round(start[1] + dy * ratio),
                            )
                        )
        elif len(points) == 1:
            cv2.circle(
                stroke, points[0], radius, 255, thickness=-1, lineType=cv2.LINE_8
            )
        else:
            for index in range(1, len(points)):
                cv2.line(
                    stroke,
                    points[index - 1],
                    points[index],
                    255,
                    thickness=thickness,
                    lineType=cv2.LINE_8,
                )
            for point in points:
                cv2.circle(
                    stroke, point, radius, 255, thickness=-1, lineType=cv2.LINE_8
                )
        return stroke

    def _apply_inpaint_mask_stroke(
        self, tool: str, points: list[tuple[int, int]]
    ) -> None:
        assets_dir = Path(
            self.session.get("assets_dir")
            or self.session_path.with_name(f"{self.session_path.stem}_assets")
        )
        mask_path = Path(
            self.session.get("inpaint_mask_path")
            or assets_dir / "inpaint_brush_mask.png"
        )
        mask = _load_mask(mask_path, self.image_size)
        stroke = self._stroke_mask(points, self.brush_size_for_tool(tool))
        if tool == "inpaint_brush":
            mask[stroke > 0] = 255
        else:
            mask[stroke > 0] = 0
        _save_mask(mask_path, mask)
        self.session["inpaint_mask_path"] = str(mask_path.resolve())
        self.status_label.setText(f"인페인팅 마스크를 수정했습니다: {mask_path.name}")

    def _apply_restore_mask_stroke(
        self, tool: str, points: list[tuple[int, int]]
    ) -> None:
        cover = tool.startswith("text_cover_")
        mask_key = "text_cover_mask_path" if cover else "restore_mask_path"
        original_path = Path(
            self.session.get("original_snapshot_path")
            or self.session.get("source_image_path")
            or ""
        )
        if not original_path.is_file():
            raise FileNotFoundError(
                "번역 전 원본 이미지를 찾을 수 없어 원본 복구 브러시를 사용할 수 없습니다."
            )
        assets_dir = Path(
            self.session.get("assets_dir")
            or self.session_path.with_name(f"{self.session_path.stem}_assets")
        )
        mask_path = Path(
            self.session.get(mask_key)
            or assets_dir / ("text_cover_mask.png" if cover else "original_restore_mask.png")
        )
        mask = (
            _load_mask(mask_path, self.image_size)
            if self.session.get(mask_key)
            else np.zeros((self.image_size[1], self.image_size[0]), dtype=np.uint8)
        )
        stroke = self._stroke_mask(points, self.brush_size_for_tool(tool))
        if tool in {"restore_brush", "text_cover_brush"}:
            mask[stroke > 0] = 255
            message = "칠한 부분의 글씨를 원본 그림으로 덮었습니다." if cover else "칠한 부분을 번역 전 원본으로 복구했습니다."
        else:
            mask[stroke > 0] = 0
            message = "칠한 부분의 글씨 덮기를 지웠습니다." if cover else "칠한 부분의 원본 복구를 취소했습니다."
        _save_mask(mask_path, mask)
        self.session[mask_key] = str(mask_path.resolve())
        self.status_label.setText(message)

    def _apply_paint_stroke(self, tool: str, points: list[tuple[int, int]]) -> None:
        assets_dir = Path(
            self.session.get("assets_dir")
            or self.session_path.with_name(f"{self.session_path.stem}_assets")
        )
        overlay_path = Path(
            self.session.get("paint_overlay_path") or assets_dir / "paint_overlay.png"
        )
        overlay = _overlay_to_array(overlay_path, self.image_size)
        stroke = self._stroke_mask(points, self.brush_size_for_tool(tool))
        pixels = stroke > 0
        if tool == "paint_brush":
            r, g, b = _rgb_from_hex(self.paint_color, (255, 255, 255))
            overlay[pixels, 0] = r
            overlay[pixels, 1] = g
            overlay[pixels, 2] = b
            overlay[pixels, 3] = 255
        else:
            overlay[pixels] = 0
        overlay_path.parent.mkdir(parents=True, exist_ok=True)
        _array_to_overlay_image(overlay).save(overlay_path)
        self.session["paint_overlay_path"] = str(overlay_path)
        self.status_label.setText(f"브러시 레이어를 수정했습니다: {overlay_path.name}")

    def _inpaint_settings(self) -> dict[str, Any]:
        settings = {
            "method": self.inpaint_method_combo.currentData(),
            "device": self.inpaint_device_combo.currentData(),
            "seed": int(self.inpaint_seed_spin.value()),
            "steps": int(self.inpaint_steps_spin.value()),
            "inpainting_size": int(self.inpainting_size_spin.value()),
            "prompt": self.inpaint_prompt_edit.toPlainText().strip(),
            "huggingface_token": self.hf_token_edit.text().strip(),
            "low_vram": self.low_vram_checkbox.isChecked(),
            "luminance_correction": self.luminance_checkbox.isChecked(),
            "upscale_small_crops": self.upscale_crop_checkbox.isChecked(),
            "strict_mask_clipping": self.strict_clip_checkbox.isChecked(),
            "force_torch": self.force_torch_checkbox.isChecked(),
            "auto_run_after_brush": self.auto_inpaint_checkbox.isChecked(),
            "precision": self.lama_precision_combo.currentData() or "bf16",
            "kontext_backend": self.kontext_backend_combo.currentData(),
            "residual_diff_threshold": float(self.residual_threshold_spin.value()),
            "opencv_radius": float(self.opencv_radius_spin.value()),
            "opencv_algorithm": self.opencv_algorithm_combo.currentData(),
        }
        self.session["inpaint_settings"] = settings
        self._remember_settings("inpaint", settings)
        return settings

    def _store_inpaint_controls(self, *_args) -> None:
        if not self._syncing:
            self._inpaint_settings()

    def _set_inpainting_progress(self, state: str, detail: str) -> None:
        labels = {
            "running": "처리 중",
            "complete": "완료",
            "failed": "실패",
        }
        if state == "running":
            self.inpaint_progress_bar.setRange(0, 0)
        else:
            self.inpaint_progress_bar.setRange(0, 100)
            self.inpaint_progress_bar.setValue(100 if state == "complete" else 0)
        self.inpaint_progress_state.setText(labels[state])
        self.inpaint_progress_detail.setText(detail)
        self.inpaint_run_button.setEnabled(state != "running")
        if state == "running":
            self._inpainting_elapsed_seconds = 0
            self.inpaint_progress_timer.start()
        else:
            self.inpaint_progress_timer.stop()

    def _update_inpainting_elapsed(self) -> None:
        self._inpainting_elapsed_seconds += 1
        self.inpaint_progress_detail.setText(
            f"모델 준비 및 이미지 복원 중 · {self._inpainting_elapsed_seconds}초 경과"
        )

    def _inpainting_failed(self, _message: str) -> None:
        self._inpainting_running = False
        self._set_inpainting_progress(
            "failed",
            "처리를 완료하지 못했습니다. 오류 내용을 확인한 뒤 다시 실행하세요.",
        )

    def run_inpainting_task(self) -> None:
        if self._inpainting_running:
            self.status_label.setText("인페인팅이 이미 실행 중입니다.")
            return
        mask_path = self.session.get("inpaint_mask_path")
        if not mask_path or not Path(mask_path).exists():
            QMessageBox.warning(
                self,
                "인페인팅",
                "먼저 도구 모음의 '인페인팅 브러시'로 지울 부분을 칠해 주세요.",
            )
            return
        mask = _load_mask(mask_path, self.image_size)
        if not np.any(mask):
            QMessageBox.warning(self, "인페인팅", "인페인팅 마스크가 비어 있습니다.")
            return
        settings = self._inpaint_settings()
        image = self._inpainting_source_image()
        self._inpainting_running = True
        self._set_inpainting_progress(
            "running", "모델 준비 및 이미지 복원 중 · 0초 경과"
        )

        def _task():
            return run_inpainting(image, mask, settings)

        def _success(result: Image.Image) -> None:
            try:
                self._push_history("인페인팅 결과 적용")
                assets_dir = Path(
                    self.session.get("assets_dir")
                    or self.session_path.with_name(f"{self.session_path.stem}_assets")
                )
                assets_dir.mkdir(parents=True, exist_ok=True)
                output_path = assets_dir / (
                    f"inpainted_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
                )
                result.convert("RGBA").save(output_path)
                self.session["inpainted_image_path"] = str(output_path.resolve())
                self.session["inpainted_background_text_free"] = True
                self.session["paint_overlay_path"] = ""
                self.session["inpaint_settings"] = settings
                save_session(self.session_path, self.session)
                self.reload_page_preview()
                self.status_label.setText(
                    f"인페인팅을 완료했습니다: {output_path.name}"
                )
                self._set_inpainting_progress(
                    "complete", f"복원 결과 적용 완료 · {output_path.name}"
                )
            finally:
                self._inpainting_running = False

        self._run_background(
            _task,
            _success,
            working_message="인페인팅을 실행 중입니다. 최초 모델 다운로드 중에는 시간이 걸릴 수 있습니다.",
            on_failure=self._inpainting_failed,
        )

    def clear_inpaint_mask(self) -> None:
        mask_path = self.session.get("inpaint_mask_path")
        if not mask_path:
            self.status_label.setText("지울 인페인팅 마스크가 없습니다.")
            return
        self._push_history("인페인팅 마스크 비우기")
        path = Path(mask_path)
        if path.exists():
            _save_mask(
                path, np.zeros((self.image_size[1], self.image_size[0]), dtype=np.uint8)
            )
        self.session["inpaint_mask_path"] = str(path.resolve())
        save_session(self.session_path, self.session)
        self.canvas.clear_mask_overlay_cache()
        self.canvas.update()
        self.status_label.setText("인페인팅 브러시 마스크를 비웠습니다.")

    def clear_restore_mask(self, *, text_cover: bool = False) -> None:
        label = "글씨 덮기" if text_cover else "원본 복구"
        mask_path = self.session.get("text_cover_mask_path" if text_cover else "restore_mask_path")
        if not mask_path or not Path(mask_path).is_file():
            self.status_label.setText(f"지울 {label} 마스크가 없습니다.")
            return
        self._push_history(f"{label} 마스크 비우기")
        try:
            _save_mask(
                Path(mask_path),
                np.zeros((self.image_size[1], self.image_size[0]), dtype=np.uint8),
            )
            save_session(self.session_path, self.session)
        except Exception as exc:
            QMessageBox.warning(self, f"{label} 마스크 지우기 실패", str(exc))
            return
        self.canvas.clear_mask_overlay_cache()
        self.reload_page_preview()
        self.status_label.setText(f"현재 이미지의 {label} 마스크를 모두 지웠습니다.")

    def clear_paint_overlay(self) -> None:
        overlay_path = self.session.get("paint_overlay_path")
        if not overlay_path or not Path(overlay_path).is_file():
            self.status_label.setText("지울 그리기 내용이 없습니다.")
            return
        overlay = _overlay_to_array(Path(overlay_path), self.image_size)
        if not np.any(overlay[..., 3]):
            self.status_label.setText("지울 그리기 내용이 없습니다.")
            return
        self._push_history("그리기 전체 지우기")
        _array_to_overlay_image(np.zeros_like(overlay)).save(overlay_path)
        save_session(self.session_path, self.session)
        self.reload_page_preview()
        self.status_label.setText("현재 이미지의 그리기 내용을 모두 지웠습니다.")

    def reset_inpainting_result(self) -> None:
        self._push_history("인페인팅 결과 초기화")
        self.session["inpainted_image_path"] = ""
        self.session["inpainted_background_text_free"] = False
        save_session(self.session_path, self.session)
        self.reload_page_preview()
        self.status_label.setText("인페인팅 결과를 초기화했습니다.")

    def _region_changed_for_fast_preview(self, region: dict[str, Any]) -> bool:
        return (
            str(region.get("id") or "") in self._dirty_region_ids
            or not _region_is_baseline(region)
        )

    def fast_preview_regions(self) -> list[dict[str, Any]]:
        return []

    def _editor_background_source(self) -> tuple[Optional[Path], str]:
        candidates = (
            ("inpainted_image_path", "inpainted"),
            ("rendered_snapshot_path", "rendered"),
            ("translated_image_path", "translated"),
            ("edited_image_path", "edited"),
            ("base_image_path", "base"),
            ("original_snapshot_path", "original"),
            ("source_image_path", "source"),
        )
        for key, source_kind in candidates:
            value = self.session.get(key)
            if value and Path(value).is_file():
                return Path(value), source_kind
        return None, ""

    def _fast_erase_bbox(
        self,
        region: dict[str, Any],
        image_size: tuple[int, int],
    ) -> tuple[int, int, int, int]:
        boxes = [_bbox(region)]
        baseline = region.get("render_baseline")
        if isinstance(baseline, dict):
            try:
                boxes.append([float(v) for v in baseline.get("bbox", [])[:4]])
            except Exception:
                pass
        x1 = min(box[0] for box in boxes)
        y1 = min(box[1] for box in boxes)
        x2 = max(box[2] for box in boxes)
        y2 = max(box[3] for box in boxes)
        width = max(1.0, x2 - x1)
        height = max(1.0, y2 - y1)
        padding = max(6.0, min(22.0, max(width, height) * 0.05))
        image_width, image_height = image_size
        left = max(0, min(image_width - 1, int(round(x1 - padding))))
        top = max(0, min(image_height - 1, int(round(y1 - padding))))
        right = max(left + 1, min(image_width, int(round(x2 + padding))))
        bottom = max(top + 1, min(image_height, int(round(y2 + padding))))
        return left, top, right, bottom

    def _paste_clean_regions_for_fast_edit(
        self,
        image: Image.Image,
        *,
        include_dirty_regions: bool,
    ) -> Image.Image:
        boxes = list(self.session.get("deleted_region_bboxes", []) or [])
        if include_dirty_regions:
            for region in self.session.get("regions", []):
                if self._region_changed_for_fast_preview(region):
                    boxes.append(self._fast_erase_bbox(region, image.size))
        if not boxes:
            return image
        clean_base = self._clean_base_image()
        if clean_base.size != image.size:
            clean_base = clean_base.resize(image.size, Image.Resampling.LANCZOS)
        for box in boxes:
            try:
                erase_box = tuple(int(v) for v in box[:4])
            except Exception:
                continue
            if len(erase_box) != 4:
                continue
            left, top, right, bottom = erase_box
            if right <= left or bottom <= top:
                continue
            image.paste(clean_base.crop(erase_box), erase_box)
        return image

    def _apply_paint_overlay_to(self, image: Image.Image) -> Image.Image:
        overlay_path = self.session.get("paint_overlay_path")
        if overlay_path and Path(overlay_path).exists():
            overlay = _load_rgba(overlay_path, image.size)
            image.alpha_composite(overlay)
        return image

    def _flatten_fast_editor_layers_after_save(
        self, saved_background_path: Path
    ) -> None:
        restore_mask_path = Path(self.session.get("restore_mask_path") or "")
        inpainted_path = Path(self.session.get("inpainted_image_path") or "")
        background = None
        if any(region.get("ai_image") for region in self.session.get("regions", [])) or Path(
            self.session.get("paint_overlay_path") or ""
        ).is_file() or Path(self.session.get("text_cover_mask_path") or "").is_file():
            background = render_session_background(self.session, include_ai=False)
        elif restore_mask_path.is_file():
            background = self._inpainting_source_image(include_paint_overlay=False)
            background = _apply_original_restore(background, self.session)
        if background is not None:
            assets_dir = Path(
                self.session.get("assets_dir")
                or self.session_path.with_name(f"{self.session_path.stem}_assets")
            )
            assets_dir.mkdir(parents=True, exist_ok=True)
            baked_path = (
                assets_dir
                / f"baked_inpaint_source_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.png"
            )
            background.convert("RGBA").save(baked_path)
            self.session["inpaint_source_path"] = str(baked_path.resolve())
        elif (
            self.session.get("inpainted_background_text_free")
            and inpainted_path.is_file()
        ):
            self.session["inpaint_source_path"] = str(inpainted_path.resolve())
        self.session["rendered_snapshot_path"] = str(saved_background_path.resolve())
        self._dirty_region_ids.clear()
        self.session["editor_dirty_region_ids"] = []
        self.session["deleted_region_bboxes"] = []
        self.session["paint_overlay_path"] = ""
        self.session["inpainted_image_path"] = ""
        self.session["inpainted_background_text_free"] = False
        self.session["restore_mask_path"] = ""
        for region in self.session.get("regions", []):
            region["render_baseline"] = _region_render_signature(region)

    def _preview_background_image(self) -> Image.Image:
        if _preview_needs_layers(self.session):
            return render_session_image(self.session)[0]
        background_path, source_kind = self._editor_background_source()
        if background_path is not None:
            image = _read_editor_image(background_path)
            image = self._apply_paint_overlay_to(image)
            has_stale_text = source_kind in {"rendered", "translated", "edited"} or (
                source_kind == "inpainted"
                and not self.session.get("inpainted_background_text_free")
            )
            has_changed_regions = any(
                self._region_changed_for_fast_preview(region)
                for region in self.session.get("regions", [])
            )
            if has_changed_regions and has_stale_text:
                image = self._paste_clean_regions_for_fast_edit(
                    image,
                    include_dirty_regions=True,
                )
            return _apply_original_restore(apply_ai_image_regions(image, self.session), self.session)

        image = self._load_base_image().copy()
        return _apply_original_restore(apply_ai_image_regions(self._apply_paint_overlay_to(image), self.session), self.session)

    def _inpainting_source_image(
        self, *, include_paint_overlay: bool = True
    ) -> Image.Image:
        inpainted_path = Path(self.session.get("inpainted_image_path") or "")
        if (
            self.session.get("inpainted_background_text_free")
            and inpainted_path.is_file()
        ):
            image = Image.open(inpainted_path).convert("RGBA")
        else:
            baked_path = Path(self.session.get("inpaint_source_path") or "")
            if baked_path.is_file():
                image = Image.open(baked_path).convert("RGBA")
            else:
                image = self._clean_base_image().copy()
        if image.size != self.image_size:
            image = image.resize(self.image_size, Image.Resampling.LANCZOS)
        if include_paint_overlay:
            return self._apply_paint_overlay_to(image)
        return image

    def _text_restore_source_image(self) -> Optional[Image.Image]:
        session_copy = copy.deepcopy(self.session)
        session_copy["inpainted_image_path"] = ""
        session_copy["paint_overlay_path"] = ""
        try:
            image, errors = render_session_image(session_copy)
            if not errors:
                if image.size != self.image_size:
                    image = image.resize(self.image_size, Image.Resampling.LANCZOS)
                return image.convert("RGBA")
        except Exception:
            pass
        for key in (
            "rendered_snapshot_path",
            "translated_image_path",
            "edited_image_path",
        ):
            value = self.session.get(key)
            if value and Path(value).is_file():
                return _load_rgba(value, self.image_size)
        return None

    def _translated_text_area_mask(self, size: tuple[int, int]) -> np.ndarray:
        width, height = size
        mask = np.zeros((height, width), dtype=bool)
        for region in self.session.get("regions", []) or []:
            if region.get("enabled", True) is False:
                continue
            x1, y1, x2, y2 = _bbox(region)
            pad = max(6, int(round(max(x2 - x1, y2 - y1) * 0.04)))
            left = max(0, min(width - 1, int(round(x1 - pad))))
            top = max(0, min(height - 1, int(round(y1 - pad))))
            right = max(left + 1, min(width, int(round(x2 + pad))))
            bottom = max(top + 1, min(height, int(round(y2 + pad))))
            mask[top:bottom, left:right] = True
        return mask

    def _restore_translated_text_pixels(
        self,
        image: Image.Image,
        inpaint_mask: np.ndarray,
    ) -> Image.Image:
        text_source = self._text_restore_source_image()
        if text_source is None:
            return image
        result = image.convert("RGBA")
        if result.size != self.image_size:
            result = result.resize(self.image_size, Image.Resampling.LANCZOS)
        if text_source.size != result.size:
            text_source = text_source.resize(result.size, Image.Resampling.LANCZOS)
        try:
            clean_base = self._clean_base_image()
        except Exception:
            return result
        if clean_base.size != result.size:
            clean_base = clean_base.resize(result.size, Image.Resampling.LANCZOS)

        mask = np.asarray(inpaint_mask)
        if mask.ndim > 2:
            mask = mask[..., 0]
        width, height = result.size
        if mask.shape[:2] != (height, width):
            mask = cv2.resize(
                mask.astype(np.uint8), (width, height), interpolation=cv2.INTER_NEAREST
            )
        mask = np.where(mask > 0, 255, 0).astype(np.uint8)
        mask = cv2.dilate(mask, np.ones((5, 5), dtype=np.uint8), iterations=1)

        source_arr = np.asarray(text_source, dtype=np.uint8)
        base_arr = np.asarray(clean_base, dtype=np.uint8)
        result_arr = np.asarray(result, dtype=np.uint8).copy()
        diff = np.max(
            np.abs(
                source_arr[..., :3].astype(np.int16)
                - base_arr[..., :3].astype(np.int16)
            ),
            axis=2,
        )
        text_pixels = diff > 30
        region_area = self._translated_text_area_mask(result.size)
        restore_mask = text_pixels & region_area & (mask > 0)
        if not np.any(restore_mask):
            return result
        result_arr[restore_mask] = source_arr[restore_mask]
        return Image.fromarray(result_arr, mode="RGBA")

    def _clean_base_image(self) -> Image.Image:
        for key in ("inpainted_image_path", "inpaint_source_path"):
            value = self.session.get(key)
            if value and Path(value).is_file():
                return Image.open(value).convert("RGBA")
        base_path = self.session.get("base_image_path")
        if base_path and Path(base_path).exists():
            return Image.open(base_path).convert("RGBA")
        return self._load_base_image().copy()

    def _font_file_for_render(self, render: dict[str, Any]) -> Optional[Path]:
        value = resolve_editor_font_path(render.get("font_dir"))
        if not value:
            return None
        path = Path(str(value))
        if "_backup" in (part.casefold() for part in path.parts):
            if path.name.casefold() == "_backup":
                return None
            return find_font_variants(str(path)).get("regular")
        fonts = self._font_files_under(path)
        if fonts:

            def score(item: Path) -> tuple[int, str]:
                numbered = yoon_font_variant(item)
                if numbered:
                    return (0 if is_default_yoon_font(item) else 1, item.name.casefold())
                name = item.stem.lower()
                if "regular" in name or "normal" in name:
                    return (0, item.name.casefold())
                if not any(
                    token in name for token in ("bold", "italic", "oblique", "black")
                ):
                    return (1, item.name.casefold())
                return (2, item.name.casefold())

            return sorted(fonts, key=score)[0]
        return None

    def _qfont_family_for_region(self, region: dict[str, Any]) -> str:
        render = (
            region.get("render", {}) if isinstance(region.get("render"), dict) else {}
        )
        font_file = self._font_file_for_render(render)
        if font_file is None:
            return "Malgun Gothic"
        key = str(font_file.resolve())
        cached = self._font_family_cache.get(key)
        if cached:
            return cached
        font_id = QFontDatabase.addApplicationFont(key)
        if font_id >= 0:
            families = QFontDatabase.applicationFontFamilies(font_id)
            if families:
                self._font_family_cache[key] = families[0]
                return families[0]
        return "Malgun Gothic"

    def _qfont_style_for_region(self, region: dict[str, Any], family: str) -> str:
        render = (
            region.get("render", {}) if isinstance(region.get("render"), dict) else {}
        )
        font_file = self._font_file_for_render(render)
        if font_file is None:
            return ""
        key = str(font_file.resolve())
        if key in self._font_style_cache:
            return self._font_style_cache[key]
        fonts_root = Path(__file__).resolve().parents[1] / "fonts"
        desired = str(_font_descriptor(font_file, fonts_root).get("style") or "")
        if yoon_font_variant(font_file):
            desired = "Regular"  # Legacy files each expose a separate Qt family.
        desired_key = "".join(char for char in desired.casefold() if char.isalnum())
        matched = ""
        for style in QFontDatabase.styles(family):
            style_key = "".join(char for char in style.casefold() if char.isalnum())
            if style_key == desired_key:
                matched = style
                break
        self._font_style_cache[key] = matched or desired
        return self._font_style_cache[key]

    def _preview_text(self, region: dict[str, Any]) -> str:
        text = visible_editor_text(str(region.get("translation") or "")).strip()
        _tag, text = extract_translation_tag(text)
        text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
        return text.replace("\\n", "\n")

    def draw_region_fast_text(
        self,
        painter: QPainter,
        region: dict[str, Any],
        rect: QRectF,
        scale: float,
    ) -> None:
        if region.get("ai_image"):
            return
        text = self._preview_text(region)
        if not text:
            return
        render = (
            region.get("render", {}) if isinstance(region.get("render"), dict) else {}
        )
        fixed_font_size = max(
            1,
            int(render.get("font_size") or render.get("max_font_size") or 24),
        )
        pixel_size = max(
            1,
            int(
                round(
                    fixed_font_size
                    * font_size_multiplier(str(render.get("font_dir") or ""))
                    * scale
                )
            ),
        )
        font_family = self._qfont_family_for_region(region)
        font = QFont(font_family)
        font_style = self._qfont_style_for_region(region, font_family)
        if font_style:
            font.setStyleName(font_style)
        font.setPixelSize(pixel_size)
        raw_text = visible_editor_text(str(region.get("translation") or ""))
        if "**" in raw_text:
            font.setBold(True)
        if re.search(r"(?<!\*)\*[^*].*?\*(?!\*)", raw_text):
            font.setItalic(True)

        align_key = str(render.get("text_alignment") or "center")
        if align_key == "left":
            horizontal_alignment = Qt.AlignmentFlag.AlignLeft
        elif align_key == "right":
            horizontal_alignment = Qt.AlignmentFlag.AlignRight
        else:
            horizontal_alignment = Qt.AlignmentFlag.AlignHCenter

        padding = max(0.0, float(render.get("padding_pixels") or 0.0) * scale)
        available_width = max(1, int(rect.width() - padding * 2.0))
        available_height = max(1, int(rect.height() - padding * 2.0))
        vertical = bool(region.get("vertical_stack", False))
        spacing_value = (
            render.get("vertical_line_spacing_mult")
            if vertical and render.get("vertical_line_spacing_mult") is not None
            else render.get("line_spacing_mult")
        )
        try:
            line_spacing_mult = float(
                spacing_value if spacing_value is not None else 1.0
            )
        except Exception:
            line_spacing_mult = 1.0
        line_spacing_mult = max(0.05, min(6.0, line_spacing_mult))

        def wrapped_horizontal_lines(metrics: QFontMetrics) -> list[str]:
            lines: list[str] = []
            paragraphs = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for paragraph in paragraphs:
                if paragraph == "":
                    lines.append("")
                    continue
                current = ""
                for char in paragraph:
                    candidate = current + char
                    if (
                        current
                        and metrics.horizontalAdvance(candidate) > available_width
                    ):
                        lines.append(current.rstrip())
                        current = char.lstrip()
                    else:
                        current = candidate
                if current:
                    lines.append(current.rstrip())
            return lines or [""]

        font.setPixelSize(pixel_size)

        color = QColor(region.get("font_color") or "#000000")
        outline_rgb = render.get("outline_color_rgb")
        outline = QColor(255, 255, 255)
        if isinstance(outline_rgb, (list, tuple)) and len(outline_rgb) >= 3:
            outline = QColor(
                int(outline_rgb[0]), int(outline_rgb[1]), int(outline_rgb[2])
            )
        outline_width = max(
            0, int(round(float(render.get("outline_width") or 0.0) * scale))
        )

        painter.save()
        center = rect.center()
        rotation = float(region.get("rotation_deg") or 0.0)
        scale_x, scale_y, skew_deg, perspective_y = _region_text_transform(region, apply_font_compensation=True)
        has_transform = (
            abs(rotation) > 0.01
            or abs(scale_x - 1.0) > 1e-4
            or abs(scale_y - 1.0) > 1e-4
            or abs(skew_deg) > 1e-4
            or abs(perspective_y) > 1e-4
        )
        if has_transform:
            painter.translate(center)
            painter.rotate(rotation)
            painter.setWorldTransform(
                QTransform(
                    scale_x,
                    0.0,
                    0.0,
                    math.tan(math.radians(skew_deg)),
                    scale_y,
                    perspective_y / max(1.0, rect.height()),
                    0.0,
                    0.0,
                    1.0,
                ),
                True,
            )
            draw_rect = QRectF(
                -rect.width() / 2.0 + padding,
                -rect.height() / 2.0 + padding,
                max(1.0, rect.width() - padding * 2.0),
                max(1.0, rect.height() - padding * 2.0),
            )
        else:
            draw_rect = rect.adjusted(padding, padding, -padding, -padding)

        painter.setFont(font)
        painter.setClipRect(
            draw_rect.adjusted(
                -outline_width, -outline_width, outline_width, outline_width
            )
        )
        metrics = QFontMetrics(font)
        line_step = max(1.0, metrics.height() * line_spacing_mult)

        def draw_text_with_outline(target_rect: QRectF, flags, value: str) -> None:
            if outline_width > 0:
                painter.setPen(outline)
                for dx, dy in (
                    (-outline_width, 0),
                    (outline_width, 0),
                    (0, -outline_width),
                    (0, outline_width),
                ):
                    painter.drawText(target_rect.translated(dx, dy), flags, value)
            painter.setPen(color)
            painter.drawText(target_rect, flags, value)

        if vertical:
            chars = [ch for ch in text if ch not in "\r\n"]
            if chars:
                total_h = metrics.height() + line_step * max(0, len(chars) - 1)
                y = draw_rect.center().y() - total_h / 2.0
                for ch in chars:
                    char_rect = QRectF(
                        draw_rect.left(), y, draw_rect.width(), metrics.height()
                    )
                    draw_text_with_outline(char_rect, Qt.AlignmentFlag.AlignCenter, ch)
                    y += line_step
        else:
            lines = wrapped_horizontal_lines(metrics)
            total_h = metrics.height() + line_step * max(0, len(lines) - 1)
            y = draw_rect.center().y() - total_h / 2.0
            flags = horizontal_alignment | Qt.AlignmentFlag.AlignTop
            for line in lines:
                line_rect = QRectF(
                    draw_rect.left(), y, draw_rect.width(), metrics.height()
                )
                draw_text_with_outline(line_rect, flags, line)
                y += line_step
        painter.restore()

    def _qimage_to_pil(self, qimage: QImage) -> Image.Image:
        converted = qimage.convertToFormat(QImage.Format.Format_RGBA8888)
        width = converted.width()
        height = converted.height()
        ptr = converted.bits()
        ptr.setsize(converted.sizeInBytes())
        arr = np.frombuffer(ptr, np.uint8).reshape((height, converted.bytesPerLine()))
        arr = arr[:, : width * 4].reshape((height, width, 4)).copy()
        return Image.fromarray(arr, mode="RGBA")

    def compose_preview_image(self) -> Image.Image:
        return self._preview_background_image().convert("RGBA")

    def reload_page_preview(self) -> None:
        if not _preview_needs_layers(self.session):
            self.reload_display_image()
            self.schedule_exact_preview()
            return
        self._show_layered_page_preview(*render_session_image(self.session))

    def _show_layered_page_preview(self, image, errors) -> None:
        self._preview_request_serial += 1
        self._preview_pending = False
        self._preview_timer.stop()
        self._show_background_image(image)
        self.displaying_rendered_result = True
        self._completed_preview_serial = self._preview_request_serial
        self._set_render_status("ready")
        if errors:
            self.status_label.setText("일부 영역 미리보기 렌더링 경고:\n" + "\n".join(errors[:3]))

    def reload_display_image(self) -> None:
        self._show_background_image(self._preview_background_image())

    def _show_background_image(self, image) -> None:
        self.base_image = image.copy()
        self.displaying_rendered_result = False
        self.display_image = image
        self.display_qimage = _pil_to_qimage(image)
        self.image_size = image.size
        self.canvas.clear_mask_overlay_cache()
        self.canvas.update()

    def save_current_session(self, *, push_history: bool = True) -> None:
        if push_history:
            self._push_history("편집 설정 변경")
        self.commit_region_form(mark_dirty=False)
        self._persist_editor_control_settings()
        self._persist_output_settings()
        save_session(self.session_path, self.session)
        self.refresh_region_list()
        self.status_label.setText("변경 내용을 저장했습니다.")

    def _persist_editor_control_settings(self) -> None:
        if hasattr(self, "show_help_checkbox"):
            self._store_editor_controls()
        if hasattr(self, "detector_combo"):
            self._ocr_settings()
        if hasattr(self, "inpaint_method_combo"):
            self._inpaint_settings()
        if hasattr(self, "editor_translation_source_combo"):
            self._translation_settings()

    def _persist_output_settings(self, *_args) -> None:
        if self._syncing:
            return
        output_settings = self.editor_settings.setdefault("output", {})
        if not isinstance(output_settings, dict):
            output_settings = {}
            self.editor_settings["output"] = output_settings
        if hasattr(self, "output_path_edit"):
            custom_output_path = self.output_path_edit.text().strip()
            self.session["custom_output_path"] = custom_output_path
            output_settings["custom_output_path"] = custom_output_path
        if hasattr(self, "overwrite_source_checkbox"):
            overwrite_source = self.overwrite_source_checkbox.isChecked()
            self.session["overwrite_source_on_save"] = overwrite_source
            output_settings["overwrite_source_on_save"] = overwrite_source
        _save_editor_settings(self.editor_settings)

    def choose_default_output_dir(self) -> None:
        current = ""
        if hasattr(self, "default_output_dir_edit"):
            current = self.default_output_dir_edit.text().strip()
        if not current:
            current = str(
                Path(self.session.get("edited_image_path") or self.session_path).parent
            )
        directory = QFileDialog.getExistingDirectory(
            self,
            "기본 저장 폴더 선택",
            current,
        )
        if not directory:
            return
        self.default_output_dir_edit.setText(directory)
        self._store_editor_controls()
        self.status_label.setText(f"기본 저장 폴더를 설정했습니다: {directory}")

    def choose_output_path(self) -> None:
        current = self.output_path_edit.text().strip()
        if not current:
            edited_path = self.session.get("edited_image_path")
            if edited_path:
                current = str(Path(edited_path).parent)
            else:
                current = str(self.session_path.parent)
        current_path = Path(current)
        if current_path.suffix:
            current = str(current_path.parent)
        target = QFileDialog.getExistingDirectory(
            self,
            "렌더링 결과 저장 폴더",
            current,
        )
        if not target:
            return
        self.output_path_edit.setText(target)
        self._persist_output_settings()
        save_session(self.session_path, self.session)

    def _default_export_filename(self) -> str:
        candidates = (
            self.session.get("source_display_path"),
            self.session.get("source_image_path"),
            self.session.get("translated_image_path"),
            self.session.get("rendered_snapshot_path"),
        )
        for value in candidates:
            text = str(value or "").strip()
            if not text:
                continue
            name = Path(text).name
            decoded = _decode_uploaded_relative_path(name)
            if decoded is not None:
                name = decoded.name
            stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", Path(name).stem).strip(" ._")
            if not stem:
                continue
            suffix = Path(name).suffix.lower()
            if suffix not in SUPPORTED_IMAGE_SUFFIXES:
                suffix = ".png"
            return f"edited_{stem}{suffix}"
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", self.session_path.stem).strip(
            " ._"
        )
        return f"edited_{stem or 'image'}.png"

    def _safe_relative_output_parts(self, value: Any) -> list[str]:
        raw = str(value or "").replace("\\", "/").strip().strip("/")
        if not raw:
            return []
        parts: list[str] = []
        for part in raw.split("/"):
            cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", part).strip(" .")
            if cleaned and cleaned not in {".", ".."}:
                parts.append(cleaned)
        return parts

    def _source_relative_output_name(self) -> Path:
        candidates = (
            self.session.get("source_display_path"),
            self.session.get("translated_image_path"),
            self.session.get("source_image_path"),
            self.session.get("rendered_snapshot_path"),
        )
        for value in candidates:
            text = str(value or "").strip()
            if not text:
                continue
            parts = self._safe_relative_output_parts(text)
            if not parts:
                continue
            last = Path(parts[-1])
            if last.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
                parts[-1] = f"{last.stem or 'image'}.png"
            return Path(*parts)
        default_name = self._default_export_filename()
        if default_name.startswith("edited_"):
            default_name = default_name[len("edited_") :]
        return Path(default_name)

    def _custom_output_target(self, *, preserve_source_name: bool) -> Optional[Path]:
        if not hasattr(self, "output_path_edit"):
            return None
        custom_path = self.output_path_edit.text().strip()
        if not custom_path:
            return None
        selected = Path(custom_path).expanduser().resolve()
        if selected.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES:
            return selected
        if preserve_source_name:
            return selected / self._source_relative_output_name()
        return selected / self._default_export_filename()

    def _overwrite_target_path(self) -> Path:
        candidates: list[Any] = []
        if self.session.get("standalone_image_session"):
            source_path = self.session.get("source_image_path")
            source_overwrite_available = bool(
                self.session.get(
                    "source_overwrite_available",
                    not _is_temporary_upload_path(source_path),
                )
            )
            if not source_overwrite_available:
                raise FileNotFoundError(
                    "이 세션은 브라우저 업로드/ZIP 임시 파일에서 만들어져 실제 원본 경로를 알 수 없습니다. "
                    "원본 파일에 그대로 덮어쓰려면 WebUI 고급 이미지 편집기의 '원본 위치 연결'에서 "
                    "실제 원본 폴더, 이미지 또는 ZIP을 연결한 뒤 편집 세션을 다시 만들거나, "
                    "체크를 해제한 뒤 저장 위치를 지정해 저장하세요."
                )
            explicit_target = self.session.get("overwrite_target_path")
            if explicit_target:
                candidates.append(explicit_target)
            candidates.append(self.session.get("source_image_path"))
        else:
            explicit_target = self.session.get("overwrite_target_path")
            if explicit_target:
                candidates.append(explicit_target)
            candidates.append(self.session.get("translated_image_path"))
            candidates.append(self.session.get("source_image_path"))

        candidates.append(self.session.get("translated_image_path"))
        candidates.append(self.session.get("source_image_path"))

        seen: set[str] = set()
        for value in candidates:
            text = str(value or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            target = Path(text).expanduser().resolve()
            if target.is_file():
                return target

        raise FileNotFoundError(
            "덮어쓸 파일을 찾을 수 없습니다. 번역 결과 또는 불러온 이미지 파일 경로가 세션에 없습니다."
        )

    def _overwrite_archive_reference(self) -> Optional[tuple[Path, str]]:
        archive_value = str(self.session.get("source_archive_path") or "").strip()
        member = (
            str(self.session.get("source_archive_member") or "")
            .replace("\\", "/")
            .strip("/")
        )
        if not archive_value and not member:
            return None
        if not archive_value or not member:
            raise FileNotFoundError(
                "원본 ZIP 연결 정보가 불완전합니다. WebUI에서 원본 ZIP을 다시 연결해 편집 세션을 만들어 주세요."
            )
        archive_path = Path(archive_value).expanduser().resolve()
        if not archive_path.is_file():
            raise FileNotFoundError(
                f"연결한 원본 ZIP을 찾을 수 없습니다: {archive_path}"
            )
        try:
            with zipfile.ZipFile(archive_path, "r") as archive:
                normalized_names = {
                    name.replace("\\", "/").strip("/") for name in archive.namelist()
                }
        except zipfile.BadZipFile as exc:
            raise ValueError(
                f"연결한 원본 ZIP이 손상되었습니다: {archive_path}"
            ) from exc
        if member not in normalized_names:
            raise FileNotFoundError(
                f"원본 ZIP에서 덮어쓸 이미지를 찾을 수 없습니다: {member}"
            )
        return archive_path, member

    def _selected_output_target(self) -> Optional[Path]:
        self._persist_output_settings()
        if self.overwrite_source_checkbox.isChecked():
            if self._overwrite_archive_reference() is not None:
                return None
            return self._overwrite_target_path()
        return self._custom_output_target(preserve_source_name=False)

    @staticmethod
    def _save_image_to_target(image: Image.Image, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        suffix = target.suffix.lower()
        if suffix in {".jpg", ".jpeg", ".bmp"}:
            image.convert("RGB").save(target, quality=95)
        else:
            image.convert("RGBA").save(target)

    @staticmethod
    def _image_bytes_for_name(image: Image.Image, name: str) -> bytes:
        suffix = Path(name).suffix.lower()
        output = io.BytesIO()
        if suffix in {".jpg", ".jpeg"}:
            image.convert("RGB").save(output, format="JPEG", quality=95)
        elif suffix == ".webp":
            image.convert("RGBA").save(output, format="WEBP", quality=95)
        elif suffix == ".bmp":
            image.convert("RGB").save(output, format="BMP")
        elif suffix in {".tif", ".tiff"}:
            image.convert("RGBA").save(output, format="TIFF")
        else:
            image.convert("RGBA").save(output, format="PNG", compress_level=2)
        return output.getvalue()

    @classmethod
    def _save_image_to_zip(
        cls,
        image: Image.Image,
        archive_path: Path,
        member: str,
    ) -> None:
        replacement = cls._image_bytes_for_name(image, member)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{archive_path.stem}_",
            suffix=".tmp.zip",
            dir=str(archive_path.parent),
        )
        os.close(fd)
        temporary_path = Path(temporary_name)
        replaced = False
        try:
            with zipfile.ZipFile(archive_path, "r") as source_archive:
                archive_comment = source_archive.comment
                with zipfile.ZipFile(temporary_path, "w") as target_archive:
                    target_archive.comment = archive_comment
                    for info in source_archive.infolist():
                        normalized = info.filename.replace("\\", "/").strip("/")
                        if normalized == member:
                            target_archive.writestr(info, replacement)
                            replaced = True
                        else:
                            target_archive.writestr(
                                info, source_archive.read(info.filename)
                            )
            if not replaced:
                raise FileNotFoundError(
                    f"원본 ZIP에서 덮어쓸 이미지를 찾을 수 없습니다: {member}"
                )
            os.replace(temporary_path, archive_path)
        finally:
            temporary_path.unlink(missing_ok=True)

    def _refresh_export_menu(self) -> None:
        selected_count = (
            len(self.session_list.selectedItems())
            if hasattr(self, "session_list")
            else 1
        )
        total_count = len(self.related_session_paths)
        self.export_selected_action.setText(
            f"선택한 이미지 내보내기 ({selected_count}장)…"
        )
        self.export_selected_action.setEnabled(selected_count > 0)
        self.export_all_action.setText(f"묶음 전체 내보내기 ({total_count}장)…")
        self.export_all_action.setEnabled(total_count > 0)

    def _selected_session_paths(self) -> list[Path]:
        if not hasattr(self, "session_list"):
            return [self.session_path]
        return [
            Path(str(item.data(Qt.ItemDataRole.UserRole))).resolve()
            for item in self.session_list.selectedItems()
        ]

    def _prepare_current_session_for_export(self) -> None:
        self.commit_region_form(mark_dirty=False)
        self._persist_editor_control_settings()
        self._persist_output_settings()
        save_session(self.session_path, self.session)

    def _session_export_relative_path(
        self, session_path: Path, session: dict[str, Any]
    ) -> Path:
        display_path = str(session.get("source_display_path") or "").strip()
        if display_path:
            parts = self._safe_relative_output_parts(display_path)
            if parts:
                candidate = Path(*parts)
                if candidate.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES:
                    return candidate
                return candidate.with_suffix(".png")
        for key in (
            "translated_image_path",
            "source_image_path",
            "rendered_snapshot_path",
        ):
            value = str(session.get(key) or "").strip()
            if value:
                candidate = Path(value).name
                if Path(candidate).suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
                    candidate = f"{Path(candidate).stem or 'image'}.png"
                return Path(candidate)
        stem = session_path.stem.removesuffix("_edit_session") or "image"
        return Path(f"{stem}.png")

    def _session_save_target(self) -> Path:
        if not self.session.get("standalone_image_session"):
            translated_path = str(
                self.session.get("translated_image_path") or ""
            ).strip()
            if translated_path:
                return Path(translated_path).expanduser().resolve()
        return (
            Path(
                self.session.get("edited_image_path")
                or self.session_path.with_name(f"{self.session_path.stem}_edited.png")
            )
            .expanduser()
            .resolve()
        )

    @staticmethod
    def _unique_export_target(target: Path, used: set[Path]) -> Path:
        candidate = target
        index = 2
        while candidate in used or candidate.exists():
            candidate = target.with_name(f"{target.stem}_{index}{target.suffix}")
            index += 1
        used.add(candidate)
        return candidate

    def save_plain_rendered_image(self, _checked: bool = False) -> None:
        self._prepare_current_session_for_export()
        suggested = self._session_export_relative_path(
            self.session_path, self.session
        ).name
        start = DEFAULT_EXPORT_DIRECTORY / suggested
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "현재 이미지 내보내기",
            str(start),
            "이미지 (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        if selected:
            self._export_sessions([self.session_path], Path(selected), single_file=True)

    def export_selected_images(self, _checked: bool = False) -> None:
        self._choose_export_folder(self._selected_session_paths())

    def export_all_images(self, _checked: bool = False) -> None:
        self._choose_export_folder(list(self.related_session_paths))

    def _choose_export_folder(self, session_paths: list[Path]) -> None:
        if not session_paths:
            return
        self._prepare_current_session_for_export()
        selected = QFileDialog.getExistingDirectory(
            self,
            f"{len(session_paths)}개 이미지 내보낼 폴더 선택",
            str(DEFAULT_EXPORT_DIRECTORY),
        )
        if selected:
            self._export_sessions(session_paths, Path(selected), single_file=False)

    def _export_sessions_work(
        self,
        session_paths: list[Path],
        destination: Path,
        *,
        single_file: bool,
        progress=None,
    ) -> tuple[list[Path], list[str], list[str]]:
        exported: list[Path] = []
        failures: list[str] = []
        warnings: list[str] = []
        used: set[Path] = set()
        total = len(session_paths)
        for index, session_path in enumerate(session_paths):
            display_name = session_path.name
            succeeded = False
            try:
                session = load_session(session_path)
                relative_path = self._session_export_relative_path(
                    session_path, session
                )
                display_name = relative_path.as_posix()
                if progress is not None:
                    progress(index, total, f"{display_name} 렌더링 중")
                image, render_errors = render_session_image(session)
                target = (
                    destination if single_file else destination / relative_path
                ).resolve()
                if not single_file:
                    target = self._unique_export_target(target, used)
                self._save_image_to_target(image, target)
                exported.append(target)
                warnings.extend(render_errors)
                succeeded = True
            except Exception as exc:
                failures.append(f"{session_path.name}: {exc}")
            finally:
                if progress is not None:
                    state = "완료" if succeeded else "실패"
                    progress(index + 1, total, f"{display_name} {state}")
        return exported, failures, warnings

    def _export_sessions(
        self, session_paths: list[Path], destination: Path, *, single_file: bool
    ) -> None:
        if self._export_running or not session_paths:
            return
        total = len(session_paths)
        progress_dialog = QProgressDialog("내보내기 준비 중", "", 0, total, self)
        progress_dialog.setObjectName("ExportProgressDialog")
        progress_dialog.setWindowTitle("이미지 내보내기")
        progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        progress_dialog.setCancelButton(None)
        progress_dialog.setMinimumDuration(0)
        progress_dialog.setAutoClose(False)
        progress_dialog.setAutoReset(False)
        progress_dialog.setMinimumWidth(420)
        progress_bar = progress_dialog.findChild(QProgressBar)
        if progress_bar is not None:
            progress_bar.setObjectName("ExportProgressBar")
            progress_bar.setTextVisible(False)
            progress_bar.style().unpolish(progress_bar)
            progress_bar.style().polish(progress_bar)
        progress_dialog.show()
        self._export_running = True

        def _progress(completed: int, count: int, detail: str) -> None:
            progress_dialog.setRange(0, count)
            progress_dialog.setValue(completed)
            progress_dialog.setLabelText(f"{detail}\n{completed}/{count} 처리")

        def _failure(_message: str) -> None:
            self._export_running = False
            progress_dialog.close()

        def _success(result: tuple[list[Path], list[str], list[str]]) -> None:
            exported, failures, warnings = result
            self._export_running = False
            progress_dialog.setValue(total)
            if failures:
                progress_dialog.close()
            else:
                progress_dialog.setLabelText(
                    f"내보내기 완료\n{len(exported)}개 이미지 저장됨"
                )
                QTimer.singleShot(1100, progress_dialog.close)
            if exported:
                destination_text = exported[0] if single_file else destination.resolve()
                self.status_label.setText(
                    f"{len(exported)}개 이미지 내보내기 완료: {destination_text}"
                )
                self._show_save_toast(f"{len(exported)}개 이미지 내보내기 완료")
            if failures:
                QMessageBox.warning(
                    self,
                    "일부 이미지 내보내기 실패",
                    "\n".join(failures[:8]),
                )
            elif warnings:
                self.status_label.setText(
                    self.status_label.text() + f"\n렌더링 경고 {len(warnings)}건"
                )

        self._run_background(
            lambda report: self._export_sessions_work(
                session_paths,
                destination,
                single_file=single_file,
                progress=report,
            ),
            _success,
            working_message=f"{total}개 이미지를 내보내는 중입니다.",
            on_failure=_failure,
            on_progress=_progress,
        )

    def render_and_save(
        self,
        _checked: bool = False,
    ) -> None:
        self.commit_region_form(mark_dirty=False)
        self._persist_editor_control_settings()
        self._persist_output_settings()
        save_session(self.session_path, self.session)
        try:
            output_path = self._session_save_target()
            self.session["edited_image_path"] = str(output_path)
            save_session(self.session_path, self.session)
            image, output_path, render_errors = rerender_session(self.session_path)
            self.session = load_session(self.session_path)
            if not render_errors:
                self._flatten_fast_editor_layers_after_save(output_path)
            save_session(self.session_path, self.session)
            package_warnings: list[str] = []
            try:
                embed_editor_package(output_path, self.session_path)
            except Exception as exc:
                package_warnings.append(f"{output_path}: {exc}")
            self.reload_display_image()
            message = f"렌더링 결과를 저장했습니다: {output_path}"
            if render_errors:
                message += (
                    "\n일부 영역 렌더링 경고가 있어 기준값은 갱신하지 않았습니다.\n"
                    + "\n".join(render_errors[:5])
                )
            if package_warnings:
                message += "\nEditor package embedding warnings:\n" + "\n".join(
                    package_warnings[:3]
                )
            self.status_label.setText(message)
            self._show_save_toast(f"{output_path.name} 저장 완료")
        except Exception as exc:
            QMessageBox.critical(self, "렌더링 실패", str(exc))

    def _capture_related_sessions(self) -> dict[str, dict[str, Any]]:
        current_key = os.path.normcase(str(self.session_path.resolve()))
        snapshots: dict[str, dict[str, Any]] = {}
        for path in self.related_session_paths:
            resolved = Path(path).resolve()
            if (
                resolved.suffix.lower() != ".json"
                or os.path.normcase(str(resolved)) == current_key
                or not resolved.is_file()
            ):
                continue
            snapshots[str(resolved)] = copy.deepcopy(load_session(resolved))
        return snapshots

    def _capture_state(
        self, *, include_related_sessions: bool = False
    ) -> dict[str, Any]:
        masks: dict[str, bytes] = {}
        for region in self.session.get("regions", []):
            path = region.get("mask_path")
            if path and Path(path).exists():
                masks[str(path)] = Path(path).read_bytes()
        inpaint_mask_path = self.session.get("inpaint_mask_path")
        if inpaint_mask_path and Path(inpaint_mask_path).exists():
            masks[str(inpaint_mask_path)] = Path(inpaint_mask_path).read_bytes()
        restore_mask_path = self.session.get("restore_mask_path")
        if restore_mask_path and Path(restore_mask_path).exists():
            masks[str(restore_mask_path)] = Path(restore_mask_path).read_bytes()
        cover_mask_path = self.session.get("text_cover_mask_path")
        if cover_mask_path and Path(cover_mask_path).is_file():
            masks[str(cover_mask_path)] = Path(cover_mask_path).read_bytes()
        overlay_path = self.session.get("paint_overlay_path")
        overlay = (
            Path(overlay_path).read_bytes()
            if overlay_path and Path(overlay_path).exists()
            else None
        )
        state = {
            "session": copy.deepcopy(self.session),
            "masks": masks,
            "overlay_path": overlay_path,
            "overlay": overlay,
            "selected_index": self.selected_index,
        }
        if include_related_sessions:
            state["related_sessions"] = self._capture_related_sessions()
        return state

    def _restore_state(self, state: dict[str, Any]) -> None:
        allowed_related_paths = {
            os.path.normcase(str(Path(path).resolve())): Path(path).resolve()
            for path in getattr(self, "related_session_paths", [self.session_path])
            if Path(path).resolve() != self.session_path.resolve()
            and Path(path).resolve().suffix.lower() == ".json"
            and Path(path).resolve().is_file()
        }
        for path, session in state.get("related_sessions", {}).items():
            target = allowed_related_paths.get(
                os.path.normcase(str(Path(path).resolve()))
            )
            if target is not None and isinstance(session, dict):
                save_session(target, copy.deepcopy(session))
        self.session = copy.deepcopy(state["session"])
        self._dirty_region_ids = {
            str(region_id)
            for region_id in self.session.get("editor_dirty_region_ids", [])
            if str(region_id)
        }
        for path, mask in state.get("masks", {}).items():
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(mask, (bytes, bytearray)):
                target.write_bytes(mask)
            else:
                _save_mask(target, mask)
        overlay_path = state.get("overlay_path")
        overlay = state.get("overlay")
        if overlay_path and overlay is not None:
            target = Path(overlay_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(overlay, (bytes, bytearray)):
                target.write_bytes(overlay)
            else:
                _array_to_overlay_image(overlay).save(target)
        self.selected_index = state.get("selected_index")
        save_session(self.session_path, self.session)
        self.refresh_region_list()
        self.load_selected_region_to_form()
        self.reload_page_preview()

    def _push_history(
        self, label: str = "편집", *, include_related_sessions: bool = False
    ) -> None:
        state = (
            self._capture_state(include_related_sessions=True)
            if include_related_sessions
            else self._capture_state()
        )
        state["history_label"] = str(label or "편집")
        self.history.append(state)
        if len(self.history) > 80:
            self.history.pop(0)
        self.redo_stack.clear()
        self._refresh_history_menu()

    def _refresh_history_menu(self) -> None:
        if not hasattr(self, "history_menu"):
            return
        self.history_menu.clear()
        if self.history:
            for steps, state in enumerate(reversed(self.history), start=1):
                label = str(state.get("history_label") or "편집")
                action = self.history_menu.addAction(f"{steps}. {label}")
                action.triggered.connect(
                    lambda _checked=False, count=steps: self.undo_steps(count)
                )
        else:
            empty_action = self.history_menu.addAction("실행 취소할 작업이 없습니다")
            empty_action.setEnabled(False)

        undo_label = (
            str(self.history[-1].get("history_label") or "편집") if self.history else ""
        )
        redo_label = (
            str(self.redo_stack[-1].get("history_label") or "편집")
            if self.redo_stack
            else ""
        )
        self.undo_action.setEnabled(bool(self.history))
        self.redo_action.setEnabled(bool(self.redo_stack))
        self.undo_action.setToolTip(
            f"실행 취소: {undo_label} (Ctrl+Z)"
            if undo_label
            else "실행 취소할 작업이 없습니다"
        )
        self.redo_action.setToolTip(
            f"다시 실행: {redo_label} (Ctrl+Shift+Z)"
            if redo_label
            else "다시 실행할 작업이 없습니다"
        )

    def undo(self) -> None:
        self.undo_steps(1)

    def undo_steps(self, count: int) -> None:
        steps = min(max(0, int(count)), len(self.history))
        if steps <= 0:
            return
        current = self._capture_state()
        related_current: Optional[dict[str, dict[str, Any]]] = None
        undone_labels: list[str] = []
        for _ in range(steps):
            previous = self.history.pop()
            if "related_sessions" in previous:
                if related_current is None:
                    related_current = self._capture_related_sessions()
                current["related_sessions"] = related_current
                related_current = previous["related_sessions"]
            label = str(previous.get("history_label") or "편집")
            current["history_label"] = label
            self.redo_stack.append(current)
            current = previous
            undone_labels.append(label)
        if related_current is not None:
            current["related_sessions"] = related_current
        self._restore_state(current)
        self._refresh_history_menu()
        if steps == 1:
            self.status_label.setText(f"실행 취소: {undone_labels[0]}")
        else:
            self.status_label.setText(
                f"{steps}개 작업을 실행 취소했습니다: {undone_labels[-1]}까지"
            )

    def redo(self) -> None:
        if not self.redo_stack:
            return
        state = self.redo_stack.pop()
        label = str(state.get("history_label") or "편집")
        current = self._capture_state()
        if "related_sessions" in state:
            current["related_sessions"] = self._capture_related_sessions()
        current["history_label"] = label
        self.history.append(current)
        self._restore_state(state)
        self._refresh_history_menu()
        self.status_label.setText(f"다시 실행: {label}")

    def closeEvent(self, event) -> None:
        self._ai_jobs.close()
        self._ai_sfx_timer.stop()
        layout = self._saved_section("window_layout")
        layout["geometry"] = bytes(self.saveGeometry().toHex()).decode("ascii")
        layout[self._splitter_layout_key()] = bytes(self.splitter.saveState().toHex()).decode("ascii")
        self.editor_settings["window_layout"] = layout
        try:
            self.commit_region_form(mark_dirty=False)
            self._persist_editor_control_settings()
            self._persist_output_settings()
            save_session(self.session_path, self.session)
        except Exception:
            pass
        super().closeEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "brush_shape_label_action"):
            compact = self.width() < 1500
            narrow = self.width() < 1320
            style = (
                Qt.ToolButtonStyle.ToolButtonIconOnly if compact
                else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            )
            for action in (self.undo_action, self.redo_action):
                button = self.action_toolbar.widgetForAction(action)
                if button is not None and button.toolButtonStyle() != style:
                    button.setToolButtonStyle(style)
            slider_width = 64 if narrow else 92 if compact else 120
            if self.brush_slider.width() != slider_width:
                self.brush_slider.setFixedWidth(slider_width)
            self.brush_shape_label_action.setVisible(not narrow)
        if hasattr(self, "save_toast") and self.save_toast.isVisible():
            self._position_save_toast()


def _write_lifecycle_log(message: str) -> None:
    try:
        repo_root = Path(__file__).resolve().parents[1]
        log_dir = repo_root / "output" / "advanced_editor_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "advanced_editor_lifecycle.log"
        timestamp = datetime.now().isoformat(timespec="seconds")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{timestamp} PID={os.getpid()} {message}\n")
    except Exception:
        pass


def launch(session_path: str | None = None, *, draft=None, loading=None) -> int:
    app = editor_application()
    app.setWindowIcon(QIcon(str(EDITOR_ICON)))
    app.setQuitOnLastWindowClosed(False)
    if session_path is None:
        dialog = OpenEditorJobDialog()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return 0
        session_path = str(dialog.session_path)
        draft = getattr(dialog, "draft", None)
    if loading is None:
        register_editor_ui_font()
        loading = EditorLoadingDialog()
    loading.set_message("편집 작업을 여는 중…", "페이지와 미리보기 준비 중")
    loading.show()

    def prepare():
        path = resolve_editor_session_input(session_path)
        _write_lifecycle_log(f"launch started session={path}")
        prepared = _prepare_editor_page(Path(path))
        fonts_root = (Path(__file__).resolve().parents[1] / "fonts").resolve()
        fonts = [
            _font_descriptor(font_path, fonts_root)
            for font_path in AdvancedEditorWindow._font_files_under(fonts_root)
        ]
        return prepared, fonts

    try:
        prepared, fonts = run_loading_task(prepare)
        window = AdvancedEditorWindow(str(prepared.path), prepared=prepared, font_descriptors=fonts)
        if getattr(window, "_start_maximized", False):
            window.showMaximized()
        else:
            window.showNormal()
    finally:
        loading.hide()
    app.setQuitOnLastWindowClosed(True)
    window.raise_()
    window.activateWindow()

    if sys.platform == "win32":
        try:
            import ctypes

            hwnd = int(window.winId())
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass

    _write_lifecycle_log("window shown")
    app.aboutToQuit.connect(lambda: _write_lifecycle_log("application quitting"))
    if draft:
        QTimer.singleShot(0, lambda: window._preview_history_draft(draft))
    exit_code = app.exec()
    _write_lifecycle_log(f"event loop exited code={exit_code}")
    return exit_code


def main() -> int:
    try:
        return launch(sys.argv[1] if len(sys.argv) > 1 else None)
    except Exception as exc:
        try:
            repo_root = Path(__file__).resolve().parents[1]
            log_dir = repo_root / "output" / "advanced_editor_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            crash_log = log_dir / "advanced_editor_crash.log"
            with open(crash_log, "a", encoding="utf-8") as f:
                f.write("\n--- Advanced editor crash ---\n")
                f.write(f"Session: {sys.argv[1] if len(sys.argv) > 1 else ''}\n")
                f.write(traceback.format_exc())
        except Exception:
            pass
        app = editor_application()
        QMessageBox.critical(None, "고급 편집기 실행 실패", str(exc))
        print(f"고급 편집기 실행 실패: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
