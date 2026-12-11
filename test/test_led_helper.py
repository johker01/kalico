import pytest

from klippy.extras import led


class _ConfigError(Exception):
    pass


class _FakeReactor:
    def mutex(self):
        return None


class _FakeGCode:
    def __init__(self):
        self.commands = {}

    def register_mux_command(self, cmd, key, value, func, desc=None):
        self.commands[cmd] = func


class _FakePrinter:
    def __init__(self):
        self.gcode = _FakeGCode()

    def get_reactor(self):
        return _FakeReactor()

    def lookup_object(self, name):
        assert name == "gcode"
        return self.gcode


class _FakeConfig:
    error = _ConfigError

    def __init__(self, options=None):
        self.printer = _FakePrinter()
        self.options = options or {}
        self.accessed = set()

    def get_printer(self):
        return self.printer

    def get_name(self):
        return "neopixel test"

    def getfloat(self, name, default, **kw):
        self.accessed.add(name)
        return self.options.get(name, default)


class _FakeGCmd:
    def __init__(self, params):
        self.params = params
        self.read = set()

    def get_float(self, name, default, **kw):
        self.read.add(name)
        return self.params.get(name, default)

    def get_int(self, name, default, **kw):
        return self.params.get(name, default)


def _make_helper(monkeypatch, channels=4, led_count=2, options=None):
    monkeypatch.setattr(
        led.output_pin, "lookup_template_eval", lambda config: None
    )
    config = _FakeConfig(options)
    helper = led.LEDHelper(
        config, lambda state, pt: None, led_count, channels=channels
    )
    return helper, config


def test_default_is_four_channels(monkeypatch):
    helper, config = _make_helper(monkeypatch)
    assert helper.get_status()["color_data"] == [(0.0, 0.0, 0.0, 0.0)] * 2
    # initial_WHITE2 must stay unread so the config check rejects it
    assert "initial_WHITE2" not in config.accessed


def test_five_channels_reads_initial_white2(monkeypatch):
    helper, _ = _make_helper(
        monkeypatch,
        channels=5,
        options={"initial_RED": 0.1, "initial_WHITE2": 0.5},
    )
    assert helper.get_status()["color_data"] == [(0.1, 0.0, 0.0, 0.0, 0.5)] * 2


def test_invalid_channel_count(monkeypatch):
    with pytest.raises(_ConfigError):
        _make_helper(monkeypatch, channels=3)


def test_set_led_white2(monkeypatch):
    helper, _ = _make_helper(monkeypatch, channels=5)
    gcmd = _FakeGCmd(
        {"WHITE": 0.3, "WHITE2": 0.7, "INDEX": 2, "SYNC": 0, "TRANSMIT": 0}
    )
    helper.cmd_SET_LED(gcmd)
    assert helper.led_state == [
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 0.3, 0.7),
    ]


def test_set_led_ignores_white2_on_four_channels(monkeypatch):
    helper, _ = _make_helper(monkeypatch, channels=4, led_count=1)
    gcmd = _FakeGCmd({"RED": 1.0, "WHITE2": 0.7, "SYNC": 0, "TRANSMIT": 0})
    helper.cmd_SET_LED(gcmd)
    assert helper.led_state == [(1.0, 0.0, 0.0, 0.0)]
    assert "WHITE2" not in gcmd.read


@pytest.mark.parametrize(
    "channels,text,expected",
    [
        (4, "0.1, 0.2", (0.1, 0.2, 0.0, 0.0)),
        (4, "0.1, 0.2, 0.3, 0.4, 0.5", (0.1, 0.2, 0.3, 0.4)),
        (5, "0.1, 0.2", (0.1, 0.2, 0.0, 0.0, 0.0)),
        (5, "0.1, 0.2, 0.3, 0.4, 0.5", (0.1, 0.2, 0.3, 0.4, 0.5)),
    ],
)
def test_template_update_matches_channels(
    monkeypatch, channels, text, expected
):
    helper, _ = _make_helper(monkeypatch, channels=channels, led_count=1)
    helper._template_update(1, text)
    assert helper.led_state == [expected]
