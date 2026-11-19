"""Printing engine: domain model, queue and worker for the booth print flow.

Layered layout
--------------
print_job.py      domain model (PrintJob) + status constants + paper sizes
printer_backend.py  PrinterBackend ABC + real (Windows) / mock backends
print_queue.py    thread-safe in-memory queue of pending jobs
printer_manager.py  PrintManager + worker thread + singleton access

The engine is deliberately synchronous: it can be driven by the Qt customer
UI (main thread) and by a worker thread without mixing async/await into the
event loop.  Persistence (SQLite ORM) is the admin/API layer's job.
"""

from .print_job import PrintJob, PaperSize, PrintStatus
from .printer_manager import PrintManager, get_print_manager
from .history import PrintHistoryStore
from .preview import generate_preview, compose_print_image, paper_pixels

__all__ = [
    "PrintJob",
    "PaperSize",
    "PrintStatus",
    "PrintManager",
    "get_print_manager",
    "PrintHistoryStore",
    "generate_preview",
    "compose_print_image",
    "paper_pixels",
]

__version__ = "0.1.0"
