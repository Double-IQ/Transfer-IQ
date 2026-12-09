import io
from types import SimpleNamespace

import pytest

from transferiq import transfer_protocols


def test_transfer_rejects_invalid_direction_and_unsafe_path():
    profile={"protocol":"ftp","host":"files.example.test","port":21,"username":"user","options":{}}
    with pytest.raises(ValueError,match="direction"):
        transfer_protocols.transfer_remote_file(profile,{"method":"password","password":"secret"},io.BytesIO(),"/file","sync")
    with pytest.raises(ValueError,match="traversal"):
        transfer_protocols.transfer_remote_file(profile,{"method":"password","password":"secret"},io.BytesIO(),"/../file","upload")


def test_ftp_upload_stages_and_refuses_unsafe_promotion(monkeypatch):
    calls={"files": set()}
    class FakeFTP:
        def __init__(self,**kwargs): pass
        def connect(self,*args,**kwargs): calls["connect"]=args
        def login(self,**kwargs): calls["login"]=kwargs
        def makepasv(self): return "203.0.113.90",50000
        def storbinary(self,command,stream,blocksize,callback):
            calls["command"]=command
            payload=bytearray()
            while True:
                block=stream.read(3)
                if not block: break
                payload.extend(block)
                callback(block)
            calls["files"].add(command.removeprefix("STOR "))
            calls["payload"]=bytes(payload)
        def quit(self): pass
        def close(self): pass
    monkeypatch.setattr(transfer_protocols.protocols,"resolve_target",lambda *a,**k:SimpleNamespace(hostname="files.example.test",address="8.8.8.8",port=21))
    monkeypatch.setattr(transfer_protocols.ftplib,"FTP",FakeFTP)
    progress=[]
    staged=[]
    profile={"protocol":"ftp","host":"files.example.test","port":21,"username":"user","options":{}}
    with pytest.raises(transfer_protocols.RemoteAtomicityUnsupported,match="staging file was retained"):
        transfer_protocols.transfer_remote_file(
            profile,{"method":"password","password":"secret"},io.BytesIO(b"abcdef"),
            "/incoming/a.bin","upload",progress.append,conflict_policy="overwrite",
            staging_callback=staged.append,
        )
    assert progress==[3,6]
    assert calls["command"]==f"STOR {staged[0]}"
    assert staged[0].startswith("/incoming/.transferiq-") and staged[0].endswith(".part")
    assert calls["files"]=={staged[0]}
    assert calls["payload"]==b"abcdef"
    assert "/incoming/a.bin" not in calls["files"]


class FakeSFTP:
    def __init__(self, files):
        self.files = set(files)
        self.calls = []
        self.support_posix_rename = True
    def stat(self, path):
        import errno
        if path not in self.files:
            raise OSError(errno.ENOENT, "No such file")
        return object()
    def remove(self, path):
        self.calls.append(("remove", path))
        self.files.remove(path)
    def rename(self, source, destination):
        self.calls.append(("rename", source, destination))
        if destination in self.files:
            raise FileExistsError(destination)
        self.files.remove(source)
        self.files.add(destination)
    def posix_rename(self, source, destination):
        self.calls.append(("posix_rename", source, destination))
        self.files.remove(source)
        self.files.add(destination)


def test_sftp_remote_promotion_creates_when_destination_absent():
    sftp = FakeSFTP({"/incoming/.transferiq-stage.part"})
    result = transfer_protocols.finalise_sftp_upload(
        sftp, "/incoming/.transferiq-stage.part", "/incoming/report.csv", "ask"
    )
    assert result == {"action": "created", "destination_path": "/incoming/report.csv"}
    assert "/incoming/report.csv" in sftp.files


def test_sftp_remote_promotion_conflict_policies_are_safe():
    stage = "/incoming/.transferiq-stage.part"
    destination = "/incoming/report.csv"

    ask = FakeSFTP({stage, destination})
    with pytest.raises(transfer_protocols.RemoteConflictError):
        transfer_protocols.finalise_sftp_upload(ask, stage, destination, "ask")
    assert ask.files == {stage, destination}

    skip = FakeSFTP({stage, destination})
    result = transfer_protocols.finalise_sftp_upload(skip, stage, destination, "skip")
    assert result["action"] == "skipped"
    assert destination in skip.files and stage not in skip.files

    rename = FakeSFTP({stage, destination})
    result = transfer_protocols.finalise_sftp_upload(rename, stage, destination, "rename")
    assert result["destination_path"] == "/incoming/report (1).csv"
    assert result["action"] == "renamed"

    overwrite = FakeSFTP({stage, destination})
    result = transfer_protocols.finalise_sftp_upload(overwrite, stage, destination, "overwrite")
    assert result["action"] == "overwritten"
    assert destination in overwrite.files and stage not in overwrite.files


def test_sftp_overwrite_fails_closed_without_atomic_extension():
    stage = "/incoming/.transferiq-stage.part"
    destination = "/incoming/report.csv"
    sftp = FakeSFTP({stage, destination})
    sftp.posix_rename = None
    with pytest.raises(transfer_protocols.RemoteAtomicityUnsupported):
        transfer_protocols.finalise_sftp_upload(sftp, stage, destination, "overwrite")
    assert sftp.files == {stage, destination}


def test_remote_staging_path_is_unique_sibling_and_safe():
    first = transfer_protocols.remote_staging_path("/incoming/report.csv")
    second = transfer_protocols.remote_staging_path("/incoming/report.csv")
    assert first.startswith("/incoming/.transferiq-") and first.endswith(".part")
    assert first != second
    with pytest.raises(ValueError):
        transfer_protocols.remote_staging_path("/incoming/../report.csv")


def test_sftp_upload_uses_remote_stage_then_promotes(monkeypatch):
    import sys
    class TransferSFTP(FakeSFTP):
        def close(self): pass
        def putfo(self, stream, destination, callback=None, confirm=True):
            payload = stream.read()
            self.files.add(destination)
            if callback:
                callback(len(payload), len(payload))
    sftp = TransferSFTP(set())
    class FakeSSH:
        def set_missing_host_key_policy(self, _policy): pass
        def load_system_host_keys(self): pass
        def connect(self, **_kwargs): pass
        def open_sftp(self): return sftp
        def close(self): pass
    fake_paramiko = SimpleNamespace(SSHClient=FakeSSH, RejectPolicy=lambda: object())
    monkeypatch.setitem(sys.modules, "paramiko", fake_paramiko)
    monkeypatch.setattr(transfer_protocols.protocols, "resolve_target",
                        lambda *a, **k: SimpleNamespace(hostname="files.example.test", address="8.8.8.8", port=22))
    class FakeSocket:
        def close(self): pass
    monkeypatch.setattr(transfer_protocols.protocols, "_open_pinned_socket", lambda *_a: FakeSocket())
    staged = []
    finalised = []
    profile = {"protocol": "sftp", "host": "files.example.test", "port": 22,
               "username": "user", "options": {}}
    total = transfer_protocols.transfer_remote_file(
        profile, {"method": "password", "password": "secret"}, io.BytesIO(b"payload"),
        "/incoming/report.bin", "upload", conflict_policy="ask",
        staging_callback=staged.append, finalisation_callback=finalised.append,
    )
    assert total == 7
    assert len(staged) == 1 and staged[0].startswith("/incoming/.transferiq-")
    assert finalised == [{"action": "created", "destination_path": "/incoming/report.bin"}]
    assert "/incoming/report.bin" in sftp.files
    assert staged[0] not in sftp.files


def test_upload_requires_explicit_conflict_policy_before_connecting():
    profile={"protocol":"ftp","host":"files.example.test","port":21,"username":"user","options":{}}
    with pytest.raises(ValueError,match="explicit remote conflict policy"):
        transfer_protocols.transfer_remote_file(
            profile,{"method":"password","password":"secret"},io.BytesIO(b"data"),
            "/incoming/file.bin","upload"
        )
