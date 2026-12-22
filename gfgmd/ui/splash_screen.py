# splash_screen.py - a small startup splash with live loading progress

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout, QWidget

from gfgmd.config.defaults import AppInfo
from gfgmd.utils.logging import write_log

# Windows 11's dark window grey, border, and corners (components/Theme.qml), whatever the theme: the
# splash shows before the theme is read.
_FRAME_STYLE = (
    "#container { background: #202020; border-radius: 8px;"
    " border: 1px solid #3d3d3d; }"
)
_BAR_STYLE = (
    "QProgressBar { background: rgba(255,255,255,0.08); border: none;"
    " border-radius: 3px; }"
    "QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
    " stop:0 #f43f5e, stop:1 #be123c); border-radius: 3px; }"  # the icon gradient (scripts/make_icons.py)
)


class SplashScreen(QWidget):
    """Frameless startup splash with a status label and progress bar."""

    def __init__(self, logo_path: str) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(440, 260)
        self._build_ui(logo_path)
        self._center_on_screen()

    def _build_ui(self, logo_path: str) -> None:
        """Assemble the logo, title, status text, and progress bar."""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        container = QFrame(self)
        container.setObjectName("container")
        container.setStyleSheet(_FRAME_STYLE)
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(36, 32, 36, 28)
        layout.setSpacing(6)

        logo = QLabel(container)
        pixmap = QPixmap(logo_path)
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaledToHeight(64, Qt.TransformationMode.SmoothTransformation))
        logo.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(logo)
        layout.addSpacing(14)

        title = QLabel(AppInfo.APP_NAME, container)
        title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        title.setStyleSheet("color: #f2f2f2; font-size: 17px; font-weight: 600;")
        layout.addWidget(title)
        layout.addStretch()

        self._status = QLabel("Starting up...", container)
        self._status.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._status.setStyleSheet("color: #9aa0a6; font-size: 12px;")
        layout.addWidget(self._status)

        bar_row = QVBoxLayout()
        bar_row.setSpacing(4)

        self._bar = QProgressBar(container)
        self._bar.setRange(0, 100)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)
        self._bar.setStyleSheet(_BAR_STYLE)
        bar_row.addWidget(self._bar)

        self._percent = QLabel("0%", container)
        self._percent.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._percent.setStyleSheet("color: #6b7280; font-size: 10px;")
        bar_row.addWidget(self._percent)

        layout.addLayout(bar_row)

    def _center_on_screen(self) -> None:
        """Center the splash on its screen."""
        try:
            screen = self.screen()
            if screen is not None:
                geo = screen.geometry()
                self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
        except Exception as error:
            write_log(f"Splash center failed: {error}", "critical")

    def set_stage(self, text: str, percent: int) -> None:
        """Update the status text and animate the bar to a new percent."""
        try:
            self._status.setText(text)
            self._percent.setText(f"{percent}%")
            anim = QPropertyAnimation(self._bar, b"value", self)
            anim.setDuration(280)
            anim.setStartValue(self._bar.value())
            anim.setEndValue(percent)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            self._anim = anim  # keep a reference so the animation isn't collected mid-flight
        except Exception as error:
            write_log(f"Splash progress update failed: {error}", "critical")
