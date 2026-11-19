"""Tests for the universal camera layer. No real camera needed."""

from __future__ import annotations

import time

import cv2
import numpy as np
import pytest

from camera_engine import (
    Camera, CameraBackend, CameraCapabilities, CameraManager, MockBackend, MockCamera,
    OpenCVBackend, wait_for_fresh_frame,
)
from camera_engine.backends.opencv_backend import OpenCVCamera, _FrameGrabber


# ---- helpers ---------------------------------------------------------------
class FakeCamera(Camera):
    backend_name = "fake"

    def __init__(self, device_id, connect_ok=True):
        super().__init__(device_id, f"Fake {device_id}")
        self.connect_ok = connect_ok
        self._connected = False
        self._id = 0

    def connect(self):
        self._connected = self.connect_ok
        return self._connected

    def disconnect(self):
        self._connected = False
        return True

    def is_connected(self):
        return self._connected

    def read_frame(self):
        if not self._connected:
            return None
        self._id += 1
        return np.full((48, 64, 3), 128, np.uint8)

    def frame_id(self):
        return self._id


class FakeBackend(CameraBackend):
    name = "fake"

    def __init__(self, cameras):
        self.cameras = cameras

    def discover(self, busy_ids=()):
        busy = set(busy_ids)
        return [c for c in self.cameras if c.device_id not in busy]


# ---- mock camera -----------------------------------------------------------
def test_mock_capture_writes_valid_jpeg(tmp_path):
    cam = MockCamera(width=640, height=360)
    assert cam.connect() and cam.is_connected()
    path = cam.capture(tmp_path)
    img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (360, 640, 3)
    cam.disconnect()
    assert cam.read_frame() is None


def test_phase1_api_still_works():
    mock = MockCamera()
    assert mock.connect() is True
    assert mock.start_preview() is True
    path = mock.capture()
    assert path and path.endswith(".jpg")
    assert mock.set_iso(800) is True and mock.get_status()["settings"]["iso"] == 800


def test_unsupported_controls_report_false():
    cam = FakeCamera("x")
    assert cam.set_iso(100) is False
    assert cam.set_shutter_speed(0.01) is False
    assert cam.capabilities == CameraCapabilities()


# ---- manager ---------------------------------------------------------------
def test_discover_and_connect_preferred():
    a, b = FakeCamera("fake:0"), FakeCamera("fake:1")
    mgr = CameraManager([FakeBackend([a, b])])
    assert [i.device_id for i in mgr.discover()] == ["fake:0", "fake:1"]
    info = mgr.connect_best(preferred="fake:1")
    assert info.device_id == "fake:1" and mgr.get_active() is b


def test_falls_back_to_next_camera_when_first_fails():
    bad, good = FakeCamera("fake:0", connect_ok=False), FakeCamera("fake:1")
    mgr = CameraManager([FakeBackend([bad, good])])
    assert mgr.connect_best().device_id == "fake:1"


def test_no_camera_means_none_unless_mock_allowed():
    mgr = CameraManager([FakeBackend([])])
    assert mgr.connect_best() is None
    info = mgr.connect_best(allow_mock=True)
    assert info is not None and info.backend == "mock"


def test_rescan_prunes_vanished_but_keeps_connected_and_manual():
    a, b = FakeCamera("fake:0"), FakeCamera("fake:1")
    backend = FakeBackend([a, b])
    mgr = CameraManager([backend])
    mgr.discover()
    manual = FakeCamera("manual:0")
    mgr.register(manual)
    mgr.connect("fake:0")                 # a stays open
    backend.cameras = []                  # both "unplugged"
    ids = {i.device_id for i in mgr.discover()}
    assert ids == {"fake:0", "manual:0"}  # b pruned; open + manual kept


def test_capture_retries_after_reconnect(tmp_path):
    class Flaky(FakeCamera):
        def __init__(self):
            super().__init__("flaky:0")
            self.calls = 0

        def capture(self, save_dir=None, prefix="capture"):
            self.calls += 1
            if self.calls == 1:
                self._connected = False       # cable glitch
                return None
            return super().capture(save_dir, prefix)

    cam = Flaky()
    mgr = CameraManager([FakeBackend([cam])])
    mgr.connect_best()
    assert mgr.capture(tmp_path) is not None and cam.calls == 2


def test_shutdown_disconnects_everything():
    a = FakeCamera("fake:0")
    mgr = CameraManager([FakeBackend([a])])
    mgr.connect_best()
    mgr.shutdown()
    assert not a.is_connected()


def test_mock_backend_discovers_one_camera():
    assert [c.device_id for c in MockBackend().discover()] == ["mock:0"]


# ---- opencv backend (logic only; no hardware) ---------------------------------
class FakeCap:
    """A capture device that only delivers some resolutions."""

    def __init__(self, supported):
        self.supported = supported
        self.w, self.h = 640, 480
        self.props = {}

    def set(self, prop, value):
        if prop == cv2.CAP_PROP_FRAME_WIDTH:
            self._req_w = int(value)
        elif prop == cv2.CAP_PROP_FRAME_HEIGHT:
            if (self._req_w, int(value)) in self.supported:
                self.w, self.h = self._req_w, int(value)
        return True

    def read(self):
        return True, np.zeros((self.h, self.w, 3), np.uint8)


def test_negotiation_picks_largest_supported_not_above_request():
    cam = OpenCVCamera(0, resolution=(1920, 1080))
    got = cam._negotiate_resolution(FakeCap({(1280, 720), (640, 480)}))
    assert got == (1280, 720)


def test_negotiation_respects_requested_ceiling():
    cam = OpenCVCamera(0, resolution=(1280, 720))
    got = cam._negotiate_resolution(FakeCap({(1920, 1080), (1280, 720)}))
    assert got == (1280, 720)


def test_negotiation_keeps_device_default_if_nothing_matches():
    cam = OpenCVCamera(0, resolution=(1920, 1080))
    assert cam._negotiate_resolution(FakeCap(set())) == (640, 480)


def test_grabber_flags_lost_device():
    class DeadCap:
        def read(self):
            return False, None

    g = _FrameGrabber(DeadCap())
    g.start()
    g.join(timeout=3)
    assert g.lost is True


def test_grabber_delivers_frames_and_stops():
    g = _FrameGrabber(FakeCap(set()))
    g.start()
    time.sleep(0.1)
    frame, fid = g.latest()
    assert frame is not None and fid > 0
    g.stop()
    assert not g.is_alive()


def test_wait_for_fresh_frame_returns_newer_frame():
    cam = FakeCamera("fake:0")
    cam.connect()
    start = cam.frame_id()
    frame = wait_for_fresh_frame(cam, min_new_frames=1, timeout=0.2)
    assert frame is not None and cam.frame_id() >= start


def test_opencv_discovery_without_hardware_does_not_raise():
    assert isinstance(OpenCVBackend(max_devices=2).discover(), list)
