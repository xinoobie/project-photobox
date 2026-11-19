# Camera support

The app is **not tied to one camera**. Every camera source is a *backend* that plugs
into `camera_engine.CameraManager`; screens never know which hardware is behind it.

## What works today

| Tier | Source | How it connects | Photo quality |
|---|---|---|---|
| 1 | USB / built-in webcam | OpenCV backend (DirectShow/MSMF on Windows, V4L2 on Linux, AVFoundation on macOS) | Video-frame resolution (up to 1080p by default) |
| 2 | **Any camera with clean HDMI out** (Sony, Canon, Nikon, Fujifilm, Panasonic, camcorders...) + HDMI/USB capture card | Shows up as a webcam, same OpenCV backend | Video-frame resolution of the capture card |
| 3 | Cameras with an official "webcam mode" utility (e.g. Sony Imaging Edge Webcam, Canon EOS Webcam Utility, Nikon Webcam Utility, Fujifilm X Webcam; model support varies) | Shows up as a webcam | Video-frame resolution |
| - | Mock camera (development) | `MockBackend` | Synthetic |

Stills in tiers 1-3 are taken from the video stream, so their quality is the resolution
the device delivers (set `camera.resolution`; use 4K only if the device really outputs it).

## Not implemented yet

Full-resolution stills and remote control (ISO, shutter, focus) of DSLR/mirrorless bodies
need a dedicated backend per control protocol (for example gphoto2, digiCamControl on
Windows, or a vendor SDK such as Sony Camera Remote SDK / Canon EDSDK). The
`CameraBackend` / `Camera` interface already supports them (`full_resolution_still`,
`iso_control`, `set_iso`, ...). Nothing in the UI has to change when one is added.

## Configuration (`config/config.json` -> `camera`)

| Key | Default | Meaning |
|---|---|---|
| `device_id` | `"default"` | Preferred camera, e.g. `"opencv:1"`. `"default"` = first one that works |
| `resolution` | 1920x1080 | Highest resolution to negotiate; the best one the device really delivers is used |
| `mirror_preview` | `true` | Mirror the live preview only. Saved photos are never mirrored |
| `allow_mock_fallback` | `false` | Use the mock camera if none is found. Keep `false` in production |
| `max_probe_devices` | `6` | How many device indexes to probe |

## Check a camera before an event

```bat
python scripts\camera_probe.py --capture
```

Prints each camera's real resolution and FPS and saves a test photo to `probe_output\`.
Optional on Windows: `pip install pygrabber` to show real device names instead of "Kamera 0".

## Adding a backend

1. Subclass `Camera` (`connect`, `disconnect`, `is_connected`, `read_frame`; override
   `capture` if stills come from a separate path) and set `capabilities`.
2. Subclass `CameraBackend` with a `discover()` that returns your cameras.
3. Register it in `get_camera_manager()` (`camera_engine/manager.py`).
