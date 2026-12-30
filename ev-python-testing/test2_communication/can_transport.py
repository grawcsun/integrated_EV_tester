"""
sends and receives messages on a CAN bus, the network that vehicle computers
(ECUs) use to talk to each other

- CAN carries small packets called frames: an ID number + up to 8 bytes of data
- every device on the bus sees every frame, watch for the ID you want
- to practice without hardware, use interface="virtual" (only works between transports inside the same program)
"""

import time
import can
from transports import CANFrame, FrameTransport, InstrumentError, InstrumentTimeout

class CANTransport(FrameTransport):

    # only stores the settings, nothing is opened until connect()
    def __init__(self, interface: str, channel: str, **options):
        self.interface = interface # type of CAN adapter, or "virtual"
        self.channel = channel # which bus to join, same channels can hear each other
        self.options = options # e.g. bitrate=500000 on real hardware
        self.bus = None 

    # join the bus
    def connect(self) -> None:
        self.close() # don't leak an earlier connection
        try:
            self.bus = can.Bus(
                interface=self.interface, channel=self.channel, **self.options
            )

        except (can.CanError, OSError) as exc: # turn python-can's errors into InstrumentError
            raise InstrumentError(f"Could not open CAN bus: {exc}") from exc

    # put one frame on the bus & doesn't wait for an answer
    def send(self, frame: CANFrame) -> None:
        if self.bus is None:
            raise InstrumentError("Not connected")
        
        # convert my CANFrame -> python-can's message type
        # is_extended_id=False -> use standard 11-bit IDs (0x000 to 0x7FF)
        message = can.Message(
            arbitration_id=frame.can_id, data=frame.data, is_extended_id=False
        )
        try:
            self.bus.send(message, timeout=1.0)
        except can.CanError as exc:
            raise InstrumentError(f"CAN send failed: {exc}") from exc

    # wait for a frame with the given ID
    def receive(self, can_id: int, timeout: float = 2.0) -> CANFrame:
        if self.bus is None:
            raise InstrumentError("Not connected")
        
        # one deadline for the whole wait, so other devices' frames can't extend it
        deadline = time.monotonic() + timeout

        while (remaining := deadline - time.monotonic()) > 0: # := saves the time left and checks it in the same step
            try:
                message = self.bus.recv(timeout=remaining) # next frame or None if none came
            except can.CanError as exc:
                raise InstrumentError(f"CAN receive failed: {exc}") from exc
            
            # accept only a normal data frame with our ID; otherwise keep looking
            if (
                message is not None
                and message.arbitration_id == can_id
                and not message.is_extended_id # not the longer 29-bit ID type
                and not message.is_error_frame # not a report of a bus error
                and not message.is_remote_frame # not a request for data
            ):
                return CANFrame(message.arbitration_id, bytes(message.data))
        
        # loop ended without a match
        raise InstrumentTimeout(f"No CAN frame 0x{can_id:X} in time")

    # leave the bus; safe to call more than once
    def close(self) -> None:
        if self.bus is not None:
            self.bus.shutdown()
            self.bus = None
