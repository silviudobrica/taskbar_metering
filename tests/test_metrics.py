from taskbar_metering import hwinfo, metrics

TEMP, USAGE = hwinfo.SENSOR_TYPE_TEMP, 7


def reading(sensor, label, value, unit="°C", rtype=TEMP):
    return {"sensor": sensor, "label": label, "unit": unit, "value": value, "type": rtype}


def test_cpu_temp_prefers_motherboard_peci():
    readings = [
        reading("CPU [#0]: AMD Ryzen 9", "CPU (Tctl/Tdie)", 65.0),
        reading("ASUS ROG X870", "CPU (PECI)", 60.0),
        reading("ASUS ROG X870", "Motherboard", 35.0),
        reading("CPU [#0]: AMD Ryzen 9", "Total CPU Usage", 50.0, unit="%", rtype=USAGE),
    ]
    assert metrics.cpu_temp(readings) == 60.0
    assert metrics.cpu_temp(readings[:1]) == 65.0
    assert metrics.cpu_temp([]) is None


def test_temperature_filters_and_converts():
    assert metrics.cpu_temp([reading("CPU", "CPU Package", 0.0)]) is None          # implausible
    assert metrics.cpu_temp([reading("CPU", "CPU Package", 140.0, unit="°F")]) == 60.0
    assert metrics.cpu_temp([reading("CPU", "CPU Package Power", 45.0, unit="W", rtype=5)]) is None


def test_drive_temp_matches_letter_or_disk_number():
    readings = [
        reading("S.M.A.R.T.: Samsung 990 PRO [C:]", "Drive Temperature", 41.0),
        reading("S.M.A.R.T.: Samsung 990 PRO [C:]", "Drive Temperature 2", 48.0),
        reading("S.M.A.R.T.: WD Black [D:]", "Drive Temperature", 36.0),
    ]
    assert metrics.drive_temp(readings, "0 C:") == 48.0
    assert metrics.drive_temp(readings, "1 D:") == 36.0
    assert metrics.drive_temp(readings, "2 E:") is None


def test_ram_temperatures_skip_gpu_memory():
    readings = [
        reading("DIMM Temperature Sensor", "DIMM #2 Temperature", 40.0),
        reading("DIMM Temperature Sensor", "DIMM #1 Temperature", 39.0),
        reading("GPU [#0]: NVIDIA RTX", "GPU Memory Junction Temperature", 70.0),
    ]
    assert metrics.ram_temperatures(readings) == [
        {"label": "DIMM #1", "temp": 39.0}, {"label": "DIMM #2", "temp": 40.0}]


def test_disk_probe_parses_powershell_json():
    parse = metrics._DiskActivityProbe._parse_line
    line = '[{"Name":"0 C:","PercentIdleTime":97},{"Name":"1 D:","PercentIdleTime":100},{"Name":"_Total","PercentIdleTime":98}]'
    assert parse(line) == [{"device": "0 C:", "percent": 3.0}, {"device": "1 D:", "percent": 0.0}]
    assert parse('{"Name":"0 C:","PercentIdleTime":20}') == [{"device": "0 C:", "percent": 80.0}]
    assert parse("not json") is None
    assert parse("") is None
