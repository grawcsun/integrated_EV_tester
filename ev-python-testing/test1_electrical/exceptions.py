import math

class InstrumentError(Exception):
    pass


class InstrumentTimeout(InstrumentError):
    pass


class InvalidMeasurement(InstrumentError):
    pass


def parse_voltage(response: str) -> float:
    try:
        voltage = float(response)

    except ValueError as exc:
        raise InvalidMeasurement(
            f"Invalid voltage response: {response!r}"
        ) from exc

    if not math.isfinite(voltage):
        raise InvalidMeasurement(
            "Voltage is NaN or infinite"
        )

    return voltage
