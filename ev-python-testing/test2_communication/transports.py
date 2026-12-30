"""
Transport: Guarantees every connection can be opened and closed.
- describes any way of talking to an instrument
- connect, send a query, close

StreamTransport: For text/byte streams (like Serial/UART or TCP) where you send a string and wait for a string reply
- The Local Hardware Path (Direct Cable): Me -> Terminal -> Serial / UART -> CLI
    - UART & Serial (hardware pipe): UART is the physical microchip/circuit that converts parallel data inside a device into a sequential stream of bits over TX/RX wires, while Serial is the broader communication method and port standard (like RS-232 or USB-Serial) that carries those bytes locally

- The Network Path (Over Wi-Fi or Ethernet): Me -> Terminal -> SSH or Telnet -> TCP -> CLI
    - TCP (network pipe): network equivalent of a Serial connection—it provides a reliable, ordered stream of raw bytes between two IP addresses without caring what the data represents
    - Telnet & SSH (The Remote Session Protocols): Both run on top of TCP to carry interactive text sessions across a network
        - Telnet sends plain, unencrypted text plus terminal control codes
        - SSH adds strong encryption and authentication to keep the session secure

- Terminal: Terminal or terminal emulator (like PuTTY, iTerm2, or Windows Terminal), forwards user text -> a Serial port, Telnet, or SSH connection.
- CLI (Bash, PowerShell, or a router's config prompt): actual software program running on the target machine that reads the text commands arriving through the pipe and generates replies

FrameTransport: For packet-based protocols (like CAN bus) where you send and receive structured data packets
CANFrame: Standardized unchangeable data packet passed to send() and returned by receive()
"""

import socket
from abc import ABC, abstractmethod
from contextlib import suppress
import serial
from dataclasses import dataclass

class InstrumentError(Exception):
    pass

class InstrumentTimeout(InstrumentError):
    pass

class InvalidResponse(InstrumentError):
    pass


class Transport(ABC):
    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

class StreamTransport(Transport):
    @abstractmethod
    def query(self, command: str) -> str: ...

@dataclass(frozen=True) # immutable instances
class CANFrame:
    can_id: int
    data: bytes # classic CAN has 8 bytes at most

class FrameTransport(Transport):
    @abstractmethod
    def send(self, frame: CANFrame) -> None: ...

    @abstractmethod
    def receive(self, can_id: int, timeout: float = 2.0) -> CANFrame: ...


# no hardware or network: replies come from a dictionary, for use in tests
class MockTransport(StreamTransport):

    def __init__(self, responses: dict[str, str | Exception]):
        self.responses = responses
        self.connected = False

    def connect(self) -> None:
        self.connected = True

    def query(self, command: str) -> str:
        if not self.connected:
            raise InstrumentError("Not connected")

        response = self.responses.get(command, "ERROR") # unknown cmd, same as simulator

        # store an exception as the reply to simulate a failure
        if isinstance(response, Exception):
            raise response
        return response

    def close(self) -> None:
        self.connected = False


# instrument on a serial port, or "loop://" to practice without hardware
class SerialTransport(StreamTransport):

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.connection = None

    def connect(self) -> None:
        self.close() # don't leak an earlier connection
        try:
            self.connection = serial.serial_for_url(
                self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
                write_timeout=self.timeout
            )
        except OSError as exc: # pySerial's errors are a type of OSError
            raise InstrumentError(f"Could not open {self.port}: {exc}") from exc

    def query(self, command: str) -> str:
        if self.connection is None:
            raise InstrumentError("Not connected")

        try:
            self.connection.write((command + "\n").encode())
            response = self.connection.readline()
        except serial.SerialTimeoutException as exc: # only raised by write
            self.close()
            raise InstrumentTimeout(f"Could not send {command} in time") from exc
        except OSError as exc:
            self.close()
            raise InstrumentError(f"Communication failed: {exc}") from exc

        # a serial read timeout raises nothing: it returns whatever arrived,
        # so a missing newline means the reply is absent or incomplete
        if not response.endswith(b"\n"):
            self.close()
            raise InstrumentTimeout(f"No complete reply to {command} in time")
        return response.decode(errors="replace").strip()

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None


# instrument on the network, or simulator.py
class TCPTransport(StreamTransport):

    def __init__(self, host: str, port: int, timeout: float = 2.0):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock = None
        self.stream = None

    def connect(self) -> None:
        self.close() # don't leak an earlier connection
        try:
            self.sock = socket.create_connection(
                (self.host, self.port),
                timeout=self.timeout
            )
            self.stream = self.sock.makefile("rwb")
        except TimeoutError as exc: # a type of OSError, so must come first
            raise InstrumentTimeout(f"Could not reach {self.host}:{self.port} in time") from exc
        except OSError as exc:
            raise InstrumentError(f"Could not connect to {self.host}:{self.port}: {exc}") from exc

    # closes the connection on any failure, so a late reply can't be mistaken
    # for the answer to the next question; call connect() before asking again
    def query(self, command: str) -> str:
        if self.stream is None:
            raise InstrumentError("Not connected")

        try:
            self.stream.write((command + "\n").encode())
            self.stream.flush()
            response = self.stream.readline()
        except TimeoutError as exc:
            self.close()
            raise InstrumentTimeout(f"No reply to {command} in time") from exc
        except OSError as exc:
            self.close()
            raise InstrumentError(f"Communication failed: {exc}") from exc

        # every full reply ends in a newline
        if not response.endswith(b"\n"):
            self.close()
            raise InstrumentError("Server closed connection")
        return response.decode(errors="replace").strip()

    def close(self) -> None:
        if self.stream is not None:
            with suppress(OSError): # closing can fail if the connection is already lost
                self.stream.close()
            self.stream = None

        if self.sock is not None:
            self.sock.close()
            self.sock = None
