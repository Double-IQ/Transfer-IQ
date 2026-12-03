import threading
import time

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

from transferiq.protocols import list_ftp_directory


def test_real_ftp_directory_listing_pins_pasv_to_control_peer(tmp_path):
    (tmp_path / "hello.txt").write_text("transferiq")
    (tmp_path / "folder").mkdir()
    authorizer = DummyAuthorizer()
    authorizer.add_user("transfer-user", "test-password", str(tmp_path), perm="elr")
    handler = type("TestFTPHandler", (FTPHandler,), {})
    handler.authorizer = authorizer
    # Deliberately advertise a different PASV address. The client must ignore it.
    handler.masquerade_address = "192.0.2.55"
    handler.passive_ports = range(30100, 30120)
    server = FTPServer(("127.0.0.1", 0), handler)
    port = server.socket.getsockname()[1]
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"timeout": 0.05, "blocking": True, "handle_exit": False},
        daemon=True,
    )
    thread.start()
    try:
        time.sleep(0.05)
        entries = list_ftp_directory(
            "127.0.0.1", port, "transfer-user", "test-password", "/",
            timeout=3, allow_private=True,
        )
        names = {entry["name"]: entry["type"] for entry in entries}
        assert names["hello.txt"] == "file"
        assert names["folder"] == "directory"
    finally:
        server.close_all()
        thread.join(timeout=2)
