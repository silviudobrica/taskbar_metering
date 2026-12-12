import struct

from taskbar_metering import hwinfo

SENSOR_SIZE, READING_SIZE = 264, 316


def _fixed(text, size):
    return text.encode("cp1252").ljust(size, b"\x00")


def build_blob(sensors, readings, signature=b"HWiS"):
    """sensors: [name]; readings: [(type, sensor_index, label, unit, value)]"""
    header_size = 44
    sensor_off = header_size
    reading_off = sensor_off + SENSOR_SIZE * len(sensors)
    blob = signature + struct.pack(
        "<IIqIIIIII", 2, 0, 0, sensor_off, SENSOR_SIZE, len(sensors), reading_off, READING_SIZE, len(readings))
    for i, name in enumerate(sensors):
        blob += struct.pack("<II", i, 0) + _fixed(name, 128) + _fixed("", 128)
    for i, (rtype, sensor_index, label, unit, value) in enumerate(readings):
        blob += (struct.pack("<III", rtype, sensor_index, i) + _fixed(label, 128) + _fixed("", 128)
                 + _fixed(unit, 16) + struct.pack("<dddd", value, value, value, value))
    return blob


def test_parse_readings():
    blob = build_blob(
        ["CPU [#0]: AMD Ryzen", "ASUS X870"],
        [(1, 0, "CPU (Tctl/Tdie)", "°C", 61.5), (7, 0, "Total CPU Usage", "%", 12.0), (1, 1, "CPU (PECI)", "°C", 58.0)],
    )
    readings = hwinfo.parse(blob)
    assert [r["label"] for r in readings] == ["CPU (Tctl/Tdie)", "Total CPU Usage", "CPU (PECI)"]
    assert readings[0] == {"sensor": "CPU [#0]: AMD Ryzen", "label": "CPU (Tctl/Tdie)", "unit": "°C",
                           "value": 61.5, "type": hwinfo.SENSOR_TYPE_TEMP}
    assert readings[2]["sensor"] == "ASUS X870"


def test_user_label_wins_over_original():
    blob = bytearray(build_blob(["S"], [(1, 0, "Original", "°C", 40.0)]))
    reading_off = 44 + SENSOR_SIZE
    blob[reading_off + 140: reading_off + 148] = b"Renamed\x00"
    assert hwinfo.parse(bytes(blob))[0]["label"] == "Renamed"


def test_rejects_dead_truncated_and_garbage():
    blob = build_blob(["S"], [(1, 0, "T", "°C", 40.0)])
    assert hwinfo.parse(build_blob(["S"], [(1, 0, "T", "°C", 40.0)], signature=b"DEAD")) == []
    assert hwinfo.parse(blob[:-10]) == []
    assert hwinfo.parse(b"") == []
    assert hwinfo.parse(b"\xff" * 4096) == []
