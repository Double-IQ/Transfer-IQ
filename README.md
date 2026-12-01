# TransferIQ
## Master Project Plan, Research Programme & Development Roadmap

**Version:** 3.0  
**Status:** Planning and research  
**Product:** Cross-platform Progressive Web Application (PWA) with a separate transfer engine  
**Design direction:** GaugeIQ-inspired  
**Repository:** https://github.com/Double-IQ/Transfer-IQ

> **This is the single source of truth for TransferIQ.** Project scope, research findings, architecture decisions, build tasks, test results, progress and release planning are maintained in this document. Do not create separate roadmap or planning documents.

---

# 1. Product vision and scope

TransferIQ will be a modern file-transfer and remote file-management platform inspired by the core workflows of FileZilla, with a cleaner GaugeIQ-inspired interface.

The product consists of two independently operating parts:

1. **TransferIQ PWA:** The user interface, installable on supported desktop and mobile platforms.
2. **TransferIQ Engine:** A persistent backend service that manages server connections, filesystem operations, transfer queues and background transfers.

The PWA must not be responsible for keeping transfers alive. The engine owns transfer execution and state, so transfers can continue when the browser closes, provided the engine and its host remain running.

## Version 1.0 scope

- FTP, explicit FTPS and SFTP.
- Saved server connections / Site Manager.
- Local and remote file browsing.
- Uploads and downloads.
- Recursive directory transfers.
- Persistent transfer queue.
- Progress, speed and estimated time.
- Pause, cancel, retry and supported resume operations.
- File conflict handling.
- Transfer and connection history.
- Diagnostics and understandable error reporting.
- Secure credential management.
- Local-engine and remote-engine deployment.
- Responsive PWA interface.

## Explicitly outside initial scope

WebDAV, cloud-storage providers, scheduled synchronisation, team collaboration, multi-user administration, remote terminal and native desktop wrappers. These may be considered after version 1.0 without compromising the initial release.

## Target platforms

Ubuntu/Linux, Windows, macOS, Android and iOS/iPadOS where supported by the browser. Browser and operating-system differences must be documented and tested; PWA installation does not guarantee identical filesystem or background capabilities.

---

# 2. Product architecture

```text
 Desktop / Mobile Browsers
           |
           v
     TransferIQ PWA
           |
    Authenticated API
     + WebSockets
           |
           v
    TransferIQ Engine
    |       |        |
  FTP/    SFTP    Transfer
  FTPS   adapter   workers
    |       |        |
    +-------+--------+
            |
            v
       Remote servers
```

## Deployment modes

### Local mode

The engine runs on the same computer as the PWA. It accesses that computer's filesystem and communicates with remote FTP/FTPS/SFTP servers.

The browser-to-local-engine connection is a critical research item. Localhost must not be treated as automatically trusted. The design must account for secure contexts, browser origin rules, Private Network Access behaviour, authentication/pairing, certificate handling and WebSocket security.

### Remote mode

The engine runs on an always-on host such as a VPS or home server. Users access it from their PWA over HTTPS and secure WebSockets. Transfers use files accessible to the remote engine; the user's phone or laptop filesystem is not automatically available to it.

### Architecture principles

- The engine owns all transfer execution and authoritative job state.
- The frontend is a client, not a transfer worker.
- Protocol adapters share a defined interface.
- Transfer jobs persist across engine restarts.
- Credentials are stored separately from ordinary application records.
- Filesystem and network access are explicitly restricted and authorised.
- Frontend and backend communicate through documented API contracts.
- Avoid unnecessary dependencies and duplicated logic.

---

# 3. Proposed technology stack — subject to Phase 1 validation

| Area | Candidate | Validation required |
|---|---|---|
| Frontend | HTML, CSS, JavaScript | Component structure and browser support |
| PWA | Web App Manifest, Service Worker | Installation, caching and update behaviour |
| Backend | Python | Runtime, packaging and maintainability |
| API | FastAPI | Authentication, validation and async needs |
| Live updates | WebSockets | Reconnection and event authorisation |
| FTP/FTPS | Python FTP implementation | TLS data channel, passive mode and compatibility |
| SFTP | Paramiko candidate | Host keys, authentication, performance and maintenance |
| Database | SQLite initially | Concurrency, migrations, backup and recovery |
| Secrets | OS keyring / protected secret store | Platform availability and remote deployment |
| Deployment | Linux service; Docker optional | Local and remote operational simplicity |

No candidate library or technology is considered final until research and a working prototype support the decision.

---

# 4. Research programme and architecture gates

Research is a required project phase, not an informal activity. Record findings, sources, alternatives, risks and the reason for each decision in this README.

## Phase 0 — Product research and requirements discovery

**Goal:** Define what TransferIQ must do and how users will work with it.

### Tasks

- **P0.1 — FileZilla workflow review:** Examine connection management, dual-pane browsing, transfers, queue, conflict handling, permissions, diagnostics and history.
- **P0.2 — Alternative-client review:** Compare useful workflows from WinSCP, Cyberduck and other relevant clients. Learn from workflows; do not copy proprietary source or assets.
- **P0.3 — Feature classification:** Mark each candidate feature as version 1.0, later release or excluded.
- **P0.4 — User journey mapping:** Document first launch, engine setup, create/edit/test connection, connect, browse, upload, download, resolve conflict, recover transfer and review history.
- **P0.5 — Requirements baseline:** Give every version 1.0 requirement an identifier and acceptance test.

**Deliverable:** Approved functional requirements and user workflows.

**Exit criteria:** Every essential user journey is documented; every version 1.0 feature has a purpose and a testable outcome.

## Phase 1 — Technical research and feasibility

**Goal:** Resolve architectural risks before building the full product.

### Work package A — Browser and PWA capability

- **P1.1:** Research installation and update support on target browsers.
- **P1.2:** Research Service Worker lifecycle, offline shell and cache invalidation.
- **P1.3:** Research File System Access API and browser file-picker support.
- **P1.4:** Document local filesystem restrictions on desktop and mobile.
- **P1.5:** Research browser background execution and confirm why transfers must belong to the engine.
- **P1.6:** Produce a platform/browser capability matrix.

**Deliverable:** Capability matrix and agreed frontend boundaries.

### Work package B — PWA-to-local-engine communication

- **P1.7:** Research secure-context requirements for localhost.
- **P1.8:** Research browser origin controls, CORS and Private Network Access restrictions.
- **P1.9:** Evaluate local HTTPS and certificate approaches.
- **P1.10:** Evaluate secure engine discovery and first-time pairing.
- **P1.11:** Define token/session handling, origin validation and WebSocket protection.
- **P1.12:** Build a minimal proof of concept: installed or served PWA discovers/pairs with a local test service and exchanges authenticated API and WebSocket messages on target browsers.

**Deliverable:** Demonstrated local communication approach.

**Exit criteria:** The proof of concept works on agreed target browsers, or a documented alternative architecture is approved. Do not build the complete frontend before this is resolved.

### Preliminary findings — PWA-to-local-engine communication (2026-12-01)

**Research status:** P1.7–P1.11 researched at documentation level; P1.12 browser proof of concept not yet tested. These findings are provisional until the test matrix is run on real target browsers.

#### Finding 1 — Localhost can be a secure origin

Modern browsers treat loopback origins such as `http://localhost` and `http://127.0.0.1` as potentially trustworthy secure contexts. This makes a local-origin PWA technically viable without requiring a publicly trusted certificate for loopback development/local access. Secure-context status does not, by itself, guarantee that every cross-origin request is permitted.

#### Finding 2 — A public PWA reaching localhost is increasingly permission-gated

Chrome's Local Network Access (LNA) controls require secure-context access and user permission when a public origin reaches loopback/local resources. Chrome's guidance says to request access after an explicit user action, handle denied permission, use ordinary CORS correctly, and not rely on the older Private Network Access preflight headers. LNA also applies to WebSockets. Edge is adopting the same general model. Firefox is introducing its own local-network/device-app permission controls; exact release and behaviour must be verified against the installed target version. Safari/WebKit does not currently provide a matching cross-browser LNA permission model, so behaviour must be tested directly rather than inferred from Chromium.

#### Finding 3 — Same-origin local delivery is the strongest first candidate

For **desktop local mode**, the leading candidate is for the installed local engine to serve both:
- the PWA application shell and static assets; and
- the engine's HTTP API and WebSocket endpoint,

from one loopback origin, for example `http://127.0.0.1:<port>` or `http://localhost:<port>`.

This avoids a public-site-to-localhost cross-origin boundary for the main local-mode workflow, and avoids needing broad CORS allowances. The engine must still authenticate sensitive actions, validate the Host/Origin headers, bind only to loopback in local mode, protect state-changing requests against CSRF, and reject unexpected origins. Localhost must not be treated as an authentication mechanism.

For **remote mode**, the PWA and engine should communicate over HTTPS/WSS with normal authenticated API and WebSocket sessions. Remote mode must not attempt to access the user's localhost as a substitute for a local engine.

A second, optional deployment arrangement—publicly hosted PWA connecting to a local companion engine—may be retained as a later experiment, but it introduces browser permission, origin, mixed-content, certificate and compatibility complexity. It should not be the default until the proof of concept demonstrates reliable behaviour.

#### Provisional browser implications

| Browser/platform | Preliminary implication | Evidence / test still required |
|---|---|---|
| Chrome desktop | Public PWA → localhost is subject to LNA permission; same-origin localhost delivery is the preferred local-mode test | Test fetch, WebSocket, permission denial/regrant, installed PWA |
| Edge desktop | Similar Chromium LNA model; permission prompts expected for public → local/loopback | Test current stable Edge and installed PWA |
| Firefox desktop | Local device/service permission controls are being introduced; exact localhost and WebSocket behaviour is version-sensitive | Test current stable Firefox; record version and permission prompts |
| Safari macOS | Do not assume Chromium's LNA or mixed-content behaviour | Test same-origin localhost and public HTTPS → local HTTP/WSS separately |
| Chrome Android | Public → local access may be permission-gated; local engine is not assumed to be installable/runnable on the phone | Test browser and installed PWA; determine practical local-engine availability |
| Safari iOS/iPadOS | Treat as remote-engine client for initial architecture; local persistent engine availability is not assumed | Test remote HTTPS/WSS PWA and any feasible local-origin experiment |

#### Proof-of-concept design

Build a deliberately small test system, not the product:
1. A local test engine binds only to loopback and serves a status page/API from one origin.
2. The page calls a health endpoint and receives a unique engine instance ID.
3. The page opens a same-origin WebSocket; the engine sends a heartbeat and accepts a harmless echo message.
4. A test-only authenticated endpoint demonstrates pairing/session authentication. No FTP credentials or filesystem operations are included.
5. A second test page served from a public HTTPS origin attempts the companion-engine connection, so permission and cross-origin behaviour can be compared separately.
6. Test allowed, denied, revoked, engine-stopped, engine-restarted, IPv4 and IPv6 cases.
7. Record browser version, OS, installation mode, permission result, HTTP result, WebSocket result and console/network errors.

**Provisional recommendation:** Implement and test same-origin local delivery first. Keep public-PWA-to-local-engine as a compatibility experiment, not an architectural dependency. If same-origin local delivery fails on a target browser, record the exact failure before selecting a certificate, native wrapper or other fallback.

**Security warning:** A loopback listener is reachable by other local processes and may be targeted by hostile websites. Require a one-time pairing secret or equivalent strong bootstrap, short-lived sessions, strict Origin/Host validation, CSRF protection for state-changing HTTP requests, rate limits, and no unauthenticated file/transfer operations. Bind to loopback only unless a separate, explicitly secured LAN-access feature is approved.

**Sources:**
- MDN, Secure contexts: https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts
- Chrome for Developers, Local Network Access: https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access
- Chrome for Developers, Local Network Access rollout: https://developer.chrome.com/blog/local-network-access
- Mozilla Support, local network/device permissions: https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
- Apple Developer, Understanding local network privacy: https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy

### Work package C — Remote engine deployment

- **P1.13:** Compare VPS, home-server and Docker deployment.
- **P1.14:** Define HTTPS and reverse-proxy requirements.
- **P1.15:** Define service startup, restart and health monitoring.
- **P1.16:** Define persistent storage, backup and restore.
- **P1.17:** Define remote authentication, revocation and network exposure controls.

**Deliverable:** Remote deployment design and tested minimal deployment.

### Work package D — Protocol library evaluation

- **P1.18:** Compare FTP library candidates for maintenance, API, passive mode, listings, timeouts and streaming.
- **P1.19:** Test explicit FTPS TLS negotiation, certificate validation and encrypted data channel.
- **P1.20:** Test SFTP candidates for password/key authentication, host-key verification, metadata and transfer behaviour.
- **P1.21:** Test server compatibility against more than one implementation where possible.
- **P1.22:** Record unsupported protocol behaviours and select libraries.

**Deliverable:** Protocol decision record backed by test results.

### Work package E — Transfer persistence and recovery

- **P1.23:** Define transfer states and permitted transitions.
- **P1.24:** Evaluate worker/concurrency model and per-server limits.
- **P1.25:** Define durable job storage and restart recovery.
- **P1.26:** Research resume semantics for FTP, FTPS and SFTP; do not assume they are identical.
- **P1.27:** Define partial-file naming, verification and safe finalisation.
- **P1.28:** Define retry policy, backoff and when user intervention is required.
- **P1.29:** Define conflict handling and protection against accidental overwrite.

**Deliverable:** Transfer lifecycle, persistence and recovery design.

### Work package F — Security and storage

- **P1.30:** Compare Linux Secret Service/keyring, Windows credential storage, macOS Keychain and remote secret-store options.
- **P1.31:** Decide what connection metadata belongs in SQLite and how it references secrets.
- **P1.32:** Define authentication, sessions, password hashing and revocation.
- **P1.33:** Threat-model SSRF, path traversal, arbitrary filesystem access, malicious server responses, WebSocket abuse and log leakage.
- **P1.34:** Define server destination restrictions and filesystem access boundaries.
- **P1.35:** Define database migration, backup, restore and retention approach.

**Deliverable:** Approved security and data-storage design.

### Phase 1 decision gate

Before Phase 1 can close, the following must be approved:

- PWA/browser capability matrix.
- Demonstrated local-engine communication.
- Local filesystem access strategy.
- Remote deployment design.
- Selected FTP/FTPS and SFTP libraries.
- Transfer state and recovery design.
- Credential storage design.
- Database and migration approach.
- Authentication and security model.

**No full application build begins until this gate is passed.**

---

# 5. Detailed design

## Phase 2 — System architecture and API contracts

**Goal:** Turn research into an implementation-ready design.

### Tasks

- **P2.1:** Define component responsibilities: API, authentication, connection manager, protocol adapters, transfer manager, workers, file service, credential manager, database and diagnostics.
- **P2.2:** Define interfaces shared by FTP, FTPS and SFTP adapters.
- **P2.3:** Define API routes, request/response schemas and error format.
- **P2.4:** Define WebSocket events and reconnect/resubscription behaviour.
- **P2.5:** Define user, connection, secret-reference, transfer-job, history and settings relationships.
- **P2.6:** Define transfer state machine and legal transitions.
- **P2.7:** Define local and remote deployment trust boundaries.
- **P2.8:** Complete threat model and security controls.
- **P2.9:** Review architecture for unnecessary complexity and future migration needs.

**Deliverable:** Approved implementation architecture, data model and API contract.

**Exit criteria:** Frontend and backend responsibilities are unambiguous; schemas and state transitions are documented; security boundaries are reviewed.

## Phase 3 — UX and visual design

**Goal:** Approve the interface before full implementation.

### Tasks

- **P3.1:** Establish GaugeIQ-inspired design tokens: navy backgrounds, blue accents, surfaces, borders, typography, spacing, radii and status colours.
- **P3.2:** Design application shell and navigation.
- **P3.3:** Design main desktop file manager with local and remote panes.
- **P3.4:** Design Site Manager and connection editor.
- **P3.5:** Design transfer queue, progress, pause/retry/cancel and conflict prompts.
- **P3.6:** Design dashboard, diagnostics, history and settings.
- **P3.7:** Design mobile navigation and local/remote browsing views.
- **P3.8:** Design empty, loading, offline, engine-unavailable, error and success states.
- **P3.9:** Review accessibility, keyboard navigation, touch targets and contrast.

**Deliverable:** Approved responsive interface specification and reusable design system.

**Exit criteria:** All primary screens and interaction states are designed; no critical workflow is missing.

---

# 6. Build programme

## Phase 4 — Repository and development foundation

**Goal:** Establish a reproducible, testable codebase.

### Tasks

- **P4.1:** Create repository structure based on the approved architecture.
- **P4.2:** Establish Python environment and pinned dependency management.
- **P4.3:** Establish frontend build/dev tooling, if required by the chosen frontend approach.
- **P4.4:** Configure formatting, linting and static checks.
- **P4.5:** Configure unit and integration test runners.
- **P4.6:** Create development/test configuration and safe environment-variable handling.
- **P4.7:** Establish Git workflow, branch protection expectations and commit conventions.
- **P4.8:** Add minimal README setup instructions and health-check smoke tests.

**Deliverable:** Reproducible development environment.

**Tests/exit criteria:** A clean checkout can install dependencies, start frontend and backend, run tests and pass smoke checks. No secrets are committed.

## Phase 5 — Backend engine foundation

**Goal:** Build a persistent service independent of the PWA.

### Tasks

- **P5.1:** Implement application configuration and startup/shutdown lifecycle.
- **P5.2:** Implement FastAPI application and health/version/capability endpoints.
- **P5.3:** Implement SQLite access and schema migrations.
- **P5.4:** Implement structured, redacted logging.
- **P5.5:** Implement persistent job model and repository layer.
- **P5.6:** Implement background worker lifecycle and graceful shutdown.
- **P5.7:** Implement startup reconciliation for jobs left active after a crash.
- **P5.8:** Implement engine health and worker status reporting.

**Tests:** Database restart persistence, migration tests, worker lifecycle tests, crash-state reconciliation and log-secret redaction.

**Deliverable:** Running engine with durable job infrastructure.

## Phase 6 — PWA foundation

**Goal:** Build the installable user interface shell.

### Tasks

- **P6.1:** Implement app shell, manifest and icons.
- **P6.2:** Implement service worker and safe static-asset caching.
- **P6.3:** Implement update detection and refresh behaviour without corrupting active UI state.
- **P6.4:** Implement design tokens and reusable UI components.
- **P6.5:** Implement navigation and placeholder screens for all approved sections.
- **P6.6:** Implement responsive desktop, tablet and mobile layouts.
- **P6.7:** Implement online/offline and engine-availability indicators.
- **P6.8:** Implement accessible loading, empty, error and notification states.

**Tests:** Installability, update lifecycle, offline shell, responsive layouts, keyboard and touch interaction.

**Deliverable:** Responsive installable PWA shell.

## Phase 7 — Authentication and secure communication

**Goal:** Establish a secure connection between PWA and engine.

### Tasks

- **P7.1:** Implement the approved owner/user authentication model.
- **P7.2:** Implement secure password hashing if password authentication is used.
- **P7.3:** Implement session/token creation, expiry and revocation.
- **P7.4:** Implement API authentication and per-resource authorisation.
- **P7.5:** Implement input validation, request limits and rate limiting.
- **P7.6:** Implement authenticated WebSocket connections and event ownership checks.
- **P7.7:** Implement local engine discovery/pairing using the Phase 1 decision.
- **P7.8:** Implement remote HTTPS configuration and secure engine registration.
- **P7.9:** Implement safe reconnect and expired-session behaviour.

**Tests:** Unauthenticated/unauthorised requests, expired sessions, token revocation, origin checks, WebSocket access control, reconnect and local/remote browser compatibility.

**Deliverable:** Secure PWA-to-engine communication.

## Phase 8 — Connection manager and protocol adapters

**Goal:** Connect to real remote servers.

### Tasks

- **P8.1:** Implement common protocol adapter interface and connection lifecycle.
- **P8.2:** Implement FTP authentication, passive mode, listings and metadata.
- **P8.3:** Implement explicit FTPS negotiation, certificate validation and encrypted data channel.
- **P8.4:** Implement SFTP password authentication.
- **P8.5:** Implement SFTP private-key authentication and encrypted-key handling.
- **P8.6:** Implement SSH host-key verification and trusted-host management.
- **P8.7:** Implement timeouts, disconnects, reconnect handling and meaningful errors.
- **P8.8:** Implement Site Manager CRUD and secure credential references.
- **P8.9:** Implement connection testing and saved remote starting directory.

**Tests:** Valid/invalid credentials, certificate failures, unknown/changed SSH keys, passive-mode behaviour, permission failures and compatibility across test servers.

**Deliverable:** Verified FTP, FTPS and SFTP connectivity.

## Phase 9 — Local and remote file management

**Goal:** Provide safe and useful file browsing.

### Tasks

- **P9.1:** Implement local file access according to the approved platform-specific strategy.
- **P9.2:** Implement remote directory listing and navigation.
- **P9.3:** Implement path breadcrumbs and refresh.
- **P9.4:** Implement sorting, filtering and hidden-file visibility.
- **P9.5:** Implement selection and file metadata display.
- **P9.6:** Implement directory creation, rename and delete.
- **P9.7:** Implement permission changes where supported.
- **P9.8:** Implement confirmations and unsupported-operation feedback.
- **P9.9:** Enforce filesystem boundaries and safe path resolution on the engine.

**Tests:** Empty/large directories, unusual filenames, permission errors, path traversal attempts, local platform behaviour and remote server differences.

**Deliverable:** Working local and remote file browsers.

## Phase 10 — Transfer engine

**Goal:** Implement reliable, observable file transfers.

### Tasks

- **P10.1:** Implement upload/download job creation and validation.
- **P10.2:** Implement streaming transfer operations; do not load entire large files into memory.
- **P10.3:** Implement recursive directory transfers.
- **P10.4:** Implement persistent queue and configurable concurrency.
- **P10.5:** Implement per-server and global concurrency limits.
- **P10.6:** Implement progress, bytes, speed and estimated remaining time.
- **P10.7:** Implement pause/cancel where technically safe and supported.
- **P10.8:** Implement retry with bounded backoff and useful failure reasons.
- **P10.9:** Implement protocol-specific resume only where server semantics support it.
- **P10.10:** Implement partial-file strategy and safe finalisation.
- **P10.11:** Implement overwrite, skip, rename and ask conflict policies.
- **P10.12:** Implement startup recovery and user intervention for ambiguous jobs.
- **P10.13:** Implement WebSocket progress events sourced from authoritative engine state.
- **P10.14:** Implement transfer history and audit-relevant metadata without secrets.

**Tests:** Small/large/zero-byte files, binary data, directory trees, concurrent jobs, network loss, browser closure, engine restart, disk-full, permission failures, conflict handling and integrity verification.

**Deliverable:** Reliable persistent transfer engine.

## Phase 11 — Diagnostics and advanced version 1.0 functionality

**Goal:** Make the product understandable and maintainable in daily use.

### Tasks

- **P11.1:** Implement transfer history and filtering.
- **P11.2:** Implement connection history and status.
- **P11.3:** Implement diagnostic view and safe log access.
- **P11.4:** Implement understandable error explanations and suggested remedies.
- **P11.5:** Implement file properties and permissions where supported.
- **P11.6:** Implement remote editing only with safe temporary-file/save semantics, if included in the approved 1.0 scope.
- **P11.7:** Implement settings, appearance preferences and transfer limits.
- **P11.8:** Review all screens for consistent GaugeIQ-inspired styling.

**Tests:** History accuracy, diagnostic redaction, settings persistence and error-state usability.

**Deliverable:** Feature-complete version 1.0 candidate.

---

# 7. Verification, deployment and release

## Phase 12 — Comprehensive QA and security validation

**Goal:** Verify the whole system, not just individual features.

### Functional test matrix

- FTP, FTPS and SFTP connections.
- Password and key authentication.
- Invalid credentials and trust failures.
- Local and remote directory browsing.
- Upload/download and recursive transfer.
- File conflicts and permissions.
- Queue ordering and concurrency.
- Pause, cancel, retry and resume where supported.
- Browser closure and reconnect.
- Engine crash/restart recovery.
- Database migration, backup and restore.

### Security test matrix

- Authentication and authorisation.
- Session expiry and revocation.
- Credential storage and log redaction.
- TLS certificate validation.
- SSH host-key verification.
- SSRF and destination restrictions.
- Path traversal and filesystem boundaries.
- Malicious filenames and server responses.
- API rate limits and request validation.
- WebSocket authentication and event ownership.
- Local-engine origin and pairing protections.

### Performance test matrix

- Large file transfers.
- Many small files.
- Large directory listings.
- Multiple concurrent transfers.
- Long-running engine sessions.
- Memory/CPU usage.
- Database growth.
- Reconnect behaviour.

### Platform test matrix

Test supported versions of Ubuntu/Linux, Windows, macOS, Android and iOS/iPadOS browsers. Record browser version, device/OS, tested features, limitations and test outcome.

**Release gate:** No unresolved critical security defects, no known data-corruption defects, all core workflows pass, and limitations are documented.

## Phase 13 — Deployment and version 1.0

### Local deployment tasks

- Prepare installation and service configuration.
- Configure startup and restart.
- Configure local secure communication.
- Configure storage and secret-store integration.
- Configure database backup and restore.
- Test clean installation and upgrade.

### Remote deployment tasks

- Prepare deployment package/container if selected.
- Configure HTTPS and reverse proxy.
- Configure authentication and firewall.
- Configure persistent storage and backups.
- Configure service monitoring and restart.
- Test remote access from multiple devices.

### PWA release tasks

- Configure production build.
- Verify manifest and icons.
- Verify service worker update lifecycle.
- Verify installability.
- Verify offline shell and reconnect.
- Verify version reporting.

### Documentation and release tasks

- Installation and first-run instructions.
- Engine setup and pairing guide.
- Site Manager guide.
- Transfer and recovery guide.
- Security and troubleshooting guide.
- Release notes and known limitations.
- Version 1.0 acceptance review.

**Deliverable:** Stable, documented TransferIQ 1.0.

---

# 8. Security requirements

Security is a release requirement, not a later enhancement.

- Never store passwords or private keys as plaintext database values.
- Keep secrets out of frontend code, API responses, logs and error messages.
- Verify SSH host keys; do not silently trust unknown keys.
- Validate TLS certificates.
- Authenticate and authorise every sensitive API operation.
- Protect WebSocket subscriptions by user/session and job ownership.
- Restrict engine filesystem access to explicitly authorised roots and operations.
- Restrict outbound server destinations to mitigate SSRF and abuse.
- Validate paths after canonicalisation; do not rely on string-prefix checks alone.
- Apply request limits, rate limits and safe timeouts.
- Use secure session handling and revocation.
- Back up databases and secrets safely; document restore procedures.
- Treat remote filenames, listings and server responses as untrusted input.

A threat model and security test results must be reviewed before release.

---

# 9. Proposed data model

The initial SQLite model is subject to Phase 1/2 validation.

| Entity | Purpose |
|---|---|
| users / owner | Engine access identity |
| connections | Server connection metadata |
| credential references | Pointer to protected secret storage |
| transfer jobs | Durable current and pending job state |
| transfer history | Completed/failed/cancelled records |
| connection history | Connection events |
| settings | Application preferences |
| engine configuration | Deployment and operational configuration |

Database migrations are required from the beginning. Store only the metadata needed for operation and diagnostics. Define deletion and retention rules before implementation.

---

# 10. Proposed repository structure

Final structure follows the approved architecture, but should preserve clear separation:

```text
Transfer-IQ/
├── frontend/
│   ├── index.html
│   ├── manifest.json
│   ├── service-worker.js
│   ├── assets/
│   ├── css/
│   ├── js/
│   └── components/
├── backend/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   ├── authentication/
│   ├── connections/
│   ├── protocols/
│   │   ├── ftp/
│   │   ├── ftps/
│   │   └── sftp/
│   ├── transfers/
│   ├── workers/
│   ├── files/
│   ├── security/
│   ├── database/
│   └── diagnostics/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── end_to_end/
│   └── security/
├── deployment/
│   ├── local/
│   ├── remote/
│   └── docker/
└── README.md
```

---

# 11. Progress tracking

## Phase tracker

| Phase | Name | Status |
|---|---|---|
| 0 | Product research and requirements | NOT STARTED |
| 1 | Technical research and feasibility | RESEARCHING |
| 2 | System architecture and API contracts | NOT STARTED |
| 3 | UX and visual design | NOT STARTED |
| 4 | Repository and development foundation | NOT STARTED |
| 5 | Backend engine foundation | NOT STARTED |
| 6 | PWA foundation | NOT STARTED |
| 7 | Authentication and secure communication | NOT STARTED |
| 8 | Connection manager and protocols | NOT STARTED |
| 9 | Local and remote file management | NOT STARTED |
| 10 | Transfer engine | NOT STARTED |
| 11 | Diagnostics and advanced functionality | NOT STARTED |
| 12 | QA and security validation | NOT STARTED |
| 13 | Deployment and release | NOT STARTED |

## Current task status — Phase 1

| Task | Work | Status | Evidence / next action |
|---|---|---|---|
| P1.7 | Secure-context requirements for localhost | RESEARCHING | Documentation reviewed; validate in browser PoC |
| P1.8 | Origin controls, CORS and Local Network Access | RESEARCHING | Chrome/Edge and Firefox permission changes identified; validate browser versions |
| P1.9 | Local HTTPS and certificate approaches | RESEARCHING | Same-origin loopback delivery is leading candidate; compare HTTPS only if required |
| P1.10 | Engine discovery and first-time pairing | NOT STARTED | Design and test pairing after transport PoC |
| P1.11 | Token/session and WebSocket protection | RESEARCHING | Security requirements drafted; implement in PoC |
| P1.12 | Minimal browser proof of concept | NOT STARTED | Build same-origin HTTP/WebSocket test and cross-origin comparison |

## Research decision register

| Decision | Current position | Status |
|---|---|---|
| Cross-platform PWA | Approved | CONFIRMED |
| Separate persistent engine | Approved | CONFIRMED |
| Local and remote deployment | Required | CONFIRMED |
| GaugeIQ-inspired interface | Approved | CONFIRMED |
| FTP / FTPS / SFTP | Required | CONFIRMED |
| Python | Candidate | TO VALIDATE |
| FastAPI | Candidate | TO VALIDATE |
| Paramiko | Candidate | TO VALIDATE |
| SQLite | Candidate | TO VALIDATE |
| Local-engine communication | Same-origin local delivery is leading candidate; PoC pending | RESEARCHING |
| Local filesystem strategy | Research required | OPEN |
| Credential storage per platform | Research required | OPEN |
| Transfer recovery semantics | Research required | OPEN |
| Final browser support matrix | Research required | OPEN |

## Task-level progress record

For every task, maintain its ID and update its status here or in the task's phase table when work starts and finishes. Record implementation reference/commit, test evidence, date and outstanding issues.

Allowed statuses:

- NOT STARTED
- RESEARCHING
- IN PROGRESS
- TESTING
- BLOCKED
- COMPLETE

A task is COMPLETE only after its acceptance criteria and tests pass. A phase is COMPLETE only when all mandatory tasks and its exit criteria pass.

## Risks to monitor

| Risk | Mitigation |
|---|---|
| Browser blocks local-engine requests | Prove local communication in Phase 1 |
| PWA cannot access arbitrary local files | Design explicit platform-specific access |
| Browser closes or suspends | Engine-owned persistent workers |
| FTP/FTPS server differences | Test multiple server implementations |
| Resume differs by protocol/server | Capability-aware recovery, never assume |
| Credentials exposed | Protected secret store and log redaction |
| Engine abused to access internal services | Destination controls and SSRF mitigation |
| Engine filesystem abused | Explicit filesystem boundaries and authorisation |
| Platform feature gaps | Maintain a tested capability matrix |

---

# 12. Working method and change control

For each work package:

1. **Plan:** Confirm scope, dependencies and acceptance criteria.
2. **Research:** Verify unfamiliar technology and compare options.
3. **Decide:** Record the decision and rationale in this README.
4. **Build:** Implement only the agreed scope in manageable changes.
5. **Test:** Run relevant unit, integration, security or end-to-end tests.
6. **Review:** Check regressions, security and incomplete requirements.
7. **Record:** Update task status, evidence and commit reference.
8. **Proceed:** Start dependent work only after the required gate passes.

### Git rules

- Keep the default branch stable.
- Use focused commits with meaningful messages.
- Avoid mixing unrelated changes.
- Review changed files before committing.
- Run relevant tests before merging.
- Never claim a change is merged without confirming the resulting commit.
- Update this README whenever a project decision, phase status or acceptance result changes.

### Change requests

For every new feature or change, assess scope, architecture impact, security impact, dependencies, tests and release impact before adding it to the plan. Protect working functionality and avoid unrelated refactoring.

---

# 13. Definition of success

TransferIQ 1.0 is ready when:

1. The PWA installs and runs on its documented supported platforms.
2. Local and remote engine modes work securely.
3. FTP, FTPS and SFTP connections are verified.
4. Local and remote file browsing works within platform constraints.
5. Uploads and downloads are reliable.
6. Transfer state persists independently of the browser.
7. Supported interrupted transfers recover safely.
8. Credentials and server trust are handled securely.
9. Diagnostics and history are useful and accurate.
10. Core workflows pass the cross-platform test matrix.
11. Installation, backup, restore and troubleshooting are documented.

---

# 14. Immediate starting work

**The project starts with Phase 0, followed by the Phase 1 feasibility work packages. Do not start the full application build yet.**

Priority order:

1. **TQ-001 / P1.1–P1.6:** Browser and PWA capability matrix.
2. **TQ-002 / P1.7–P1.12:** Local PWA-to-engine communication proof of concept.
3. **TQ-003:** Local filesystem access strategy.
4. **TQ-004:** Remote engine deployment research.
5. **TQ-005:** FTP, FTPS and SFTP library evaluation.
6. **TQ-006:** Transfer persistence and recovery design.
7. **TQ-007:** Security and credential storage design.

The first critical milestone is a working, authenticated PWA-to-local-engine proof of concept, alongside the research decision record. This is the most consequential early architectural risk.

---

## Project commitment

TransferIQ will be built methodically, with research before high-impact decisions, explicit build steps, testable acceptance criteria and visible progress tracking.

This README is the one master project document. Keep it current throughout the project so that the project can be resumed at any time without losing decisions, context or the next action.
