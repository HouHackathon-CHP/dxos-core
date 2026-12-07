# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
import struct

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from test_core import ROOT, load_module, headers


@pytest.mark.parametrize("reply,status", [(b"stream: OK\0", None), (b"stream: Eicar-Test-Signature FOUND\0", 422),
                                         (b"INSTREAM size limit exceeded. ERROR\0", 503), (b"stream: OK", 503)])
def test_clamd_protocol_fail_closed(monkeypatch, reply, status):
    scanner = load_module("clamd_protocol_test", ROOT / "data/app/malware.py")
    sent = bytearray()
    class Socket:
        done = False
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, timeout): pass
        def sendall(self, data): sent.extend(data)
        def recv(self, count):
            if self.done: return b""
            self.done = True
            return reply
    monkeypatch.setattr(scanner.socket, "create_connection", lambda *a, **k: Socket())
    if status:
        with pytest.raises(HTTPException) as error: scanner.scan(b"sample")
        assert error.value.status_code == status
    else:
        scanner.scan(b"sample")
    assert sent == b"zINSTREAM\0" + struct.pack("!I", 6) + b"sample" + b"\0\0\0\0"


@pytest.mark.parametrize("status", [422, 503])
def test_rejected_upload_never_reaches_object_store(tmp_path, monkeypatch, status):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'data.db'}")
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", "test-secret")
    module = load_module("scan_upload_test", ROOT / "data/app/main.py")
    def reject(content): raise HTTPException(status, detail="Rejected by scanner")
    def no_storage(): pytest.fail("Object storage must not be called for unscanned/rejected files")
    monkeypatch.setattr(module, "scan", reject)
    monkeypatch.setattr(module, "s3_client", no_storage)
    with TestClient(module.app) as client:
        result = client.post("/objects", files={"file": ("sample.txt", b"sample", "text/plain")}, headers=headers("alice"))
        assert result.status_code == status
