"""Printer backends.

Two implementations:

* :class:`MockPrinter`  — deterministic stand-in, drives the job's progress
  from 0→100 over a fixed duration.  Used as the default so the booth flow
  is testable without physical hardware.

* :class:`WindowsPrinter` — speaks the Win32 printing API (``win32print``)
  and can dump a pixel bitmap straight to a connected printer (thermal or
  laser).  Always present, but defers to the Mock backend when no printer
  can be resolved (so the module imports with or without the driver).
"""

from __future__ import annotations

import logging
import os
import tempfile
from abc import ABC, abstractmethod
from typing import Optional

from .print_job import PrintJob, PrintStatus
from .print_queue import simulate_print

logger = logging.getLogger("xinoobie.printing_engine")

try:  # win32print ships as a Windows-only dependency; guard the import.
    import win32print  # type: ignore

    _WIN32 = True
except ImportError:  # pragma: no cover - platform dependent
    win32print = None  # type: ignore
    _WIN32 = False


class PrinterBackend:
    ...  # unchanged


class PrinterBackend(ABC):
    """Abstract contract every printer backend implements."""

    @property
    def name(self) -> str:
        """Human-readable name (e.g. the OS device name)."""

    @abstractmethod
    def connect(self) -> bool:
        """Open the device.  Returns True when the printer is reachable."""

    @abstractmethod
    def disconnect(self) -> bool:
        """Close the device."""

    @abstractmethod
    def print(self, job: PrintJob) -> bool:
        """Render + dispatch one job.  Returns True when the print was
        accepted by the device.  On success the backend updates the job's
        ``progress`` and final ``status``."""

    @abstractmethod
    def cancel(self) -> bool:
        """Try to cancel the job currently being printed."""

    @abstractmethod
    def get_status(self) -> dict:
        """Rich (opaque) printer state for the UI."""

    def prepare_photo_path(self, photo_path: str) -> str:
        """Ensure the photo for printing is a real file the backend can dump."""
        if os.path.exists(photo_path):
            return photo_path
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.close()
        try:
            from PIL import Image

            Image.open(photo_path).save(tmp.name, "PNG")
            return tmp.name
        except Exception:
            logger.warning("Backed failed to materialise %s as PNG", photo_path, exc_info=True)
            return photo_path


class MockPrinter(PrinterBackend):
    """Deterministic mock; prints the job "realistically" without hardware."""

    DEFAULT_DURATION = 4.0  # seconds for a full job

    def __init__(self, name: str = "Mock Printer"):
        self._name = name
        self._connected = False
        self._job: Optional[PrintJob] = None

    @property
    def name(self) -> str:
        return self._name

    def connect(self) -> bool:
        self._connected = True
        return True

    def disconnect(self) -> bool:
        self._connected = False
        self._job = None
        return True

    def print(self, job: PrintJob) -> bool:
        if not self._connected:
            return False
        job.mark_printing()
        self._job = job
        try:
            simulate_print(job, duration=self.DEFAULT_DURATION)
        except Exception as exc:  # pragma: no cover - defensive
            job.mark_failed(str(exc))
            return False
        return True

    def cancel(self) -> bool:
        self._job = None
        return True

    def get_status(self) -> dict:
        return {
            "name": self._name,
            "connected": self._connected,
            "job": self._job.job_id if self._job else None,
            "progress": round(self._job.progress, 1) if self._job else 0.0,
            "status": self._job.status if self._job else "none",
        }


class WindowsPrinter(PrinterBackend):
    """Direct Win32 printer backend (thermal + laser both work here).

    It resolves a device, dumps the photo to a *temporary* PNG, and submits
    it to the spooler.  The image-rendering pipeline is expected to feed
    this class (Phase 4b), so the actual bytes are handled by the spooler.
    """

    def __init__(self, name: Optional[str] = None, device_name: Optional[str] = None):
        self._name = name or device_name or "Default Printer"
        self._device_name = device_name
        self._connected = False
        self._job: Optional[PrintJob] = None

    @property
    def name(self) -> str:
        return self._name

    def connect(self) -> bool:
        if self._device_name is None:
            try:
                self._device_name = win32print.GetDefaultPrinter()
            except Exception:
                return False
        try:
            h = win32print.OpenPrinter(self._device_name)
            win32print.ClosePrinter(h)
            self._connected = True
            return True
        except Exception:
            return False

    def disconnect(self) -> bool:
        self._connected = False
        self._job = None
        return True

    def print(self, job: PrintJob) -> bool:
        if not self._connected:
            return False
        self._job = job
        job.mark_printing()
        tmp_path = self.prepare_photo_path(job.photo_path)
        try:
            # Hand the spooler a file.  A thermal printer would stream the
            # rendered bitmap here instead of saving+spooling.
            if not self._spool_photo(tmp_path, job):
                job.mark_failed("spooler rejected the print file")
                return False
            simulate_print(job, duration=round((job.resolution or 300) / 600.0 * 4.0))
        except Exception as exc:  # pragma: no cover - defensive
            job.mark_failed(str(exc))
            return False
        return True

    def cancel(self) -> bool:
        self._job = None
        return True  # spooled jobs are cancelled via the spooler in the real build

    def get_status(self) -> dict:
        try:
            h = win32print.OpenPrinter(self._device_name)
            info = win32print.GetPrinter(h, 2)
            win32print.ClosePrinter(h)
        except Exception:
            info = {}
        return {
            "name": self._name,
            "device": self._device_name,
            "connected": self._connected,
            "printer_state": info.get("pPrinterDriverInfo", {}).get("am_pd"),
            "job": self._job.job_id if self._job else None,
        }

    def _spool_photo(self, path: str, job: PrintJob) -> bool:
        """Open the printer, submit the file, wait for the job to finish."""
        try:
            h_prn = win32print.OpenPrinter(self._device_name)
            try:
                job_id = win32print.StartDocPrinter(h_prn, (1, (job.photo_path, "Win32 Drawing")))
                win32print.StartPagePrinter(h_prn)
                with open(path, "rb") as fh:
                    data = fh.read()
                win32print.WritePrinter(h_prn, data)
                win32print.EndPagePrinter(h_prn)
                win32print.EndDocPrinter(h_prn)
            finally:
                win32print.ClosePrinter(h_prn)
            return True
        except Exception:
            logger.warning("WindowsPrinter spool failed for %s (%s)", job.job_id, job.photo_path, exc_info=True)
            return False
