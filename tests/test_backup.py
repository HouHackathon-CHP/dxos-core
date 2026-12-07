# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
import io
import json
import tarfile

import pytest
from test_core import ROOT, load_module

ops = load_module("backup_tools_test", ROOT / "scripts/backup.py")


def make_backup(path):
    for name in ops.DATABASES: (path / f"{name}.dump").write_bytes(b"test dump")
    (path / "manifest.json").write_text(json.dumps({"format": "dxos.backup.v1", "source_project": "source",
                                                    "databases": list(ops.DATABASES), "volumes": []}))
    ops.checksums(path)


def test_backup_checksum_rejects_corruption(tmp_path):
    make_backup(tmp_path)
    assert ops.validate(tmp_path)["source_project"] == "source"
    (tmp_path / "dxos_workflow.dump").write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="Checksum mismatch"): ops.validate(tmp_path)


def test_backup_rejects_tar_path_escape(tmp_path):
    make_backup(tmp_path)
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    manifest["volumes"] = ["object-data"]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    with tarfile.open(tmp_path / "object-data.tar.gz", "w:gz") as archive:
        entry = tarfile.TarInfo("../../escape"); entry.size = 4
        archive.addfile(entry, io.BytesIO(b"test"))
    ops.checksums(tmp_path)
    with pytest.raises(ValueError, match="Unsafe volume"): ops.validate(tmp_path)
