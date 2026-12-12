"""
Reader for the HWiNFO sensor shared memory (Global\\HWiNFO_SENS_SM2).

Layout (packed, little-endian):
  header   u32 signature, u32 version, u32 revision, i64 poll_time,
           u32 sensor_offset, u32 sensor_size, u32 sensor_count,
           u32 reading_offset, u32 reading_size, u32 reading_count
  sensor   u32 id, u32 instance, char name_orig[128], char name_user[128], ...
  reading  u32 type, u32 sensor_index, u32 id, char label_orig[128],
           char label_user[128], char unit[16], f64 value, f64 min, f64 max, f64 avg, ...
Element sizes come from the header, so newer HWiNFO versions that append fields still parse.
"""

import ctypes
import logging
import struct
import threading
import time

logger = logging.getLogger(__name__)

MAPPING_NAME = "Global\\HWiNFO_SENS_SM2"
SENSOR_TYPE_TEMP = 1

_HEADER = struct.Struct("<IIIqIIIIII")
_READING_MIN_SIZE = 292  # up to and including the current value
_DEAD_SIGNATURES = (b"DEAD", b"DAED")  # written by HWiNFO when shared memory is switched off
_MAX_BLOB = 8 * 1024 * 1024
_FILE_MAP_READ = 0x0004


def _text(raw):
    return raw.split(b"\x00", 1)[0].decode("cp1252", errors="ignore").strip()


def parse(blob):
    """Parse a shared-memory snapshot into [{sensor, label, unit, value, type}, ...]."""
    if len(blob) < _HEADER.size or blob[:4] in _DEAD_SIGNATURES:
        return []

    (_, _, _, _, sensor_off, sensor_size, sensor_count,
     reading_off, reading_size, reading_count) = _HEADER.unpack_from(blob, 0)

    if sensor_size < 264 or reading_size < _READING_MIN_SIZE:
        return []
    if sensor_count > 4096 or reading_count > 50000:
        return []
    if sensor_off + sensor_size * sensor_count > len(blob):
        return []
    if reading_off + reading_size * reading_count > len(blob):
        return []

    sensors = []
    for i in range(sensor_count):
        base = sensor_off + i * sensor_size
        name = _text(blob[base + 136: base + 264]) or _text(blob[base + 8: base + 136])
        sensors.append(name)

    readings = []
    for i in range(reading_count):
        base = reading_off + i * reading_size
        reading_type, sensor_index, _ = struct.unpack_from("<III", blob, base)
        label = _text(blob[base + 140: base + 268]) or _text(blob[base + 12: base + 140])
        (value,) = struct.unpack_from("<d", blob, base + 284)
        readings.append({
            "sensor": sensors[sensor_index] if sensor_index < len(sensors) else "",
            "label": label,
            "unit": _text(blob[base + 268: base + 284]),
            "value": value,
            "type": reading_type,
        })
    return readings


class _MemoryBasicInformation(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", ctypes.c_uint32),
        ("PartitionId", ctypes.c_uint16),
        ("RegionSize", ctypes.c_size_t),
        ("State", ctypes.c_uint32),
        ("Protect", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
    ]


class _Reader:
    def __init__(self, ttl=0.5):
        self._ttl = ttl
        self._lock = threading.Lock()
        self._kernel32 = None
        self._readings = []
        self._read_at = None
        self._available = None  # None until the first read, then True/False

    def _api(self):
        if self._kernel32 is None:
            k = ctypes.windll.kernel32
            k.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            k.OpenFileMappingW.restype = ctypes.c_void_p
            k.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                        ctypes.c_uint32, ctypes.c_size_t]
            k.MapViewOfFile.restype = ctypes.c_void_p
            k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            k.CloseHandle.argtypes = [ctypes.c_void_p]
            k.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
            k.VirtualQuery.restype = ctypes.c_size_t
            self._kernel32 = k
        return self._kernel32

    def _read_blob(self):
        k = self._api()
        handle = k.OpenFileMappingW(_FILE_MAP_READ, 0, MAPPING_NAME)
        if not handle:
            return None
        view = None
        try:
            view = k.MapViewOfFile(handle, _FILE_MAP_READ, 0, 0, 0)
            if not view:
                return None
            # Copy exactly the mapped region; reading past it raises an access violation.
            info = _MemoryBasicInformation()
            if not k.VirtualQuery(view, ctypes.byref(info), ctypes.sizeof(info)):
                return None
            size = int(info.RegionSize)
            return ctypes.string_at(view, min(size, _MAX_BLOB)) if size > 0 else None
        finally:
            if view:
                k.UnmapViewOfFile(view)
            k.CloseHandle(handle)

    def read(self):
        with self._lock:
            now = time.monotonic()
            if self._read_at is not None and now - self._read_at <= self._ttl:
                return self._readings

            readings = []
            try:
                blob = self._read_blob()
                if blob:
                    readings = parse(blob)
            except Exception:
                logger.debug("HWiNFO shared memory read failed", exc_info=True)

            available = bool(readings)
            if available != self._available:
                if available:
                    logger.info("HWiNFO shared memory connected (%d readings)", len(readings))
                else:
                    logger.warning(
                        "HWiNFO shared memory not available; temperature sensors will show N/A. "
                        "Run HWiNFO with Shared Memory Support enabled.")
                self._available = available

            self._readings = readings
            self._read_at = now
            return readings


_reader = _Reader()


def read_sensors():
    """Current HWiNFO readings, or [] when HWiNFO / shared memory support is not running."""
    return _reader.read()
