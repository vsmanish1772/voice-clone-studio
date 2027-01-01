"""Check local CUDA capabilities before downloading PyTorch. No GPU identifiers leave the app."""

import ctypes
import sys
from functools import lru_cache

# CUDA driver API constants from cuda.h
MAJOR = 75  # CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR
MINOR = 76  # CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR
# Allow for the small amount of VRAM reserved by Windows on nominal 6 and 8 GB cards.
MIN_MIB = 5632
RECOMMENDED_MIB = 7680


def choose(driver_version, devices):
    """Return the ordinal of the best visible device and a human-readable setup hint."""
    if driver_version < 13000:
        return dict(
            index=None,
            recommended=False,
            message="Update your NVIDIA driver for CUDA 13.0 or use CPU.",
        )
    options = [
        (memory, capability, index)
        for index, capability, memory in devices
        if capability >= (7, 5) and memory >= MIN_MIB
    ]
    if not options:
        return dict(
            index=None,
            recommended=False,
            message="Using CPU. The NVIDIA option needs a compatible GPU with at least 6 GB of VRAM.",
        )
    memory, _, index = max(options)
    recommended = memory >= RECOMMENDED_MIB
    return dict(
        index=index,
        recommended=recommended,
        message=f"NVIDIA · {memory / 1024:.1f} GiB VRAM. "
        + ("1.7B recommended." if recommended else "Limited VRAM. Try a short line or use CPU."),
    )


def detect(driver):
    version = ctypes.c_int()
    if driver.cuDriverGetVersion(ctypes.byref(version)):
        raise OSError("No working CUDA driver")
    if version.value < 13000:
        return choose(version.value, [])
    count = ctypes.c_int()
    if driver.cuInit(0) or driver.cuDeviceGetCount(ctypes.byref(count)):
        raise OSError("No visible CUDA device")
    devices = []
    for index in range(count.value):
        device, major, minor = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        memory = ctypes.c_size_t()
        if (
            driver.cuDeviceGet(ctypes.byref(device), index)
            or driver.cuDeviceGetAttribute(ctypes.byref(major), MAJOR, device)
            or driver.cuDeviceGetAttribute(ctypes.byref(minor), MINOR, device)
            or driver.cuDeviceTotalMem_v2(ctypes.byref(memory), device)
        ):
            continue
        devices.append((index, (major.value, minor.value), memory.value // (1024**2)))
    return choose(version.value, devices)


@lru_cache(maxsize=1)
def status():
    if sys.platform == "win32":
        try:
            # LOAD_LIBRARY_SEARCH_SYSTEM32 excludes downloaded DLLs in the working directory.
            return detect(ctypes.WinDLL("nvcuda.dll", winmode=0x800))
        except (OSError, AttributeError):
            pass
    return dict(
        index=None, recommended=False, message="No compatible NVIDIA driver detected. Using CPU."
    )
