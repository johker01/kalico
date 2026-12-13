import pytest

from klippy.extras import dotstar, led, pca9533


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


def _make_helper(monkeypatch, led_count=2, options=None):
    monkeypatch.setattr(
        led.output_pin, "lookup_template_eval", lambda config: None
    )
    config = _FakeConfig(options)
    helper = led.LEDHelper(config, lambda state, pt: None, led_count)
    return helper, config


def test_initial_state_has_five_channels(monkeypatch):
    helper, config = _make_helper(
        monkeypatch, options={"initial_RED": 0.1, "initial_WHITE2": 0.5}
    )
    assert helper.get_status()["color_data"] == [(0.1, 0.0, 0.0, 0.0, 0.5)] * 2
    assert "initial_WHITE2" in config.accessed


def test_set_led_white2(monkeypatch):
    helper, _ = _make_helper(monkeypatch)
    gcmd = _FakeGCmd(
        {"WHITE": 0.3, "WHITE2": 0.7, "INDEX": 2, "SYNC": 0, "TRANSMIT": 0}
    )
    helper.cmd_SET_LED(gcmd)
    assert helper.led_state == [
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 0.3, 0.7),
    ]


def test_set_led_without_white2_turns_it_off(monkeypatch):
    helper, _ = _make_helper(
        monkeypatch, led_count=1, options={"initial_WHITE2": 0.5}
    )
    gcmd = _FakeGCmd({"RED": 1.0, "SYNC": 0, "TRANSMIT": 0})
    helper.cmd_SET_LED(gcmd)
    assert helper.led_state == [(1.0, 0.0, 0.0, 0.0, 0.0)]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("0.1, 0.2", (0.1, 0.2, 0.0, 0.0, 0.0)),
        ("0.1, 0.2, 0.3, 0.4", (0.1, 0.2, 0.3, 0.4, 0.0)),
        ("0.1, 0.2, 0.3, 0.4, 0.5", (0.1, 0.2, 0.3, 0.4, 0.5)),
        ("not a number", (0.0, 0.0, 0.0, 0.0, 0.0)),
    ],
)
def test_template_update_pads_to_five(monkeypatch, text, expected):
    helper, _ = _make_helper(monkeypatch, led_count=1)
    helper._template_update(1, text)
    assert helper.led_state == [expected]


def test_get_status_pads_externally_written_rgbw(monkeypatch):
    # led_effect writes RGBW tuples straight into led_state
    helper, _ = _make_helper(monkeypatch)
    helper.led_state[0] = (1.0, 0.0, 0.0, 0.5)
    assert helper.get_status()["color_data"] == [
        (1.0, 0.0, 0.0, 0.5, 0.0),
        (0.0, 0.0, 0.0, 0.0, 0.0),
    ]


@pytest.mark.parametrize(
    "color,expected",
    [
        ((0.1, 0.2, 0.3), (0.1, 0.2, 0.3, 0.0, 0.0)),
        ([0.1, 0.2, 0.3, 0.4], (0.1, 0.2, 0.3, 0.4, 0.0)),
        ((0.1, 0.2, 0.3, 0.4, 0.5), (0.1, 0.2, 0.3, 0.4, 0.5)),
        ((0.1, 0.2, 0.3, 0.4, 0.5, 0.6), (0.1, 0.2, 0.3, 0.4, 0.5)),
    ],
)
def test_pad_color(color, expected):
    assert led.pad_color(color) == expected


class _FakeBus:
    def __init__(self):
        self.sent = []

    def spi_send(self, data, **kw):
        self.sent.append(list(data))

    def i2c_write(self, data, **kw):
        self.sent.append(list(data))


@pytest.mark.parametrize(
    "color", [(1.0, 0.5, 0.0, 0.2), (1.0, 0.5, 0.0, 0.2, 0.9)]
)
def test_dotstar_accepts_four_and_five_channels(color):
    dled = object.__new__(dotstar.PrinterDotstar)
    dled.prev_data = None
    dled.spi = _FakeBus()
    dled.update_leds([color], None)
    data = [b for chunk in dled.spi.sent for b in chunk]
    assert data[4:8] == [0xFF, 0, 128, 255]


@pytest.mark.parametrize(
    "color", [(1.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0, 1.0)]
)
def test_pca9533_accepts_four_and_five_channels(color):
    pled = object.__new__(pca9533.PCA9533)
    pled.i2c = _FakeBus()
    pled.update_leds([color], None)
    assert pled.i2c.sent == [[pca9533.PCA9533_PLS0, 1]]
