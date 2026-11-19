"""End-to-end walk through the customer flow using the REAL main window (offscreen Qt)."""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    from app_core.config import Config
    from camera_engine import get_camera_manager
    from customer_interface.main_window import MainApplicationWindow
    from customer_interface.screens.printing_screen import PrintingScreen

    Config.instance()._data.setdefault("camera", {})["allow_mock_fallback"] = True
    old_step, PrintingScreen.STEP = PrintingScreen.STEP, 60.0     # finish "printing" fast
    w = MainApplicationWindow()
    w.show()
    app.processEvents()
    yield w
    PrintingScreen.STEP = old_step
    worker = w.screens["live_preview"]._worker
    if worker is not None:
        worker.wait(5000)
    get_camera_manager().shutdown()
    w.close()
    app.processEvents()


def pump(app, seconds: float = 0.2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def where(w) -> str:
    return next(name for name, s in w.screens.items() if s is w.current_screen)


def test_all_19_screens_load(window):
    assert len(window.screens) == 19


def test_full_session_flow(app, window):
    w, S = window, window.screens
    w.show_screen("welcome")

    S["welcome"]._on_start_clicked()
    assert where(w) == "language"

    S["language"]._group.select(1)                       # English
    S["language"]._on_proceed()
    assert where(w) == "package" and w.session_id

    S["package"]._group.select(2)                        # Premium
    S["package"]._on_next()
    assert where(w) == "layout" and w.package["name"] == "Premium"

    S["layout"]._on_next()
    assert where(w) == "frame" and w.selected_layout

    S["frame"]._group.select(2)
    S["frame"]._on_next()
    assert where(w) == "filter" and w.selected_frame == "Sky Pastel"

    S["filter"]._group.select(2)                         # B&W
    S["filter"]._on_next()
    assert where(w) == "instructions" and w.selected_filter == "B&W"

    S["instructions"]._on_next()
    assert where(w) == "live_preview"
    pump(app, 2.5)                                       # mock camera connects, frames render
    lp = S["live_preview"]
    assert lp._state == "connected"
    assert lp._preview_label.pixmap() is not None and not lp._preview_label.pixmap().isNull()

    lp._on_start_session()
    assert where(w) == "countdown"
    cd = S["countdown"]
    assert cd._countdown_value == 3
    for _ in range(3):
        cd._countdown_tick()
    assert where(w) == "capture"

    S["capture"]._on_continue()
    assert where(w) == "photo_selection"
    ps = S["photo_selection"]
    for i in range(4):
        ps._toggle(i)
    ps._on_next()
    assert where(w) == "photo_editor" and len(w.selected_photos) == 4

    S["photo_editor"]._sliders["brightness"][0].setValue(20)
    S["photo_editor"]._on_done()
    assert where(w) == "final_preview"
    assert w.final_edits["frame"] == "Sky Pastel" and w.final_edits["filter"] == "B&W"
    assert abs(w.final_edits["edits"]["brightness"] - 1.2) < 1e-6

    S["final_preview"]._on_payment()
    assert where(w) == "payment"
    S["payment"]._on_pay()
    assert where(w) == "printing"

    deadline = time.monotonic() + 8
    while where(w) != "qr_download" and time.monotonic() < deadline:
        pump(app, 0.1)
    assert where(w) == "qr_download"

    S["qr_download"].nav("thank_you")()
    assert where(w) == "thank_you"

    old_session = w.session_id
    S["thank_you"]._on_new_session()
    assert where(w) == "start"
    assert w.session_id != old_session and w.selected_photos is None


def test_countdown_restarts_each_visit(app, window):
    w, S = window, window.screens
    w.show_screen("countdown")
    S["countdown"]._countdown_tick()
    assert S["countdown"]._countdown_value == 2
    w.show_screen("welcome")
    w.show_screen("countdown")
    assert S["countdown"]._countdown_value == 3          # fresh 3-2-1, not stuck at 2
    w.show_screen("welcome")


def test_nav_callback_does_not_keep_screen_alive(app):
    import gc
    import weakref

    from customer_interface.screens.welcome_screen import WelcomeScreen

    s = WelcomeScreen()
    s.setup_ui()
    ref = weakref.ref(s)
    s.nav("language")                                    # would be a leak with a plain lambda
    del s
    gc.collect()
    assert ref() is None
