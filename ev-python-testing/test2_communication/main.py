import serial

# using pySerial's loopback URL to practice without hardware
with serial.serial_for_url(
    "loop://",
    baudrate=115200,
    timeout=1.0
) as port:

    port.write(b"STATUS?\n")

    response = port.readline()
    
    print(response.decode().strip())
