from taskbar_metering import netconfig, updater


def test_parse_version():
    assert updater.parse_version("v1.3.1") == (1, 3, 1)
    assert updater.parse_version("1.10.0") > updater.parse_version("v1.9.9")
    assert updater.parse_version("v2.0.0-beta1") == (2, 0, 0)
    assert updater.parse_version("") == (0, 0, 0)


def test_parse_proxy_string():
    assert netconfig.parse_proxy_string("proxy.corp:8080") == ("proxy.corp", "8080")
    assert netconfig.parse_proxy_string("http://user:pw@proxy.corp:3128/") == ("proxy.corp", "3128")
    assert netconfig.parse_proxy_string("http://proxy.corp") == ("proxy.corp", "80")
    assert netconfig.parse_proxy_string("") == ("", "")


def test_pac_and_proxy_dict():
    pac = 'function FindProxyForURL(u, h) { return "PROXY proxy.corp:8080; DIRECT"; }'
    assert netconfig.extract_pac_proxy(pac) == "proxy.corp:8080"
    assert netconfig.extract_pac_proxy("return 'DIRECT';") is None
    assert netconfig.build_proxy_dict("proxy.corp", 8080) == {
        "http": "http://proxy.corp:8080", "https": "http://proxy.corp:8080"}
    assert netconfig.build_proxy_dict("", "") is None
