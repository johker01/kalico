import pytest

from klippy.extras import neopixel


class _FakeMutex:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class _FakeReactor:
    def mutex(self):
        return _FakeMutex()


class _FakeMcu:
    def __init__(self, non_critical_disconnected=False):
        self.non_critical_disconnected = non_critical_disconnected

    def create_oid(self):
        return 0

    def register_config_callback(self, cb):
        pass

    def get_non_critical_reconnect_event_name(self):
        return "danger:non_critical_mcu_pixel:reconnected"


class _FakePins:
    def __init__(self, mcu):
        self._mcu = mcu

    def lookup_pin(self, pin):
        return {"chip": self._mcu, "pin": pin}


class _FakePrinter:
    def __init__(self, mcu):
        self._objects = {"pins": _FakePins(mcu)}
        self.event_handlers = {}

    def get_reactor(self):
        return _FakeReactor()

    def lookup_object(self, name):
        return self._objects[name]

    def register_event_handler(self, event, callback):
        self.event_handlers.setdefault(event, []).append(callback)

    def get_start_args(self):
        return {}


class _FakeConfig:
    error = Exception

    def __init__(self, printer, options=None):
        self._printer = printer
        self._options = options or {}

    def get_printer(self):
        return self._printer

    def get(self, name):
        assert name == "pin"
        return "pixel:PA1"

    def getint(self, name, default, **kw):
        return self._options.get(name, default)

    def getlist(self, name, default):
        return self._options.get(name, default)


class _FakeLEDHelper:
    def __init__(self, config, update_func, count, channels=4):
        self.count = count
        self.channels = channels

    def get_status(self, eventtime=None):
        return {"color_data": [(0.0,) * self.channels] * self.count}


def _make_neopixel(monkeypatch, mcu, **options):
    monkeypatch.setattr(neopixel.led, "LEDHelper", _FakeLEDHelper)
    printer = _FakePrinter(mcu)
    config = _FakeConfig(printer, options)
    return neopixel.PrinterNeoPixel(config), printer


def test_send_data_skips_disconnected_non_critical_mcu(monkeypatch):
    mcu = _FakeMcu(non_critical_disconnected=True)
    np, _ = _make_neopixel(monkeypatch, mcu)
    # build_config never ran (mcu disconnected), so the commands are None;
    # klippy:connect must not crash with a NoneType .send AttributeError
    assert np.neopixel_update_cmd is None
    assert np.color_data != np.old_color_data
    np.send_data()


def test_reconnect_event_resends_led_data(monkeypatch):
    mcu = _FakeMcu()
    np, printer = _make_neopixel(monkeypatch, mcu)
    reconnect_event = mcu.get_non_critical_reconnect_event_name()
    assert printer.event_handlers.get(reconnect_event) == [np.send_data]


def _byte(value):
    return int(value * 255.0 + 0.5)


def test_rgbwx_chain_uses_five_bytes_per_led(monkeypatch):
    np, _ = _make_neopixel(
        monkeypatch, _FakeMcu(), chain_count=54, color_order=["RGBWX"]
    )
    assert len(np.color_data) == 54 * 5
    assert np.led_helper.channels == 5
    state = [(0.0,) * 5] * 54
    state[53] = (0.1, 0.2, 0.3, 0.4, 0.5)
    np.update_color_data(state)
    assert list(np.color_data[-5:]) == [
        _byte(v) for v in (0.1, 0.2, 0.3, 0.4, 0.5)
    ]
    assert not any(np.color_data[:-5])


def test_rgbwx_color_order_permutation(monkeypatch):
    np, _ = _make_neopixel(
        monkeypatch, _FakeMcu(), chain_count=1, color_order=["GRBXW"]
    )
    np.update_color_data([(0.1, 0.2, 0.3, 0.4, 0.5)])
    assert list(np.color_data) == [_byte(v) for v in (0.2, 0.1, 0.3, 0.5, 0.4)]


def test_rgbwx_tolerates_four_channel_state(monkeypatch):
    # External modules (eg, led_effect) may write RGBW tuples
    np, _ = _make_neopixel(
        monkeypatch, _FakeMcu(), chain_count=1, color_order=["RGBWX"]
    )
    np.update_color_data([(1.0, 0.0, 0.0, 1.0)])
    assert list(np.color_data) == [255, 0, 0, 255, 0]


def test_mixed_chain_with_rgbwx(monkeypatch):
    np, _ = _make_neopixel(
        monkeypatch,
        _FakeMcu(),
        chain_count=3,
        color_order=["GRB", "GRBW", "RGBWX"],
    )
    assert len(np.color_data) == 3 + 4 + 5
    assert np.led_helper.channels == 5


def test_rgbw_chain_keeps_four_channels(monkeypatch):
    np, _ = _make_neopixel(
        monkeypatch, _FakeMcu(), chain_count=2, color_order=["GRBW"]
    )
    assert len(np.color_data) == 8
    assert np.led_helper.channels == 4
    assert np.reset_min_time == neopixel.RESET_MIN_TIME


def test_rgbwx_uses_longer_reset_time(monkeypatch):
    np, _ = _make_neopixel(
        monkeypatch, _FakeMcu(), chain_count=1, color_order=["RGBWX"]
    )
    assert np.reset_min_time == neopixel.RESET_MIN_TIME_5CH
    assert np.reset_min_time > 0.000280


@pytest.mark.parametrize("order", ["RGBWW", "RGBX", "RGBWXX", "RGBWC"])
def test_invalid_color_order_rejected(monkeypatch, order):
    with pytest.raises(Exception, match="Invalid color_order"):
        _make_neopixel(
            monkeypatch, _FakeMcu(), chain_count=1, color_order=[order]
        )
