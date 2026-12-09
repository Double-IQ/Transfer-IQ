# TransferIQ protocol test harness (research only)

This harness provides repeatable, user-directed smoke tests for FTP, explicit FTPS and SFTP candidates. It is not part of the production engine and has not been executed against a live server yet.

## Safety and scope

- The default run is read-only: connect, authenticate, report server identity where available, and list the configured test directory.
- Upload/download/delete checks run only when `--write-tests` is explicitly supplied.
- For write tests, use a dedicated, empty test directory on a server you control. The harness creates a uniquely named temporary file, downloads it, compares SHA-256 hashes, then attempts to delete both test files.
- Never point write tests at a production directory or files belonging to another user.
- Passwords are read from environment variables, not command-line arguments. Do not commit credentials or private keys.
- FTPS uses the operating system's trusted CA store and hostname verification. Invalid certificates fail closed.
- SFTP requires an explicit known-hosts file and rejects unknown or changed host keys. Do not bypass this check.

## Requirements

- Python 3.10+
- Install dependencies: `python -m pip install -r requirements.txt`
- FTP/FTPS use Python's standard library. SFTP uses Paramiko.

## Configure and run

Set only the variables for the protocol being tested.

### FTP

```bash
export TQ_HOST="ftp.example.test"
export TQ_PORT="21"
export TQ_USERNAME="test-user"
export TQ_PASSWORD="..."
export TQ_REMOTE_DIR="/transferiq-test"
python protocol_test.py ftp
```

### Explicit FTPS

```bash
export TQ_HOST="ftps.example.test"
export TQ_PORT="21"
export TQ_USERNAME="test-user"
export TQ_PASSWORD="..."
export TQ_REMOTE_DIR="/transferiq-test"
python protocol_test.py ftps
```

The harness uses explicit FTPS (AUTH TLS), verifies the server certificate, and calls `prot_p()` to protect the data channel. It does not test implicit FTPS on port 990.

### SFTP

```bash
export TQ_HOST="sftp.example.test"
export TQ_PORT="22"
export TQ_USERNAME="test-user"
export TQ_PASSWORD="..."
export TQ_KNOWN_HOSTS="$HOME/.ssh/known_hosts"
export TQ_REMOTE_DIR="/transferiq-test"
python protocol_test.py sftp
```

For key authentication, set `TQ_PRIVATE_KEY` to a local private-key path and optionally `TQ_KEY_PASSPHRASE`. If both password and key are configured, Paramiko may try both. The host key must already be trusted in the supplied known-hosts file. Obtain and verify its fingerprint through a trusted, independent channel before adding it.

### Optional write round-trip

Append `--write-tests` only after confirming that `TQ_REMOTE_DIR` is a dedicated test directory and the account may create and delete files there:

```bash
python protocol_test.py ftps --write-tests
```

The test payload includes a random run identifier and is checked by SHA-256 after download. Cleanup is attempted in a `finally` path; if cleanup fails, the exact remote test filename is printed.

## Results

The program prints PASS/FAIL lines and exits non-zero if a test fails. Capture:
- protocol and host (never password/token/private-key contents);
- server product/version and configuration, if known;
- Python and Paramiko versions;
- OS and date/time;
- output and any redacted server-side logs;
- whether the test was read-only or included write tests.

A successful smoke test does not prove broad compatibility. Run the complete PROTO-01–PROTO-18 matrix against at least two independent server implementations for each protocol before selecting production libraries.

## Current status

Source created only. The harness has **not** been executed or validated in this environment. No server credentials have been supplied, and no live server has been contacted.
