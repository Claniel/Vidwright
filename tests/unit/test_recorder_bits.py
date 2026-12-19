from vidwright.recorder import display_url, simulate_script, ua_override


def test_display_url_looks_like_the_address_bar():
    assert display_url("https://example.com/") == "example.com"
    assert display_url("https://example.com/docs?x=1") == "example.com/docs?x=1"
    assert display_url("file:///tmp/a.html") == "file:///tmp/a.html"


def test_ua_override_is_a_normal_chrome():
    o = ua_override("131.0.6778.85", "Windows")
    assert "Headless" not in o["userAgent"]
    assert "Windows NT 10.0" in o["userAgent"] and "Chrome/131.0.0.0" in o["userAgent"]
    m = o["userAgentMetadata"]
    assert m["platform"] == "Windows" and m["platformVersion"] == "15.0.0"
    assert all("Headless" not in b["brand"] for b in m["brands"])


def test_ua_override_falls_back_to_host_platform():
    o = ua_override("131.0.1.2", "")
    assert o["userAgentMetadata"]["platform"] in ("Windows", "macOS", "Linux")


def test_simulate_script_covers_device_data():
    js = simulate_script({"cores": 16, "memory": 8, "battery": 64, "gpu": "RTX 4060", "storage": 120})
    assert "quota: 120000000000" in js
    assert "hardwareConcurrency" in js and "16" in js
    assert "deviceMemory" in js
    assert "level: 0.64" in js and "charging: false" in js
    assert "RTX 4060" in js and "37446" in js
    assert simulate_script({}) == ""
