"""Show startup feedback before importing the editor and its render dependencies."""

import os
import sys
from importlib import import_module
from pathlib import Path

from PyQt6.QtCore import QEventLoop, QPointF, QRectF, Qt, QThread, QVariantAnimation
from PyQt6.QtGui import QBrush, QColor, QConicalGradient, QFontDatabase, QIcon, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget,
)


EDITOR_ICON = Path(__file__).resolve().parents[1] / "assets" / "nene-himekawa-editor.ico"


def editor_application() -> QApplication:
    app = QApplication.instance()
    if app is not None:
        return app
    args = sys.argv[:1]
    if sys.platform == "win32" and not os.environ.get("QT_QPA_PLATFORM"):
        # FreeType gives small KoPubWorld UI text neutral, grayscale edges on Windows.
        args += ["-platform", "windows:fontengine=freetype"]
    return QApplication(args)


def register_editor_ui_font():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return
    # Qt may not enumerate fonts installed for the current Windows user.
    font_dir = Path(local_app_data) / "Microsoft" / "Windows" / "Fonts"
    styles = QFontDatabase.styles("KoPubWorldDotum_Pro")
    for style in ("Medium", "Bold"):
        font_path = font_dir / f"KoPubWorld Dotum_Pro {style}.otf"
        if style not in styles and font_path.is_file():
            QFontDatabase.addApplicationFont(str(font_path))


def allow_loading_animation():
    if sys.platform == "win32":
        import ctypes

        enabled = ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    return True


class LoadingIndicator(QWidget):
    def __init__(self, *, search=False):
        super().__init__()
        self._search = search
        size = 18 if search else 34
        self.setFixedSize(size, size)
        self._motion = QVariantAnimation(self)
        self._motion.setDuration(1500)
        self._motion.setStartValue(0.0)
        self._motion.setEndValue(1.0)
        self._motion.setLoopCount(-1)
        self._motion.valueChanged.connect(lambda _value: self.update())

    def showEvent(self, event):
        super().showEvent(event)
        if allow_loading_animation():
            self._motion.start()

    def hideEvent(self, event):
        self._motion.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(self.width() / 18, self.height() / 18)
        phase = float(self._motion.currentValue())
        if self._search:
            self._paint_search(painter, phase)
        else:
            self._paint_comic(painter, phase)

    @staticmethod
    def _paint_search(painter, phase):
        ink = QColor("#554fd1")
        pen = QPen(ink, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawEllipse(QRectF(1.5, 1.5, 11.5, 11.5))
        painter.drawLine(QPointF(11.5, 11.5), QPointF(16.25, 16.25))
        sweep = QConicalGradient(QPointF(7.25, 7.25), 90 - phase * 360)
        transparent_ink = QColor(ink)
        transparent_ink.setAlpha(0)
        sweep.setColorAt(0, ink)
        sweep.setColorAt(0.30, transparent_ink)
        sweep.setColorAt(1, transparent_ink)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(sweep))
        painter.drawEllipse(QRectF(3.5, 3.5, 7.5, 7.5))

    @staticmethod
    def _paint_comic(painter, phase):
        ink = QColor("#b5b5ff")
        painter.setPen(QPen(ink, 1))
        painter.drawRoundedRect(QRectF(1.5, 1.5, 15, 15), 2, 2)
        painter.setPen(Qt.PenStyle.NoPen)
        position = phase * 3
        current = int(position) % 3
        fraction = position % 1
        strengths = [0.25] * 3
        strengths[current] += 0.75 * (1 - fraction)
        strengths[(current + 1) % 3] += 0.75 * fraction
        panels = (QRectF(4, 4, 10, 4), QRectF(4, 10, 4, 4), QRectF(10, 10, 4, 4))
        for panel, strength in zip(panels, strengths):
            ink.setAlphaF(strength)
            painter.setBrush(ink)
            painter.drawRoundedRect(panel, 1, 1)


class EditorLoadingDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        # Let the compositor show through until Qt has painted the card.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedWidth(324)
        self.setStyleSheet("""
            QFrame#EditorLoadingCard {
                background: #1b1e30;
                border: 1px solid #444966;
                border-radius: 13px;
            }
            QLabel {
                background: transparent;
                font-family: "KoPubWorldDotum_Pro", "Malgun Gothic";
                font-size: 16px; font-weight: 700; color: #f0f5f8;
            }
            QLabel#EditorLoadingDetail {
                font-size: 13px; font-weight: 500; color: #c0cdd7;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        card = QFrame(self)
        card.setObjectName("EditorLoadingCard")
        layout.addWidget(card)
        body = QHBoxLayout(card)
        body.setContentsMargins(20, 17, 20, 18)
        body.setSpacing(14)
        body.addWidget(LoadingIndicator())
        labels = QVBoxLayout()
        labels.setSpacing(4)
        self._title = QLabel(card)
        self._detail = QLabel(card)
        self._detail.setObjectName("EditorLoadingDetail")
        labels.addWidget(self._title)
        labels.addWidget(self._detail)
        body.addLayout(labels, 1)
        self.set_message("고급 편집기 시작 중…", "편집기 준비 중")

    def set_message(self, title, detail):
        self.setWindowTitle(title)
        self._title.setText(title)
        self._detail.setText(detail)

    def reject(self):
        # Opening has no cancellation step. The caller hides the dialog on completion.
        pass


class _LoadingTask(QThread):
    def __init__(self, work):
        super().__init__()
        self._work = work
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self._work()
        except Exception as exc:
            self.error = exc


def run_loading_task(work):
    """Run file and image preparation while Qt continues to paint the modal dialog."""
    task = _LoadingTask(work)
    loop = QEventLoop()
    task.finished.connect(loop.quit)
    task.start()
    loop.exec()
    task.wait()
    if task.error is not None:
        raise task.error
    return task.result


def main():
    app = editor_application()
    app.setWindowIcon(QIcon(str(EDITOR_ICON)))
    app.setQuitOnLastWindowClosed(False)
    register_editor_ui_font()
    startup = EditorLoadingDialog()
    startup.show()

    try:
        draft = None
        session = sys.argv[1] if len(sys.argv) > 1 else None
        if session is None:
            OpenEditorJobDialog = run_loading_task(
                lambda: import_module("advanced_editor.job_picker").OpenEditorJobDialog
            )
            picker = OpenEditorJobDialog()
            picker.show()
            startup.hide()
            if picker.exec() != QDialog.DialogCode.Accepted:
                return 0
            session = str(picker.session_path)
            draft = getattr(picker, "draft", None)
            startup.set_message("편집 작업을 여는 중…", "페이지와 미리보기 준비 중")
            startup.adjustSize()
            startup.move(picker.geometry().center() - startup.rect().center())
            startup.show()
        launch = run_loading_task(lambda: import_module("advanced_editor.launcher").launch)
        return launch(session, draft=draft, loading=startup)
    except Exception as exc:
        startup.hide()
        QMessageBox.critical(None, "고급 편집기 실행 실패", str(exc))
        return 1
    finally:
        startup.hide()


if __name__ == "__main__":
    raise SystemExit(main())
