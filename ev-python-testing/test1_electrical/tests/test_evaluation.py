import pytest

from drivers import MockMultimeter
from exceptions import InvalidMeasurement, parse_voltage
from main import within_limits

@pytest.mark.parametrize(
    "value, expected",
    [
        (12.0, True),
        (11.5, True),
        (12.5, True),
        (11.49, False),
        (12.51, False),
    ]
)
def test_voltage_limits(value, expected):
    assert within_limits(
        value,
        11.5,
        12.5
    ) == expected


def test_valid_response():
    assert parse_voltage("12.08") == 12.08


@pytest.mark.parametrize(
    "response",
    ["OVLD", "", "nan", "inf"]
)
def test_invalid_response(response):
    with pytest.raises(InvalidMeasurement):
        parse_voltage(response)


@pytest.fixture
def dmm():
    instrument = MockMultimeter(voltage=12.0)
    instrument.connect()

    yield instrument

    instrument.disconnect()

def test_dmm_measurement(dmm):
    assert dmm.read_voltage() == 12.0