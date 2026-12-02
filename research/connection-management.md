# Connection management and Site Manager

**Status:** Research/design contract; no production connection-management implementation is claimed.

## 1. Goals and boundaries

The Site Manager is the user's durable catalogue of remote endpoints and connection preferences. It is not a credential vault and it does not hold live sockets. The engine owns connection establishment, protocol negotiation, trust decisions, sessions and remote capability observations. The PWA edits profiles and presents asynchronous test/connect outcomes.

A saved profile must be safe to open, edit, duplicate, move between folders and export without exposing secrets. A connection test must distinguish a successful login from a usable, secure transfer path.

## 2. Saved profile model

A profile should contain:

- Stable opaque profile ID; owner ID; display name; optional folder, tags, notes and sort order.
- Protocol: FTP, explicit FTPS or SFTP. Implicit FTPS is not in the v1 scope unless separately approved.
- Hostname or IP literal; port; optional connection timeout; optional address-family preference.
- Username and authentication mode.
- A reference to a separately stored credential record, never the secret itself.
- Initial remote directory; optional local start directory/root ID; directory listing preferences.
- Transfer preferences: passive FTP mode (default), binary/ascii transfer type (binary default), overwrite/conflict policy, parallelism within engine limits, bandwidth cap, resume preference.
- Protocol-specific security configuration: FTPS certificate policy and minimum TLS policy; SFTP host-key trust references and accepted user-authentication methods.
- Optional encoding/listing compatibility overrides, timestamp interpretation and server-specific feature overrides.
- Created/updated timestamps, profile schema version and optimistic-concurrency version.

Do not persist ephemeral values such as sockets, TLS sessions, SSH transport objects, passwords in profile JSON, bearer tokens, or cached authentication prompts.

### Credential separation

The profile stores only an opaque credential reference and authentication metadata. Passwords, private keys and key passphrases go through the engine's protected secret provider described by the credential-storage design. Secret replacement is a separate operation; API responses and profile exports return only presence/type metadata, never secret values or reversible secret fingerprints.

Deleting a profile must have an explicit policy for its credential reference: default to unlinking the reference and ask before deleting a credential that may be shared by another profile. Secret deletion must be audited without logging the secret. Credential rotation must not partially overwrite a working secret if validation or storage fails.

### Import/export

Use a versioned, documented, bounded-size profile format. Export excludes secrets, session cookies, host private keys and local absolute paths by default. It may include a non-secret credential-presence marker so the user knows credentials must be re-entered. Host-key pins may be exported only through an explicit trust-metadata option with clear warnings; never silently trust a pin imported from an untrusted file. Import validates schema, protocol/port ranges, field lengths, folder references and duplicate IDs; it never initiates a connection. Duplicate profile names are allowed, but IDs are regenerated on import and the UI identifies likely duplicates by host/port/protocol/username without merging automatically.

## 3. Protocol connection profiles

### FTP and explicit FTPS

- Plain FTP is an explicit user choice and must be visibly marked as unencrypted. Do not silently downgrade an FTPS profile when TLS negotiation fails.
- Explicit FTPS starts on the FTP control port and negotiates TLS using AUTH TLS. After successful TLS negotiation, use PBSZ 0 and PROT P for protected data connections. A successful encrypted control channel alone does not mean file data is encrypted.
- Default to private/protected data channels. A clear data-channel setting, if ever exposed for compatibility, must be an explicit per-profile exception, visually warned, and never selected automatically.
- Passive mode is the default. Parse PASV/EPSV responses defensively; validate the selected data endpoint against the configured network policy. Do not blindly connect to an arbitrary address returned by the server. Prefer the control peer address when policy requires it, with a narrowly scoped compatibility override for known server/NAT configurations.
- Active mode is deferred from the default UX because it requires an inbound listener, firewall/NAT handling and a larger attack surface. If later supported, it must bind only to an approved interface and validate the peer.
- Treat FTP data sockets as separate outbound connections subject to the same DNS/IP/SSRF policy as control sockets. Re-resolve and validate addresses at connection time; defend against DNS rebinding and private/metadata address access according to the engine's explicit LAN policy.
- After AUTH TLS, account for RFC 4217's reset of FTP transfer parameters and current working directory; re-establish required session state.
- FEAT/SYST/OPTS and server replies are untrusted protocol input: bound line length, multiline response size, command count and timeouts; never execute server-provided paths or commands as local shell input.

### SFTP

- SFTP is carried over SSH; the SSH server host key authenticates the server. User authentication (password, private key, optionally agent integration later) is a separate step.
- Store host-key trust by canonical connection identity (hostname, port and relevant host-key algorithm/key identity), not merely by IP address. Handle aliases and changed ports deliberately.
- Unknown host: stop before sending credentials or allowing file operations; show key algorithm, SHA-256 fingerprint, hostname/port and available verification guidance. User may accept only after an explicit trust decision. A managed deployment may require out-of-band verification and disallow first-use acceptance.
- Changed host key: hard failure by default. Show previous and presented fingerprints and require a deliberate replacement workflow after independent verification. Never auto-overwrite a pin or offer a one-click “ignore” as the default.
- Store accepted keys in an owner-scoped trust store. Record when/how trust was established. Revocation removes the pin and returns the host to unknown status.
- Use maintained SSH algorithms and library defaults; do not enable obsolete algorithms merely to make a legacy server connect. Any compatibility exception must be narrow, per-profile, time-bounded where possible, and prominently identified.
- Private keys and passphrases remain in the protected credential provider. Parse/validate key material without logging or echoing it. Agent, hardware token and PKCS#11 support are later candidates, not v1 assumptions.

### FTPS certificate validation

- Validate the certificate chain to configured trust anchors and verify the requested hostname against certificate subject alternative names; enforce validity dates and acceptable key/signature algorithms.
- Default to system trust roots. Optional private CA certificates are scoped to a profile or managed engine policy and stored as trust material, not as a global “accept anything” switch.
- Certificate expiry, hostname mismatch, untrusted issuer, revoked certificate when revocation checking is available/required, and TLS negotiation failure are distinct actionable errors.
- No insecure certificate bypass by default. If a deliberate exception is later approved, it must be per-profile, explicit, auditable, time-limited where feasible and clearly visible on every connection.
- Do not confuse client certificates (optional mutual TLS identity) with server certificate validation. Client-certificate support is a separate future feature requiring protected private-key storage.

## 4. Connection test and connect state machine

Connection tests are asynchronous engine operations with an operation ID, durable result and bounded timeout. Suggested stages:

1. Validate profile and required credential reference locally.
2. Resolve hostname; record only redacted address diagnostics and apply network/SSRF policy to every candidate address.
3. Establish TCP connection to the approved endpoint.
4. Negotiate protocol security: FTPS TLS chain/hostname checks or SSH key exchange and host-key trust.
5. Authenticate user; do not retry credentials automatically after explicit authentication rejection.
6. Discover basic server capabilities (for example FTP FEAT/SYST; SFTP protocol version/extensions).
7. Verify initial remote directory and list it.
8. For FTP/FTPS, open and close a real passive data connection with a bounded harmless listing operation. A control-channel login alone is not a full transfer-path test.
9. Report each stage separately with duration, safe server response code/category and a clear overall result.

Result states should distinguish: invalid profile, DNS failure, policy-blocked address, TCP timeout/refusal, TLS validation failure, SSH host-key unknown/changed, authentication rejected, protocol negotiation failure, directory missing/denied, data-channel failure, unsupported feature and success. Never include passwords, private key contents, session tokens or unredacted sensitive paths in diagnostics.

A test must not create, overwrite or delete remote files. An optional write-permission test would require a separately confirmed, uniquely named temporary-file operation and cleanup; it is not part of the default test.

## 5. Reconnect and retry policy

- A profile is configuration, not a persistent live connection. Connections are created for an operation or a bounded session and are re-established as needed.
- Retry transient DNS/network resets, timeouts and server-busy responses using capped exponential backoff with full jitter, a total deadline and a per-host circuit breaker.
- Do not retry authentication rejection, unknown/changed SSH host key, TLS certificate validation failure, policy-blocked destinations, malformed protocol responses or permission denial without user/configuration change.
- Reconnect does not imply replaying the last command. Classify operations by replay safety. Read-only metadata/list operations may be retried within limits. Upload/download chunks may resume only after verifying remote/local identity and committed offsets under the resumable-transfer contract.
- Never blindly replay rename, delete, mkdir, chmod, overwrite, append or finalisation after an ambiguous disconnect. Reconcile remote state first; otherwise mark outcome unknown and request user resolution.
- On session expiry, obtain fresh authentication only through the approved secret provider or user prompt. Do not persist interactive prompts or repeatedly prompt in a tight retry loop.
- Respect cancellation immediately; close sockets and release worker/host concurrency leases. Record a structured reason and next retry time.
- Retry settings are policy-bounded; a profile cannot override global safety ceilings.

## 6. Server capability and compatibility model

Capability discovery is evidence, not a guarantee that every advertised feature works. Store observations with timestamp, protocol/library version and a short expiry; re-probe after server identity/version changes or repeated operation failures.

Examples:
- FTP: FEAT extensions, UTF8, MLSD/MLST, SIZE, MDTM, REST STREAM, EPSV/EPRT, AUTH TLS/PBSZ/PROT and server system type.
- FTPS: control/data protection support, accepted TLS versions/ciphers and certificate identity.
- SFTP: negotiated SFTP version and extensions, supported rename/posix-rename, fsync, statvfs, limits and server banner (redacted).
- File semantics: case sensitivity, filename encoding, timestamp precision/timezone, symlink behaviour, permissions and atomic rename support.

Use capability-driven behaviour with conservative fallbacks. Do not infer resume support merely from a successful login. Probe risky features only with safe, non-destructive operations or dedicated test fixtures. Server banners and extension strings are untrusted data and must be bounded and escaped before UI display.

## 7. Site Manager UX

- Organise profiles into folders and optional tags; support search, duplicate, rename, edit, delete and sort.
- Show protocol/security badges (FTP unencrypted, FTPS verified, SFTP host trusted/needs verification).
- Provide separate **Test** and **Connect** actions. Test does not change the active remote pane or start queued transfers.
- Show last test time/result, last successful connection, and non-secret server capability summary.
- Make trust decisions a blocking, clearly explained step; unknown/changed SSH keys and invalid TLS certificates are not ordinary warning toasts.
- Allow per-profile default remote directory, while remembering the last browsed directory separately so an intentional default is not overwritten.
- Provide a “duplicate profile” workflow that copies non-secret settings and asks whether to reuse an existing credential reference.
- Confirm destructive profile/credential deletion and explain shared credential impact.
- Keep connection history separate from saved profiles; history is bounded and redacted.

## 8. API and persistence implications

The existing API contract already has connection CRUD, connection test, credential replacement and SSH host-key trust routes. Implementation should preserve these boundaries:
- Profile writes use owner-scoped authorization and optimistic concurrency (ETag/If-Match).
- Test returns 202 with a generic operation Location; detailed stages arrive through the operation resource and owner-scoped event stream.
- Credentials are supplied only to dedicated secret operations and never returned by profile GET/list.
- Host-key trust changes are explicit audited operations and require the current profile/host identity to be revalidated.
- Network policy is enforced by the engine at resolution and socket creation, not trusted to PWA validation.
- Imported profile content is data only; it cannot set engine filesystem roots, bypass destination policy, inject arbitrary commands or disable certificate/host-key checks.

## 9. Acceptance-test plan

Connection-management fixtures should include controllable FTP, explicit-FTPS and SFTP servers, self-signed and trusted certificates, mismatched/expired certificates, known/unknown/rotated host keys, authentication failures, passive data-port failures, DNS A/AAAA changes and deliberately malformed server replies.

Minimum acceptance cases:

- CM-01 profile CRUD, owner isolation, ETag conflict, duplicate names and stable IDs.
- CM-02 secret separation: profile API, logs, events, exports and diagnostics never reveal secrets.
- CM-03 import/export schema validation, size limits, ID regeneration and no auto-connect.
- CM-04 plain FTP visibly marked; FTPS never silently downgrades.
- CM-05 FTPS verifies CA, SAN hostname, validity and data-channel PROT P; rejects invalid certificate and clear data channel under secure policy.
- CM-06 SFTP unknown key blocks authentication until explicit trust; matching key reconnects; changed key blocks and preserves old pin.
- CM-07 DNS rebinding, passive endpoint redirection, private/metadata IP policy and IPv4/IPv6 handling.
- CM-08 test stages distinguish TCP, TLS/SSH trust, authentication, directory listing and FTP data channel.
- CM-09 retries use jitter/deadline; permanent trust/auth/policy errors are not retried.
- CM-10 ambiguous destructive command is reconciled, never blindly replayed.
- CM-11 capability cache expiry and server-version change trigger re-probe.
- CM-12 cancellation closes sockets and releases worker/host leases.
- CM-13 server response/banner/path strings are bounded, escaped and redacted.
- CM-14 no default write/delete side effects during connection test.

These are planned tests. They are not implemented or passing runtime controls.

## 10. Standards and reference material

- RFC 4217, Securing FTP with TLS: https://www.rfc-editor.org/rfc/rfc4217.html
- RFC 4251, SSH Protocol Architecture and host-key trust models: https://www.rfc-editor.org/rfc/rfc4251.html
- RFC 3659, Extensions to FTP (including REST STREAM): https://www.rfc-editor.org/rfc/rfc3659.html
- RFC 5280, Internet X.509 Public Key Infrastructure Certificate and CRL Profile: https://www.rfc-editor.org/rfc/rfc5280.html
- RFC 9525, Service Identity in TLS: https://www.rfc-editor.org/rfc/rfc9525.html
- OpenSSH manual pages, ssh_config and ssh-keygen: https://www.openssh.com/manual.html

## 11. Decisions still open

- Whether Site Manager profiles are local-engine-only, remote-engine-only or exportable between engine owners (current design supports explicit secret-free export/import).
- Exact library-level APIs and compatibility quirks after the protocol adapter PoCs.
- Whether FTP active mode, implicit FTPS, client certificates, SSH agents and hardware-backed keys are deferred beyond v1.
- Revocation policy details for offline engines and private CA deployments.
- Exact capability cache TTLs and retry budgets, to be set from fixtures and operational tests.
- Whether managed deployments can require out-of-band SSH host-key verification and disable TOFU.

**Current status:** Research/design contract added. No Site Manager UI, profile repository, connection test worker, certificate validator, SSH trust store or reconnect implementation is claimed.
