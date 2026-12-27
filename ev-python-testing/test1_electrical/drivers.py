from abc import ABC, abstractmethod
import pyvisa
from contextlib import contextmanager
from pyvisa.constants import StatusCode
from exceptions import InstrumentError, InstrumentTimeout, parse_voltage

class Multimeter(ABC):

    @abstractmethod
    def connect(self) -> None:
        ...

    @abstractmethod
    def read_voltage(self) -> float:
        ...

    @abstractmethod
    def disconnect(self) -> None:
        ...

# mock multimeter, here I supply a voltage reading
class MockMultimeter(Multimeter):

    def __init__(self, voltage: float = 12.08):
        self.voltage = voltage
        self.connected = False

    def connect(self) -> None:
        self.connected = True

    def read_voltage(self) -> float:
        if not self.connected:
            raise InstrumentError("DMM not connected")

        return self.voltage

    def disconnect(self) -> None:
        self.connected = False

""" 
this works because acquire_voltage accepts any Multimeter obj, and both
multimeter classes have the same connect(), read_voltage(), and disconnect() methods!!!
"""
def acquire_voltage(dmm: Multimeter) -> float:
    dmm.connect()

    try:
        return dmm.read_voltage()
    finally:
        dmm.disconnect()

# SCPI/VISA driver, here I supply address & then instrument gives reading
class VisaMultimeter(Multimeter):

    def __init__(self, resource: str, timeout_ms: int = 3000):
        self.resource = resource
        self.timeout_ms = timeout_ms
        self.rm = None
        self.instrument = None

    def connect(self) -> None:
        try:
            self.rm = pyvisa.ResourceManager()
            self.instrument = self.rm.open_resource(self.resource)
            self.instrument.timeout = self.timeout_ms

        except Exception as exc:
            self.disconnect()
            raise InstrumentError(f"Could not connect to {self.resource}") from exc

    def read_voltage(self) -> float:
        if self.instrument is None:
            raise InstrumentError("DMM not connected")
        
        try:
            response = self.instrument.query("MEAS:VOLT:DC?")
        
        except pyvisa.errors.VisaIOError as exc:
            if exc.error_code == StatusCode.error_timeout:
                raise InstrumentTimeout("DMM did not respond in time") from exc
            raise InstrumentError("DMM communication failed") from exc
        
        return parse_voltage(response)

    def disconnect(self) -> None:
        if self.instrument is not None:
            self.instrument.close()
            self.instrument = None

        if self.rm is not None:
            self.rm.close()
            self.rm = None

# simple session
@contextmanager
def connected_instrument(dmm: Multimeter):
    dmm.connect()

    try:
        yield dmm

    finally:
        dmm.disconnect()

def create_multimeter(settings: dict) -> Multimeter:
    driver = settings["driver"]
    if driver == "mock":
        return MockMultimeter()
    if driver == "visa":
        return VisaMultimeter(settings["resource"], settings["timeout_ms"])
    # real dmm, but runs on a made up USB addy so won't work lol
    raise ValueError(f"Unknown driver: {driver!r}")
