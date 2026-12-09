# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Disposable SMTP sink for integration tests; never relays or returns mail contents."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from socketserver import StreamRequestHandler, ThreadingTCPServer
import threading

messages = []
lock = threading.Lock()


class SMTP(StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 test-sink ESMTP\r\n")
        recipients = []
        while line := self.rfile.readline(65536):
            command = line.decode(errors="replace").strip()
            if command.upper().startswith(("EHLO", "HELO")):
                self.wfile.write(b"250 test-sink\r\n")
            elif command.upper().startswith("RCPT TO:"):
                recipients.append(command[8:].strip())
                self.wfile.write(b"250 OK\r\n")
            elif command.upper() == "DATA":
                self.wfile.write(b"354 End with dot\r\n")
                size = 0
                while (content := self.rfile.readline(65536)) not in (b".\r\n", b""):
                    size += len(content)
                    if size > 2 * 1024 * 1024:
                        return
                with lock:
                    messages.append({"recipients": recipients, "bytes": size})
                recipients = []
                self.wfile.write(b"250 Captured\r\n")
            elif command.upper() == "QUIT":
                self.wfile.write(b"221 Bye\r\n")
                return
            else:
                self.wfile.write(b"250 OK\r\n")


class Counts(BaseHTTPRequestHandler):
    def do_GET(self):
        with lock:
            body = json.dumps({"count": len(messages), "messages": messages}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = ThreadingTCPServer(("0.0.0.0", 1025), SMTP)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8025), Counts).serve_forever()
