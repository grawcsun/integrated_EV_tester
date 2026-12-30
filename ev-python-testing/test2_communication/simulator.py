"""
local simulated server for an ECU (vehicle computer)
- doesn't connect to an actual network instrument for the sake of practicing

waits for clients (such as client.py) to connect over TCP, reads one text
command per line, and sends back one line in reply:
    *IDN?      ->  SIMULATED,ECU,001,1.0   (identity)
    VOLTAGE?   ->  12.04                   (ex reading)
    CURRENT?   ->  0.85                    (ex reading)
    STATUS?    ->  READY
    other      ->  ERROR

commands that misbehave on purpose, to check that the client notices:
    TEST:INVALID?     ->  ###              (nonsense reply)
    TEST:DELAY?       ->  READY, but 3 seconds late
    TEST:SILENT?      ->  no reply, stays connected
    TEST:DISCONNECT?  ->  no reply, closes the connection

run this first and leave it running
"""

import socketserver
import time

from settings import load_settings

# defines how to talk to one client
# server creates a new handler object for every client that connects
class InstrumentHandler(
    socketserver.StreamRequestHandler  # provides self.rfile and self.wfile
):

    # called automatically when client connects
    def handle(self):
        # rfile = incoming data
        # loop ends when client disconnects
        for raw_line in self.rfile:
            # bytes --> text & remove trailing newline.
            command = raw_line.decode().strip()

            # choose the reply (cmds are case-matched)
            if command == "*IDN?": # "who are you?" query
                response = "SIMULATED,ECU,001,1.0"
            elif command == "VOLTAGE?":
                response = "12.04"
            elif command == "STATUS?":
                response = "READY"
            elif command == "TEST:INVALID?":
                response = "###" # invalid reply
            elif command == "TEST:DELAY?":
                time.sleep(3.0) # longer than the client's 2-second timeout
                response = "READY" # correct reply, but too late
            elif command == "TEST:SILENT?":
                continue # send no reply; wait for the next command
            elif command == "TEST:DISCONNECT?":
                return # ends handle(), which closes the connection
            elif command == "CURRENT?":
                response = "0.85" # hard-coded current, TODO: change
            else:
                response = "ERROR" # unknown cmd

            # wfile = outgoing data
            # add a newline to mark end of reply, then convert the text back to bytes
            self.wfile.write(
                (response + "\n").encode()
            )


HOST = "127.0.0.1" # this computer only; not reachable from the network
PORT = load_settings()["communication"]["port"] # from config.yaml

# TCP server that runs each client in its own thread
# allows several clients to be connected at once
class SimulatorServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True 
    daemon_threads = True

# start the server only when this file is run directly, not when it is imported
# (for example, by a test).
if __name__ == "__main__":
    # closes the server's socket on exit
    with SimulatorServer((HOST, PORT), InstrumentHandler) as server:
        print(f"Simulator running on {HOST}:{PORT}")
        try:
            server.serve_forever()  # blocks here, handling clients until stopped
        except KeyboardInterrupt:   # raised by Ctrl+C
            print("Simulator stopped")
