"""Connection checks; no acquired image is written to disk."""

from pathlib import Path

from contracts import DeviceError
from devices.camera import Camera
from devices.zkfinger import FingerprintReader


def probe_camera(index: int = 0) -> dict:
    try:
        with Camera(index=index) as camera:
            image = camera.capture()
            return {"status": "ready", "index": index,
                    "width": image.shape[1], "height": image.shape[0]}
    except DeviceError as error:
        return {"status": "unavailable", "index": index, "message": str(error)}


def probe_fingerprint(index: int = 0, dll_path: str | Path | None = None) -> dict:
    reader = FingerprintReader(index=index, dll_path=dll_path)
    result = {"index": index, "dll_path": str(reader.dll_path),
              "dll_exists": reader.dll_path.is_file()}
    try:
        with reader:
            result.update(status="ready", device_count=reader.device_count,
                          width=reader.width, height=reader.height)
    except DeviceError as error:
        result.update(status="unavailable", message=str(error))
    return result
