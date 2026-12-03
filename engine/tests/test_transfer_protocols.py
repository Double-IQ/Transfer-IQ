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


def test_ftp_upload_streams_and_reports_cumulative_progress(monkeypatch):
    calls={}
    class FakeFTP:
        def __init__(self,**kwargs): pass
        def connect(self,*args,**kwargs): calls["connect"]=args
        def login(self,**kwargs): calls["login"]=kwargs
        def makepasv(self): return "203.0.113.90",50000
        def storbinary(self,command,stream,blocksize,callback):
            calls["command"]=command
            while True:
                block=stream.read(3)
                if not block: break
                callback(block)
        def quit(self): pass
        def close(self): pass
    monkeypatch.setattr(transfer_protocols.protocols,"resolve_target",lambda *a,**k:SimpleNamespace(hostname="files.example.test",address="8.8.8.8",port=21))
    monkeypatch.setattr(transfer_protocols.ftplib,"FTP",FakeFTP)
    progress=[]
    profile={"protocol":"ftp","host":"files.example.test","port":21,"username":"user","options":{}}
    total=transfer_protocols.transfer_remote_file(profile,{"method":"password","password":"secret"},io.BytesIO(b"abcdef"),"/incoming/a.bin","upload",progress.append)
    assert total==6
    assert progress==[3,6]
    assert calls["command"]=="STOR /incoming/a.bin"
