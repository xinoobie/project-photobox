"""Live Preview Screen: real camera feed + pose tips.

Shows the live feed of whatever camera the CameraManager finds (webcam, capture
card, camera in webcam mode, ...). Camera search runs in a worker thread so the
kiosk UI never freezes, and a watchdog reconnects if the device drops.
"""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QVBoxLayout

from app_core.config import Config
from app_core.logging_config import get_logger
from camera_engine import get_camera_manager

from .. import art
from ..theme import ACCENT_HI, heading, text_style
from ..widgets import RoundButton, icon_pixmap
from .base_screen import BaseScreen

logger = get_logger("xinoobie.customer_interface.live_preview")

config = Config.instance()
_camera_mgr = get_camera_manager()

TIPS = [("hand", "Pose V"), ("smile", "Smile"), ("eye", "Look Here")]


class _ConnectWorker(QThread):
    """Finds + opens a camera off the GUI thread (opening a device can take seconds)."""

    done = Signal(object)  # CameraInfo | None

    def __init__(self, mgr, preferred, allow_mock, parent=None):
        super().__init__(parent)
        self._mgr, self._preferred, self._allow_mock = mgr, preferred, allow_mock

    def run(self):
        info = None
        try:
            info = self._mgr.connect_best(self._preferred, allow_mock=self._allow_mock)
            if info is None:  # maybe replugged on another port: rescan once
                self._mgr.discover()
                info = self._mgr.connect_best(self._preferred, allow_mock=self._allow_mock)
        except Exception:
            logger.exception("Camera connect failed")
        self.done.emit(info)


class LivePreviewScreen(BaseScreen):
    """Live camera preview with pose tips and the shutter button."""

    FRAME_INTERVAL_MS = 33   # ~30 fps
    WATCHDOG_MS = 2000

    _STATES = {
        "searching": ("#F59E0B", "Mencari kamera..."),
        "connected": ("#22C55E", "Terhubung"),
        "none": ("#EF4444", "Kamera tidak ditemukan"),
        "lost": ("#EF4444", "Kamera terputus, menyambung ulang..."),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = "searching"
        self._worker = None
        self._last_frame_id = -1
        self._mirror = True
        self._showing_frame = False
        self._frame_timer = QTimer(self)
        self._frame_timer.timeout.connect(self._on_frame_tick)
        self._watchdog = QTimer(self)
        self._watchdog.timeout.connect(self._on_watchdog)

    # ---- UI ----------------------------------------------------------------
    def setup_ui(self):
        self._status_pill = QLabel()
        lay = self.build_page(dark=True, header_right=self._status_pill, shadow=False,
                              margins=(48, 32, 48, 32))
        body = QHBoxLayout()
        body.setSpacing(32)

        left = QVBoxLayout()
        self._preview_label = QLabel("Menunggu kamera...")
        self._preview_label.setAlignment(Qt.AlignCenter)
        # The pixmap must not drive the label's size (would grow every frame).
        self._preview_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self._preview_label.setMinimumSize(480, 270)
        self._set_preview_placeholder_style()
        left.addWidget(self._preview_label, 1)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate while searching for a camera
        left.addWidget(self._progress)
        body.addLayout(left, 7)

        right = QVBoxLayout()
        right.setSpacing(16)
        t = QLabel("Tips Pose:")
        t.setStyleSheet(heading(30, "#FFFFFF", 800))
        right.addWidget(t)
        for icon_name, text in TIPS:
            row = QHBoxLayout()
            row.setSpacing(16)
            ic = QLabel()
            ic.setFixedSize(60, 60)
            ic.setAlignment(Qt.AlignCenter)
            ic.setStyleSheet("background:rgba(255,255,255,0.12);border-radius:30px;")
            ic.setPixmap(icon_pixmap(icon_name, "#FFFFFF", 30, 2))
            lbl = QLabel(text)
            lbl.setStyleSheet(text_style(24, "#FFFFFF", 600))
            row.addWidget(ic)
            row.addWidget(lbl, 1)
            right.addLayout(row)
        right.addStretch(1)
        body.addLayout(right, 2)
        lay.addLayout(body, 1)

        bar = QHBoxLayout()
        bar.setSpacing(24)
        back = RoundButton("arrow-left", "glass", 72)
        back.clicked.connect(self.nav("instructions"))
        bar.addWidget(back)
        bar.addStretch(1)
        hint = QLabel("Tekan tombol untuk mulai!")
        hint.setStyleSheet(text_style(26, "#FFFFFF", 600))
        bar.addWidget(hint)
        self._shutter = RoundButton("camera", "primary", 96, 44)
        self._shutter.clicked.connect(self._on_start_session)
        bar.addWidget(self._shutter)
        bar.addStretch(1)
        bar.addSpacing(72)
        lay.addLayout(bar)
        self._set_status("searching")

    def _set_preview_placeholder_style(self):
        self._preview_label.setStyleSheet(
            "background:rgba(255,255,255,0.07);border:2px dashed rgba(255,255,255,0.28);"
            "border-radius:28px;font-size:22px;color:#CFC8F5;"
        )
        self._showing_frame = False

    def _set_status(self, state: str, detail: str = ""):
        color, text = self._STATES[state]
        self._state = state
        self._status_pill.setText(f"●  {detail or text}")
        self._status_pill.setStyleSheet(
            f"color:{color};font-size:18px;font-weight:700;background:rgba(255,255,255,0.10);"
            f"border:1.5px solid {color};border-radius:20px;padding:8px 20px;"
        )

    def _on_start_session(self):
        self.logger.info("Start session triggered: %s", getattr(self.main_window(), "session_id", "S-UNKNOWN"))
        self.go("countdown")

    # ---- camera lifecycle ------------------------------------------------------
    def showEvent(self, event):
        """Screen shown: make sure a camera is open and start rendering."""
        super().showEvent(event)
        self._start_camera()

    def hideEvent(self, event):
        """Stop rendering. The camera stays open: countdown/capture need it.

        It is released in MainApplicationWindow.closeEvent.
        """
        self._frame_timer.stop()
        self._watchdog.stop()
        super().hideEvent(event)

    def _start_camera(self):
        if _camera_mgr.is_camera_connected():
            self._on_camera_ready(_camera_mgr.get_active().get_info())
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._set_status("searching")
        self._progress.setRange(0, 0)
        self._progress.show()
        settings = config.camera_settings
        self._worker = _ConnectWorker(
            _camera_mgr, settings.get("device_id"), bool(settings.get("allow_mock_fallback", False)), self
        )
        self._worker.done.connect(self._on_connect_done)
        self._worker.start()

    def _on_connect_done(self, info):
        self._progress.hide()
        if info is None:
            self._set_status("none")
            self._preview_label.setPixmap(QPixmap())
            self._set_preview_placeholder_style()
            self._preview_label.setText(
                "📷  Kamera tidak ditemukan\nPeriksa kabel/driver, atau aplikasi lain yang memakai kamera"
            )
            self._watchdog.start(3000)  # keep trying
            return
        self._on_camera_ready(info)

    def _on_camera_ready(self, info):
        self._progress.hide()
        self._mirror = bool(config.camera_settings.get("mirror_preview", True))
        self._last_frame_id = -1
        self._set_status("connected", f"Terhubung: {info.label}")
        self._frame_timer.start(self.FRAME_INTERVAL_MS)
        self._watchdog.start(self.WATCHDOG_MS)
        self.logger.info("Preview using %s (%dx%d)", info.device_id, info.resolution_width, info.resolution_height)

    def _on_watchdog(self):
        """Detect a dropped camera and bring it back."""
        if _camera_mgr.is_camera_connected():
            return
        if self._state == "connected":
            self._frame_timer.stop()
            self._set_status("lost")
        self._start_camera()

    def _on_frame_tick(self):
        fid = _camera_mgr.frame_id()
        if fid == self._last_frame_id:
            return
        frame = _camera_mgr.read_frame()
        if frame is None:
            return
        self._last_frame_id = fid
        lw, lh = self._preview_label.width(), self._preview_label.height()
        if lw < 2 or lh < 2:
            return
        h, w = frame.shape[:2]
        scale = min(lw / w, lh / h)
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        frame = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        if self._mirror:  # preview only: saved photos are never mirrored
            frame = cv2.flip(frame, 1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        # Show the selected filter live on the camera preview (same engine
        # implementation used for the final photo, so preview == output).
        mw = self.main_window()
        fname = getattr(mw, "selected_filter", None) or "Normal"
        intensity = getattr(mw, "filter_intensity", 1.0)
        if fname != "Normal":
            if fname == "Soft Flash Beauty":
                # Process at a capped resolution to keep the preview real-time,
                # then upscale to the display size.
                proc = rgb
                if proc.shape[1] > 320:
                    ph = max(1, int(proc.shape[0] * 320 / proc.shape[1]))
                    proc = cv2.resize(proc, (320, ph), interpolation=cv2.INTER_AREA)
                proc = art.apply_filter(proc, fname, intensity)
                rgb = cv2.resize(proc, (nw, nh), interpolation=cv2.INTER_LINEAR)
            else:
                rgb = art.apply_filter(rgb, fname, intensity)
        rgb = np.ascontiguousarray(rgb)

        image = QImage(rgb.data, nw, nh, rgb.strides[0], QImage.Format_RGB888).copy()
        if not self._showing_frame:
            self._preview_label.setStyleSheet("background:transparent;border:none;")
            self._showing_frame = True
        self._preview_label.setPixmap(art.rounded_pixmap(image, nw, nh, 28))
