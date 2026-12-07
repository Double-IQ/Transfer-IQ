from transferiq import updater_cli
import hashlib
import zipfile

def test_verified_archive_extracts_only_expected_executables(tmp_path):
    package=tmp_path/"release.zip"
    with zipfile.ZipFile(package,"w") as archive:
        archive.writestr("TransferIQ-Linux/","")
        for name in updater_cli.EXPECTED_FILES:
            archive.writestr("TransferIQ-Linux/"+name,b"binary")
        archive.writestr("TransferIQ-Linux/README.txt","ignored")
    staging=tmp_path/"stage"
    updater_cli._extract_verified(package,staging)
    assert sorted(p.name for p in staging.iterdir())==sorted(updater_cli.EXPECTED_FILES)
    assert all((staging/name).read_bytes()==b"binary" for name in updater_cli.EXPECTED_FILES)

def test_archive_path_traversal_is_rejected(tmp_path):
    package=tmp_path/"bad.zip"
    with zipfile.ZipFile(package,"w") as archive:
        archive.writestr("TransferIQ-Linux/../evil","bad")
    try:
        updater_cli._extract_verified(package,tmp_path/"stage")
    except ValueError as exc:
        assert "unexpected path" in str(exc)
    else:
        raise AssertionError("unsafe archive path was accepted")

def test_checksum_manifest_is_enforced(tmp_path):
    package=tmp_path/"TransferIQ-Linux-x86_64.zip"
    package.write_bytes(b"archive bytes")
    digest=hashlib.sha256(package.read_bytes()).hexdigest()
    manifest=tmp_path/"SHA256SUMS"
    manifest.write_text(digest+"  TransferIQ-Linux-x86_64.zip\n")
    updater_cli._verify_checksum(package,manifest)
    manifest.write_text("0"*64+"  TransferIQ-Linux-x86_64.zip\n")
    try:
        updater_cli._verify_checksum(package,manifest)
    except ValueError as exc:
        assert "checksum mismatch" in str(exc)
    else:
        raise AssertionError("invalid checksum was accepted")


def test_database_backup_can_restore_pre_update_state(tmp_path, monkeypatch):
    import sqlite3
    data_dir=tmp_path/"private-data"
    data_dir.mkdir()
    database=data_dir/"transferiq.sqlite3"
    connection=sqlite3.connect(database)
    connection.execute("CREATE TABLE sample(value TEXT)")
    connection.execute("INSERT INTO sample VALUES('before')")
    connection.commit()
    connection.close()
    monkeypatch.setenv("TRANSFERIQ_DATA_DIR",str(data_dir))
    backup_dir=tmp_path/"backup"
    backup_dir.mkdir(mode=0o700)
    snapshot,source=updater_cli._backup_database(backup_dir)
    assert source==database
    assert snapshot.stat().st_mode & 0o777 == 0o600
    connection=sqlite3.connect(database)
    connection.execute("INSERT INTO sample VALUES('after')")
    connection.commit()
    connection.close()
    updater_cli._restore_database(snapshot,database)
    connection=sqlite3.connect(database)
    values=[row[0] for row in connection.execute("SELECT value FROM sample")]
    connection.close()
    assert values==["before"]
