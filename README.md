# TransferIQ
## Master Project Plan, Research Programme & Development Roadmap

**Version:** 3.0  
**Status:** MVP implementation in progress — first PWA and local engine application slice committed  
**Product:** Cross-platform Progressive Web Application (PWA) with a separate transfer engine  
**Design direction:** GaugeIQ-inspired  
**Repository:** https://github.com/Double-IQ/Transfer-IQ

> **This is the single source of truth for TransferIQ.** Project scope, research findings, architecture decisions, build tasks, test results, progress and release planning are maintained in this document. Do not create separate roadmap or planning documents.

---


## Linux automatic-update work — 2026-12-07

The Linux package currently installs a bundled engine and bundled PWA assets. A normal source change therefore cannot update an already-installed frozen engine by itself. The release pipeline is being extended to publish immutable, versioned Linux release assets with SHA-256 checksums. The next dependent work is the authenticated in-app release checker and a separate, rollback-capable per-user updater that verifies release metadata and checksums before replacing application binaries. User data under `~/.local/share/transferiq` must remain outside the application install directory and untouched by upgrades. Until the updater is complete, existing installations still require a package replacement for engine or bundled-asset changes.

## Immediate MVP implementation status — 2026-12-05

The responsive PWA and FastAPI engine now have authenticated connection-profile workflows, secure remote browsing, durable transfer jobs, a standalone queue-worker loop, and first-pass staged upload/download execution. SQLite uses restrictive local permissions, WAL mode, foreign-key enforcement and checksum-verified migrations.

Implemented and tested:
- Owner authentication, HTTPS for remote protected sessions, tightly scoped same-origin localhost access for local mode, CSRF checks, persistent per-peer login throttling and owner-scoped connection profile APIs.
- FTP, explicit FTPS and SFTP directory browsing with outbound destination screening, address pinning, system TLS trust and strict SSH known-hosts validation.
- OS credential-vault storage; credentials are not returned by profile APIs or stored in ordinary SQLite fields.
- Durable transfer queue creation, listing and retrieval, with owner-scoped endpoints and validated local/remote endpoints.
- Atomic worker job claims, hashed one-time lease tokens, heartbeat fencing and conservative expiry handling. Expired workers are revoked and jobs require reconciliation rather than being blindly replayed.
- Engine-owned local root bindings. Public APIs expose opaque root IDs and safe metadata only; absolute paths remain in the private engine database. The localhost PWA can now open a native OS folder picker, receive a five-minute owner-bound single-use selection handle, and exchange it for a revocable list/read/create/rename grant (no delete). The engine never accepts browser-supplied paths; remote callers are rejected.
- POSIX local filesystem browsing and file opening through directory descriptors with no-follow traversal, root inode checks, owner/permission checks and revocable grants.
- Same-directory private local staging files, fsync and atomic local finalisation with ask, skip, overwrite and rename conflict policies.
- A remote-to-local download executor with staged writes, byte progress, size verification and safe local finalisation.
- A local-to-remote upload executor with source-file stability checks, staged remote writes, progress and persisted remote staging/finalisation metadata.
- SFTP upload promotion: ordinary rename for an absent destination, explicit conflict handling, and atomic POSIX rename for overwrite only when the server advertises support.
- The API starts and supervises an embedded queue worker by default, stops it during graceful application shutdown, and reports liveness/heartbeat through `/api/health`. A renewable singleton database lease prevents duplicate workers from competing for the same data directory. The standalone worker service remains available; set `TRANSFERIQ_WORKER_ENABLED=0` when deliberately running it separately. Host service installation, startup-on-boot, crash/restart supervision and graceful deployment upgrades remain outstanding.
- Transfer queue read models expose attempt number, state, byte progress, completion and safe error/conflict details.
- The PWA now lets the owner select a local file and a remote file in the two panes, then queue an upload or download directly. It uses the durable worker queue, ask-on-conflict and size verification; transfer execution still respects protocol-specific fail-closed promotion rules.
- Unresolved transfers expose a validated, owner-scoped staging-file locator in the API; the queue UI labels it for inspection. No automatic stage promotion or deletion is performed.
- Worker shutdown responds to SIGINT/SIGTERM and stops polling cleanly between jobs; a currently executing transfer remains lease-fenced and is reconciled conservatively if interrupted.

The latest full engine regression run, including localhost setup, `__Host-` session cookies, persistent per-peer login throttling, native folder selection handles and revocable local root grants, completed successfully: **94 tests passed**, with one non-blocking dependency deprecation warning. Dedicated engine tests, PWA shell checks and OpenAPI/security-contract validation run through GitHub Actions.

A first **Linux x86_64 desktop package** is now available as the GitHub Actions artifact `TransferIQ-Linux-x86_64` (run 47493777130). The standalone engine and native picker are bundled together; CI smoke-tested the frozen app, static PWA assets, all five SQLite migrations and the first-run localhost setup endpoint. The artifact is temporary (30-day retention). Actual picker behaviour still needs a real Ubuntu desktop test; Windows and macOS packages are not built yet.

**Important implementation boundaries — not yet a finished transfer product:**
- FTP/FTPS uploads are now streamed to unique hidden remote staging files, but promotion is deliberately blocked. Standard FTP RNFR/RNTO does not guarantee safe no-replace semantics across servers; the engine retains the staging file and marks the job for attention rather than risking replacement of an existing destination. A verified server-specific promotion adapter is still required.
- The API now supervises an embedded queue worker by default, with a renewable singleton lease, health reporting and graceful shutdown between jobs. A standalone worker remains supported. Host service installation, startup-on-boot, restart supervision and graceful deployment upgrades remain outstanding.
- Checksum verification, robust pause/resume/cancel/retry, complete restart reconciliation and safe, user-directed staging cleanup are not yet implemented. Staging locators are currently read-only inspection metadata.
- Local first-owner account setup now has a same-origin localhost bootstrap. The localhost PWA can invoke a native OS folder picker on supported POSIX desktop sessions; selected paths stay inside the engine and only a short-lived opaque selection handle and then an opaque root ID are returned. The initial grant is list/read/create/rename, without delete. Engine discovery/pairing polish and real-device picker validation remain outstanding.
- The secure local filesystem adapter uses POSIX directory-descriptor semantics. Windows still needs a dedicated secure adapter; macOS needs real-device validation, including any distribution-specific privacy/sandbox behaviour.
- Remote protected APIs require HTTPS. Local mode accepts only the browser-trustworthy `http://localhost` origin from loopback peers; arbitrary HTTP hosts and LAN clients remain blocked. A same-origin local first-run proof bootstrap is implemented. Remote first-owner setup proof delivery and the polished installation/pairing flow remain outstanding, so the app is not yet ready for normal end-user operation.
- Automated tests use controlled/fake protocol peers. Real FTP, FTPS and SFTP server interoperability, cross-platform end-to-end validation and release packaging remain outstanding.

Next implementation priorities are FTP/FTPS server-specific safe promotion, user-directed staging inspection/cleanup, host-level worker installation/startup, cross-platform filesystem adapters (especially Windows), native pairing polish, remote HTTPS/reverse-proxy deployment validation, and real-server end-to-end validation. Keep transfer capability reporting disabled until those paths are genuinely operational.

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

**Research status:** P1.7–P1.11 researched at documentation level. The same-origin localhost transport and local first-owner bootstrap are now implemented in the application and covered by automated request-boundary tests. P1.12 is partially implemented; real browser/device validation, cookie persistence and WebSocket tests remain outstanding.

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

**Current implementation:** Local mode serves the PWA and API from one origin and accepts `http://localhost` only when the TCP peer is loopback. Session cookies retain the Secure attribute, and first-owner proof is delivered only to a same-origin localhost POST. Remote mode remains HTTPS-only. Keep public-PWA-to-localhost as a compatibility experiment, not an architectural dependency. Real browser validation must confirm Secure-cookie handling and same-origin behaviour before release.

**Security warning:** A loopback listener is reachable by other local processes and may be targeted by hostile websites. Require a one-time pairing secret or equivalent strong bootstrap, short-lived sessions, strict Origin/Host validation, CSRF protection for state-changing HTTP requests, rate limits, and no unauthenticated file/transfer operations. Bind to loopback only unless a separate, explicitly secured LAN-access feature is approved.

**Sources:**
- MDN, Secure contexts: https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts
- Chrome for Developers, Local Network Access: https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access
- Chrome for Developers, Local Network Access rollout: https://developer.chrome.com/blog/local-network-access
- Mozilla Support, local network/device permissions: https://support.mozilla.org/en-US/kb/control-personal-device-local-network-permissions-firefox
- Apple Developer, Understanding local network privacy: https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy

#### Local communication PoC implementation record

- **Source added:** `research/local-engine-poc/app.py`, `index.html`, `requirements.txt`, and `README.md`.
- **Scope:** loopback-only FastAPI service; same-origin page/API/WebSocket; one-time terminal pairing code; short-lived in-memory bearer session; authenticated HTTP status and WebSocket ping/pong.
- **Explicit exclusions:** no filesystem access, remote server connections, transfer operations, persistent credentials or production deployment.
- **Current result:** source committed; execution and browser results are NOT YET VERIFIED.
- **Next test:** run on a desktop machine with Python 3.10+, then record exact OS/browser versions and HTTP/WebSocket outcomes. Do not progress to filesystem or transfer functionality until this transport test is understood.

### Remote-engine deployment research — 2026-12-01

**Scope:** P1.13–P1.17. Documentation research only; no VPS, home-server or Docker deployment has been provisioned or tested.

#### Deployment options

| Option | Advantages | Costs / risks | Current assessment |
|---|---|---|---|
| Linux host + systemd service | Native process supervision, startup on boot, restart policy, logs through journal, direct access to host storage and networking | Linux-specific service packaging; host configuration and upgrades must be managed | **Preferred first remote deployment target** |
| Docker / Compose | Reproducible runtime, explicit volumes and port mappings, easier dependency isolation and migration | Volume ownership, backup, networking, container update and persistent-state management add complexity | Supported deployment option, not a prerequisite |
| Home server | User-controlled storage and network; can run the same Linux service profile | Availability depends on power, ISP, router/NAT, dynamic DNS and local network security | Supported after VPS smoke test |
| VPS | Predictable public reachability and always-on operation | Recurring cost, public attack surface, provider firewall and backup configuration | Best first remote-mode validation environment |

#### Provisional reference deployment

1. A supported Linux LTS host runs the TransferIQ engine as a dedicated, unprivileged service account.
2. The engine listens only on a private loopback interface and a high, explicitly configured port; it is not directly exposed to the public internet.
3. Caddy is the public HTTPS entry point and reverse-proxies API and WebSocket traffic to the engine. Caddy's documented reverse proxy supports WebSocket upgrades, and automatic HTTPS provisions and renews public certificates when DNS and reachability requirements are met.
4. The host firewall exposes only the required public web ports. SSH administration is separately restricted. FTP/SFTP destination connections are outbound from the engine.
5. Persistent application state, SQLite database, transfer staging area, logs and backups use explicitly defined directories with least-privilege ownership. These paths must be outside the disposable application release directory.
6. Secrets are injected through a protected deployment mechanism or secret file with restrictive permissions; they are not baked into an image, committed to Git, or stored as plaintext in SQLite.
7. A deployment health endpoint reports engine readiness, database access, queue-worker status and storage availability without exposing credentials, filesystem paths or server connection details.

#### Service supervision and host hardening

For the native Linux profile, use a systemd system service with:
- a dedicated `User=` and `Group=`, no root execution;
- `Restart=on-failure` with bounded restart-rate behaviour;
- explicit working directory, environment/configuration file and writable state directories;
- `NoNewPrivileges=yes`, and suitable filesystem/kernel sandboxing such as `ProtectSystem=`, `ProtectHome=`, `PrivateTmp=` and capability restrictions where compatible with the selected storage layout;
- journald logging with secret redaction in the application itself;
- graceful SIGTERM handling so active jobs are checkpointed before shutdown.

Do not copy a generic hardened unit file blindly: TransferIQ needs access to configured local transfer roots and persistent state. The final unit must grant write access only to those approved paths and be tested against the actual filesystem layout. systemd documents both the recommended `Restart=on-failure` behaviour for long-running services and sandbox controls such as `ProtectSystem=` and `ProtectHome=`.

#### Reverse proxy and network requirements

- Caddy is the leading low-maintenance proxy candidate for the first deployment because it automates public certificate issuance/renewal and supports WebSocket proxying.
- DNS must point to the host; public certificate issuance requires the relevant domain and network reachability. If ports 80/443 cannot be exposed, an alternate ACME challenge or managed TLS termination must be evaluated rather than assuming automatic issuance will work.
- The proxy must preserve WebSocket upgrade behaviour and use deliberate read/write/stream timeouts suitable for long-lived sessions.
- The backend must trust forwarded headers only from the local proxy and must not accept client-supplied forwarded identity or IP headers as authoritative.
- The backend port must not be reachable externally. Verify this from outside the host.
- Apply request body limits and rate limits at the proxy and application layers; large file transfer bodies need explicit, tested limits rather than arbitrary small defaults.
- Restrict outbound engine connections to the intended transfer protocols and apply the SSRF/DNS-rebinding protections already identified in the security work package.

#### Docker position

Docker remains optional. If selected, prefer rootless operation where supported, run the application as a non-root UID, publish only the reverse proxy, keep the engine on an internal container network, and mount persistent state explicitly. Rootless Docker runs both daemon and containers without root privileges, reducing the impact of daemon/runtime compromise; it does not replace application-level authorisation, filesystem boundaries, outbound network controls or secure secret handling. Test UID/GID ownership and backup/restore of mounted volumes before recommending Docker as the default.

#### Deployment acceptance tests still required

| Test ID | Test | Pass condition |
|---|---|---|
| DEP-01 | Clean install on supported Linux LTS | Reproducible documented install with no manual source edits |
| DEP-02 | Boot and crash recovery | Service starts on boot and restarts after an unexpected process failure |
| DEP-03 | Graceful restart | Engine checkpoints jobs and reports recoverable state after restart |
| DEP-04 | Public exposure | Only intended proxy ports are externally reachable; engine port is private |
| DEP-05 | HTTPS renewal | Valid certificate is issued and renewal is demonstrated |
| DEP-06 | API and WebSocket proxy | Authenticated API and sustained WebSocket session work through HTTPS |
| DEP-07 | Persistent storage | Jobs and history survive service/container restart |
| DEP-08 | Backup and restore | Database and required state restore to a clean test host with integrity verified |
| DEP-09 | Permissions | Engine cannot write outside configured state and approved transfer roots |
| DEP-10 | Logs and diagnostics | Useful failure details are retained without secrets or sensitive payloads |
| DEP-11 | Resource limits | Large transfer and multiple sessions do not exhaust memory, disk or file descriptors |
| DEP-12 | Home-server variant | NAT/DNS/firewall setup is documented and externally validated |

**Provisional decision:** Native Linux + systemd + Caddy is the first remote deployment profile to validate. Docker is a secondary supported packaging route, not a requirement. This is a research recommendation only; P1.13–P1.17 remain open until the deployment tests pass.

**Sources:**
- systemd service restart behaviour: https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html
- systemd execution sandboxing and state directories: https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html
- Caddy automatic HTTPS: https://caddyserver.com/docs/automatic-https
- Caddy reverse proxy and WebSocket support: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
- Docker rootless mode: https://docs.docker.com/engine/security/rootless/

### Phase 1 consolidated research findings — 2026-12-01

**Overall status: RESEARCHING.** Documentation research has advanced across all six work packages. No browser proof of concept, live protocol interoperability tests, deployment test or security test has yet been run. Findings below are provisional design recommendations, not proof of implementation.

#### A. Browser and PWA capability findings (P1.1–P1.6)

1. **PWA installation is not equivalent to native filesystem or background-service access.** Installability, file pickers, persistent storage and background execution are separate capabilities. The product must feature-detect capabilities at runtime and present a clear supported/limited mode rather than assuming all installed PWAs behave alike.
2. **Service workers are event-driven and browser-controlled.** They can be stopped and restarted; long-running work is not guaranteed to remain alive. Background Sync is not a general-purpose large-transfer worker, and Background Fetch has limited browser availability. Therefore, transfer execution must remain in the separate engine, not in a page, service worker or browser download task.
3. **File System Access API is not a cross-browser baseline.** The modern `showOpenFilePicker()`, `showSaveFilePicker()` and directory picker APIs are useful progressive enhancements on Chromium desktop, but they are not supported consistently across Firefox and Safari. Permission may also need to be requested again after it is no longer granted.
4. **Baseline fallback:** use standard HTML file input and browser download/save behaviour for broad compatibility. These provide user-mediated access, not arbitrary filesystem browsing. For full desktop local filesystem browsing, the local engine should perform filesystem operations. For remote-engine mode, the remote engine can only browse files available to that remote host; it cannot automatically browse the phone/laptop filesystem.
5. **Mobile reality:** treat iOS/iPadOS and Android as remote-engine-first clients for the initial architecture. Support user-selected upload files and browser-managed downloads, but do not promise a desktop-style local filesystem pane or a persistent local engine on mobile.
6. **Offline shell:** cache only application assets and non-sensitive static resources. Do not cache credentials, directory listings or transfer payloads by default. Reconnection must restore authoritative state from the engine.

##### Preliminary platform capability matrix

| Platform/browser family | PWA install / shell | User-selected files | Rich directory / save handles | Long-running transfers after browser closes |
|---|---|---|---|---|
| Chrome desktop (Windows/Linux/macOS) | Supported; verify install flow per OS | Standard picker and File System Access APIs | Strongest current support; permission and persistence must be tested | Not guaranteed by PWA; engine required |
| Edge desktop (Windows/Linux/macOS) | Supported; verify install flow per OS | Standard picker and File System Access APIs | Strong Chromium support; test enterprise policies | Not guaranteed by PWA; engine required |
| Firefox desktop | PWA-like install experience varies by OS/version | Standard file input/download fallback | Do not depend on showOpenFilePicker/showSaveFilePicker | Not guaranteed; engine required |
| Safari macOS | Add-to-Dock/web-app behaviour is OS-version dependent | Standard file input/download fallback | Do not depend on Chromium File System Access APIs | Not guaranteed; engine required |
| Chrome Android | Installable PWA | Browser/OS-mediated file selection | Feature availability differs from desktop; test actual device | Not guaranteed; remote engine recommended |
| Safari iOS/iPadOS | Add to Home Screen | Files app/browser-mediated selection | No desktop-style general filesystem access | Not guaranteed; remote engine recommended |
| Other mobile browsers | Varies | Standard picker fallback where available | Feature-detect only | Not guaranteed; remote engine recommended |

**Architecture recommendation A:** The engine is the authoritative file-access and transfer layer for desktop local mode and remote mode. The PWA uses user-mediated file picker APIs only as an optional capability for direct browser uploads/downloads or mobile workflows. Do not make rich File System Access API support a release prerequisite.

#### B. Local PWA-to-engine communication (P1.7–P1.12)

See the preliminary findings and proof-of-concept design recorded earlier in this README. Current recommendation remains:
- Desktop local mode: engine serves the PWA shell, API and WebSocket from one loopback origin.
- Remote mode: PWA communicates with the remote engine over HTTPS/WSS.
- Public PWA → localhost companion mode: optional experiment, not the default architecture.
- Localhost is not an authentication boundary; require pairing, short-lived sessions, strict origin/host checks, CSRF protection and loopback-only binding.

**Outstanding:** P1.12 must be implemented and tested on Chrome, Edge, Firefox and Safari desktop, with mobile remote-mode checks. Do not mark this package complete from documentation alone.

#### C. Remote engine deployment findings (P1.13–P1.17)

**Candidate deployment model:** a persistent Python service on Linux, managed by systemd for a straightforward host installation. Docker may be offered as an optional deployment package, not a mandatory dependency.

- Put a reverse proxy (for example, Caddy or Nginx) in front of the remote engine for public HTTPS/WSS, certificate renewal, request-size limits and connection handling.
- Keep the application server bound to a private interface or loopback behind the proxy. Do not expose its raw development server directly to the internet.
- Configure trusted forwarded headers only from the known proxy; never trust arbitrary client-supplied forwarding headers.
- Run the service as a dedicated unprivileged OS account with a restricted data directory and explicit filesystem roots.
- Persist the SQLite database, transfer staging files, logs and configuration on durable storage. Keep secrets in a protected secret store or encrypted deployment secret mechanism, not in the container image or source repository.
- Configure service restart, graceful shutdown, health checks, disk-space monitoring, backup and restore. A restart must reconcile interrupted jobs rather than silently marking them complete.
- Restrict inbound firewall access to HTTPS (and SSH administration as separately configured). Restrict outbound destinations and ports to mitigate SSRF and abuse.
- For Docker, use a non-root user, read-only image filesystem where practical, explicit volumes, dropped capabilities, resource limits and a documented upgrade/backup process.

**Provisional recommendation C:** support a native Linux service installation as the primary remote deployment path; provide Docker as an optional convenience after the service lifecycle and storage design are proven. Keep the engine portable enough for local Windows/macOS packaging research, but do not let that complicate the first Linux proof.

#### D. FTP / FTPS / SFTP library evaluation (P1.18–P1.22)

**Research conclusion:** The current Python candidates are suitable for focused prototypes, but documentation review is not interoperability evidence. The implementation must hide library-specific details behind protocol adapters and expose server capabilities to the transfer manager.

##### Candidate comparison

| Candidate | What it covers well | Integration considerations | Current position |
|---|---|---|---|
| Python standard-library `ftplib.FTP` | Plain FTP control/data connections, passive and active modes, common commands, MLSD where supported | Synchronous; blocking sockets must not run on the async API event loop; listings vary by server; configure finite timeouts and explicit encoding | Baseline FTP prototype |
| Python standard-library `ftplib.FTP_TLS` | Explicit FTPS using AUTH TLS; TLS context can enforce certificate-chain and hostname validation; inherits FTP operations | Must call `prot_p()` after login to encrypt the data channel; use a secure default SSL context; test passive data-channel TLS and certificate failures; does not by itself establish support for implicit FTPS | Baseline explicit-FTPS prototype |
| Paramiko | SSH client and SFTP subsystem; password and key authentication; file operations and transfer callbacks; known-host stores | Synchronous/blocking; run in bounded worker threads or a dedicated worker process, never block the async event loop; use a reject-by-default host-key policy and a deliberate first-use fingerprint confirmation flow | Baseline SFTP prototype |
| AsyncSSH | Async SSH/SFTP APIs; asyncio integration; known-host validation; useful when many concurrent connections are required | Adds an async dependency and different API model; validate key formats, server compatibility, cancellation and performance before preferring it | Alternative SFTP prototype; compare if Paramiko worker integration is limiting |

##### Protocol-specific requirements

**FTP**
- Support passive mode as the normal default because clients commonly operate behind NAT/firewalls; retain active mode only if the test matrix justifies it.
- Prefer MLSD/MLST structured listings where supported. Provide a tested fallback for LIST output, and clearly mark metadata which could not be parsed rather than fabricating values.
- Treat FTP as unencrypted and display a clear security warning before saving or using credentials over plain FTP.
- Apply finite connect, control-channel and data-channel timeouts. Handle control/data channel failures independently and close both reliably.
- Do not assume that rename, chmod, timestamps, UTF-8 filenames, symlinks or resume behave identically across servers.

**Explicit FTPS**
- The initial scope is **explicit FTPS** (FTP upgraded using AUTH TLS), not implicit FTPS. Implicit FTPS on port 990 is a separate mode and must not be silently inferred from a port number.
- Construct the TLS context with certificate verification and hostname checking enabled; never use an unverified context as a normal fallback.
- After login, call `prot_p()` so the data connection is protected as well as the control connection. Test this directly, including passive data connections.
- Test valid, expired, self-signed, hostname-mismatched and untrusted certificates. A user-approved private CA/custom trust option may be considered, but must not disable verification globally.
- Test servers which require or reject TLS session reuse on data connections; document compatibility behaviour without weakening TLS by default.

**SFTP**
- SFTP is the SSH File Transfer Protocol subsystem, not FTP over TLS.
- Verify server host keys before sending credentials. Unknown keys require an explicit trust-confirmation flow showing a fingerprint; changed keys must stop the connection and trigger a warning. Do not use automatic trust-on-first-use without a user-visible confirmation, and never silently accept changed keys.
- Test password and public-key authentication, encrypted/private-key formats, key passphrases, permissions, timestamps, symlinks, directory listing and large-file streaming.
- Treat server-side rename/posix-rename, fsync, chmod and resume as optional capabilities, not universal guarantees.

##### Interoperability test server set

Use independent server implementations so the tests do not merely prove compatibility with one vendor's interpretation.

| Protocol | First implementation | Independent implementation | Coverage purpose |
|---|---|---|---|
| FTP | vsftpd on Linux | FileZilla Server or ProFTPD | Passive mode, MLSD/LIST, UTF-8 names, permissions and REST behaviour |
| Explicit FTPS | vsftpd with explicit TLS | FileZilla Server or ProFTPD with explicit TLS | AUTH TLS, certificate validation, PBSZ/PROT P, encrypted data channel, passive transfers and TLS session behaviour |
| SFTP | OpenSSH `sshd` | Bitvise SSH Server on Windows, or another independently implemented SFTP server | Host-key trust/change, password/key auth, metadata, rename, resume and Windows interoperability |

The server list is a proposed test fixture, not a claim that these tests have already been run. Record exact server product/version, OS, TLS/SSH configuration and enabled extensions with every result. If a second server implementation cannot be provisioned, record the limitation and keep the task open.

##### Required protocol test matrix

| Test ID | Test | Pass condition |
|---|---|---|
| PROTO-01 | Connect, authenticate and disconnect | Correct success/failure classification; no leaked session or worker |
| PROTO-02 | Wrong password / denied account | Clear authentication error; no retry loop |
| PROTO-03 | DNS failure, refused port and timeout | Bounded failure time and useful diagnostic |
| PROTO-04 | Passive FTP data connection | Listing and binary transfer work behind a typical NAT/firewall setup |
| PROTO-05 | Active FTP mode | Works when explicitly selected, or limitation is documented |
| PROTO-06 | MLSD and LIST fallback | Accurate listing or explicit unsupported/unknown metadata |
| PROTO-07 | Unicode, spaces and unusual filenames | Names round-trip without corruption or path confusion |
| PROTO-08 | Binary and zero-byte upload/download | Byte-for-byte integrity verified |
| PROTO-09 | Explicit FTPS certificate validation | Trusted matching certificate succeeds; invalid/untrusted/mismatched certificate fails closed |
| PROTO-10 | FTPS protected data channel | Control and data channels both encrypted; server logs/config confirm protection |
| PROTO-11 | SFTP unknown host key | Connection pauses for explicit fingerprint confirmation; no credentials sent before trust |
| PROTO-12 | SFTP changed host key | Connection rejected with actionable security warning |
| PROTO-13 | SFTP password and key authentication | Supported methods work; invalid credentials fail safely |
| PROTO-14 | Metadata and filesystem operations | Supported attributes/operations accurate; unsupported operations reported honestly |
| PROTO-15 | Large-file streaming | Bounded memory use; no whole-file buffering |
| PROTO-16 | Network interruption | Worker stops/reports accurately and leaves recoverable state; no false completion |
| PROTO-17 | Resume and restart | Resume only when capability and remote/source identity checks pass |
| PROTO-18 | Concurrent sessions and transfers | No event-loop blocking, cross-session state leakage or unbounded resource growth |

For each test, capture expected and actual result, logs with secrets redacted, server version/configuration, library version, OS, file size/checksum and whether the result is repeatable. Do not mark a test passed from a successful directory listing alone.

##### Resume and feature capability rules

- FTP REST is defined by RFC 959 as a restart marker followed by the relevant transfer command; actual server support and direction must still be tested. Test download (RETR) and upload (STOR) resume independently.
- SFTP offset-based reads/writes do not prove the remote file is unchanged. Before resuming, compare available stable identity information (size, modification time and preferably checksum); otherwise restart or ask the user.
- Maintain a per-connection capability record (for example: MLSD, UTF-8, REST download, REST upload, atomic rename, POSIX rename, chmod, symlink metadata and timestamp precision). Unknown means unsupported until proven, not assumed supported.
- The UI and transfer engine must explain when resume is unavailable and offer a safe restart rather than silently appending.

##### Provisional library decision

1. Prototype FTP and explicit FTPS with Python `ftplib` / `FTP_TLS`, using verified TLS contexts and mandatory `prot_p()` for protected FTPS transfers.
2. Prototype SFTP with Paramiko, using strict host-key verification and bounded worker execution.
3. Run the same SFTP test cases against AsyncSSH if Paramiko's blocking model materially complicates concurrency or cancellation.
4. Keep adapter interfaces independent of the chosen library so a later replacement does not require rewriting the PWA or transfer queue.
5. Do not make a final library selection or claim broad server compatibility until PROTO-01–PROTO-18 have evidence across the independent server fixtures.

**Current status:** Documentation comparison complete at a preliminary level; no interoperability tests have been executed. P1.18–P1.20 remain RESEARCHING, P1.21 is NOT STARTED, and P1.22 is NOT STARTED.

**Sources:**
- Python `ftplib` / `FTP_TLS` documentation (including explicit TLS and the requirement to call `prot_p()`): https://docs.python.org/3/library/ftplib.html
- Python SSL security guidance: https://docs.python.org/3/library/ssl.html#security-considerations
- Paramiko SSH client and host-key policies: https://docs.paramiko.org/en/stable/api/client.html
- Paramiko SFTP API: https://docs.paramiko.org/en/stable/api/sftp.html
- AsyncSSH documentation and client examples: https://asyncssh.readthedocs.io/en/latest/
- RFC 959, FTP RESTART (REST): https://datatracker.ietf.org/doc/html/rfc959

##### Protocol test harness source record

- **Source added:** `research/protocol-poc/protocol_test.py`, `requirements.txt`, and `README.md`.
- **Default behaviour:** read-only connection/authentication and directory-listing smoke test.
- **Opt-in write test:** `--write-tests` creates a uniquely named temporary binary file in the explicitly configured test directory, downloads it, verifies SHA-256, and attempts cleanup.
- **FTP/FTPS:** standard-library `ftplib`; explicit FTPS uses a default certificate-verifying SSL context and `PROT P`.
- **SFTP:** Paramiko; requires a supplied known-hosts file and rejects unknown host keys.
- **Credentials:** environment variables; no secrets are embedded in source or command-line arguments.
- **Current result:** source committed; static review only. The harness has NOT been executed, syntax-checked or tested against a live server. No protocol test is marked passed.
- **Next action:** run read-only tests first against controlled test servers, then opt into write round-trips only in a dedicated test directory. Capture server product/version and redacted output.

#### E. Transfer persistence and recovery findings (P1.23–P1.29)

**Core design:** persist each transfer job and its state transitions before/after externally visible operations. Workers execute jobs; the database is the authoritative record. Browser disconnects must not cancel a job.

Recommended initial state model:
- `QUEUED` → `VALIDATING` → `CONNECTING` → `TRANSFERRING` → `VERIFYING` → `FINALISING` → `COMPLETED`.
- Recoverable failure can move to `RETRY_WAIT`; explicit user pause to `PAUSED`; user cancellation to `CANCEL_REQUESTED` then `CANCELLED`.
- Permanent or ambiguous failure becomes `FAILED` or `NEEDS_ATTENTION`.
- State transitions must be validated centrally; terminal states cannot be silently reopened.

##### Formal transfer state and recovery contract (design proposal)

The state machine is authoritative in the engine and must be enforced by one transition function/service. API handlers and protocol adapters must not update job states directly.

| Current state | Permitted next state(s) | Meaning / guard |
|---|---|---|
| `QUEUED` | `VALIDATING`, `CANCELLED` | Worker claims the job, or user cancels before work begins |
| `VALIDATING` | `CONNECTING`, `FAILED`, `NEEDS_ATTENTION`, `CANCEL_REQUESTED` | Paths, permissions, destination policy, source identity and required settings checked |
| `CONNECTING` | `TRANSFERRING`, `RETRY_WAIT`, `FAILED`, `NEEDS_ATTENTION`, `CANCEL_REQUESTED` | Connection and trust checks completed; permanent trust/auth failures do not enter retry loops |
| `TRANSFERRING` | `VERIFYING`, `PAUSED`, `RETRY_WAIT`, `FAILED`, `NEEDS_ATTENTION`, `CANCEL_REQUESTED` | Progress checkpoint committed; cancellation/pause takes effect at a safe I/O boundary |
| `VERIFYING` | `FINALISING`, `RETRY_WAIT`, `FAILED`, `NEEDS_ATTENTION`, `CANCEL_REQUESTED` | Size/checksum/source identity checks complete or a clear failure reason is recorded |
| `FINALISING` | `COMPLETED`, `NEEDS_ATTENTION`, `FAILED` | Final rename/commit is attempted; recovery must determine whether it already happened |
| `RETRY_WAIT` | `VALIDATING`, `CANCELLED`, `NEEDS_ATTENTION` | Retry time reached; revalidate source, destination and credentials before reconnecting |
| `PAUSED` | `VALIDATING`, `CANCELLED` | User resumes; all identities and capabilities are revalidated |
| `CANCEL_REQUESTED` | `CANCELLED`, `NEEDS_ATTENTION` | Worker confirms safe stop and cleanup, or cannot determine cleanup outcome |
| `NEEDS_ATTENTION` | `VALIDATING`, `CANCELLED` | User explicitly chooses a safe recovery/retry action or cancels |
| `COMPLETED`, `FAILED`, `CANCELLED` | none | Terminal records are immutable; a retry creates a linked new attempt/job |

**Transition invariants**
- Every transition is committed in a database transaction with a timestamp, reason code and job version. Reject stale updates using optimistic version checks.
- A worker must hold a time-limited lease before performing work. Lease renewal and progress checkpoints are persisted; after a crash, an expired lease can be reclaimed.
- A worker may emit progress only for the current lease/version. Late events from an old worker must be ignored.
- Persist intent before irreversible external operations. In particular, record that finalisation is starting before rename, then reconcile the destination after a crash before retrying the rename.
- Progress bytes are observations, not proof of durable remote content. Checkpoint only at defined I/O boundaries and reconcile against actual source/destination state after restart.
- User pause/cancel requests are durable commands. They do not claim completion until the worker acknowledges a safe stopping point.
- A retry is a new attempt under the same logical job or a linked new job according to the final history model; attempt count and prior failure remain auditable.

##### Restart reconciliation matrix

| Persisted state at engine restart | Required recovery action |
|---|---|
| `QUEUED` | Leave queued; eligible worker may claim it |
| `VALIDATING` / `CONNECTING` | Expire old lease; restart validation and connection from the beginning |
| `TRANSFERRING` | Expire old lease; inspect local staging and remote partial file; verify source identity and resume capability before any append |
| `VERIFYING` | Re-run verification against actual bytes; do not trust a previous in-memory result |
| `FINALISING` | Inspect both temporary and final destination names; determine whether rename/commit succeeded; never blindly overwrite |
| `RETRY_WAIT` | Preserve scheduled retry time; revalidate before retry |
| `PAUSED` | Keep paused until explicit user resume |
| `CANCEL_REQUESTED` | Inspect worker/partial state, finish safe cleanup if possible, otherwise mark `NEEDS_ATTENTION` |
| `COMPLETED` / `FAILED` / `CANCELLED` | Preserve terminal record; no automatic restart |

**Minimum durable job record (proposal):** immutable job ID; logical operation and direction; protocol and connection reference; source/destination identifiers; local/remote staging and final paths; expected size and validated source identity where available; confirmed byte checkpoint; current state and monotonically increasing version; attempt/retry schedule; worker lease owner/expiry; created/updated/started/finished timestamps; final verification result; redacted error code; and a link to prior attempts. Credentials remain referenced through the secret manager and are never copied into the job record.

**Crash-safety rule:** Transfer execution is at-least-once after recovery, not exactly-once. External FTP/SFTP operations may have succeeded even when the engine crashed before recording the result. Every retry/recovery step must therefore be idempotent or reconcile remote state before repeating it. If the outcome cannot be established safely, stop in `NEEDS_ATTENTION` rather than risk overwriting or corrupting data.


**Recovery rules:**
- Persist source/destination identity, protocol, remote path, local staging path, expected size when known, bytes confirmed, timestamps, retry count, and a redacted error code/message.
- Use unique temporary/partial destination names. Do not expose a partial file under its final name unless the user explicitly chooses that policy.
- On restart, reconcile the actual local partial file and remote file metadata with the last persisted checkpoint. Never trust the stored byte count alone.
- Resume only when the protocol/server and transfer direction support a safe offset operation and source identity can be revalidated. Otherwise restart from zero or ask the user.
- FTP REST provides restart markers, but server behaviour and transfer mode matter; verify REST support for both RETR and STOR with each server. Do not assume every FTP server implements restart correctly.
- SFTP can reopen/seek/write at offsets, but this is not by itself a universal guarantee that the remote file is unchanged or safe to append. Verify remote size/mtime and, where possible, checksum or stable identity before resuming.
- For downloads, compare the remote source identity and size/mtime before appending. For uploads, compare the remote partial file and local source identity before continuing.
- Finalise by verifying size and, where feasible, a cryptographic checksum, then atomically rename the temporary file to its final name when the server/filesystem supports it.
- Use bounded exponential backoff with jitter for transient network errors; do not retry authentication, permission, host-key or certificate failures indefinitely.
- Provide per-host and global concurrency limits. A transfer cancellation request must be cooperative and safe at chunk boundaries.

**Provisional recommendation E:** SQLite-backed durable queue with a single authoritative job state machine, worker leases/heartbeats, restart reconciliation, temporary-file staging and protocol-specific resume capability flags. Do not promise universal resume.

#### Worker execution and concurrency model (P1.24) — design proposal

**Separation of responsibilities**
- The API process validates requests, authorises users, writes durable job commands and streams state/events. It does not perform FTP/SFTP file I/O.
- A scheduler claims eligible jobs from SQLite using a short transaction, assigns a unique lease token and expiry, and dispatches work to a bounded worker pool.
- Protocol adapters perform blocking network and file operations outside the API event loop. The initial `ftplib` and Paramiko candidates are synchronous, so their calls must never run directly in async request handlers.
- Workers report state transitions and checkpoints through a narrow engine-owned persistence interface. A worker cannot choose arbitrary state transitions or write another worker's jobs.
- A separate event publisher reads committed state changes and sends authorised WebSocket notifications. WebSocket delivery is advisory; clients can always resynchronise from the job API/database.

**Initial execution choice**
1. Keep the API/scheduler and transfer execution as logically separate components, even if they initially ship in one application package.
2. Start with a small, bounded pool of worker processes for transfer execution. Each process owns its protocol connection and file handles; no live FTP/SFTP client object is shared between processes.
3. Use process isolation for blocking I/O and fault containment. A worker process is not forcibly killed as the normal pause/cancel mechanism: it receives a durable stop request and exits at a safe checkpoint. A supervisor may terminate an unresponsive worker after a configured grace period; its lease expires and the job enters restart reconciliation.
4. Keep worker count and per-host concurrency configurable. Begin conservatively (for example, two global workers and one active transfer per destination host) and raise limits only after measurements on target hardware and representative servers. These are test defaults, not final product limits.
5. Do not introduce a distributed broker or multi-host scheduler for version 1.0. SQLite plus a single-host scheduler is the simplest fit for the current single-engine architecture. Revisit a broker/database change only if measured scale or multi-engine requirements justify it.

**Concurrency controls**
- Enforce global active-job limit, per-host active-job limit, per-protocol connection limit, and optional per-user limit in the scheduler—not only in the UI.
- Reserve capacity transactionally so two scheduler loops cannot claim the same slot/job.
- Apply bounded queues and backpressure. Reject or leave jobs queued when limits are reached; never spawn an unbounded thread/process per transfer.
- Give each network operation explicit connect, control-channel, data-channel and idle timeouts. A stalled worker must not hold a lease forever.
- Use per-job temporary paths and unique names to prevent concurrent jobs colliding. Detect conflicting writes to the same final destination before transfer and recheck immediately before finalisation.
- Keep SQLite write transactions short. Never hold a database transaction open while waiting for network or disk I/O. Use WAL only on a local filesystem, with a single-host deployment; do not share the database over NFS/SMB.
- Use a single authoritative job state/version and lease token. Progress events from expired or superseded workers are rejected.
- Avoid nested concurrency inside protocol libraries until measured; account for worker processes, protocol-level parallelism and per-host limits together.

**Pause, cancellation and shutdown**
- Pause/cancel are cooperative durable commands. Workers check them between bounded read/write chunks and before verification/finalisation.
- A transfer cannot always be paused instantly inside a blocked socket operation; finite I/O timeouts bound the delay.
- On graceful shutdown, stop claiming new jobs, signal active workers, allow a configured checkpoint grace period, persist recoverable state, then exit. On forced termination, rely on lease expiry and the restart reconciliation matrix.
- A cancelled transfer must not be reported as cancelled until the worker has stopped and partial-file cleanup or retention status is known. If cleanup outcome is ambiguous, use `NEEDS_ATTENTION`.

**Tests required before approval**
- Saturate global and per-host limits and verify no excess connections are created.
- Run simultaneous transfers to different hosts and confirm independent progress.
- Disconnect the browser while jobs continue in the engine.
- Pause/cancel during connect, transfer, verification and finalisation; confirm safe outcomes and bounded response time.
- Kill a worker during network I/O and during final rename; confirm lease expiry and safe reconciliation.
- Hold SQLite busy/locked conditions and confirm bounded retries without lost or duplicated jobs.
- Verify memory, process count, file descriptors and throughput under load; ensure limits prevent resource exhaustion.

**Status:** Architecture proposal only. No worker implementation, load test or crash test has been run. P1.24 remains RESEARCHING until the execution model is reviewed and validated in a prototype.

#### F. Security and storage findings (P1.30–P1.35)

**Credential storage — platform strategy:**

| Deployment | Preferred store | Important constraints / fallback |
|---|---|---|
| Windows desktop local engine | Windows Credential Manager / Credential Locker through a native OS-backed provider | Scope entries to the TransferIQ service identity; test packaged and service-account behaviour. Do not assume a credential saved by an interactive user is visible to a Windows Service running as another identity. |
| macOS desktop local engine | macOS Keychain through an OS-backed provider | Use an appropriate access group and access-control policy; test first-run prompts, locked keychain and app updates/signing identity. |
| Linux desktop local engine | Secret Service-compatible store (for example GNOME Keyring) or KWallet where available | Desktop session services may be absent, locked or unavailable to a system service. Detect this explicitly; never silently fall back to plaintext. |
| Linux headless remote engine | Dedicated secret manager where available; otherwise an owner-only secret file with restrictive permissions and a separately managed encryption key | Document service startup/unlock, key rotation, backup and restore. Do not depend on an interactive desktop keyring. |
| Container deployment | Injected secret manager or mounted secret file with narrow read permissions | Secrets must not be embedded in image layers, environment dumps, Compose files committed to Git, or container logs. |

Python `keyring` is a candidate abstraction, not a guarantee of secure or available storage on every platform. The engine must identify the active backend and fail closed when a secure backend is required but unavailable. A clearly labelled, explicit operator-managed alternative may be configured for headless deployments; plaintext SQLite or silent file fallback is prohibited.

**Credential lifecycle and data contract (design proposal):**

1. **Create:** the PWA submits a secret only over an authenticated, TLS-protected or same-origin local session. The engine validates the connection owner and secret type, writes the secret to the selected store, then stores only an opaque reference in the connection record.
2. **Use:** workers resolve the reference at execution time through a narrow secret-store interface. Secrets are held in memory only for the duration needed; avoid copying them into job payloads, command-line arguments, logs, exception text or progress events.
3. **Read:** the API returns secret-presence metadata (for example, `password_configured: true`), never the secret or a reversible representation. The UI displays a masked/configured state, not a value fetched from the engine.
4. **Replace:** changing a password/key creates or updates the protected secret, verifies the new reference, then atomically updates the connection metadata. Remove the old secret only after the new reference is committed.
5. **Delete:** deleting a connection revokes/cleans up its owned secret reference after active jobs are safely handled. Shared references, if ever supported, require explicit reference counting and must not be assumed in v1.
6. **Rotate/revoke:** provide an explicit replace/remove operation; revocation prevents new jobs from using the old reference. Active workers must observe revocation at a safe boundary and must not silently continue with stale credentials after a defined policy point.
7. **Backup/restore:** database backups contain references but not necessarily the secrets. The operator must back up the configured secret store separately using its supported secure method. Restore validation must detect missing references and report a recoverable connection configuration error, never substitute an empty/default credential.

**Reference and ownership rules:**
- Use an unguessable opaque identifier, not a username, hostname, path or secret-derived hash.
- Bind each secret reference to an engine owner and connection; enforce ownership at every resolve, replace and delete operation.
- Store provider/backend name and a non-sensitive secret version/status marker as metadata only. Do not store secret contents, private-key material, passphrases or access tokens in SQLite.
- Keep SSH host-key trust records separate from login credentials. A trusted host key is security state and must be verified/pinned; it is not a password secret.
- Imported SSH private keys should be handled as sensitive material. Prefer a user-selected file reference where the engine can securely access it, or import into the protected secret store; never persist an unprotected private-key path as though it were portable across devices.
- Avoid environment variables as the normal runtime credential channel because they may be exposed through process inspection, diagnostics or crash dumps. Use OS secret APIs or protected files with strict permissions.

**Failure behaviour:**
- If the store is locked, missing, inaccessible or returns an error, do not attempt the connection and do not fall back to plaintext.
- If a referenced secret is missing after restore or deletion, mark the connection as requiring credential repair and expose a safe actionable error.
- If secret replacement fails, preserve the previous valid reference and report that the change was not applied.
- If a secret is orphaned after a crash between secret creation and database commit, provide a reconciliation/cleanup routine that can identify stale TransferIQ-owned entries without enumerating or deleting unrelated OS credentials.

**Minimum acceptance tests (not yet run):**
- Confirm selected secure backend and identity under interactive desktop, packaged desktop and headless service contexts on each target OS.
- Verify no plaintext secret appears in SQLite, API responses, WebSocket events, logs, exception traces, process arguments or diagnostic exports.
- Test create, resolve, replace, failed replace, revoke, delete, missing reference, locked store, unavailable backend and permission-denied cases.
- Test database-only restore, database-plus-secret-store restore, secret rotation and orphan cleanup.
- Verify a Windows service identity cannot accidentally read another user's credential namespace; verify macOS access prompts and Linux session/keyring availability.
- Verify remote/container secret injection does not expose values in image layers, source control, process listings or logs.

**Provisional credential decision:** use OS-native secure stores for interactive local desktop deployments where the engine identity can access them; use an explicitly configured headless secret provider or protected secret file for remote deployments. SQLite stores opaque references and non-secret metadata only. This is a design direction, not a validated cross-platform implementation.
**Authentication, ownership and session model (P1.32 design proposal):**

#### Identity and first-run ownership

- Version 1.0 is single-owner per engine deployment. A local engine belongs to the OS user/service identity that installed and configured it; a remote engine has one explicitly provisioned owner account. This is not a team or multi-tenant product in v1.
- Do not expose public self-registration. Remote first-run owner creation must be an out-of-band setup action (for example, a one-time local setup command or a short-lived setup secret available only to the host operator). Disable setup mode permanently after owner creation unless the operator deliberately re-enters a protected recovery procedure.
- Local mode pairing is separate from remote account login. The engine generates a cryptographically random, single-use pairing code, displays it only through a trusted local setup channel, expires it quickly (proposed five minutes), rate-limits attempts and consumes it atomically on success. Pairing grants a browser session for that engine; it must not expose FTP/SFTP credentials or bypass later authorisation.
- Remote pairing/first login must occur over HTTPS. Do not use a predictable default password, public setup endpoint without a secret, or a pairing code embedded in the PWA bundle.

#### Password and session credentials

- Store owner passwords using a dedicated password-hashing function such as Argon2id with a maintained implementation and deployment-appropriate cost parameters. If Argon2id cannot be deployed, evaluate scrypt as a fallback. Never use plain SHA-256, reversible encryption or a fast general-purpose hash for passwords. Parameters must be benchmarked on the minimum supported host and versioned so they can be upgraded.
- Generate session and pairing secrets with the operating system cryptographic random source. Session identifiers must be high entropy (at least 256 random bits); store only a cryptographic hash of opaque bearer/session tokens in the database so a database-only disclosure does not immediately disclose live tokens.
- Prefer same-origin cookie sessions for the browser PWA: HttpOnly, SameSite=Strict where the workflow permits (otherwise Lax with documented CSRF controls), narrow Path, and Secure on HTTPS. For loopback local mode, test browser Secure-cookie behaviour on the actual localhost/127.0.0.1 origin before fixing the cookie policy. Do not put bearer or refresh tokens in localStorage, IndexedDB, URLs or service-worker caches.
- The browser should hold no long-lived credential in JavaScript. If an access token is needed for a non-cookie client, keep it in memory, use a short lifetime and require explicit re-authentication after expiry.
- Proposed initial policy for validation: short-lived access session (15 minutes idle/absolute policy to be refined) plus a rotating refresh/session cookie with a bounded maximum lifetime (for example, 30 days). These are starting values, not final constants. Enforce idle and absolute expiry on the server, rotate refresh tokens on use, invalidate the previous token atomically, and detect reuse as a possible theft event that revokes the affected session family.
- Support logout of the current session, revoke-all-sessions, password change (revoke other sessions), and operator recovery. Revocation must take effect on subsequent HTTP requests and WebSocket messages, not merely hide the UI.

#### Request, API and WebSocket authorisation

- Authenticate every non-public API route. Authorise every operation against the engine owner and resource owner; never rely on an unguessable job or connection ID as authorisation.
- For cookie-authenticated state-changing HTTP requests, enforce CSRF protection using strict Origin/Host validation and a CSRF token or equivalent robust same-origin mechanism. Reject missing or unexpected Origin on browser mutation routes where Origin is expected. Validate Host independently to mitigate DNS rebinding.
- Apply rate limits to pairing, login, password recovery, session refresh and sensitive connection-test endpoints. Use bounded backoff/temporary lockout without creating an easy permanent account-denial mechanism. Return generic login failures that do not reveal whether an account exists.
- WebSocket handshake must authenticate the same owner session, validate exact allowed Origin and Host, and authorise each subscription to a job/connection. Re-check session revocation and ownership during the connection; close sockets promptly when the session expires or is revoked. Do not accept access tokens in query strings because URLs commonly enter logs and history.
- WebSocket events contain only authorised, minimal operational metadata. Never send passwords, private keys, session tokens, secret references that enable resolution, or unredacted remote error payloads.
- Enforce request size limits, schema validation, finite timeouts and safe error responses. Security-sensitive changes (pairing, password/session changes, trust-key changes, secret replacement, filesystem-root changes) should be auditable without recording secret values.

#### Session persistence and database records

- Persist session metadata: opaque session ID, owner ID, token hash, creation/last-seen/expiry timestamps, revocation timestamp/reason, refresh-family identifier and rotation/version metadata. Never persist the raw bearer token or cookie value.
- Persist pairing challenges as one-way hashes with expiry, attempt count, creation channel and consumed timestamp. Do not log the raw pairing code.
- Keep password hash and algorithm/parameter version on the owner record; never store the plaintext password.
- Use database transactions for single-use pairing consumption, refresh rotation and revocation to prevent concurrent replay.
- On engine restart, sessions may remain valid only if their server-side records and signing/secret material remain valid; otherwise require re-pair/re-login. The policy must be explicit and tested. Do not silently regenerate a key and accept stale tokens.
- WebSocket connections are ephemeral and must reconnect with a valid session after engine restart. Re-subscription must repeat ownership checks.

#### Recovery and operational controls

- Provide a documented local operator recovery route for a locked-out owner that requires host-level access and creates a new setup challenge; it must revoke existing sessions and be recorded in audit logs.
- Remote recovery must require host/operator access or a previously configured secure recovery mechanism. No unauthenticated public password-reset endpoint in v1.
- Support session listing with device/browser label, creation and last-used time, and a revoke action. Treat labels and user-agent strings as untrusted display metadata.
- Never trust client clock for expiry; evaluate expiry using engine time. Use monotonic time for in-process deadlines where appropriate and persisted UTC timestamps for durable records.
- Do not expose whether a session token, pairing code or password was correct in detailed error responses. Keep diagnostic logs redacted.

**Proposed acceptance tests (not yet run):**
- Pairing code entropy, expiry, one-time consumption under concurrent requests, attempt throttling, restart behaviour and no code leakage in logs.
- Remote owner bootstrap unavailable from the public network after setup; no default credentials or public registration.
- Password hash verification, parameter upgrade, generic login failure and rate limiting.
- Cookie flags, CSRF rejection, Origin/Host validation, DNS-rebinding-style Host tests and no tokens in browser storage/URLs.
- Token rotation, concurrent refresh, replay/reuse detection, idle/absolute expiry, logout, revoke-all and password-change revocation.
- API resource ownership checks for every connection, file operation, transfer job and history record.
- WebSocket origin/session checks, unauthorised subscription rejection, revocation during a live socket and reconnect after engine restart.
- Recovery procedure requires host/operator authority and invalidates prior sessions.
- Verify no password, raw pairing code, token, cookie or secret material appears in database dumps, logs, errors, WebSocket payloads or diagnostic exports.

**Provisional authentication decision:** single-owner engine deployment in v1; out-of-band owner provisioning for remote mode; short-lived one-time pairing for local mode; opaque high-entropy server-side sessions with hashed token storage and rotation; browser cookie-based same-origin sessions with CSRF and strict Origin/Host validation. Exact expiry values and cookie behaviour remain subject to browser and deployment tests. No production authentication implementation exists yet.
#### Threat model and abuse cases (P1.33)

Security decisions must be enforced by the engine, not merely by the PWA. Treat every browser request, remote server response, filename, directory listing, protocol message and imported connection profile as untrusted input.

**Trust boundaries and protected assets:**
- Local engine boundary: an untrusted website or process may attempt to contact localhost; a local engine is not trusted solely because traffic originates from loopback.
- Remote engine boundary: authenticated browser clients are still untrusted and may be compromised; the engine must protect its host filesystem, network position, credentials and other sessions.
- Protocol boundary: FTP/FTPS/SFTP servers are external systems. Even an authenticated server can return malformed, hostile or unexpectedly large listings, metadata and error strings.
- Protected assets include local/remote files, connection credentials, SSH trust records, session tokens, job state, audit records, filesystem roots and engine availability.

**Threats and mandatory controls:**

| Threat | Attack path / impact | Required engine-side controls |
|---|---|---|
| SSRF and internal-network pivoting | A remote engine is instructed to connect to loopback, private infrastructure, cloud metadata or internal admin services | Apply destination policy before every connection; validate literal IPs and all DNS answers; reject prohibited address classes; connect only to a validated resolved address; revalidate on reconnect; restrict ports and protocols; block redirects/alternate endpoints unless explicitly validated. |
| DNS rebinding / resolution changes | A hostname resolves to a permitted address during validation and a prohibited address at connection time | Resolve once per attempt, validate every returned A/AAAA address, pin the selected validated address for that connection while preserving TLS hostname verification, and repeat validation for each new connection. Reject mixed permitted/prohibited answers by default. |
| Path traversal and symlink escape | Crafted paths or symlinks escape an authorised local root | Canonicalise and validate paths in the engine; enforce root containment at every operation; use directory-handle-relative operations and no-follow semantics where supported; defend against time-of-check/time-of-use races; do not rely only on string-prefix checks. |
| Unauthorised filesystem access | API caller supplies arbitrary local paths or reuses another user's identifiers | Restrict engine-visible roots; enforce owner and root permissions on every list/read/write/rename/delete; use least-privilege OS accounts; never expose unrestricted filesystem APIs. |
| Malicious remote listings and filenames | Control characters, terminal/HTML injection, path separators, invalid encodings or huge listings affect UI, logs or local paths | Treat names as opaque data; safely encode for UI; strip/control-render control characters; bound listing sizes and field lengths; parse protocol formats defensively; keep remote path semantics separate from local paths. |
| Resource exhaustion | Slow servers, endless listings, huge files, many jobs, decompression or stalled sockets exhaust workers, memory, disk or file descriptors | Finite connect/read/write timeouts; bounded workers and queues; per-host and global concurrency; streaming I/O; listing/page limits; disk-space checks; request/body limits; cancellation deadlines; rate limits and backpressure. |
| WebSocket abuse | Cross-origin socket attempts, unauthorised job subscriptions, message floods or stale sessions | Exact Origin/Host allowlist; authenticate handshake; authorise every subscription; validate message schema and size; rate-limit; enforce heartbeat/idle timeout; re-check session revocation and close promptly. |
| Credential and token leakage | Secrets appear in URLs, logs, exceptions, crash dumps, diagnostics or events | Redaction at structured logging boundary; no secrets in URLs or process arguments; minimise in-memory copies; never return secret values; restrict diagnostics and backups; test for canary-secret leakage. |
| TLS/SSH downgrade or impersonation | Invalid certificates or changed SSH host keys are accepted | Keep certificate and hostname validation enabled; require explicit FTPS data-channel protection; pin/verify SSH host keys; fail closed on unknown/changed keys unless the user completes an explicit trust workflow. |
| Database theft/corruption | SQLite or backups expose sessions, job metadata or allow state tampering | Restrictive OS permissions; keep secret values outside SQLite; hash session tokens; consistent backups; integrity checks; tested restore and migration procedures. |
| Localhost request forgery | Malicious web page targets a local engine endpoint | Bind loopback only; strict Host and Origin checks; pairing/session authentication; CSRF controls; no state-changing unauthenticated endpoints; reject unexpected content types and cross-origin preflights. |

**Protocol-specific handling:**
- FTP/FTPS: do not interpret server-supplied listing names as trusted local paths. Bound response sizes and parsing time. Use passive mode by default for compatibility, while applying the same outbound destination policy to data-channel endpoints; do not blindly trust a server-provided data address. Active mode, if supported, needs a separately reviewed firewall and callback policy.
- FTPS: require a verified TLS control connection and protected data channel (`PROT P`); never silently downgrade to plaintext after a certificate or TLS failure.
- SFTP: verify host keys against an explicit trust store; reject unknown or changed keys by default. Bound channel, packet, listing and file-operation timeouts; do not follow server-provided symlinks outside authorised remote paths without an explicit policy.
- All adapters: convert low-level exceptions into safe typed errors; preserve diagnostic detail only in redacted logs; never render raw protocol text as trusted HTML.

**Security verification plan (not yet executed):**
- Test prohibited IPv4/IPv6 destinations, mixed DNS answers, DNS changes between attempts, IPv4-mapped IPv6, unusual numeric IP forms and port-policy bypasses.
- Test localhost DNS-rebinding and malicious Origin/Host requests against local mode.
- Test `../`, absolute paths, encoded separators, Unicode normalization edge cases, symlink swaps and concurrent rename/delete races at each filesystem boundary.
- Fuzz FTP directory listings and SFTP names/attributes with control characters, invalid encodings, oversized fields and truncated responses.
- Simulate slow-drip servers, stalled data channels, excessive listings, many simultaneous jobs, disk-full and worker termination.
- Test WebSocket cross-origin access, token/session revocation, unauthorised subscriptions, oversized messages and event floods.
- Inject canary passwords, private keys and tokens; scan database, logs, exceptions, API responses, WebSocket events and diagnostic bundles for leakage.

#### Destination policy and filesystem boundaries (P1.34)

**Outbound server destination policy:**
- The engine, not the UI, owns destination validation. A connection profile stores a hostname/IP, protocol and port, but cannot grant itself permission to reach a network range.
- Default remote-engine policy blocks loopback, link-local, unspecified, multicast, reserved and private/internal address ranges, including IPv4 and IPv6 equivalents and cloud metadata endpoints. This prevents a remote TransferIQ instance from becoming a general internal-network proxy.
- Because local desktop users commonly connect to NAS devices and LAN servers, local mode may permit private LAN ranges by default only after explicit product/security review; loopback and link-local remain restricted unless a specific supported use case requires them. The user must be able to see the resolved destination before connecting.
- Remote operators may explicitly allow selected private CIDRs for trusted internal deployments. Such exceptions are administrator-controlled, narrow, visible in diagnostics and audited; never permit a client profile to add its own exception.
- Initially allow only required protocols (FTP, explicit FTPS, SFTP) and documented ports. Custom ports can be supported, but must still pass address and policy checks. Reject unsupported schemes, URL credentials, embedded control characters and ambiguous host syntax.
- Resolve and validate at connection time, validate all A/AAAA answers, reject mixed safe/unsafe results by default, and connect to the exact validated address. Preserve the original hostname for TLS certificate validation and SSH known-host matching. Re-run policy for reconnects and any separate data-channel connection.
- No automatic redirect or protocol fallback. If a server advertises a separate data endpoint, validate it against policy; reject a destination that changes host unexpectedly unless the protocol-specific policy explicitly permits it.

**Filesystem authority model:**
- Each engine has one or more configured filesystem roots. The default root is a dedicated TransferIQ data/workspace directory, not the operating-system root, home directory or entire mounted filesystem.
- Local desktop mode can offer a user-approved root picker, but the engine persists the approved canonical root and enforces it independently of browser state. A user may add/remove roots through an authenticated, auditable settings flow.
- Remote mode exposes only operator-configured roots on the remote host. The PWA cannot browse the phone/laptop filesystem through a remote engine; local device files require a browser-mediated upload/download workflow.
- All file operations are expressed as root ID plus a relative path. Do not accept arbitrary absolute paths from clients. The engine resolves the root ID for the authenticated owner, validates each path segment, rejects traversal and enforces containment after resolution.
- Defend against symlink escapes and time-of-check/time-of-use races. Prefer descriptor-relative operations rooted at an already-open directory handle, with no-follow flags where supported. Where the platform cannot guarantee safe semantics, fail closed or use a narrowly scoped implementation with explicit tests.
- Separate local filesystem paths from remote FTP/SFTP paths in types and API schemas. Remote paths are interpreted by the remote protocol adapter and must never be concatenated into local paths.
- Define operation permissions per root (browse, download/read, upload/create, overwrite, rename, delete). Default to least privilege; destructive operations require explicit UI confirmation and server-side revalidation.
- Enforce file-size, path-length, depth, listing-count, concurrent-open and disk-space limits. Use unique staging files within the authorised destination filesystem, verify content before finalisation, and prevent overwrite races with atomic operations where supported.
- Run the engine under a dedicated unprivileged OS identity. Do not grant administrator/root privileges for normal transfer operations. Service-level filesystem permissions are an independent outer boundary.

**Boundary acceptance tests (not yet run):**
- Verify each configured root can be browsed and operated on only by its owner and allowed operation set.
- Prove traversal, encoded traversal, symlink escape and symlink-swap attempts cannot read, overwrite or delete files outside roots.
- Verify path handling on Windows drive letters/UNC paths, POSIX absolute paths, case sensitivity, Unicode normalization and reserved names.
- Verify local and remote modes expose only their respective engine-side filesystems and do not confuse remote protocol paths with local paths.
- Verify remote outbound policy blocks internal/metadata addresses by default and permits only explicit operator CIDR exceptions.
- Verify FTP data-channel endpoint validation and reconnect-time DNS revalidation.
- Verify service OS identity cannot access unrelated user data or privileged system files.

#### Database migration, backup, restore and retention (P1.35)

**Database and migration model:**
- SQLite remains the v1 single-engine, single-host database candidate. It is not a shared database for multiple hosts and must not be placed on a network filesystem. WAL mode is suitable only when all database processes are on the same host and the filesystem supports its locking/shared-memory requirements.
- Use a migration framework or a small explicit versioned migration runner. Store a schema version in a migration table; migrations are ordered, deterministic, idempotent where practical and applied before the API accepts traffic.
- Each migration declares preconditions, transactional behaviour, postconditions and rollback/forward-repair strategy. Prefer transactional DDL where SQLite supports it. For operations that cannot be safely rolled back, take and verify a pre-migration backup first.
- Never edit production schema ad hoc at runtime. Refuse startup on an unknown newer schema; do not silently downgrade or discard columns. Back up before upgrade and record migration ID, timestamp, duration and result without recording sensitive row values.
- Enforce foreign keys, unique constraints, check constraints and indexes for owner/resource relationships and job-state invariants. Use parameterised SQL, bounded transactions, busy timeouts and a single-writer discipline where appropriate.
- Keep secrets outside SQLite. Session tokens are stored only as hashes; credential references are opaque. Database encryption at rest is an OS/storage deployment responsibility unless a separately reviewed database-encryption design is adopted.

**Backup policy:**
- Provide an engine-controlled backup operation using SQLite's online backup API (or an equivalent consistent snapshot procedure). Do not tell operators to copy only the live `.db` file while WAL is active; the WAL/SHM sidecars and transaction state can make a naive copy incomplete.
- A backup set includes the consistent database snapshot, schema/application version, backup timestamp and a manifest. Secret-store backup is separate and must use the selected provider's secure export/backup method; never export secrets into the ordinary database archive.
- Protect backup files with restrictive permissions and encryption at rest appropriate to the deployment. Remote backups should be transferred to a separate failure domain and access-controlled. Do not put backups in a publicly served directory.
- Initial proposed retention for operator review: daily backups for 7 days and weekly backups for 4 weeks, with configurable policy and disk-space monitoring. This is a starting point, not a confirmed user retention requirement.
- Document that restoring a database without its corresponding secret store may restore connection metadata but leave credentials unavailable; mark those connections for credential repair rather than silently failing authentication or substituting empty secrets.

**Restore and disaster recovery sequence:**
1. Stop the engine and prevent new jobs from being claimed.
2. Preserve the current database and data directory for forensic/recovery purposes.
3. Restore the database snapshot and required application version; validate ownership and file permissions.
4. Restore the corresponding secret-store material through its supported secure process, or explicitly mark missing credentials as requiring repair.
5. Run schema/integrity checks and migration compatibility checks before accepting requests.
6. Reconcile transfer jobs against staging files and remote endpoints; do not blindly resume ambiguous transfers. Jobs with uncertain external state enter `NEEDS_ATTENTION`.
7. Revoke sessions if session records or server-side token material cannot be trusted; require owner re-authentication.
8. Start the engine in a restricted recovery mode, verify health and audit results, then re-enable scheduling.

**Integrity, retention and privacy:**
- Run SQLite integrity checks as part of scheduled maintenance and after abnormal shutdown/restore; report failures and preserve the damaged database rather than overwriting evidence.
- Define retention by record type: active jobs and their staging data are retained until resolved; completed transfer history follows a configurable policy; audit/security events have a separate policy; temporary files and orphaned staging files are cleaned only after reconciliation proves they are not owned by a live job.
- Proposed initial defaults for discussion: retain completed job history for 90 days and security audit events for 180 days. These are provisional values and must be configurable and reviewed against privacy, disk usage and operational needs.
- Do not automatically delete user files as part of database retention. File cleanup is limited to engine-created temporary/staging artifacts whose ownership and age are verified.
- Backups inherit the sensitivity and retention requirements of the data they contain. Expired backups must be securely removed according to the host's storage capabilities.

**Recovery objectives and acceptance tests (not yet validated):**
- Set and publish service-specific recovery objectives before release. Initial engineering targets for evaluation: RPO no worse than the most recent successful scheduled backup; RTO within 4 hours for a documented single-host restore. These are targets for testing, not guarantees.
- Test migration from every released schema version, interrupted migration, failed migration, unknown future schema, backup during active transfers, WAL checkpointing, restore to a clean host and restore with missing secret-store data.
- Test database corruption detection, disk-full behaviour, permission failures, backup encryption/access control, retention expiry and backup deletion.
- Test recovery reconciliation for every durable job state, orphaned staging files, finalisation in progress and a remote transfer whose completion is ambiguous.
- Verify restored sessions are either valid under the documented key continuity policy or revoked; verify no raw secrets appear in backup archives.

**Provisional P1.35 decision:** use versioned SQLite migrations, transactional schema changes, engine-managed consistent backups, separately protected secret-store backups, explicit restore reconciliation and configurable retention. SQLite remains single-host only; PostgreSQL is a future scale-out decision, not a v1 prerequisite.

**Provisional recommendation F:** use OS keyring for interactive desktop local mode where reliably available; use a separately secured secret mechanism for headless remote mode. Keep SQLite metadata-only. Threat-model and test SSRF, path traversal, DNS rebinding, local-origin attacks, credential leakage and recovery before release.

#### Phase 1 provisional architecture direction

The documentation supports the following working direction, subject to proof and tests:
1. PWA frontend with progressive enhancement and conventional file-picker fallbacks.
2. Separate persistent Python engine; engine owns all transfers and authoritative state.
3. Same-origin loopback-served PWA/API/WebSocket for desktop local mode.
4. HTTPS/WSS reverse-proxied remote engine for remote mode.
5. Engine-side filesystem access with explicit authorised roots.
6. stdlib FTP/explicit-FTPS prototype and Paramiko SFTP prototype, with AsyncSSH retained as an alternative.
7. SQLite durable job database; secrets stored outside SQLite.
8. Protocol-aware resume only after identity validation and interoperability tests.

#### Phase 1 architecture decision review (2026-12-02)

**Purpose:** Consolidate the research into a coherent implementation direction, distinguish decisions that are settled at product level from technology choices that remain provisional, and identify the evidence required before the Phase 1 gate can close.

**Review outcome:** The product architecture is coherent enough to begin Phase 2 detailed design and API-contract work. It is not yet cleared for full implementation or release-critical technology commitments. Phase 1 remains open because the local-engine, browser, protocol, persistence, credential and recovery proposals have not been validated through execution.

##### A. Architecture decisions and confidence

| Area | Working decision | Confidence / gate status | Evidence still required |
|---|---|---|---|
| Product shape | Cross-platform PWA frontend plus a separate persistent TransferIQ Engine | **Confirmed product direction** | Validate platform-specific capabilities; no native-only or website-only redesign is intended. |
| Transfer ownership | Engine owns sockets, file handles, queue, retries, durable state and background execution; browser is a control/monitoring client | **Confirmed architectural principle** | Demonstrate browser disconnect/reconnect and engine restart without losing job integrity. |
| Deployment modes | Local engine for desktop filesystem access; remote engine for always-on transfers and mobile access | **Confirmed product requirement** | Prove local installation/startup and remote deployment lifecycle on representative hosts. |
| Local PWA/API delivery | Prefer engine-served same-origin PWA, API and WebSocket on loopback | **Leading design; not validated** | Run PoC on current Chrome/Edge, Firefox and Safari where applicable; test Host/Origin, cookies, WebSocket and localhost secure-context behaviour. |
| Remote access | HTTPS/WSS through a reverse proxy to a private engine listener | **Leading design; not deployed** | Complete a clean-host deployment, certificate renewal, firewall, restart, health and external security smoke test. |
| Engine language/runtime | Python | **Provisional** | Validate packaging, upgrades, process supervision, performance and support on Windows, macOS and Linux. |
| API framework | FastAPI | **Provisional** | Validate authentication middleware, WebSocket lifecycle, blocking adapter isolation and shutdown behaviour. |
| FTP / explicit FTPS | Python standard-library `ftplib` / `FTP_TLS` prototype | **Candidate only** | Run compatibility matrix against independent servers; verify TLS certificate failures, `PROT P`, passive data endpoint handling, timeouts and streaming. |
| SFTP | Paramiko prototype; AsyncSSH remains an alternative | **Candidate only** | Compare maintainability, host-key behaviour, async integration, cancellation, throughput and interoperability against independent servers. |
| Worker execution | Bounded worker processes, each owning its protocol connection and file handles | **Design proposal** | Prototype cancellation, crash recovery, throughput, resource bounds and SQLite coordination before fixing process model/limits. |
| Durable state | SQLite on one host, versioned schema, transactional state transitions and reconciliation after restart | **Leading v1 choice** | Implement migration/backup/recovery PoC; validate write contention, WAL behaviour and crash recovery. Never share the SQLite WAL database over a network filesystem. |
| Credentials | OS-native secure stores for interactive local use; explicit protected provider/file strategy for headless remote use; SQLite stores opaque references only | **Design proposal** | Test provider availability and service identity on each OS; test backup/restore, locked stores and secret leakage. |
| Authentication | Single-owner engine in v1; local one-time pairing; remote out-of-band owner setup; hashed, rotating server-side sessions | **Design proposal** | Implement and attack-test pairing, password hashing, cookies, CSRF, Origin/Host, revocation and WebSocket authorisation. |
| Network/filesystem boundaries | Engine-enforced destination policy and explicitly authorised filesystem roots | **Security requirement; implementation open** | Test IPv4/IPv6, DNS rebinding, FTP data endpoints, path traversal, symlinks and platform-specific path rules. |
| Client/platform scope | Same PWA experience with documented capability differences; mobile is remote-engine-first with user-mediated local file transfer | **Confirmed product direction** | Complete actual device/browser matrix and verify picker/download limitations. |

##### B. Coherent reference architecture

```text
Desktop browser / installed PWA          Mobile browser / installed PWA
             |                                      |
             | same-origin loopback                | HTTPS + WSS
             v                                      v
       Local TransferIQ Engine              Remote TransferIQ Engine
             |                                      |
             +---------- Authenticated API ---------+
                              |
                    Connection / File API
                              |
                    Durable Job Scheduler
                              |
                    Bounded Worker Pool
                       /           \
                FTP / FTPS         SFTP
                       \           /
                      Remote servers

Engine-owned services: authentication/session, policy enforcement, filesystem roots,
credential provider, SQLite job/history store, event publisher and diagnostics.
```

- The same PWA codebase is used in both modes. The engine deployment determines which filesystem is local to the engine and which connections are available.
- Desktop local mode accesses only roots granted to the local engine. Remote mode accesses only roots configured on the remote host; it does not gain access to the phone or laptop filesystem merely because the PWA is open there.
- Transfers are scheduled and executed by bounded engine workers. API requests validate and persist commands; they do not perform long-running protocol I/O.
- The database stores job state, metadata, session hashes and opaque secret references. Credential material remains in the selected secret provider.
- The engine enforces authentication, resource ownership, destination policy and filesystem boundaries for every operation; the PWA is never the security boundary.

##### C. Important unresolved decisions and risks

| Priority | Open question / risk | Required resolution |
|---|---|---|
| **Gate blocker** | Can the same-origin local engine serve the PWA and maintain secure API/WebSocket sessions consistently across target browsers? | Execute the local PoC and record exact browser/OS versions, permissions, cookie behaviour, reconnect and failure cases. |
| **Gate blocker** | How should the local engine run under each desktop OS without confusing user permissions and service identity? | Decide per-user startup model and filesystem authority. Windows interactive-user versus Windows Service identity is a major distinction; evaluate equivalent macOS LaunchAgent/daemon and Linux user/system service options. |
| **Gate blocker** | Do the FTP, FTPS and SFTP candidates work against independent server implementations? | Run protocol harness and full test matrix; compare Paramiko with AsyncSSH if evidence warrants it. |
| **Gate blocker** | Can worker processes pause, cancel, resume and recover safely through crashes and finalisation? | Build a focused worker/state prototype and inject process termination at transfer and rename boundaries. |
| **Gate blocker** | Are secure credential providers available to the actual engine identity on all target desktop and remote profiles? | Run provider probes under packaged and service contexts; document supported deployment profiles and fail-closed behaviour. |
| **Gate blocker** | Can SQLite migration, backup, restore and secret-store reconciliation preserve job integrity? | Implement a small schema/backup/restore spike and test WAL, interrupted migration, missing secrets and ambiguous transfers. |
| **High** | What exact browsers and minimum OS versions are supported for v1? | Establish a realistic support matrix from current stable releases and representative devices; explicitly classify full, limited and unsupported capabilities. |
| **High** | Which private destination ranges are permitted in local mode and remote mode? | Finalise secure defaults and operator exception model; test FTP data-channel endpoint behaviour. |
| **High** | Which session lifetime, cookie and local-loopback security policy works across browsers? | Validate cookie Secure/SameSite behaviour and choose concrete idle/absolute expiry after usability and threat testing. |
| **High** | What are the initial worker/concurrency, file-size, listing and disk-space limits? | Measure on minimum supported hardware; choose conservative defaults and expose safe limits where appropriate. |
| **Later** | Is PostgreSQL or multi-engine coordination needed? | Keep out of v1 unless measured single-host SQLite constraints or a concrete multi-engine requirement justify it. |
| **Later** | Are native wrappers, team accounts, WebDAV or cloud providers required? | Keep outside v1; revisit only after core transfer reliability and security are proven. |

##### D. Platform-specific local-engine identity decision to investigate

The local engine needs filesystem permissions that match the user's expectations. A background service running as a different OS identity may not see the interactive user's files or desktop credential store. The initial implementation should therefore evaluate a **per-user engine process** as the default desktop mode, launched at user login and supervised by the OS. A machine-wide service can be a later, explicitly configured option with dedicated roots and a dedicated credential namespace. This is a recommendation to test, not a final cross-platform decision.

- Windows: compare per-user startup/background process with Windows Service; test Credential Manager identity and access to user-selected roots.
- macOS: compare per-user LaunchAgent with system LaunchDaemon; test Keychain access and permissions.
- Linux: compare systemd user service with system service; test session Secret Service availability and root ownership.
- If the OS session ends, local transfers may stop unless a separately configured service profile is used. The product must communicate this distinction rather than imply every local deployment is always-on.

##### E. Phase 1 exit gate — evidence required

Phase 1 may close only when the following evidence is recorded in the repository. A design document or committed but unexecuted PoC is not a passing test.

1. **Local engine:** run the committed PoC; demonstrate pairing, authenticated HTTP and WebSocket communication, browser close/reopen and origin/host rejection on the chosen supported browsers.
2. **Desktop filesystem:** demonstrate root selection, browse/read/write boundaries and safe path handling under the actual local-engine OS identity.
3. **Remote deployment:** install on a clean Linux host; verify HTTPS/WSS, firewall exposure, service restart, persistent storage, backup and restore.
4. **Protocol interoperability:** run FTP, explicit FTPS and SFTP tests against at least two independent server implementations per protocol where practical; record server versions and test outcomes.
5. **Transfer reliability:** demonstrate large-file streaming, integrity verification, pause/cancel, supported resume, browser disconnect, engine restart and worker-kill recovery.
6. **Security:** execute authentication/session, SSRF/destination, filesystem traversal/symlink, SSH host-key, TLS validation, WebSocket and secret-leakage tests.
7. **Database and secrets:** demonstrate schema migration, consistent backup/restore, missing-secret recovery and transfer reconciliation.
8. **Platform matrix:** publish tested OS/browser/device combinations and clearly mark limitations; do not claim platform support from theoretical browser compatibility alone.
9. **Decision record:** update each provisional technology choice with evidence, accepted limitations and a named reason for selection or rejection.

##### F. Recommended execution order

1. Run the local-engine PoC and settle the desktop process/identity model first; it affects filesystem permissions, credentials, pairing and local PWA delivery.
2. In parallel, execute the protocol harness against controlled FTP, FTPS and SFTP servers; choose libraries from measured interoperability and security results.
3. Build a minimal engine persistence/worker spike to validate durable jobs, cancellation, process supervision and crash reconciliation.
4. Validate credential providers and authentication/session behaviour under real browser and OS identities.
5. Complete the clean-host remote deployment and SQLite/secret backup-restore exercise.
6. Record evidence, update the decision register, and hold a formal Phase 1 gate review before full implementation.

**Phase 1 gate decision: NOT PASSED.** The architecture is sufficiently coherent to start Phase 2 design work, but all gate-blocking execution evidence above remains outstanding. Phase 2 design may proceed in parallel; full application implementation should wait until the Phase 1 gate is explicitly passed.

**Phase 1 is not complete.** A minimal same-origin local-engine PoC source has been committed under `research/local-engine-poc/`, but it has not yet been executed or browser-tested. Outstanding gates include real browser/platform checks, local filesystem PoC, remote deployment smoke test, protocol interoperability tests, transfer crash/recovery tests, and a reviewed security design.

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


### Phase 2 working design — component boundaries and contracts (2026-12-02)

**Status:** IN PROGRESS — design baseline only. This defines responsibilities and proposed boundaries; it does not claim that components, APIs or candidate technologies have been implemented or validated. Phase 1 feasibility blockers remain open.

#### 2.1 Component map and ownership

The engine is authoritative for connections, filesystem access, transfer jobs, scheduling and durable state. The PWA presents and requests actions; it must not independently perform protocol transfers or become the source of truth for job status.

| Component | Owns / is responsible for | Must not do |
|---|---|---|
| PWA application shell | Navigation, responsive layouts, user interaction, display preferences and client-side presentation state | Hold server passwords/private keys; perform FTP/SFTP transfers; invent authoritative job state |
| PWA data/session client | API requests, session lifecycle, WebSocket connection, reconnect and snapshot refresh | Treat cached data as current authority; persist bearer secrets in localStorage or service-worker caches |
| API / transport layer | HTTP routing, WebSocket handshake, request parsing, schema validation, rate limits and consistent response envelopes | Contain protocol-specific transfer logic or long-running blocking I/O |
| Authentication and authorisation | Owner identity, pairing/bootstrap, session validation/revocation, CSRF/Origin/Host checks and resource ownership checks | Return secret material or trust client-supplied owner/resource identifiers |
| Application services | Use cases for connections, browsing, transfer commands, history, settings and diagnostics; orchestrate domain and infrastructure interfaces | Bypass policy checks or write database rows from arbitrary API handlers |
| Domain/core | Transfer state machine, legal transitions, job/connection value types, capability rules, conflict and retry policy | Depend directly on FastAPI, SQLite, browser code or a specific protocol library |
| Persistence layer | SQLite repositories, migrations, transaction boundaries, durable commands, job leases and recovery queries | Store passwords/private keys/session tokens in plaintext or hold transactions open during network I/O |
| Credential provider | Save, resolve, replace and revoke secret references using the platform's protected store | Expose secret values through ordinary API responses, events, logs or database records |
| Filesystem service | Register permitted roots; browse and perform authorised local file operations; enforce path and symlink boundaries | Accept arbitrary unrestricted absolute paths from the PWA |
| Connection manager | Validate connection profiles, resolve credential references, apply destination policy and coordinate protocol sessions | Persist live protocol objects or share a connection object across unrelated workers |
| Protocol adapters | Implement a common FTP, explicit FTPS or SFTP operation contract and report capabilities/errors | Decide user permissions, own queue scheduling or silently weaken TLS/SSH trust |
| Transfer scheduler | Select eligible jobs, enforce global/per-host limits, grant leases and dispatch work | Perform blocking transfer I/O or hold database locks while waiting for workers |
| Worker supervisor and workers | Start/monitor bounded workers; each worker owns its protocol session and file handles; report progress and safe checkpoints | Trust stale leases, share live protocol sessions, or make uncommitted progress appear authoritative |
| Event publisher | Publish committed, authorised state changes to active PWA sessions; support reconnect snapshots | Publish secrets, unauthorised resource data or progress that has not been committed |
| OS/deployment integration | Start/stop engine, configure service identity, state directories, health and controlled shutdown | Assume a system service has the interactive user's filesystem or credential-store access |
| Diagnostics | Redacted structured logs, health, safe error mapping and operational counters | Log passwords, private keys, session tokens or unrestricted remote server responses |

#### 2.2 Dependency direction

Use inward dependencies: transport/API calls application use cases; use cases depend on domain rules and narrow interfaces; infrastructure implements persistence, secrets, filesystem, protocol and worker interfaces. Domain rules must remain testable without a running web server or live remote server.

Logical flow: PWA → authenticated API/session layer → application use cases → domain rules and infrastructure interfaces. Infrastructure implementations include SQLite persistence, credential provider, filesystem service, connection manager and protocol adapters. The scheduler leases durable jobs and dispatches bounded workers. Workers communicate results to the engine; committed state changes flow through the event publisher to authenticated PWA sessions.

This is a logical architecture, not a mandated process topology. API, scheduler and supervisor may initially run within one engine installation, while transfer workers remain isolated processes if Phase 1 validation supports that model.

#### 2.3 Core interfaces (provisional)

Define interfaces around product behaviour rather than leaking library-specific classes:

- **ProtocolAdapter:** connect(connection_config, credential_handle, trust_config); list_directory(session, remote_path); stat(session, remote_path); mkdir/rename/delete; download and upload with stream, offset and progress callback; close(session). Expose explicit capabilities such as listing format, safe resume direction, atomic rename, permission operations and server-side checksum support. Unsupported operations return a typed unsupported-capability result, not an unsafe emulation.
- **CredentialProvider:** store(owner_id, connection_id, secret_kind, secret_material) → opaque_secret_ref; resolve(owner_id, connection_id, opaque_secret_ref) → secret material (trusted engine boundary only); replace, revoke, delete and non-secret availability/status. Secret material must be short-lived in memory and excluded from serialisation, logs, events and exception text.
- **FilesystemService:** operate on registered root_id + relative_path values, not arbitrary client-supplied absolute paths. Provide list/stat/read-stream/write-staging/create-directory/rename/delete operations with per-root permissions and safe path resolution.
- **JobRepository / UnitOfWork:** create/retrieve jobs; claim eligible work with a lease; apply version-checked transitions; record confirmed progress and attempt outcomes; reconcile interrupted work. Keep transactions short; never hold one during network or file streaming.
- **Worker command/result contract:** commands carry job ID, attempt ID, lease token, operation, approved endpoint/profile reference, source/destination references and safe checkpoint metadata. Results carry attempt ID, lease token, sequence/version, transition request, confirmed bytes, timestamps and a redacted typed error. Workers must not receive credentials in command-line arguments or persist them in job payloads.
- **EventPublisher:** publish only committed changes, with monotonically increasing per-job version/sequence information so clients can discard duplicates and detect gaps.

These are logical contracts, not final Python signatures. Exact types, cancellation semantics, streaming mechanics and process-IPC encoding remain design tasks.

#### 2.4 Main application workflows

**A. Create or edit a saved connection**
1. PWA submits protocol, host, port, username, display name and non-secret options.
2. API authenticates the owner, validates the request and applies connection/destination policy.
3. If a secret is supplied, the credential service stores it in the protected provider and returns an opaque reference. Failed replacement preserves the previous working reference.
4. Application service saves connection metadata and the opaque reference in SQLite; it never stores the secret itself.
5. API returns the saved profile and secret-presence metadata only.
6. Connection testing is a separately authorised action and returns a safe, redacted result.

**B. Browse a local or remote directory**
1. PWA requests a listing using a local root ID + relative path, or saved remote connection ID + remote path.
2. API validates owner access and operation permissions.
3. Local browsing goes through FilesystemService. Remote browsing goes through ConnectionManager and a protocol adapter, using bounded I/O execution.
4. Results are normalised into entries: name, entry type, size when known, modified time when known, and supported metadata/capabilities.
5. Untrusted names are treated as data; path navigation is revalidated by the engine on every request.

**C. Enqueue and execute a transfer**
1. PWA submits a transfer intent (direction, source/destination reference, conflict policy and options).
2. API validates source/destination ownership, roots, permissions, connection status, destination policy and requested operation.
3. Application service creates a durable job and initial attempt in a short SQLite transaction, then returns the job ID and current state.
4. Scheduler claims eligible jobs transactionally, grants a lease and dispatches a worker command.
5. Worker opens its own protocol session, streams data with bounded buffers/timeouts and writes to a unique staging target where supported.
6. Worker reports confirmed progress. Engine accepts it only for the active attempt and lease; committed changes are published to authorised PWA sessions.
7. Verification and finalisation are explicit persisted phases. Rename into the final target occurs only after configured verification/conflict rules pass.
8. Terminal result and history are committed. Browser disconnection at any point does not cancel the engine-owned job.

**D. Pause, cancel, retry and reconnect**
- Pause/cancel are durable commands, not merely frontend flags. A worker observes them at safe I/O/checkpoint boundaries; the engine records the resulting state.
- Retry policy distinguishes transient network/server failures from permanent authentication, certificate and host-key failures. A user retry creates a traceable new attempt or attempt link; terminal history is not silently rewritten.
- After reconnect, the PWA fetches an authoritative snapshot, then resumes WebSocket updates from a known event/version position. If an event gap is detected, it refreshes the snapshot.
- After engine restart, scheduler reconciliation inspects expired leases and persisted states before redispatch. Ambiguous remote side effects are held for reconciliation or marked NEEDS_ATTENTION; do not claim exactly-once execution.

#### 2.5 Proposed API surface (not yet frozen)

Use a versioned prefix such as /api/v1. All endpoints require an authenticated owner session except explicitly limited health/bootstrap routes. Resource IDs are opaque and ownership is checked server-side.

| Area | Proposed endpoint | Purpose |
|---|---|---|
| Engine | GET /api/v1/engine/status | Readiness and safe capability/status information |
| Pairing / sessions | POST /api/v1/pairing; POST /api/v1/sessions; DELETE /api/v1/sessions/current | Local pairing and session lifecycle; remote owner bootstrap separately protected |
| Connections | GET/POST /api/v1/connections; GET/PATCH/DELETE /api/v1/connections/{id} | Manage profiles without returning secret material |
| Connection test | POST /api/v1/connections/{id}/test | Test reachability/authentication and return redacted diagnostics |
| Local roots | GET /api/v1/local-roots | List explicitly registered roots and permissions |
| Files | GET /api/v1/files/local/{root_id}; GET /api/v1/files/remote/{connection_id} | Browse using validated relative paths |
| File operations | POST /api/v1/files/operations | Explicitly authorised create/rename/delete; no arbitrary filesystem path |
| Transfers | GET/POST /api/v1/transfers; GET /api/v1/transfers/{id} | Create and inspect durable jobs |
| Transfer commands | POST /api/v1/transfers/{id}/pause; /resume; /cancel; /retry | Durable state-machine commands |
| History | GET /api/v1/history/transfers; GET /api/v1/history/connections | Filtered history |
| Settings | GET/PATCH /api/v1/settings | Owner preferences and safe engine settings |
| Diagnostics | GET /api/v1/diagnostics/health; GET /api/v1/diagnostics/logs | Redacted health and bounded diagnostic access |

This is a resource map, not a final REST specification. Before implementation, define exact methods, request/response schemas, pagination, filtering, idempotency, status codes, validation and authorisation for each operation. Do not expose arbitrary log files or filesystem paths through diagnostics.

**Common error envelope (provisional):** stable machine-readable code, safe human-readable message, optional field-level details, correlation/request ID and retryability classification. Never include stack traces, credentials, private paths or raw untrusted server text in user-facing errors.

**Idempotency:** Mutating operations that may be retried after network loss (notably transfer creation and commands) need explicit idempotency semantics. A reconnect/retry must not accidentally create duplicate transfers or apply a stale command twice.


#### 2.5A API contract detail — schemas, validation and command semantics (2026-12-02)

**Status:** IN PROGRESS — proposed contract for review. Field names and examples are design-level, not generated OpenAPI or implemented server behaviour. All JSON examples are illustrative.

##### Shared conventions

- Base path: `/api/v1`; JSON request/response bodies use UTF-8 and `application/json`.
- IDs are opaque strings generated by the engine. Clients must not infer ownership or meaning from an ID.
- Timestamps are UTC RFC 3339 strings. Durations are numeric milliseconds; byte counts are non-negative integers.
- Unknown request fields are rejected for security-sensitive mutations unless a specific forward-compatible extension field is documented.
- Missing, `null` and empty values have distinct meanings. PATCH changes only supplied fields; explicit `null` clears a field only where the schema says it is nullable.
- Lists use bounded pagination: `limit` default 50, maximum 200, plus opaque `cursor`. Sorting is stable and documented per resource. Never accept unbounded listing requests.
- Every request receives a server-generated `request_id`; include it in responses and safe diagnostics.
- Owner identity comes from the authenticated session. No endpoint accepts an authoritative `owner_id` from the client.
- Mutations accept an `Idempotency-Key` header where specified. Keys are scoped to owner + route/operation, retained for a defined period, and bound to a request-body hash. Reusing a key with a different body returns a conflict.
- Resource updates that depend on a previously read version use `If-Match` or an explicit `expected_version`; stale updates return `409` and the client refreshes the resource.

##### Common response and error shapes

Successful single-resource response:

```json
{
  "data": {
    "id": "opaque-resource-id"
  },
  "meta": {
    "request_id": "opaque-request-id"
  }
}
```

Paginated response:

```json
{
  "data": [],
  "page": {
    "next_cursor": null,
    "limit": 50
  },
  "meta": {
    "request_id": "opaque-request-id"
  }
}
```

Error response:

```json
{
  "error": {
    "code": "TRANSFER_STATE_CONFLICT",
    "message": "The transfer has changed. Refresh and try again.",
    "retryable": false,
    "field_errors": [],
    "request_id": "opaque-request-id"
  }
}
```

Field errors contain a JSON field path and stable validation code, not reflected secret input. Error messages are safe for display; stack traces, credentials, raw remote responses and private filesystem paths remain server-side.

##### Connection profile contract

Create request (secret fields shown only to explain the one-time submission boundary; the server must not echo them):

```json
{
  "name": "Production SFTP",
  "protocol": "sftp",
  "host": "files.example.net",
  "port": 22,
  "username": "transfer-user",
  "authentication": {
    "method": "password",
    "secret": "submitted-over-authenticated-tls"
  },
  "trust": {
    "host_key_policy": "known_hosts"
  },
  "options": {
    "connect_timeout_ms": 15000
  }
}
```

Supported protocol enum initially: `ftp`, `ftps_explicit`, `sftp`. Do not silently accept implicit FTPS in v1. Authentication method and trust options are protocol-specific and validated as a compatible combination. Host, port and username are required; port must be 1–65535; host parsing rejects URL schemes, embedded credentials and malformed address literals. Destination policy is checked after DNS resolution and again on reconnect.

Response contains `id`, `name`, `protocol`, `host`, `port`, `username`, `authentication_method`, `secret_configured`, trust summary, safe options, timestamps and `version`. It never contains secret material or the provider's internal secret handle.

PATCH accepts only editable non-secret fields plus an optional replacement secret through the dedicated credential update flow. A failed secret replacement leaves the prior credential intact. Deleting a connection referenced by active jobs is rejected or requires an explicit safe detach policy; it must not orphan running jobs.

##### Directory listing contract

Local listing query: `GET /api/v1/files/local/{root_id}?path=relative/path&limit=100&cursor=...`

Remote listing query: `GET /api/v1/files/remote/{connection_id}?path=/remote/path&limit=100&cursor=...`

The local `path` is relative to the registered root; empty path means root. The engine rejects absolute paths, traversal segments, alternate separator tricks and symlink escapes. Remote paths are interpreted by the selected adapter and still validated against protocol/path rules.

Each entry has a normalised shape: `name`, `kind` (`file`, `directory`, `symlink`, `other`), `size_bytes` nullable, `modified_at` nullable, `permissions` nullable and a capability list. Unknown values are null, not guessed. Listing responses include the current directory reference and pagination cursor. Names are untrusted display data and must be escaped by the PWA.

##### Transfer creation contract

Create request:

```json
{
  "operation": "copy",
  "direction": "upload",
  "source": {
    "kind": "local",
    "root_id": "local-root-id",
    "path": "reports/archive.zip"
  },
  "destination": {
    "kind": "remote",
    "connection_id": "connection-id",
    "path": "/incoming/archive.zip"
  },
  "conflict_policy": "ask",
  "verification": {
    "mode": "size"
  }
}
```

Allowed operations and directions must be explicitly enumerated. Initial directions: `upload`, `download`; `server_to_server` is excluded unless a later design proves safe support. For v1, source and destination must be one local endpoint and one remote endpoint; local-to-local file management is handled by file operations, not the transfer queue. Verification mode is capability-aware: `size` where available, `checksum` only when both sides expose a compatible trustworthy checksum, otherwise an explicit documented weaker verification mode or a user-visible unsupported result. Never claim checksum verification when only size was compared.

Conflict policies: `ask`, `overwrite`, `skip`, `rename`. The server enforces the selected policy at execution time because the destination may change after the UI's initial listing. `ask` moves the job to `NEEDS_ATTENTION` with reason code `DESTINATION_CONFLICT`; it must not overwrite automatically.

Creation requires an `Idempotency-Key`. The response is `202 Accepted` with a durable job resource in `QUEUED`, plus a `Location` header for the job. Repeating the same key and body returns the same job; same key with a different body returns `409 IDEMPOTENCY_KEY_REUSED`.

Transfer resource response fields:
- identity: `id`, `operation`, `direction`, `source`, `destination`;
- execution: `state`, `state_version`, `attempt_number`, `created_at`, `updated_at`, `started_at`, `finished_at`;
- progress: `bytes_confirmed`, `total_bytes` nullable, `bytes_per_second` nullable, `eta_seconds` nullable;
- outcome: `verification`, `conflict`, `error` (redacted typed summary), `capabilities_used`.
Sensitive absolute local paths and credential references are not returned; paths are expressed relative to authorised root or remote path.

##### Transfer command contract and state mapping

All commands target `POST /api/v1/transfers/{id}/{command}`, require owner authorisation, an `Idempotency-Key`, and the current `expected_state_version`. Commands are persisted before acknowledgement. A `202 Accepted` means the command is durably accepted, not that the worker has already reached the requested state. Conflict resolution does not add a new state: it uses `NEEDS_ATTENTION` with a specific reason code, preserving the existing formal state machine.

| Command | Allowed current state(s) | Durable effect | Expected eventual result |
|---|---|---|---|
| `pause` | `TRANSFERRING` | Set pause request; worker stops at safe I/O boundary | `PAUSED`; if unsafe/uncertain, `NEEDS_ATTENTION` |
| `resume` | `PAUSED` | Clear pause intent and queue revalidation | `VALIDATING`, then normal flow |
| `cancel` | Any non-terminal state except already cancelling | Persist cancellation request | `CANCEL_REQUESTED` then `CANCELLED`; uncertain cleanup → `NEEDS_ATTENTION` |
| `retry` | `FAILED` or `NEEDS_ATTENTION`; `RETRY_WAIT` may be expedited explicitly | Create a new auditable attempt after checking retry eligibility | `VALIDATING`; unsafe ambiguity remains blocked pending user resolution |
| `resolve-conflict` | `NEEDS_ATTENTION` with reason `DESTINATION_CONFLICT` only | Persist selected resolution and expected destination identity | Revalidation, then `VALIDATING` or `TRANSFERRING` as appropriate |

A queued job may be cancelled directly to `CANCELLED` before any worker starts. A cancel command against a terminal job returns `409 TRANSFER_TERMINAL`; it does not mutate history. Pause during `CONNECTING`, `VERIFYING` or `FINALISING` is not promised in the first contract; UI must disable it or explain the safe boundary. Cancellation in `FINALISING` may require reconciliation rather than interruption.

Command request:

```json
{
  "expected_state_version": 12,
  "reason": "user_requested"
}
```

Command acknowledgement:

```json
{
  "data": {
    "transfer_id": "transfer-id",
    "command_id": "command-id",
    "accepted": true,
    "state": "TRANSFERRING",
    "state_version": 13,
    "command_status": "pending"
  },
  "meta": {
    "request_id": "request-id"
  }
}
```

The acknowledged state may remain unchanged while the durable command is pending. The client follows resource versions/events and refreshes the job snapshot. Duplicate command keys return the original command result. Conflicting or stale state versions return `409`.

##### Status codes and stable error catalogue

| HTTP status | Use |
|---|---|
| `200` | Successful read or synchronous update |
| `201` | Resource created synchronously |
| `202` | Durable asynchronous command/job accepted |
| `204` | Successful deletion/logout with no response body |
| `400` | Malformed request or invalid query syntax |
| `401` | Missing, invalid, expired or revoked session |
| `403` | Authenticated but not authorised, or origin/CSRF policy rejected |
| `404` | Unknown resource or resource not visible to this owner |
| `409` | State/version/idempotency/conflict precondition failed |
| `413` | Request body exceeds configured limit |
| `422` | Well-formed request fails field or domain validation |
| `429` | Rate or resource limit exceeded; include safe retry guidance |
| `502` | Upstream protocol/server failure mapped to a safe typed error |
| `503` | Engine component unavailable or shutting down |
| `504` | Bounded upstream operation timed out |

Stable domain error codes include `VALIDATION_FAILED`, `AUTH_REQUIRED`, `ORIGIN_REJECTED`, `RESOURCE_NOT_FOUND`, `RESOURCE_FORBIDDEN`, `DESTINATION_BLOCKED`, `CREDENTIAL_UNAVAILABLE`, `TLS_CERTIFICATE_INVALID`, `SSH_HOST_KEY_UNKNOWN`, `SSH_HOST_KEY_CHANGED`, `REMOTE_AUTH_FAILED`, `REMOTE_TIMEOUT`, `REMOTE_UNAVAILABLE`, `PROTOCOL_UNSUPPORTED`, `CAPABILITY_UNSUPPORTED`, `TRANSFER_STATE_CONFLICT`, `TRANSFER_TERMINAL`, `TRANSFER_NEEDS_ATTENTION`, `DESTINATION_CONFLICT`, `IDEMPOTENCY_KEY_REUSED`, `RATE_LIMITED` and `ENGINE_SHUTTING_DOWN`. Map internal exceptions to these codes; do not expose raw exception strings.

##### File operation contract

File operations use a typed action and source/destination references under registered roots or a saved remote connection. Each action (create directory, rename, delete) has a dedicated schema and permission check. Recursive delete is excluded from casual single-click actions and, if later approved, requires explicit confirmation, bounded traversal and a dry-run/preview contract. Overwrite/rename must revalidate the target at execution time to avoid time-of-check/time-of-use races.

##### Session, settings and diagnostics contracts

- Session creation returns a cookie through the approved secure transport; JSON must not expose a reusable session token. Logout revokes the server-side session and clears the cookie.
- Settings are divided into user preferences and engine operational configuration. The public PWA may change only settings explicitly delegated to the owner; host paths, bind addresses and service identity require trusted local/remote administration.
- Health returns component readiness booleans and a correlation ID, not environment variables, absolute paths, secret-provider internals or remote credentials.
- Diagnostic log access is bounded, paginated and redacted. Raw log file paths and arbitrary file reads are never exposed.

##### API contract test obligations

For each route, tests must cover: unauthenticated request; wrong owner/resource ID; malformed and oversized body; invalid enum/range; missing/invalid CSRF or Origin where applicable; rate limit; duplicate idempotency key with same and different body; stale resource/state version; engine shutdown; safe error redaction; and success path. Transfer tests additionally cover duplicate creation, command races, pause/cancel acknowledgement semantics, unsupported resume, conflict changes between listing and execution, and reconnect after lost acknowledgement.


#### 2.5B Worker-to-engine contract — leases, IPC, checkpoints and recovery (2026-12-02)

**Status:** IN PROGRESS — detailed design proposal, not implemented or tested. This contract extends the durable state machine and API command design. The database remains authoritative; workers are temporary executors holding revocable authority for one attempt.

##### 1. Ownership and execution boundary

- The **scheduler** decides which durable job is eligible and atomically grants a lease.
- The **worker supervisor** starts, monitors and stops worker processes, associates each process with one worker identity, and reports process exit/health.
- A **worker process** owns one active attempt's protocol session, network sockets, streaming buffers and open file handles. It does not own the job's durable state.
- The **job transition service** alone validates and commits state changes. API handlers, scheduler and workers request transitions through this service; they do not write state columns directly.
- The **repository** validates the active attempt, lease token/generation and expected job version before accepting worker reports.
- The **event publisher** emits only after the corresponding state/progress transaction commits.

A worker must never be able to select arbitrary jobs, roots, paths or remote endpoints. Its execution specification is generated by the engine after owner, filesystem, destination and protocol policies have passed.

##### 2. Lease model and fencing

A lease is a time-limited grant for one job attempt. Proposed durable fields:

| Field | Meaning |
|---|---|
| `job_id` | Logical transfer job |
| `attempt_id` | Unique execution attempt |
| `worker_id` | Engine-generated worker identity |
| `lease_generation` | Monotonically increasing fencing number for this job |
| `lease_token_hash` | Hash of a high-entropy lease token; raw token is not stored |
| `issued_at` / `expires_at` | Lease start and expiry in UTC |
| `last_heartbeat_at` | Most recent accepted worker heartbeat |
| `job_state_version` | Job version when the lease was granted |
| `status` | Active, released, expired or revoked |

**Acquire sequence**
1. Scheduler begins a short database transaction and selects an eligible job using a concurrency-safe claim operation.
2. It checks that the job state and retry time allow execution, and that global/per-host/per-protocol limits permit another worker.
3. It increments the job's lease generation, creates an attempt if required, stores the lease hash and expiry, and transitions the job to `VALIDATING` with a new state version.
4. It commits before starting the worker. No network or filesystem streaming occurs in this transaction.
5. Supervisor starts a worker and passes a one-time execution grant over a private local IPC channel, not command-line arguments or an exposed network listener.
6. Worker acknowledges startup. If process creation or acknowledgement fails, supervisor records the failure and releases/expires the lease through the normal transition path.

**Fencing rule:** every worker message includes job ID, attempt ID, lease generation, raw lease token and a monotonically increasing message sequence. The engine checks all of them against the current lease before accepting the message. A stale generation, wrong attempt, expired/revoked lease, invalid token or duplicate/out-of-order sequence is rejected. A late worker cannot update progress or state after a replacement worker has acquired a newer generation.

The generation is the fencing authority; wall-clock expiry alone is insufficient because clocks and process scheduling can vary. Lease expiry makes a job eligible for reconciliation, but the engine must revoke/fence the old generation before granting a new one.

##### 3. Heartbeats, renewal and worker health

- Worker sends a heartbeat at a configurable fraction of the lease duration. Initial tuning values are deliberately open; a short prototype should measure heartbeat overhead and recovery latency before fixing them.
- Heartbeat carries attempt ID, generation, message sequence, worker phase and last checkpoint identifier. It must not carry secrets or unbounded diagnostic text.
- Engine renews only a currently valid lease whose job/attempt/generation still match and whose worker is not in a terminal or cancellation-complete condition.
- Heartbeat timeout marks the worker suspect, not immediately dead. Supervisor checks process liveness and allows a bounded grace period before termination/reconciliation.
- A live but unresponsive worker is not allowed to retain a lease indefinitely. After the configured grace period the supervisor requests cooperative stop, then may terminate the process. The lease is fenced before any replacement worker starts.
- A worker that loses IPC or lease authority must stop external I/O at the next safe boundary and must not continue claiming progress. It cannot self-renew outside the engine.

Health signals are distinct: process alive, IPC responsive, lease current and transfer I/O progressing. A live process is not proof of a healthy transfer.

##### 4. Worker IPC message contract

Use a private local transport selected for the target OS (for example, inherited pipes or a protected local socket). The exact transport and framing remain a Phase 1/implementation decision. Messages must be bounded, schema-validated, versioned and authenticated by the engine-issued lease grant.

**Engine → worker: execution grant**

- `message_type`: `worker.execute`
- `contract_version`
- `job_id`, `attempt_id`, `lease_generation`
- one-time `lease_token`
- `operation`, `direction`, protocol identifier
- approved connection/profile reference and non-secret connection settings
- approved source/destination root IDs and relative/remote paths
- staging and finalisation plan
- timeout, buffer and retry constraints
- capability and policy decisions already made by the engine
- safe checkpoint/resume metadata and expected source identity
- cancellation/pause initial state

The grant contains no owner-supplied absolute local path outside a registered root and no unrestricted destination address. Credential access is a separate trusted operation: workers must not receive credentials in argv, environment dumps, job records or logs. If the worker requires secret material to establish its protocol session, it receives it only through a narrowly scoped, protected IPC exchange bound to this attempt and cleared as soon as practical. The credential-provider and worker identity model must prove that this is safe on each OS.

**Worker → engine: messages**

| Message | Required data | Purpose |
|---|---|---|
| `worker.started` | attempt, generation, sequence, process instance | Confirm execution grant accepted |
| `worker.phase` | phase, sequence, safe reason code | Report validation/connect/transfer/verify/finalise phase |
| `worker.heartbeat` | sequence, phase, checkpoint ID | Liveness and lease renewal |
| `worker.progress` | sequence, bytes confirmed, total if known, rate sample optional, checkpoint ID | Report bounded progress |
| `worker.pause_ack` | sequence, checkpoint ID, staging identity, safe-to-resume flag | Confirm I/O stopped at safe boundary |
| `worker.cancel_ack` | sequence, cleanup result, partial-file disposition | Confirm cancellation/cleanup outcome |
| `worker.retryable_failure` | typed code, retry hint, checkpoint and redacted details | Request retry classification |
| `worker.permanent_failure` | typed code, redacted details, partial-file disposition | Report non-retryable outcome |
| `worker.verification_result` | method, expected/observed values, result | Report verification evidence |
| `worker.finalisation_result` | staging/final identity, rename/commit result | Report final destination outcome |
| `worker.exited` | final sequence, exit category, last checkpoint | Clean worker completion |

Worker messages are requests/evidence, not direct database updates. Engine validates legal state transitions, lease authority and message ordering. IPC frame size, string length, progress frequency and diagnostic size are bounded. Unknown contract versions fail closed and are recorded safely.

**Engine → worker control messages:** `worker.pause`, `worker.cancel`, `worker.stop` and `worker.lease_revoked`. Each includes a control ID and the current generation. Repeated control messages are idempotent. Worker acknowledges the control and its safe stopping point; silence is not treated as success.

##### 5. Progress and checkpoint semantics

Progress must distinguish bytes read, bytes sent/received, bytes durably confirmed and total size. The UI's primary durable progress value is **confirmed bytes**, not an optimistic socket-write count.

- A progress report is accepted only for the current attempt and lease, with a newer message sequence.
- Worker reports may be coalesced to a bounded cadence or byte threshold. The engine commits checkpoints often enough to bound lost work after a crash without creating excessive SQLite writes.
- A checkpoint records direction, confirmed offset, source identity/version where available, staging target identity, protocol resume capability used and checkpoint time.
- For uploads, bytes handed to the local socket are not automatically proof the remote server durably stored them. Confirmation depends on protocol acknowledgement and any available server-side size/stat/checksum check.
- For downloads, bytes written to a local staging file are not automatically proof they reached durable storage. Flush/sync policy and filesystem semantics must be considered before a checkpoint is called durable.
- FTP REST and SFTP offset support do not by themselves prove that append/resume is safe. Revalidate source identity and partial destination before resuming.
- Rate and ETA are presentation estimates derived from recent samples. They are not durable correctness fields and must not drive recovery decisions.
- Progress must be monotonic within a single attempt unless an explicit reconciliation records a corrected offset and reason. A new attempt has its own checkpoint history.

The worker may stream with bounded buffers and report checkpoints at safe I/O boundaries. It must not send an IPC message per small read/write operation.

##### 6. Pause protocol

1. API validates owner, job state version and idempotency key; transition service persists a pause request/control record.
2. Engine sends `worker.pause` to the current lease holder. If the job is queued and no worker has claimed it, scheduler simply leaves it unclaimed in the paused state.
3. Worker stops scheduling new I/O, finishes or safely aborts the in-flight operation according to adapter capability, flushes the staging target as required, and records a safe checkpoint.
4. Worker returns `worker.pause_ack` with checkpoint and partial-file disposition.
5. Engine validates lease/generation and commits `PAUSED`, releases the lease and retains safe staging metadata.
6. If no safe boundary is possible within the grace period, the engine may terminate the worker only after fencing it; job becomes `NEEDS_ATTENTION` if the partial operation cannot be reconciled safely.

Pause acknowledgement means the worker has stopped I/O and the checkpoint is recoverable under recorded conditions. It does not promise that every server supports resumption from that point. Resume always revalidates identities and capabilities.

##### 7. Cancellation protocol

1. API persists `CANCEL_REQUESTED` and a unique cancellation command ID before acknowledging the request.
2. Engine sends `worker.cancel` to the current worker. A queued job with no worker may move directly to `CANCELLED`.
3. Worker stops new I/O, reaches a safe boundary, closes protocol/file handles and applies the approved partial-file cleanup policy.
4. Worker reports whether partial data was deleted, retained as a staging file or left uncertain. Cleanup is never allowed to delete a pre-existing user destination.
5. Engine commits `CANCELLED` only after safe stop/cleanup is confirmed. If the process disappears or cleanup outcome is ambiguous, reconcile and use `NEEDS_ATTENTION`.
6. Cancellation during `FINALISING` is special: do not interrupt a possibly atomic rename blindly. Fence the worker if required, inspect staging and final targets, then decide `CANCELLED`, `COMPLETED` or `NEEDS_ATTENTION` from observed evidence.

Cancellation is not reported as complete merely because the API accepted the command or the worker process was killed.

##### 8. Worker failure, timeout and restart recovery

| Failure point | Engine action | Job outcome |
|---|---|---|
| Worker fails before startup acknowledgement | Fence/release lease; record attempt failure; retry only under bounded policy | `RETRY_WAIT` or `FAILED` |
| Worker exits during validation/connection | Fence generation; repeat validation and connection after classification | `RETRY_WAIT`, `FAILED` or `NEEDS_ATTENTION` |
| Worker exits during transfer | Fence generation; inspect local staging, remote partial and source identity; resume only when safe | `RETRY_WAIT` or `NEEDS_ATTENTION` |
| Worker exits during verification | Re-run verification from actual stored bytes | `VERIFYING` after reconciliation, or `NEEDS_ATTENTION` |
| Worker exits during finalisation | Inspect both staging and final targets and compare recorded identities | `COMPLETED`, `NEEDS_ATTENTION` or `FAILED` |
| Heartbeat/IPC timeout but process alive | Suspect → cooperative stop → bounded termination; fence before replacement | Reconcile current phase |
| Engine process crashes | On restart, expire/fence all leases from prior engine instance; reconcile durable job state before scheduling | State-specific recovery |
| SQLite unavailable/locked | Stop accepting new claims; workers must not invent success or continue unbounded without reporting; recover after DB is healthy | Preserve last committed state; reconcile uncertain side effects |

A restart must not immediately redispatch a job merely because its lease timestamp is old. First fence the previous generation, inspect durable attempt/checkpoint/finalisation records and reconcile external state. If the old worker may still be running, OS process supervision must ensure it is stopped or isolated before a replacement starts.

##### 9. Finalisation handshake and crash safety

Finalisation is a two-sided operation across database and remote/local filesystem; there is no distributed transaction. Use a persisted intent and reconciliation:

1. Verify staging bytes and source identity according to the selected verification policy.
2. Check conflict policy again against the current destination state.
3. Commit a `FINALISING` intent containing staging identity, expected final target identity/absence, operation and attempt/generation.
4. Perform the rename/commit using the strongest atomic operation supported by that endpoint.
5. Worker reports the observed outcome and identities.
6. Engine independently rechecks the final target where possible, then commits `COMPLETED` with verification/finalisation evidence.
7. If a crash occurs between steps 4 and 6, restart inspects staging and final target. It must not blindly repeat overwrite or rename. If evidence cannot distinguish success from a conflicting external change, use `NEEDS_ATTENTION`.

If the protocol/server does not support safe atomic replacement, document the weaker semantics and use a conservative backup/rename strategy only if it is demonstrably safe. Never advertise atomic finalisation universally.

##### 10. Retry classification and limits

- Retry only typed transient failures (temporary network loss, server busy, bounded timeout) and only after safe reconciliation.
- Do not automatically retry wrong credentials, rejected certificates, unknown/changed SSH host keys, blocked destinations, invalid paths or unsupported capabilities.
- Apply bounded exponential backoff with jitter, a maximum attempt count and a maximum elapsed retry window. Defaults require test evidence and should be configurable within safe bounds.
- Respect server throttling/retry hints only when parsed and bounded.
- Manual retry requires an explicit user action and preserves prior attempt history. If a partial file may conflict with a new attempt, ask for resolution rather than append blindly.
- Repeated crashes, lease expiry loops or repeated no-progress intervals eventually become `NEEDS_ATTENTION`, not infinite retry.

##### 11. Worker isolation, resource limits and shutdown

- Each worker has bounded memory, file descriptors, sockets, per-transfer buffers and execution timeouts.
- Scheduler enforces global, per-host and per-protocol concurrency; workers cannot raise their own limits.
- A worker handles one transfer attempt at a time in the initial design. Sharing one process across jobs is a later optimisation requiring isolation evidence.
- Worker processes run with the least OS privilege necessary and receive only the filesystem roots and operations required for that job.
- Worker logs are structured and redacted. Remote filenames and server messages are untrusted data.
- Graceful engine shutdown stops new claims, persists shutdown intent, sends stop/pause controls, waits a bounded grace period, fences and terminates remaining workers, then leaves jobs in recoverable persisted states.
- Forced termination is followed by the same reconciliation path as a crash. It is never treated as proof of cancellation or completion.

##### 12. Required invariants and test scenarios

The implementation must prove these properties:
1. At most one current lease generation may commit progress/state for a job attempt.
2. A stale worker cannot mutate a job after lease expiry, revocation or reassignment.
3. Every accepted progress update is ordered, bounded and tied to a checkpoint and attempt.
4. API command acceptance is distinct from worker acknowledgement and final state.
5. Pause/cancel do not claim success before safe-stop acknowledgement or reconciliation.
6. Browser disconnect has no effect on worker ownership.
7. Engine restart never blindly repeats an ambiguous external operation.
8. Finalisation intent is durable before rename/commit; completion is committed only after observed verification/finalisation.
9. Credentials never appear in command-line arguments, environment dumps, SQLite job records, logs, events or PWA responses.
10. A failed/locked database cannot cause workers to report uncommitted success.

Minimum test matrix:
- Two schedulers race to claim one job; only one lease succeeds.
- Old worker sends progress after a new lease generation is issued; message is rejected.
- Duplicate, delayed, out-of-order and oversized IPC messages are rejected or safely deduplicated.
- Worker crashes before startup acknowledgement, during connection, mid-stream, during verification and immediately before/after final rename.
- Heartbeat lost while process is alive; worker is stopped and reconciled without duplicate execution.
- Pause during high-throughput transfer; checkpoint is safe and resume revalidates source/destination.
- Cancel while queued, transferring and finalising; no false cancelled/completed state.
- Browser closes and reconnects; engine job continues and snapshot reflects authoritative state.
- SQLite busy/locked/unavailable during progress, command and finalisation; no false acknowledgement.
- Two jobs target same destination; conflict and per-host policies prevent unsafe races.
- Shutdown with active workers; graceful and forced paths both recover safely.
- Large files and slow servers; memory/buffer usage remains bounded and progress checkpoints do not overwhelm SQLite.

**Open decisions:** IPC transport and authentication per OS; exact lease/heartbeat/grace defaults; whether the worker resolves secrets directly or through a brokered engine IPC call; durability level for local file checkpoints; precise retry thresholds; and the safest atomic-replacement strategy for each protocol/server. These require prototype and failure-injection evidence. No worker implementation or test result is claimed by this design.



#### 2.5C Remaining HTTP route contracts — lifecycle, trust, files, settings and operations (2026-12-02)

**Status:** IN PROGRESS — route-level design proposal extending §2.5A. These contracts are not an OpenAPI document and are not implemented or tested. All routes are under /api/v1. Owner identity is always derived from the authenticated session. Engine-administration routes require a separate trusted-administration capability and are not exposed to an ordinary PWA session.

##### 1. Route inventory and access classes

| Method and route | Purpose | Access / result |
|---|---|---|
| POST /auth/setup | Create the first owner during protected first-run setup | One-time setup capability; 201 |
| POST /auth/login | Authenticate owner and issue session cookie | Public but rate-limited; 200 |
| POST /auth/logout | Revoke current session | Authenticated + CSRF; 204 |
| GET /auth/session | Return safe current-session and owner status | Authenticated; 200 |
| POST /auth/session/rotate | Rotate current session credentials | Authenticated + CSRF; 200 |
| POST /auth/password/change | Change owner password and revoke other sessions | Authenticated + CSRF + recent re-authentication; 204 |
| GET /connections | List connection profiles | Owner; paginated |
| POST /connections | Create profile and credential | Owner + CSRF + idempotency; 201 |
| GET /connections/{id} | Read safe profile details | Owner; 200 |
| PATCH /connections/{id} | Update non-secret profile fields | Owner + CSRF + If-Match; 200 |
| DELETE /connections/{id} | Disable/remove profile when safe | Owner + CSRF + If-Match; 204 |
| POST /connections/{id}/test | Test network, protocol and authentication | Owner + CSRF + idempotency; 202 job resource |
| GET /connections/{id}/trust | Read host-trust summary | Owner; 200 |
| POST /connections/{id}/trust/ssh-host-key | Add or replace explicitly reviewed SSH host key | Owner + recent re-authentication; 201 |
| DELETE /connections/{id}/trust/ssh-host-key/{fingerprint} | Remove a trusted SSH host key | Owner + recent re-authentication; 204 |
| GET /files/roots | List registered local roots and permissions | Owner; 200 |
| POST /files/roots | Register a local root through trusted engine-side selection | Trusted local administration; 201 |
| PATCH /files/roots/{id} | Rename, change permissions or disable root | Trusted local administration + If-Match; 200 |
| DELETE /files/roots/{id} | Disable/remove an unused root | Trusted local administration; 204 |
| GET /files/local/{root_id} | Browse within a registered local root | Owner + root read permission; 200 |
| GET /files/remote/{connection_id} | Browse a remote directory | Owner + connection; 200 |
| POST /files/operations | Create directory, rename or delete a file/directory | Owner + CSRF + idempotency; 202 |
| GET /files/operations/{id} | Read operation result/status | Owner; 200 |
| GET /transfers | List jobs with bounded filters and pagination | Owner; 200 |
| GET /transfers/{id} | Read one job and safe attempt summary | Owner; 200 |
| GET /transfers/{id}/attempts | List attempt history | Owner; 200 |
| GET /transfers/{id}/events | Read bounded durable job history | Owner; 200 |
| GET /settings | Read allow-listed owner preferences | Owner; 200 |
| PATCH /settings | Update allow-listed owner preferences | Owner + CSRF + If-Match; 200 |
| GET /engine/health | Read minimal readiness/liveness | Local trusted probe or authenticated owner with reduced fields; 200/503 |
| GET /engine/status | Read safe engine status and capacity summary | Owner; 200 |
| GET /diagnostics | Read bounded redacted diagnostic records | Owner; 200 |
| POST /diagnostics/bundle | Request a redacted support bundle | Owner + CSRF + idempotency; 202 |
| GET /diagnostics/bundle/{id} | Read bundle status or download through a short-lived authorised response | Owner; 200/202 |
| GET /events | WebSocket event stream | Authenticated session; see §2.6 |

##### 2. Authentication and first-run lifecycle

**First-run setup — POST /auth/setup**

The setup route is enabled only while no owner exists and only through a short-lived setup capability delivered by a trusted local channel or deployment bootstrap process. It is not a public registration endpoint.

Request fields: owner display label (optional), password, and one-time setup proof. Password policy is enforced server-side, with bounded length and breached/common-password checks where feasible. The proof is single-use, expires, is rate-limited and is consumed atomically with owner creation. The response contains only owner ID, safe account metadata and a newly issued session cookie. The proof and password are never echoed or logged. Once the owner exists, setup returns 404 or 409 without revealing account details.

**Login — POST /auth/login**

Request: username/owner identifier if the selected single-owner UX requires it, password, and optional client display metadata. For the one-owner deployment, avoid exposing account enumeration; generic authentication failure response for unknown owner and wrong password. Apply IP/local-peer and account-level rate limits, bounded password-hash work, and delay/backoff. Successful response sets an opaque random session cookie with the approved HttpOnly, Secure where supported, SameSite and path attributes. JSON contains safe session expiry metadata only, never the cookie value.

**Session read — GET /auth/session**

Returns owner display metadata, session creation/last activity/expiry, authentication strength and required re-authentication state. It does not return token hashes, session IDs usable as credentials or password metadata that assists guessing.

**Rotation — POST /auth/session/rotate**

Requires valid current session and CSRF protection. Rotate token material atomically, invalidate the old token, and apply a short overlap only if required to avoid concurrent-request races; any overlap must be one-time and bounded. Detect reuse of a rotated token and revoke the affected session family. Return a replacement cookie and safe expiry metadata.

**Password change — POST /auth/password/change**

Request: current password, new password and expected account version. Require recent re-authentication, CSRF and rate limits. Hash using the selected password-hashing policy. On success revoke all other sessions and rotate the current session. Password change does not change or reveal stored connection credentials. Return 204.

Logout revokes the current server-side session before clearing the browser cookie. Logout-all, if exposed, is a separate POST /auth/sessions/revoke-all route requiring recent re-authentication and returns 204; all active WebSocket sessions are closed.

##### 3. Connection lifecycle, testing and SSH trust

Connection create/update follows §2.5A. Secret replacement is a dedicated operation: POST /connections/{id}/credential with an authenticated TLS request, CSRF, recent re-authentication and idempotency key. The request identifies the authentication method and supplies the new secret or key material once. The provider stores it; the API returns only secret_configured, credential_updated_at and a safe provider-availability status. A failed replacement preserves the prior credential. DELETE /connections/{id}/credential removes the provider entry only after checking active attempts and confirming the user's intent.

**Connection test — POST /connections/{id}/test**

Request: optional bounded timeout override and test mode (connect_only or authenticate_and_list). The engine uses the saved profile and credential reference; the client cannot override host, port, protocol, DNS result or destination policy through this route. The response is 202 with test_id and Location. GET /connection-tests/{test_id} returns state, timestamps, typed result, latency measurements and safe capability observations. It never returns raw banners, server paths, credentials or unrestricted server diagnostics. Test execution uses the same worker isolation, outbound policy and concurrency limits as transfers, but does not mutate transfer jobs.

**SSH host-key trust**

Unknown host keys are never silently accepted. A connection test may return a typed SSH_HOST_KEY_UNKNOWN result with the presented public-key algorithm, SHA-256 fingerprint and a bounded display representation. The UI must require an explicit trust decision after presenting the fingerprint and host/port context through an authenticated session. The trust-write request includes the exact fingerprint and key material returned by the engine's pending test, plus the profile version. The engine verifies that the fingerprint matches the supplied key, binds trust to the canonical host and port, and stores it in the protected trust provider. Changed keys return SSH_HOST_KEY_CHANGED and block connection until the owner explicitly reviews and replaces trust. Trust changes are audited. Never offer a one-click accept-any-key or automatic trust-on-first-use fallback.

FTP/FTPS certificate validation remains strict. Any future certificate exception workflow must be separately designed; the initial contract has no ignore-invalid-certificate flag.

##### 4. Local filesystem roots and file operations

A filesystem root is a capability boundary, not merely a shortcut. The ordinary remote PWA must not be able to submit an arbitrary server absolute path to register a root. Root registration is performed through a trusted local engine UI/OS picker or a separately authenticated administration channel that can prove local operator intent.

GET /files/roots returns root ID, display name, enabled state, allowed operations and a coarse availability state. It does not reveal resolved absolute paths by default. A trusted local administrator may request a path display for that root only where the platform permits and the operator is authorised.

POST /files/operations uses a discriminated request body:

- create_directory: root_id, parent_relative_path, new_name;
- rename: root_id, source_relative_path, destination_parent_relative_path, new_name, expected_source_identity;
- delete: root_id, target_relative_path, expected_target_identity, recursive=false.

All paths are relative to the root and pass the same descriptor-relative/no-follow boundary checks as browsing and transfer staging. Names reject separators, dot segments, reserved device names where applicable, invalid encoding and platform-specific forbidden forms. Rename cannot cross roots in v1. Recursive delete is not available in the initial contract. Delete and overwrite-like actions require expected identity/version to reduce time-of-check/time-of-use races. Operations are durably queued and return 202; the operation resource reports completed, failed or needs_attention with a typed safe result. A retry must revalidate the target and must not repeat an ambiguous delete/rename blindly.

Remote file mutations are not exposed through this generic local file-operation route. Remote create/rename/delete require a separate adapter-capability-aware contract and explicit confirmation; they remain out of scope for the initial route set.

##### 5. Transfer read, history and retention routes

GET /transfers supports only allow-listed filters: state, direction, connection_id, created_after, created_before and bounded text search over safe display names. Pagination is stable and owner-scoped. Sort keys are allow-listed; no arbitrary SQL/order expressions. GET /transfers/{id} returns the safe resource defined in §2.5A and an ETag/state_version.

GET /transfers/{id}/attempts returns attempt number, lifecycle timestamps, terminal category, confirmed byte totals, verification result and redacted failure. Lease tokens, worker process internals, local absolute paths, credential references and private IPC data are excluded.

GET /transfers/{id}/events returns bounded, ordered, schema-versioned history with an opaque cursor. Event payloads are allow-listed and secret-free. Retention expiry is explicit: if a cursor predates retained history, return 410 EVENT_HISTORY_EXPIRED with a current snapshot URL or instruction to fetch the job resource. History deletion/compaction must never remove the current job state or records needed for active recovery.

##### 6. Settings and engine operations

GET/PATCH /settings exposes only documented owner preferences such as theme, layout density, default conflict choice, confirmation preferences, transfer display units and notification preferences. PATCH rejects unknown keys and validates each value; use If-Match/version to prevent lost updates. Security policy, filesystem roots, bind address, TLS, outbound network policy, worker limits and service identity are not ordinary preferences.

GET /engine/status returns engine version, uptime, readiness, active/queued worker counts, configured concurrency ceilings, storage health and feature capabilities. It excludes process command lines, environment variables, secret-provider identifiers, absolute storage paths and network interface inventory.

GET /engine/health has minimal liveness and readiness modes. Liveness indicates the process can respond; readiness additionally checks database availability, migration compatibility and required core services. A failing dependency returns 503 with stable component codes, not sensitive details. Do not expose unauthenticated detailed health remotely.

Diagnostics are redacted, bounded and paginated. A support bundle is generated asynchronously, excludes database contents and secrets by default, applies path/user-data redaction, records its own audit event and expires automatically. Bundle download uses an owner-authorised short-lived response; never return a permanent public URL. The bundle manifest lists included categories and redaction policy.

##### 7. Common mutation and concurrency rules

- Every state-changing cookie-authenticated route requires CSRF validation and strict Origin/Host checks. SameSite cookies are defence in depth, not a replacement.
- All create/command operations use Idempotency-Key where retry could duplicate effects. A replay with the same body returns the original result; a different body returns 409.
- Updates require If-Match or expected_version. Return 412 PRECONDITION_FAILED for a missing required If-Match header where HTTP conditional semantics are used, and 409 VERSION_CONFLICT for a supplied stale version.
- Deletes are soft/disable operations where retained history or active jobs reference the resource. Physical deletion is a controlled lifecycle operation.
- Long-running tests, diagnostics and file operations return 202 plus a resource URL; the request handler never waits for network transfer or unbounded filesystem work.
- All list endpoints enforce maximum page size, query length, date range and response size. All payloads have configured byte limits.
- Rate limits apply separately to login/setup, credential mutation, connection tests, file mutations, diagnostics and general API traffic.
- Error bodies use the common §2.5A envelope and stable domain codes. Never reflect passwords, key material, raw remote paths, server banners or exception strings.

##### 8. Route-level acceptance checklist

- Setup succeeds once only; concurrent setup requests cannot create two owners; expired/replayed setup proof fails.
- Login is generic for wrong password/unknown owner, rate-limited and does not leak session tokens in JSON, URLs or logs.
- Session rotation rejects old tokens and detects reuse; password change revokes other sessions and closes their WebSockets.
- Connection test cannot override a saved host or bypass DNS/address policy; test jobs obey worker limits and return safe typed results.
- Unknown/changed SSH host keys block access until explicit fingerprint review; trust is host/port-bound and audited.
- Credential replacement failure preserves the previous usable credential; delete/revoke cannot race an active transfer into secret loss.
- Root registration is unavailable to an ordinary remote PWA session; every local browse/mutation is constrained to registered root permissions.
- Rename/delete identity races fail safely; recursive delete is rejected in v1.
- Transfer history pagination is stable; expired event cursors require snapshot recovery; retention never removes active recovery evidence.
- Settings reject unknown/security-sensitive keys and stale versions.
- Health and diagnostics disclose no secrets, environment values, unrestricted paths or internal topology.
- Every mutation is covered for missing CSRF, invalid Origin, wrong owner, idempotency replay, stale version, oversized payload, rate limit and engine shutdown.

**Open decisions:** exact setup bootstrap mechanism for each deployment mode; whether trusted local administration is a separate local UI or protected CLI/service interface; SSH trust provider format and rotation UX; remote file mutation scope for a later release; support-bundle export format and retention; and the final OpenAPI schema/code-generation approach. Resolve these before implementation. No route in this section is claimed to exist or to have passed tests.



#### 2.5D OpenAPI 3.1 contract baseline (2026-12-02)

**Status:** IN PROGRESS — first machine-readable API baseline committed at api/openapi.yaml. The OpenAPI 3.1 structural/reference validator passed in GitHub Actions (run 46840972638); request examples have been added. This remains a design artefact, not a generated server/client or deployed API.

The specification currently defines:
- OpenAPI 3.1 document metadata, proposed local/remote server placeholders, tags and reusable security schemes.
- Session-cookie authentication, CSRF and idempotency header schemes; local filesystem administration uses a server-verified local-pairing owner session rather than a second placeholder cookie.
- Route definitions for first-run setup, login/logout/session/password lifecycle; connection profiles, credentials and connection tests; SSH host-key trust; filesystem roots, browsing and local file operations; transfers, commands, attempts and events; preferences; engine health/status; and diagnostics.
- Shared request/response schemas, pagination, resource versions, error envelopes, typed transfer states, endpoint discriminators and asynchronous operation responses.
- Explicit descriptions for security boundaries and operations that are intentionally unavailable to ordinary remote PWA sessions.

**Important review notes before implementation:**
1. Treat the document as a contract baseline, not yet a frozen API. The remaining architectural decisions recorded in §§2.5A–2.5C and the Phase 1 gate still need closure.
2. The five high-priority security findings and four medium-priority API consistency findings now have explicit draft resolutions in §§2.5E–2.5F and `api/SECURITY-REVIEW.md`. These are design decisions, not implemented security controls.
3. Asynchronous connection tests, filesystem operations and diagnostic bundles now use the common owner-scoped `GET /operations/{operation_id}` polling resource; each corresponding `202` response returns its required `Location`. Older polling routes are deprecated aliases.
4. Protected operations document common `401`/`403` responses. Strong ETags/`If-Match`, missing-precondition `428`, stale-resource `412`, transfer-state `409` and idempotency replay/mismatch semantics are now explicit.
5. Both local and remote deployments use the same strict `__Host-tq_session` cookie profile. Desktop-local mode requires a trusted HTTPS loopback origin; there is no plain-HTTP or JavaScript-token fallback.
6. Local filesystem administration requires a server-verified local-pairing session and a native OS directory-picker handle; runtime isolation and picker tests remain mandatory.
7. The only intentionally non-standard HTTP response is the WebSocket `101` protocol upgrade. Redocly's 2xx-response warning for that endpoint is expected; do not add a fictitious 200 response merely to silence lint.
8. Generate client types only after the contract passes validation and review. Server handlers and generated clients must not silently diverge from this file.

Validation evidence: GitHub Actions run 46844765056 passed both `openapi-spec-validator 0.7.2` and Redocly CLI 1.34.5 after the common operation resource, error matrix and concurrency rules were added. GitHub Actions run 46847636269 validates the current API and event contracts and passes openapi-spec-validator 0.7.2, scripts/validate_security_contract.py and Redocly CLI 1.34.5. The sole remaining lint warning is the intentional WebSocket 101 handshake. These checks do not prove runtime security, browser cookie compatibility, endpoint behaviour or protocol interoperability. Detailed findings and required runtime tests are in `api/SECURITY-REVIEW.md`.

#### 2.5E High-priority API security decisions (2026-12-02)

**Status:** DESIGN DECISIONS RECORDED — incorporated into the current OpenAPI draft; runtime implementation and acceptance tests are not complete.

1. **Password change and session rotation**
   - Password change returns `200`, a safe owner/session summary and a replacement `Set-Cookie` header.
   - Password update, revocation of all other sessions and rotation of the current session must be one atomic application operation. A failed transaction must not leave the password changed with an unusable session or preserve other sessions.
   - The raw session token is never returned in JSON. Cookie flags and local-versus-remote transport profiles remain subject to browser/platform verification.

2. **Local filesystem administration**
   - Removed the separate placeholder `tq_local_admin` cookie. Local root administration uses the normal owner session only when the engine verifies a trusted local-pairing capability and desktop-local deployment mode.
   - A new `POST /files/roots/selection` operation asks an engine-side OS helper to display the native directory picker. The browser cannot submit an arbitrary absolute path.
   - The helper returns a short-lived, single-use, owner/session-bound opaque selection handle. Root registration exchanges that handle for an engine-controlled root record.
   - Loopback address and Origin checks are defence-in-depth, never authentication. Remote-engine deployments do not expose arbitrary remote host paths through the PWA; those roots are provisioned by the host operator.

3. **Credential payloads**
   - Connection profile creation contains no credential material. Credentials are submitted separately through the credential replacement route.
   - Password authentication uses a password-specific payload. SFTP private-key authentication uses PEM text and a separate optional passphrase; the two values are never conflated.
   - The engine validates format, key/protocol compatibility and size before replacing the old credential. Secrets go directly to the platform credential provider and never to SQLite, logs, responses, events or diagnostics. Failed replacement preserves the existing credential.

4. **Outbound destination / SSRF policy**
   - Before every outbound socket, resolve and inspect every A and AAAA answer, reject prohibited addresses, and pin an approved address for that connection attempt. Revalidate on reconnect to resist DNS rebinding.
   - Remote mode denies loopback, private, link-local, multicast, unspecified, reserved and cloud metadata destinations by default. Local mode may permit LAN destinations only through an explicit owner-approved policy.
   - FTP/FTPS passive data-channel endpoints receive the same independent validation; do not trust a server-provided PASV/EPSV endpoint. Policy rejection fails closed before connecting.

5. **First-owner setup proof**
   - First startup generates a cryptographically random 256-bit base64url proof. Persist only its hash; deliver the value once through a trusted native local launcher in desktop mode or an authenticated operator provisioning channel in remote mode.
   - Proof lifetime is five minutes. Consumption is atomic with owner creation; attempts are rate-limited and failures throttled. Never place the proof in a URL, browser storage, logs or diagnostics.
   - After the first owner is created, this setup route is permanently disabled. Recovery is a distinct operator-controlled process and must not reopen public setup.

**Implementation gate:** These decisions must be translated into server-side enforcement and automated tests before the related authentication, filesystem, credential or connection features can be marked complete. See `api/SECURITY-REVIEW.md` for negative-test scenarios. No runtime security behaviour is claimed yet.

#### 2.5F Medium-priority API consistency decisions (2026-12-02)

**Status:** DESIGN DECISIONS RECORDED — incorporated into the OpenAPI draft; runtime behaviour and acceptance tests remain outstanding.

1. **Common asynchronous operation resource**
   - Connection tests, filesystem operations and diagnostic bundle generation return `202 Accepted` with a required `Location` header.
   - Every `Location` points to owner-scoped `GET /operations/{operation_id}`, which returns operation kind, state, timestamps, optional progress, safe result and safe error data.
   - Existing file-operation and diagnostic-bundle polling paths remain deprecated compatibility aliases. New PWA clients must use the common resource.

2. **Protected-route error response matrix**
   - All protected operations document `401 Unauthorized` and `403 Forbidden` using the shared error envelope.
   - Public first-owner setup, login and minimal engine-health operations retain their own relevant public errors.
   - Domain responses remain specific: `404` for missing/hidden resources, `409` for state/idempotency/domain conflicts, `412` for stale ETags, `422` for request validation, `429` for throttling, `502` for upstream failures, `503` for readiness and `410` for expired event history.

3. **Idempotency and optimistic concurrency**
   - Idempotency keys contain at least 128 bits of cryptographic randomness, use base64url encoding, and are scoped by owner, method, canonical route and key.
   - The engine retains a request fingerprint and result for at least 24 hours. Concurrent duplicates join the same in-flight operation; later duplicates replay the original status/body/Location. Same-key/different-payload reuse returns `409 IDEMPOTENCY_KEY_REUSED`.
   - Fingerprints for secret-bearing requests use a keyed digest; plaintext credentials are never retained in idempotency records.
   - Versioned resource reads/updates use strong ETags and `If-Match`: stale validators return `412`, missing required validators return `428`, and no mutation occurs on either failure.
   - Transfer commands use `expected_state_version` as a domain guard; stale transfer state returns `409 TRANSFER_STATE_VERSION_CONFLICT`, distinct from HTTP resource preconditions.

4. **Uniform local and remote session cookie**
   - Both deployment modes use `__Host-tq_session` with `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`, no `Domain`, and server-enforced idle/absolute expiry.
   - Remote mode requires valid HTTPS. Desktop-local mode requires a trusted HTTPS loopback origin and locally trusted engine certificate. If secure origin setup fails, authentication remains unavailable; do not downgrade to HTTP or expose tokens to JavaScript.

**Implementation gate:** Add concurrency, replay, expiry, cross-owner access, conditional-update and supported-browser cookie tests before marking the corresponding API/authentication work complete. See `api/SECURITY-REVIEW.md`.

#### 2.5G Security acceptance test plan (2026-12-02)

**Status:** TEST DESIGN BASELINE COMPLETE — implementation and execution remain outstanding.

Created `tests/security/ACCEPTANCE-PLAN.md` with stable test IDs and observable pass criteria covering:
- First-owner setup proof lifecycle, login throttling, session storage/rotation, cookie flags, CSRF, Origin and WebSocket authentication.
- Local filesystem root selection, owner-bound picker handles, traversal/symlink boundaries, remote-mode isolation and OS process identity.
- Credential-provider isolation, SQLite/WAL/backup exclusion, logging/diagnostic redaction, private-key parsing and atomic replacement.
- DNS answer validation, IP pinning, DNS rebinding, prohibited IPv4/IPv6 ranges, LAN opt-in, FTP passive/active data channels, TLS and SSH host-key verification.
- Idempotency races/replay, ETag preconditions, transfer state versions, common async operation polling and safe results.

The plan defines an isolated test harness using temporary databases/filesystems, fake clocks and DNS, recording socket connectors, credential-provider fakes, disposable local protocol servers and browser automation. A separate static contract guard now runs in CI as scripts/validate_security_contract.py; it checks the OpenAPI invariants but is not a runtime security test. The backend test framework remains open until the implementation language/runtime is frozen.

**Security gate:** No security implementation or passing acceptance test is claimed. The tests must be implemented against the real engine, run in CI and pass before authentication, filesystem or connection security can be marked complete.

#### 2.6 WebSocket event contract (2026-12-02)

**Status:** DETAILED DESIGN BASELINE — protocol, synchronization and recovery rules are documented in `api/EVENTS.md`; static contract checks pass in CI run 46848756765; no WebSocket server/client implementation or runtime tests are claimed.

- Endpoint: same-origin GET /api/v1/events, cookie-authenticated with the `__Host-tq_session` session and exact Origin/Host validation.
- Negotiated subprotocol: `transferiq.v1`. No tokens or credentials in query strings or subprotocol values.
- Event envelope: schema version, unique event ID, owner-scoped durable cursor (null for ephemeral events), durability class, event type, UTC timestamp, resource identity/version and an allow-listed payload.
- Initial event types: engine.status, connection.status, transfer.created, transfer.state_changed, transfer.progress, transfer.completed, transfer.failed and diagnostic.notice.
- Initial synchronization uses a server-issued snapshot barrier cursor. The client fetches authoritative REST snapshots, acknowledges snapshot completion, then receives durable events after the barrier.
- Reconnect replays retained durable events after the last applied cursor. Expired cursors require a full snapshot resynchronization. Resource versions make duplicates safe; ephemeral progress is not replayed.
- Durable event records and state changes commit atomically; publication occurs only after commit. The event publisher must retry after failure and must not silently drop durable events.
- Progress events are ephemeral, bounded and coalesced. Backpressure drops/coalesces progress first; durable events are replayed or the connection is forced to resynchronize.
- Session expiry/revocation closes the socket. Heartbeats, size limits, subscription filters, close codes and redaction rules are specified in api/EVENTS.md.
- No transfer/file/connection mutation commands are accepted over WebSocket; all mutations remain on the authenticated REST API.
- Required acceptance tests EVT-01–EVT-12 cover handshake, owner isolation, commit-before-publish, snapshot barriers, replay, backpressure and payload redaction.

**Data-model alignment:** §§2.7A–2.7B now define owners.event_sequence, the canonical engine_events log, transfer-specific job_events index and transactional event_outbox. Durable cursor allocation is atomic with resource state changes; the cursor is owner-bound and HMAC-authenticated. Migration, retention, restart and replay tests remain outstanding.

#### 2.7 Data ownership and transaction boundaries

Keep the existing proposed entities, with these relationships and rules:

- One engine deployment has one owner in v1.0. Owner ID is derived from the authenticated session, not trusted from request bodies.
- A connection belongs to the owner and stores only non-secret configuration plus an opaque credential reference.
- A transfer job belongs to the owner and references its source/destination, connection, current attempt and state/version.
- A transfer attempt records one execution attempt, worker lease history, start/end, confirmed progress, verification/finalisation outcome and redacted failure.
- History is derived from durable job/attempt/connection events with agreed retention; deletion must not break active-job recovery.
- Settings are owner-scoped unless explicitly classified as engine deployment configuration.
- Sessions store only token hashes and lifecycle metadata. Secret-store records are separate from SQLite.
- Use foreign keys and constraints. State transition + version + audit metadata commit atomically. Worker progress is version/lease checked.
- Do not introduce a separate event-sourcing platform or message broker for v1 without measured need. SQLite plus transactional event records/outbox-style publication is the simpler candidate. The WebSocket contract in api/EVENTS.md now requires a durable owner-scoped stream cursor; reconcile the logical tables and migration before implementation.


#### 2.7A SQLite persistence schema — entities, constraints and migrations (2026-12-02)

**Status:** IN PROGRESS — logical schema proposal. This is a design specification, not an applied migration or tested database. SQLite is the v1 persistence candidate for a single engine host. It is not a shared multi-host database and its WAL database must remain on a supported local filesystem.

##### 1. Storage principles

- One engine deployment owns one SQLite database. A database file is never shared by multiple engine hosts over a network filesystem.
- Use SQLite foreign keys on every connection, WAL mode where supported, a deliberate synchronous/durability setting, bounded busy timeout and short write transactions. Verify actual settings at startup and expose safe diagnostics.
- Store UTC timestamps in one consistent representation (integer Unix milliseconds is the proposed canonical storage form); convert to RFC3339 UTC at the API boundary. Never compare locale-formatted timestamps.
- Use opaque random text IDs for externally addressable records. Do not expose sequential SQLite row IDs as API identifiers.
- Store enums as constrained text values with explicit application/schema versioning. Do not use SQLite ENUM assumptions.
- Store paths as root IDs plus validated relative paths, never as arbitrary client-supplied absolute paths.
- Store credential references as opaque provider/key identifiers only. Passwords, private keys, passphrases and session/lease raw tokens are never stored in ordinary tables.
- Add `created_at`, `updated_at` and, where mutable concurrency matters, integer `version` fields. Use optimistic version checks for API commands and state changes.
- Prefer restrictive foreign keys and explicit deletion workflows. Do not cascade-delete active jobs, attempts, audit evidence or credentials as an incidental side effect of deleting a connection.

##### 2. Proposed tables

The table list below is the v1 logical baseline. Exact SQL types, ID lengths and constraints must be fixed in the first migration review.

| Table | Key fields | Purpose and rules |
|---|---|---|
| `schema_migrations` | `version` PK, unique `name`, lowercase SHA-256 `checksum`, `applied_at`, `engine_version` | Ordered immutable migration ledger; exact filename/checksum validation and forward-only upgrades |
| `engine_metadata` | `key` PK, `value`, `updated_at` | Engine instance/deployment metadata and recovery markers; no secrets |
| `owners` | `owner_id` PK, `password_hash`, `created_at`, `updated_at`, `version`, `event_sequence` | Single owner identity; store only a slow password hash and account lifecycle metadata plus the last committed durable event sequence |
| `sessions` | `session_id` PK, `owner_id` FK, `token_hash` UNIQUE, `created_at`, `last_seen_at`, `idle_expires_at`, `absolute_expires_at`, `revoked_at`, `rotated_from_session_id` | Session lifecycle; never store raw cookie/bearer tokens |
| `connection_profiles` | `connection_id` PK, `owner_id` FK, `name`, `protocol`, `host`, `port`, `username`, `credential_ref`, `host_trust_ref`, `settings_json`, `created_at`, `updated_at`, `version`, `deleted_at` | Non-secret FTP/explicit-FTPS/SFTP settings; secrets and SSH trust material live in their dedicated providers |
| `filesystem_roots` | `root_id` PK, `owner_id` FK, `display_name`, `engine_path_ref`, `permissions`, `created_at`, `updated_at`, `version`, `disabled_at` | Registered local roots; sensitive resolved OS paths are engine-controlled and must not be exposed unnecessarily |
| `transfer_jobs` | `job_id` PK, `owner_id` FK, `source_kind`, `source_root_id` FK nullable, `source_connection_id` FK nullable, `source_relative_path`, `destination_kind`, `destination_root_id` FK nullable, `destination_connection_id` FK nullable, `destination_relative_path`, `direction`, `conflict_policy`, `verification_policy`, `state`, `state_reason`, `state_version`, `current_attempt_id` nullable, `created_at`, `updated_at`, `completed_at`, `deleted_at` | Durable user intent and current summary; must not contain passwords, lease tokens or transient worker state |
| `transfer_attempts` | `attempt_id` PK, `job_id` FK, `attempt_number`, `state`, `started_at`, `ended_at`, `bytes_confirmed`, `bytes_read`, `bytes_written`, `total_bytes`, `source_identity_json`, `staging_identity_json`, `verification_json`, `finalisation_json`, `failure_code`, `failure_detail_redacted`, `created_at` | Immutable attempt history except bounded progress/checkpoint summary updates; unique attempt number per job |
| `worker_leases` | `lease_id` PK, `job_id` FK, `attempt_id` FK, `worker_id`, `generation`, `token_hash`, `issued_at`, `expires_at`, `last_heartbeat_at`, `released_at`, `revoked_at`, `release_reason` | Lease/fencing history; raw token exists only in protected worker IPC memory; at most one current lease per job |
| `transfer_checkpoints` | `checkpoint_id` PK, `job_id` FK, `attempt_id` FK, `lease_id` FK, `sequence`, `confirmed_offset`, `source_identity_json`, `staging_identity_json`, `resume_capability`, `created_at` | Append-only safe recovery points; checkpoint is evidence, not an unconditional promise that a remote server supports resume |
| `job_commands` | `command_id` PK, `job_id` FK, `owner_id` FK, `command_type`, `idempotency_key`, `expected_state_version`, `status`, `requested_at`, `acknowledged_at`, `result_code`, `result_detail_redacted` | Durable pause/resume/cancel/retry/conflict commands; unique idempotency key within owner/operation scope |
| `engine_events` | `event_id` PK, `owner_id` FK, `stream_sequence`, `schema_version`, `event_type`, `resource_type`, `resource_id`, `resource_version`, `payload_json`, `occurred_at`, `created_at` | Canonical durable owner-scoped event log. Unique (`owner_id`, `stream_sequence`); sequence is allocated transactionally from `owners.event_sequence` and remains monotonic across engine restarts. Cursor is an opaque, owner-bound encoding of this sequence. |
| `job_events` | `event_id` PK/FK to `engine_events`, `job_id` FK, `attempt_id` nullable FK, `job_sequence` | Transfer-specific ordered index over canonical engine events; unique (`job_id`, `job_sequence`). Event payload is not duplicated. |
| `event_outbox` | `outbox_id` PK, `event_id` UNIQUE FK to `engine_events`, `published_at`, `attempt_count`, `next_attempt_at` | Transactional publication queue; durable event and resource state commit together, publisher retries without losing committed state. Retain engine event-log rows for the replay-history window; published queue rows may be retired after acknowledgement. |
| `api_idempotency` | `owner_id` FK, `scope`, `idempotency_key`, `request_hash`, `response_status`, `response_body`, `resource_id`, `created_at`, `expires_at` | Prevent duplicate create/command effects after client retries; reject key reuse with a different request hash |
| `audit_events` | `audit_id` PK, `owner_id` nullable FK, `actor_type`, `action`, `resource_type`, `resource_id`, `outcome`, `redacted_detail_json`, `created_at` | Security-sensitive actions and administrative changes; append-only to application roles |
| `owner_settings` | `owner_id` FK, `setting_key`, `value_json`, `updated_at`, `version` | Owner preferences; allowlisted keys and validated values only |
| `engine_settings` | `setting_key` PK, `value_json`, `updated_at`, `version` | Deployment/operational settings distinct from owner preferences; secrets excluded |

**Durable event cursor allocation:** Within the same short SQLite write transaction as a resource state/version change, increment the owner's stream sequence in engine metadata, insert the canonical engine_events row and its event_outbox row, and update the resource. A rollback must leave no visible event or sequence gap. The publisher reads committed outbox rows only. The owner-scoped cursor remains stable across restarts; retention cleanup advances a recorded replay floor so clients with older cursors receive a full snapshot resynchronization. Progress-only events are ephemeral and are not inserted into engine_events.

**Event transaction rule:** Begin a short SQLite write transaction, increment owners.event_sequence for the authenticated owner, read the new value, update the resource state/version, insert engine_events with that stream_sequence, insert job_events when the event belongs to a transfer, and insert event_outbox. Commit all of these together. Any failure rolls back the sequence increment and every associated write. The durable cursor is derived from the owner scope and committed stream_sequence; the API returns an opaque owner-bound cursor, not the raw database key.

**Nullable endpoint rule:** each source/destination endpoint must have exactly one valid representation for its kind: local endpoint references a registered root and relative path; remote endpoint references a connection and remote path. Enforce this in application validation and, where practical, SQLite CHECK constraints. Do not permit both or neither. The same endpoint may not be inferred from an untrusted absolute path.

**Connection deletion:** use soft deletion/disablement while referenced by active jobs or retained history. A connection may be permanently removed only after active jobs are stopped/reassigned and its credential/trust references are safely retired. Historical attempts retain a non-secret connection snapshot sufficient for audit, not the live secret.

##### 3. Constraints and indexes

Required uniqueness and integrity rules:

- Unique `sessions.token_hash`; index active sessions by owner and expiry.
- Unique `transfer_attempts(job_id, attempt_number)`.
- Unique `worker_leases(job_id, generation)`; index active leases by expiry and worker ID. Enforce at most one unreleased/unrevoked lease per job using a partial unique index where supported, plus transactional claim logic.
- Unique `transfer_checkpoints(attempt_id, sequence)`; index latest checkpoint by attempt and descending sequence.
- Unique `job_events(job_id, job_sequence)`; each job-event row carries `owner_id` and uses composite foreign keys to prove that its canonical `engine_events` row and `transfer_jobs` row belong to the same owner. The database rejects cross-owner event attachment even if an application query omits an ownership check.
- Unique `job_commands(owner_id, command_type, idempotency_key)` or a clearly defined owner/scope/key tuple; document command key retention.
- Unique `api_idempotency(owner_id, scope, idempotency_key)`.
- Index `transfer_jobs(owner_id, state, updated_at)`, `transfer_jobs(state, created_at)`, and `transfer_jobs(current_attempt_id)`.
- Index attempts by `job_id, attempt_number`; audit by `created_at` and `resource_type, resource_id`; outbox by `published_at, next_attempt_at`.
- Foreign-key indexes for every frequently joined FK. Add CHECK constraints for non-negative byte counts, valid direction/protocol/state values, timestamp ordering where feasible and valid boolean representations.
- All owner-scoped queries include owner ID even when the resource ID is globally random. Random IDs are not authorisation.

##### 4. Transaction boundaries

Keep every transaction short; never hold a database transaction while performing network I/O, hashing a large file, waiting for a worker or streaming bytes.

| Operation | Atomic database work |
|---|---|
| Create connection | Validate owner and protocol; insert profile and audit event; credential provider write is coordinated as a separate operation with compensating cleanup if DB commit fails |
| Create transfer | Validate endpoints/policies; insert job, initial event and idempotency response in one transaction |
| Claim job | Conditional claim, attempt creation, lease generation/token hash, state/version update and event/outbox insert in one transaction |
| Worker progress | Validate lease/generation/sequence; update attempt/job summary and append checkpoint/event only at checkpoint cadence |
| Pause/cancel | Persist command and state intent plus event/outbox before dispatching IPC |
| Worker acknowledgement | Validate current lease; update command, attempt and job state; append event/outbox atomically |
| Finalisation intent | Persist intent/state and event before external rename/commit |
| Completion | After external outcome is independently checked, commit final state, attempt evidence, event and outbox atomically |
| Session rotation/revocation | Insert/revoke session rows and audit event atomically |
| Delete connection/root | Check references and active jobs, soft-delete/disable and audit; provider cleanup follows with reconciliation for orphaned secrets |

External credential stores and remote filesystems cannot participate in a SQLite transaction. Use explicit compensating actions and reconciliation records; never pretend these operations are atomic across systems.

##### 5. State, event and history retention

- `transfer_jobs` is the current queryable summary; `transfer_attempts` and `job_events` preserve execution history.
- State transitions append an event in the same transaction as the state/version update. Event sequence is monotonic per job and allocated under that transaction.
- The outbox publisher may deliver more than once. Consumers deduplicate by event ID; publication is at-least-once, not exactly-once.
- Do not publish an event before its transaction commits. If publication fails, retry from the outbox.
- Keep active jobs, unresolved attention cases, active leases, required checkpoints and unpublished outbox rows regardless of age.
- Proposed retention baseline remains provisional: completed job/attempt detail 90 days; audit events 180 days; outbox rows removed only after confirmed publication and safety window; checkpoints compacted only after terminal state and retention policy permits. User must be able to configure retention within safe minimums.
- Delete/compact history in bounded batches to avoid long write locks. Back up before destructive retention migrations or large compaction.
- Do not store full directory listings, file contents, transfer payloads or secrets in event JSON.

##### 6. Migration and startup policy

1. First database creation applies the ordered baseline migration in a transaction where SQLite supports the operation.
2. Each migration has a monotonically increasing version and checksum. Record it only after successful application.
3. Startup obtains the engine's exclusive migration lock, reads the migration ledger and applies pending migrations before accepting API traffic or scheduling workers.
4. Before a destructive or non-trivial upgrade, create and verify a SQLite online backup. Backup metadata records database schema version and engine version.
5. If the database schema is newer than the running engine, stop safely; never attempt a downgrade or silently ignore unknown columns.
6. If a migration fails, roll back where transactional, preserve the pre-upgrade backup, stop startup and provide actionable diagnostics without leaking data.
7. Migrations must be forward-only in production. Rollback means restore a verified backup or ship a corrective forward migration.
8. Test migrations from an empty database and every supported prior schema version, including interrupted upgrade and restore.
9. Run integrity and foreign-key checks during controlled diagnostics/maintenance; do not run expensive full checks on every ordinary request.
10. Schema changes must include migration tests, data-preservation tests and documented backup/restore compatibility.

##### 7. Backup and restore model

- Prefer SQLite's online backup API for live snapshots. It reads a consistent database snapshot while allowing source readers and writers to continue; incremental backup can bound I/O. VACUUM INTO is an acceptable alternative when a compact, consistent snapshot is useful, but it requires sufficient free space and interrupted output may be incomplete.
- Never copy only the main database file while WAL writes are active. A raw file-level copy is permitted only after all database connections are cleanly closed and journal state is settled; otherwise committed data may remain in the WAL sidecar.
- Write backups to a new, access-restricted temporary destination; finish the backup successfully, close it, then validate it independently with PRAGMA integrity_check, PRAGMA foreign_key_check, expected migration version/checksum and required metadata. Only then atomically promote it to the verified-backup name on the same filesystem.
- Maintain a backup manifest containing creation time, engine version, schema version, migration checksums, backup method, database byte size and a cryptographic digest. Keep manifest and backup free of raw credentials, session tokens and worker lease tokens.
- Back up the SQLite database and secret-store material separately. A database backup without the corresponding recoverable credential provider may restore profiles whose credentials are unavailable; surface these as requiring credential repair.
- Encrypt backups at rest, restrict access and verify backup integrity on a schedule. Protect the encryption key separately from the backup medium; never include secrets in backup filenames or logs.
- Restore sequence: stop engine/workers and prevent concurrent database access; restore into a staging path; validate the backup manifest, digest, schema/migration checksums, integrity_check and foreign_key_check; atomically replace the live database only after validation; restore or reconnect the secret provider; revoke all prior sessions; fence all old worker leases; reconcile in-flight jobs and finalisation intents; then resume scheduling.
- Never replay old worker leases after restore. Generate a new engine instance identity and new lease generations.
- Provisional recovery objectives remain RPO based on last verified backup and RTO target of four hours; validate with timed restore drills before making commitments.

##### 8. Required schema and recovery tests

- Fresh database creation and migration ledger checksum validation.
- Upgrade from every supported schema version; interrupted migration and backup restore.
- Foreign-key enforcement on every connection; composite owner-scoped event/job relationships reject attaching another owner's event to a job.
- Two schedulers concurrently claiming one job; partial unique lease constraint and transaction prevent double ownership.
- Duplicate idempotency key with same request returns the original result; different request hash is rejected.
- State transition, event and outbox insert commit or roll back together.
- Crash between finalisation intent, filesystem rename and completion transaction; reconciliation produces correct outcome.
- Worker lease expiry/reassignment rejects stale generation progress.
- WAL-mode online backup during concurrent reads/writes, plus VACUUM INTO snapshot validation where supported; prove committed transactions are present in the snapshot and uncommitted transactions are absent.
- Reject truncated/corrupt backups, manifest digest mismatch, migration checksum mismatch and foreign-key violations without replacing the live database; test atomic promotion and recovery after interruption.
- Restore with active/expired leases, old sessions, missing credential-provider material and in-flight finalisation intents; verify old leases cannot resume and jobs are reconciled before scheduling.
- Retention compaction never deletes active jobs, unresolved attention cases or unpublished events.
- Database busy/locked/full/read-only/corrupt conditions fail safely with bounded retries and diagnostics.
- Secret references remain opaque; deleting/replacing credentials and restoring a DB without provider backup are handled explicitly.

**Detailed failure-injection specification:** `tests/security/ACCEPTANCE-PLAN.md` §7 now defines MIG-01–MIG-20, BAK-01–BAK-12 and RST-01–RST-13. Coverage includes exact migration-byte hashing and manifest tampering; unknown/newer/gapped schema versions; concurrent migration locks; DDL/ledger transaction rollback and process termination at commit boundaries; backup during WAL writes; corrupt/digest-mismatched backup rejection; atomic backup/restore promotion; session revocation; old-worker lease fencing; missing credential-provider material; in-flight transfer/finalisation reconciliation; and measured RPO/RTO. Named deterministic fault-injection checkpoints and a data-preservation invariant are required. These are planned acceptance tests, not implemented runtime tests.

**Open decisions:** JSON versus normalised columns for protocol-specific options and snapshots; outbox delivery guarantees and retention; SQLite synchronous mode and checkpoint policy per platform; encryption/key custody for backups; credential-store orphan reconciliation; and retention defaults. The online-backup and restore procedure is now specified, but backup/restore automation and failure-injection tests remain unimplemented.


#### 2.7B Baseline SQLite DDL and migration plan (2026-12-02)

**Status:** IN PROGRESS — proposed baseline migration for engineering review. The SQL below is a concrete starting point, not an applied migration. It targets SQLite 3.38+ (for built-in JSON functions) and intentionally avoids newer optional syntax where possible. The first implementation must run this DDL in a clean test database, validate every constraint and test upgrades before it is accepted.

The SQL is mirrored byte-for-byte in `database/migrations/0001_initial_schema.sql`. The schema now uses composite owner-scoped foreign keys for `job_events`: a job event must reference a canonical event and transfer job owned by the same owner. GitHub Actions run 46850342807 passed the migration mirror and isolated SQLite checks, including two-owner transfer fixtures, deferred job/attempt references, cross-owner event rejection, mismatched attempt rejection, lease pairing, single-active-lease enforcement, lease generation after release, restrictive owner deletion and transaction rollback. This is schema validation only; no production database has been created or migrated.

##### 1. Baseline migration: core schema

The initial migration is named `0001_initial_schema.sql`. IDs are opaque UUIDv4/UUIDv7 or cryptographically random URL-safe strings generated by the engine; the database does not generate public IDs. All timestamps are UTC Unix milliseconds. JSON columns contain validated, bounded, versioned JSON objects and never secrets.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE schema_migrations (
    version             INTEGER PRIMARY KEY CHECK (version > 0),
    name                TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 160),
    checksum            TEXT NOT NULL
                        CHECK (length(checksum) = 64 AND checksum NOT GLOB '*[^0-9a-f]*'),
    applied_at          INTEGER NOT NULL CHECK (applied_at > 0),
    engine_version      TEXT NOT NULL CHECK (length(engine_version) BETWEEN 1 AND 64)
);

CREATE TABLE engine_metadata (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL,
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0)
);

CREATE TABLE owners (
    owner_id            TEXT PRIMARY KEY,
    password_hash       TEXT NOT NULL,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    event_sequence      INTEGER NOT NULL DEFAULT 0 CHECK (event_sequence >= 0)
);

CREATE TABLE sessions (
    session_id          TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    token_hash          TEXT NOT NULL UNIQUE,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    last_seen_at        INTEGER NOT NULL CHECK (last_seen_at >= created_at),
    idle_expires_at     INTEGER NOT NULL CHECK (idle_expires_at >= created_at),
    absolute_expires_at INTEGER NOT NULL CHECK (absolute_expires_at >= idle_expires_at),
    revoked_at          INTEGER,
    rotated_from_session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
    CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);
CREATE INDEX idx_sessions_owner_expiry
    ON sessions(owner_id, idle_expires_at, absolute_expires_at);
CREATE INDEX idx_sessions_active
    ON sessions(owner_id, revoked_at, absolute_expires_at);

CREATE TABLE connection_profiles (
    connection_id       TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    name                TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    protocol            TEXT NOT NULL CHECK (protocol IN ('ftp', 'ftps_explicit', 'sftp')),
    host                TEXT NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
    port                INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    username            TEXT NOT NULL CHECK (length(username) BETWEEN 1 AND 512),
    authentication_method TEXT NOT NULL,
    credential_ref      TEXT,
    host_trust_ref      TEXT,
    settings_json       TEXT NOT NULL DEFAULT '{}'
                        CHECK (json_valid(settings_json) AND json_type(settings_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    deleted_at          INTEGER,
    CHECK (deleted_at IS NULL OR deleted_at >= created_at),
    UNIQUE(owner_id, connection_id)
);
CREATE INDEX idx_connections_owner_updated
    ON connection_profiles(owner_id, deleted_at, updated_at DESC);
CREATE INDEX idx_connections_host
    ON connection_profiles(owner_id, host, port);

CREATE TABLE filesystem_roots (
    root_id             TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    display_name        TEXT NOT NULL CHECK (length(display_name) BETWEEN 1 AND 120),
    engine_path_ref     TEXT NOT NULL,
    permissions_json    TEXT NOT NULL
                        CHECK (json_valid(permissions_json) AND json_type(permissions_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    disabled_at         INTEGER,
    CHECK (disabled_at IS NULL OR disabled_at >= created_at),
    UNIQUE(owner_id, display_name),
    UNIQUE(owner_id, root_id)
);
CREATE INDEX idx_roots_owner_enabled
    ON filesystem_roots(owner_id, disabled_at);

CREATE TABLE transfer_jobs (
    job_id              TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    operation           TEXT NOT NULL CHECK (operation IN ('copy')),
    source_kind         TEXT NOT NULL CHECK (source_kind IN ('local', 'remote')),
    source_root_id      TEXT REFERENCES filesystem_roots(root_id) ON DELETE RESTRICT,
    source_connection_id TEXT REFERENCES connection_profiles(connection_id) ON DELETE RESTRICT,
    source_relative_path TEXT NOT NULL,
    destination_kind    TEXT NOT NULL CHECK (destination_kind IN ('local', 'remote')),
    destination_root_id TEXT REFERENCES filesystem_roots(root_id) ON DELETE RESTRICT,
    destination_connection_id TEXT REFERENCES connection_profiles(connection_id) ON DELETE RESTRICT,
    destination_relative_path TEXT NOT NULL,
    direction           TEXT NOT NULL CHECK (direction IN ('upload', 'download')),
    conflict_policy     TEXT NOT NULL CHECK (conflict_policy IN ('ask', 'overwrite', 'skip', 'rename')),
    verification_policy TEXT NOT NULL CHECK (verification_policy IN ('none', 'size', 'checksum')),
    state               TEXT NOT NULL CHECK (state IN (
                            'QUEUED', 'VALIDATING', 'CONNECTING', 'TRANSFERRING',
                            'VERIFYING', 'FINALISING', 'COMPLETED', 'RETRY_WAIT',
                            'PAUSED', 'CANCEL_REQUESTED', 'CANCELLED', 'FAILED',
                            'NEEDS_ATTENTION'
                        )),
    state_reason        TEXT,
    state_version       INTEGER NOT NULL DEFAULT 1 CHECK (state_version > 0),
    current_attempt_id TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    updated_at          INTEGER NOT NULL CHECK (updated_at >= created_at),
    completed_at        INTEGER,
    deleted_at          INTEGER,
    UNIQUE(owner_id, job_id),
    CHECK (
        (source_kind = 'local' AND source_root_id IS NOT NULL AND source_connection_id IS NULL)
        OR
        (source_kind = 'remote' AND source_root_id IS NULL AND source_connection_id IS NOT NULL)
    ),
    CHECK (
        (destination_kind = 'local' AND destination_root_id IS NOT NULL AND destination_connection_id IS NULL)
        OR
        (destination_kind = 'remote' AND destination_root_id IS NULL AND destination_connection_id IS NOT NULL)
    ),
    CHECK (
        (direction = 'upload' AND source_kind = 'local' AND destination_kind = 'remote')
        OR
        (direction = 'download' AND source_kind = 'remote' AND destination_kind = 'local')
    ),
    CHECK (source_relative_path <> '' AND destination_relative_path <> ''),
    CHECK (completed_at IS NULL OR completed_at >= created_at),
    CHECK (deleted_at IS NULL OR deleted_at >= created_at),
    FOREIGN KEY (job_id, current_attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id)
        DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY (owner_id, source_root_id)
        REFERENCES filesystem_roots(owner_id, root_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, destination_root_id)
        REFERENCES filesystem_roots(owner_id, root_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, source_connection_id)
        REFERENCES connection_profiles(owner_id, connection_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, destination_connection_id)
        REFERENCES connection_profiles(owner_id, connection_id) ON DELETE RESTRICT
);
CREATE INDEX idx_jobs_owner_state_updated
    ON transfer_jobs(owner_id, state, updated_at DESC);
CREATE INDEX idx_jobs_state_created
    ON transfer_jobs(state, created_at);
CREATE INDEX idx_jobs_current_attempt
    ON transfer_jobs(current_attempt_id);

CREATE TABLE transfer_attempts (
    attempt_id          TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_number      INTEGER NOT NULL CHECK (attempt_number > 0),
    state               TEXT NOT NULL CHECK (state IN (
                            'VALIDATING', 'CONNECTING', 'TRANSFERRING', 'VERIFYING',
                            'FINALISING', 'COMPLETED', 'RETRY_WAIT', 'PAUSED',
                            'CANCEL_REQUESTED', 'CANCELLED', 'FAILED', 'NEEDS_ATTENTION'
                        )),
    started_at          INTEGER NOT NULL CHECK (started_at > 0),
    ended_at            INTEGER,
    bytes_confirmed     INTEGER NOT NULL DEFAULT 0 CHECK (bytes_confirmed >= 0),
    bytes_read          INTEGER NOT NULL DEFAULT 0 CHECK (bytes_read >= 0),
    bytes_written       INTEGER NOT NULL DEFAULT 0 CHECK (bytes_written >= 0),
    total_bytes         INTEGER CHECK (total_bytes IS NULL OR total_bytes >= 0),
    source_identity_json TEXT CHECK (source_identity_json IS NULL OR
                            (json_valid(source_identity_json) AND json_type(source_identity_json) = 'object')),
    staging_identity_json TEXT CHECK (staging_identity_json IS NULL OR
                            (json_valid(staging_identity_json) AND json_type(staging_identity_json) = 'object')),
    verification_json  TEXT CHECK (verification_json IS NULL OR
                            (json_valid(verification_json) AND json_type(verification_json) = 'object')),
    finalisation_json  TEXT CHECK (finalisation_json IS NULL OR
                            (json_valid(finalisation_json) AND json_type(finalisation_json) = 'object')),
    failure_code        TEXT,
    failure_detail_redacted TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(job_id, attempt_number),
    UNIQUE(job_id, attempt_id),
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX idx_attempts_job_number
    ON transfer_attempts(job_id, attempt_number DESC);

CREATE TABLE worker_leases (
    lease_id            TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_id          TEXT NOT NULL REFERENCES transfer_attempts(attempt_id) ON DELETE RESTRICT,
    worker_id           TEXT NOT NULL,
    generation          INTEGER NOT NULL CHECK (generation > 0),
    token_hash          TEXT NOT NULL,
    issued_at           INTEGER NOT NULL CHECK (issued_at > 0),
    expires_at          INTEGER NOT NULL CHECK (expires_at > issued_at),
    last_heartbeat_at   INTEGER,
    released_at         INTEGER,
    revoked_at          INTEGER,
    release_reason      TEXT,
    UNIQUE(job_id, generation),
    UNIQUE(lease_id, job_id, attempt_id),
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT,
    CHECK (last_heartbeat_at IS NULL OR last_heartbeat_at >= issued_at),
    CHECK (released_at IS NULL OR released_at >= issued_at),
    CHECK (revoked_at IS NULL OR revoked_at >= issued_at)
);
CREATE UNIQUE INDEX idx_one_current_lease_per_job
    ON worker_leases(job_id)
    WHERE released_at IS NULL AND revoked_at IS NULL;
CREATE INDEX idx_leases_expiry
    ON worker_leases(expires_at, revoked_at, released_at);
CREATE INDEX idx_leases_worker
    ON worker_leases(worker_id, released_at, revoked_at);

CREATE TABLE transfer_checkpoints (
    checkpoint_id       TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    attempt_id          TEXT NOT NULL REFERENCES transfer_attempts(attempt_id) ON DELETE RESTRICT,
    lease_id            TEXT NOT NULL REFERENCES worker_leases(lease_id) ON DELETE RESTRICT,
    sequence            INTEGER NOT NULL CHECK (sequence > 0),
    confirmed_offset    INTEGER NOT NULL CHECK (confirmed_offset >= 0),
    source_identity_json TEXT CHECK (source_identity_json IS NULL OR
                            (json_valid(source_identity_json) AND json_type(source_identity_json) = 'object')),
    staging_identity_json TEXT CHECK (staging_identity_json IS NULL OR
                            (json_valid(staging_identity_json) AND json_type(staging_identity_json) = 'object')),
    resume_capability   TEXT NOT NULL CHECK (resume_capability IN ('none', 'protocol_offset', 'verified_staging')),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(attempt_id, sequence),
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT,
    FOREIGN KEY (lease_id, job_id, attempt_id)
        REFERENCES worker_leases(lease_id, job_id, attempt_id) ON DELETE RESTRICT
);
CREATE INDEX idx_checkpoints_latest
    ON transfer_checkpoints(attempt_id, sequence DESC);

CREATE TABLE job_commands (
    command_id          TEXT PRIMARY KEY,
    job_id              TEXT NOT NULL REFERENCES transfer_jobs(job_id) ON DELETE RESTRICT,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    command_type        TEXT NOT NULL CHECK (command_type IN (
                            'pause', 'resume', 'cancel', 'retry', 'resolve_conflict'
                        )),
    idempotency_key     TEXT NOT NULL,
    expected_state_version INTEGER NOT NULL CHECK (expected_state_version > 0),
    status              TEXT NOT NULL CHECK (status IN (
                            'ACCEPTED', 'DISPATCHED', 'ACKNOWLEDGED', 'REJECTED', 'TIMED_OUT'
                        )),
    requested_at        INTEGER NOT NULL CHECK (requested_at > 0),
    acknowledged_at     INTEGER,
    result_code         TEXT,
    result_detail_redacted TEXT,
    UNIQUE(owner_id, command_type, idempotency_key),
    FOREIGN KEY (owner_id, job_id)
        REFERENCES transfer_jobs(owner_id, job_id) ON DELETE RESTRICT,
    CHECK (acknowledged_at IS NULL OR acknowledged_at >= requested_at)
);
CREATE INDEX idx_commands_job_requested
    ON job_commands(job_id, requested_at DESC);

CREATE TABLE engine_events (
    event_id            TEXT PRIMARY KEY,
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    stream_sequence     INTEGER NOT NULL CHECK (stream_sequence > 0),
    schema_version      INTEGER NOT NULL DEFAULT 1 CHECK (schema_version > 0),
    event_type          TEXT NOT NULL,
    resource_type       TEXT,
    resource_id         TEXT,
    resource_version    INTEGER,
    payload_json        TEXT NOT NULL
                        CHECK (json_valid(payload_json) AND json_type(payload_json) = 'object'),
    occurred_at         INTEGER NOT NULL CHECK (occurred_at > 0),
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    UNIQUE(owner_id, stream_sequence),
    UNIQUE(owner_id, event_id),
    CHECK (
        (resource_type IS NULL AND resource_id IS NULL AND resource_version IS NULL)
        OR
        (resource_type IS NOT NULL AND resource_id IS NOT NULL AND resource_version > 0)
    )
);
CREATE INDEX idx_engine_events_stream
    ON engine_events(owner_id, stream_sequence);
CREATE INDEX idx_engine_events_resource
    ON engine_events(owner_id, resource_type, resource_id, resource_version);

CREATE TABLE job_events (
    event_id            TEXT NOT NULL,
    owner_id            TEXT NOT NULL,
    job_id              TEXT NOT NULL,
    attempt_id          TEXT,
    job_sequence        INTEGER NOT NULL CHECK (job_sequence > 0),
    PRIMARY KEY(owner_id, event_id),
    UNIQUE(job_id, job_sequence),
    FOREIGN KEY (owner_id, event_id)
        REFERENCES engine_events(owner_id, event_id) ON DELETE RESTRICT,
    FOREIGN KEY (owner_id, job_id)
        REFERENCES transfer_jobs(owner_id, job_id) ON DELETE RESTRICT,
    FOREIGN KEY (job_id, attempt_id)
        REFERENCES transfer_attempts(job_id, attempt_id) ON DELETE RESTRICT
);
CREATE INDEX idx_job_events_job_sequence
    ON job_events(job_id, job_sequence);
CREATE INDEX idx_job_events_owner_job
    ON job_events(owner_id, job_id, job_sequence);

CREATE TABLE event_outbox (
    outbox_id           TEXT PRIMARY KEY,
    event_id            TEXT NOT NULL UNIQUE REFERENCES engine_events(event_id) ON DELETE RESTRICT,
    published_at        INTEGER,
    attempt_count       INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    next_attempt_at     INTEGER,
    created_at          INTEGER NOT NULL CHECK (created_at > 0)
);
CREATE INDEX idx_outbox_pending
    ON event_outbox(published_at, next_attempt_at, created_at);

CREATE TABLE api_idempotency (
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    scope               TEXT NOT NULL,
    idempotency_key     TEXT NOT NULL,
    request_hash        TEXT NOT NULL,
    response_status     INTEGER,
    response_body       TEXT CHECK (response_body IS NULL OR json_valid(response_body)),
    resource_id         TEXT,
    created_at          INTEGER NOT NULL CHECK (created_at > 0),
    expires_at          INTEGER NOT NULL CHECK (expires_at > created_at),
    PRIMARY KEY(owner_id, scope, idempotency_key)
);
CREATE INDEX idx_idempotency_expiry
    ON api_idempotency(expires_at);

CREATE TABLE audit_events (
    audit_id            TEXT PRIMARY KEY,
    owner_id            TEXT REFERENCES owners(owner_id) ON DELETE RESTRICT,
    actor_type          TEXT NOT NULL CHECK (actor_type IN ('owner', 'engine', 'worker', 'system')),
    action              TEXT NOT NULL,
    resource_type       TEXT,
    resource_id         TEXT,
    outcome             TEXT NOT NULL CHECK (outcome IN ('success', 'failure', 'denied')),
    redacted_detail_json TEXT NOT NULL DEFAULT '{}'
                        CHECK (json_valid(redacted_detail_json) AND json_type(redacted_detail_json) = 'object'),
    created_at          INTEGER NOT NULL CHECK (created_at > 0)
);
CREATE INDEX idx_audit_created
    ON audit_events(created_at DESC);
CREATE INDEX idx_audit_resource
    ON audit_events(resource_type, resource_id, created_at DESC);

CREATE TABLE owner_settings (
    owner_id            TEXT NOT NULL REFERENCES owners(owner_id) ON DELETE RESTRICT,
    setting_key         TEXT NOT NULL,
    value_json          TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    PRIMARY KEY(owner_id, setting_key)
);

CREATE TABLE engine_settings (
    setting_key         TEXT PRIMARY KEY,
    value_json          TEXT NOT NULL CHECK (json_valid(value_json)),
    updated_at          INTEGER NOT NULL CHECK (updated_at > 0),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version > 0)
);
```

##### 2. Required schema refinements before implementation

The DDL is intentionally strict but does not replace application-level authorisation or path validation. Before the migration is frozen, resolve these items:

- **Circular job/attempt reference:** jobs reference their current attempt and attempts reference their job. The composite deferred foreign key makes the relationship job-specific, but migration tests must prove SQLite accepts the forward reference and deferred insert/update sequence. Alternative: remove `current_attempt_id` and query the latest attempt by attempt number if the extra pointer is not worth the complexity.
- **Owner consistency:** the DDL now includes composite unique keys and foreign keys tying each job's local roots and remote connection profiles to the same owner. Repository queries must still include owner ID; database constraints supplement, not replace, authorisation.
- **Lease consistency:** the DDL ties each lease to the matching job/attempt pair and each checkpoint to the matching job/attempt/lease triple. Migration tests must prove SQLite accepts the composite references.
- **Command consistency:** the DDL ties each command's owner and job through a composite foreign key. Event attempt references are also constrained to the same job.
- **Path validation:** application validates root-relative paths and forbids traversal, NUL, separators in path segments and unsafe symlink resolution. SQL only rejects empty paths.
- **Protocol-specific settings:** validate options against protocol and authentication method in typed application schemas before storing JSON.
- **Credential references:** provider writes and SQLite commits need a compensating-action workflow and periodic orphan reconciliation.
- **JSON availability:** startup checks JSON functions and minimum SQLite version; fail safely rather than silently skipping JSON constraints.
- **Migration ledger:** migration runner calculates checksum from exact migration bytes and inserts the ledger row in the same successful migration transaction. Never edit an already-released migration; create a new migration.
- **Database connection policy:** every connection explicitly enables foreign keys, sets busy timeout and registers required pragmas. WAL/synchronous policy is configured and verified at engine startup, not assumed from a previous connection.

##### 3. Migration runner contract

1. Acquire a process-wide exclusive migration lock before opening worker activity; use a bounded SQLite busy timeout and ensure only one engine instance can migrate a database at a time. The API may expose only a minimal not-ready health response; scheduler and workers must remain stopped.
2. Open the database, enable `PRAGMA foreign_keys = ON` before beginning a transaction, and verify foreign-key enforcement, minimum SQLite version, JSON support and required journal settings.
3. For a new empty database, execute `0001_initial_schema.sql` as the bootstrap migration. That migration creates `schema_migrations`; insert its ledger row in the same transaction as the schema DDL. Do not create a separate untracked schema bootstrap path.
4. The engine ships an immutable ordered migration manifest containing each positive integer version, exact filename and expected SHA-256 checksum. Compute SHA-256 over the migration file's exact UTF-8 bytes (UTF-8 without BOM; LF line endings); the checksum is supplied by the runner and is not embedded in the SQL file, avoiding a self-referential checksum.
5. Compare the installed ledger with the manifest before applying anything: every installed version must exist in the manifest, names and checksums must match exactly, versions must be contiguous, and no duplicate or unknown migration may be present. A database version newer than the engine, a missing historical migration or any checksum/name mismatch is a hard startup failure requiring an explicit compatible engine or operator recovery; never auto-downgrade or silently rewrite the ledger.
6. Create and independently verify a pre-upgrade SQLite online backup before applying any migration to an existing database. Preserve the original database and backup if a migration fails.
7. Apply pending migrations strictly in ascending order, one migration per transaction. Execute the migration DDL and insert its `schema_migrations` row (version, filename, SHA-256, UTC Unix-millisecond applied time and engine version) in that same transaction. Commit only when both succeed; a failure rolls back both schema changes and ledger row, then stops startup.
8. After each migration, run its declared postconditions, `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. Verify the installed ledger again after the full sequence. Record the engine version that applied each migration for diagnostics; do not use it as a substitute for the migration checksum.
9. Never run destructive downgrade scripts automatically. Recovery is restore-from-verified-backup followed by a compatible engine version; forward corrective migrations are preferred.
10. Start authenticated API functionality only after schema validation. Start scheduler/workers only after application startup checks and interrupted-job/lease reconciliation complete.

##### 3A. Migration, backup and recovery component boundaries

**Status:** Proposed implementation contract; no runtime component exists yet. The following boundaries are deliberately narrow so database migration, filesystem promotion, credential recovery and worker startup cannot independently make conflicting decisions.

| Component | Sole responsibility | Must not do |
|---|---|---|
| `MigrationManifest` | Load the engine-shipped ordered manifest; validate positive contiguous versions, exact allowlisted filenames, UTF-8/LF policy and SHA-256 of exact shipped bytes | Discover and execute arbitrary files from a writable directory; rewrite historical migrations |
| `MigrationLock` | Exclude competing engine processes during migration or restore; expose owner/process identity and bounded acquisition timeout | Reclaim a lock merely because its timestamp is old |
| `DatabaseConnectionFactory` | Create configured connections with foreign keys, busy timeout, row factory and verified journal/synchronous policy | Share a connection across threads/processes or assume connection-local PRAGMAs persist |
| `MigrationRunner` | Bootstrap an empty database, compare ledger to manifest, apply one migration per transaction, verify postconditions | Start workers, perform restore swaps or silently repair ledger mismatches |
| `BackupCoordinator` | Create, validate, encrypt/verify, manifest and promote database backups; coordinate retention | Delete the last verified backup or include secrets/tokens in manifests |
| `RestoreCoordinator` | Quiesce engine activity, stage and verify candidate database, perform controlled promotion, invalidate stale authority and coordinate reconciliation | Promote an unverified candidate or independently restart workers |
| `StartupOrchestrator` | Enforce startup dependency order and publish readiness state | Mark ready based only on process liveness or a successful TCP bind |
| `WorkerSupervisor` | Stop/start workers and enforce new lease generations after recovery | Permit pre-restore worker leases or messages to regain authority |

**Manifest and migration execution**
- The manifest is packaged as immutable application data and contains only version, exact filename and expected digest. Resolve filenames beneath the packaged migration directory; reject separators, traversal, symlinks escaping that directory, duplicate names/versions and unlisted files.
- Hash the exact bytes that will be executed. The release/build process verifies UTF-8 without BOM and LF line endings; runtime must not silently normalise bytes before hashing.
- A migration is one explicit transaction containing its DDL and ledger insert. Do not use a convenience script-execution API if it implicitly commits between statements; use a transaction-aware statement execution strategy verified against SQLite's DDL behaviour.
- Existing ledger mismatch, unsupported SQLite, failed postcondition, integrity error or foreign-key error is a hard stop. Preserve the database and verified pre-upgrade backup; report a typed, redacted not-ready reason.
- A fresh database is distinguishable from a damaged or partially initialised database. Only a genuinely empty database may take the bootstrap path; an unrecognised non-empty database is not overwritten.

**Locking and database ownership**
- One process-wide engine lock serialises migration and restore. The implementation must use a cross-platform OS-backed exclusive lock primitive with a held OS handle (or a proven equivalent), not a timestamp-based lock file. The OS releases the lock on process death; diagnostic metadata may record PID, process-start token, host and operation but is not authority to steal a live lock.
- Lock acquisition is bounded and fail-closed. A second engine instance must not open workers or perform schema writes while another owns the lock. A stale metadata record can be cleaned only after exclusive lock acquisition proves no owner holds it.
- Global order: **engine migration/restore lock → quiesce workers and close database handles → filesystem promotion lock → open/validate database → release locks in reverse order**. Normal request transactions never acquire the engine lock while holding a database write transaction. Backup uses SQLite's online backup mechanism and a dedicated destination; it does not hold a long-lived application write transaction.
- Keep SQLite transactions short. Never perform network I/O, encryption of large payloads, backup copying or worker waits while holding a database write transaction. Every connection is created by the factory and explicitly configured.

**Backup creation and promotion**
1. Acquire the required backup coordination lock and allocate a unique restricted staging file in the same filesystem as the verified-backup destination.
2. Use SQLite Online Backup API from a dedicated read connection. The source may remain online for an ordinary backup; migration/restore coordination must prevent a schema transition from racing the snapshot.
3. Close the destination, flush file contents and required directory metadata using platform-appropriate durability operations, then independently reopen and validate integrity, foreign keys, migration ledger/checksums and required engine metadata.
4. Compute a cryptographic digest over the completed database and write a restricted manifest containing backup ID, timestamp, engine/schema versions, migration checksums, method, size and digest. The manifest contains no credential material.
5. Encrypt at rest through a separately managed key provider. Verify the encrypted artifact can be authenticated/decrypted and the plaintext database still passes validation before marking the backup verified.
6. Promote only a verified staging artifact using an atomic same-filesystem operation. If the platform cannot guarantee atomic replacement for the chosen path layout, retain the prior verified backup and use a versioned backup directory plus an atomic pointer/manifest update.
7. Retention runs only after a newer backup is verified and promoted. It must preserve the configured minimum number/age of verified recovery points and never remove the last verified backup.

**Restore transaction and crash journal**
- Restore is an offline engine operation. First acquire the engine lock, reject new state-changing requests, stop scheduler/workers, wait for bounded shutdown acknowledgements, fence worker leases and close every database connection. If any process still holds the database or sidecar files, abort before promotion.
- Decrypt to a restricted staging location; validate the backup manifest digest, encryption authentication, SQLite integrity, foreign keys, schema/migration compatibility and required metadata. A missing or mismatched credential-store backup is a recoverable-but-not-ready condition, not a reason to invent credentials.
- Use a durable, checksummed restore journal outside the database being replaced. Journal writes use temp-write, flush, atomic rename and directory flush where supported. It records operation ID, candidate identity/digest, prior live identity, phase and timestamps only—never secrets. The journal is recovery metadata, not a source of application truth.
- Proposed journal states: `PREPARED` → `CANDIDATE_VERIFIED` → `QUIESCED` → `SWAP_STARTED` → `LIVE_REOPENED` → `RECONCILED` → `COMPLETE`. Every transition is durable before the next irreversible action. Startup examines the journal under the engine lock and deterministically resumes validation/rollback; it never assumes a swap completed merely because a rename was attempted.
- **Platform constraint:** SQLite database, WAL and SHM files must be treated as one coordinated state. Do not rename/replace the main file while any connection is open. Windows may prevent replacement while handles remain open; POSIX rename semantics do not remove the need to close handles and settle sidecars. The first implementation must test same-volume atomic operations on Windows, Linux and macOS. A versioned database directory with an atomically switched active pointer is the leading portable option to prototype, but is not approved until crash-consistency and path/permission tests pass on all three platforms.
- After promotion, reopen through the connection factory; verify integrity, foreign keys and migration ledger again. Reconcile the secret provider, revoke all pre-restore sessions, rotate/re-establish engine session signing material as designed, increment/fence worker lease generations, reconcile interrupted jobs and finalisation state, then mark `RECONCILED`.
- Only after all required checks pass may the orchestrator publish ready and start scheduler/workers. If credential references are unavailable, retain safe read-only diagnostics and require explicit credential repair; do not start affected transfers.

**Startup/readiness state machine**
`LOCKING` → `DATABASE_OPENING` → `MIGRATION_CHECK` → `BACKUP_CHECK` (only when required) → `SCHEMA_VALIDATION` → `SECRET_PROVIDER_CHECK` → `RESTORE_RECOVERY` (if journal exists) → `SESSION_AND_LEASE_FENCING` → `JOB_RECONCILIATION` → `WORKER_START` → `READY`.

Any failure transitions to a typed `NOT_READY` state with a safe operator action. Authenticated application routes and workers remain unavailable until their dependencies pass. Liveness and readiness are separate signals.

**Typed failure categories**
- `MigrationManifestError`: missing, duplicate, untrusted or checksum-mismatched migration.
- `MigrationHistoryError`: unknown/newer/gapped/tampered installed ledger.
- `MigrationExecutionError`: DDL, ledger commit or postcondition failure.
- `BackupCreationError` / `BackupVerificationError`: incomplete, corrupt, unauthenticated or incompatible backup.
- `RestorePreconditionError`: active process/handle, missing key or unsupported candidate.
- `RestorePromotionError`: swap/journal transition failed; preserve both candidate and prior recovery point.
- `RecoveryReconciliationError`: session, credential, lease or job reconciliation incomplete; remain not-ready.
- Error messages and diagnostics include operation ID and safe category, never SQL secrets, credentials, private keys, tokens or unrestricted filesystem paths.

**Implementation order and acceptance mapping**
1. Connection factory + migration manifest parser → MIG-01–05.
2. OS-backed engine lock + concurrent-start tests → MIG-06–08.
3. Transactional migration runner + crash checkpoints → MIG-09–20.
4. Online backup, validation, encryption and atomic promotion → BAK-01–12.
5. Restore journal, platform-specific swap adapter and rollback/restart recovery → RST-01–08.
6. Secret-provider reconciliation, session revocation, lease fencing and job reconciliation → RST-09–13.
7. Startup orchestrator/readiness and cross-platform crash drills → MIG/BAK/RST end-to-end gates.

**Design decision still open:** Do not choose a specific OS-lock library, encryption envelope, active-database pointer implementation or platform swap primitive until a small executable cross-platform spike proves lock release on process death, crash-safe promotion, WAL/SHM handling and Windows/macOS/Linux behaviour. This work package defines the contract, not a production implementation.

##### 3B. Executable database-lifecycle spike

An isolated experiment now lives in `research/recovery-poc/`. It contains a candidate OS-held exclusive lock (POSIX `flock`, Windows one-byte `msvcrt.locking`) and tests for bounded contention, lock release after owner-process termination, and SQLite Online Backup API snapshots with WAL enabled. It intentionally excludes production migrations, restore promotion, encryption, credential storage and transfer execution.

A dedicated GitHub Actions workflow, `.github/workflows/recovery-poc.yml`, runs the experiment on Ubuntu, Windows and macOS with Python 3.12. Results must be assessed per operating system; a passing run does not approve a production lock or restore strategy. The next experiments are crash-safe versioned database promotion, WAL/SHM cleanup and restore-journal restart recovery.

**Current evidence status:** source and CI matrix are committed; cross-platform execution results are pending. No lock primitive or database layout is approved for production.

##### 3C. Crash-recoverable database promotion experiment

The PoC now includes `research/recovery-poc/promotion.py` and `tests/test_promotion.py`. It explores a versioned database layout: each verified SQLite database remains in its own immutable directory, while a small `active.json` pointer is replaced atomically within the same directory. This avoids replacing an open SQLite main file and preserves the previous version for rollback.

The tests cover normal version switching, injected interruption immediately before and after pointer replacement, actual child-process termination on both sides of the pointer swap, corrupt candidate rejection, active-pointer digest tampering, and journal recovery. The initial promotion/lock/WAL-backup suite passed on Ubuntu, Windows and macOS (Actions run 46856612473). A further hardening pass now stages candidates in unique temporary directories, verifies them before same-volume rename into immutable version directories, validates journal metadata, and removes abandoned staging only after verifying the active database. New tests include an actual child-process kill during candidate copying; that staging/orphan-cleanup suite passed on Ubuntu, Windows and macOS in run 46862297586. The recovery rule validates the active pointer's target and digest; if it identifies the journal's candidate, it completes the journal, otherwise it retains the previous active database and discards only the journal-identified, digest-matching unactivated candidate. The latest extension journals candidate identity before publishing its immutable version directory, kills a child process immediately after directory publication, verifies recovery removes only the unactivated candidate, tests promotion of an Online Backup API snapshot taken while the source database is in WAL mode, rejects symlinked active database paths and unsafe version identifiers, and removes abandoned temporary JSON files left by interrupted atomic metadata writes after validating the active database.

**Limitations:** these are process-termination and controlled interruption tests, not hard power-loss tests. The candidate-before-publish, actual post-publish process-kill, WAL-backup promotion and symlink-hardening additions are under expanded CI validation; the path-hardening and post-publish process-kill suite passed on Ubuntu and Windows in run 46863312286 while macOS remained queued; the abandoned-metadata cleanup additions passed on Ubuntu and Windows in run 46863610773; macOS is still queued. The isolated handle-registry experiment confirms that pointer replacement alone is unsafe with live connections: old handles remain attached to the retired database and can continue writing there. A bounded process-local quiescence gate blocks new registered handles and allows promotion only after all registered handles close. This does not coordinate other processes or connections that bypass the registry. Subprocess tests now reproduce stale-worker writes after pointer replacement, cooperative shutdown/checkpoint, and recovery of a killed worker's committed uncheckpointed WAL. A restore-coordinator PoC holds the OS engine lock, confirms worker exit and external handle closure, enters local quiescence and then promotes; it fails closed if shutdown is not confirmed. The 35-test suite passed Ubuntu in run 46866752859; Ubuntu and Windows passed in run 46866752859; macOS remains queued. Added tests prove the coordinator will not request worker shutdown before obtaining the engine lock and will not promote while external handles remain. The tests also caught a prototype digest mistake: an activation digest identifies the original verified candidate and must not be compared to mutable live database bytes after normal writes or WAL checkpoints. Live validation now uses SQLite integrity/FK checks plus journal/pointer identity. This remains isolated evidence, not a production worker supervisor or engine-wide handle coordinator. Hard power-loss durability, complete WAL/SHM restart recovery, credential recovery, backup encryption and filesystem durability remain outstanding. POSIX directory fsync and Windows durability semantics differ. The versioned-directory/atomic-pointer approach remains a candidate pending completion of the expanded Windows/Linux/macOS suite and platform-specific crash testing.

##### 4. First implementation migration sequence

| Migration | Scope | Compatibility rule |
|---|---|---|
| `0001_initial_schema.sql` | Core owners, sessions, connections, roots, jobs, attempts, leases, checkpoints, commands, events, outbox, idempotency, audit and settings | Fresh database only; no existing user data to transform |
| `0002_owner_scoped_foreign_keys.sql` | Composite owner/resource constraints and job-attempt-lease consistency after exact DDL review | Add through table rebuild if SQLite cannot add required constraints |
| `0003_indexes_and_query_tuning.sql` | Additional workload-driven indexes only | Benchmark first; avoid redundant indexes |
| `0004_retention_metadata.sql` | Retention/compaction markers and any additional lifecycle metadata | Preserve active jobs, attention cases and unpublished outbox rows |

The sequence is provisional. Prefer correcting the initial migration before first release rather than carrying unnecessary follow-up migrations. Once migration 0001 is released to users, never rewrite it; all schema changes become forward-only migrations.

##### 5. SQL-level verification checklist

- Execute migration 0001 against an empty database using the minimum supported SQLite version.
- Verify every table and index is created and all required PRAGMAs are enabled on every connection.
- Attempt invalid protocol, state, direction, conflict policy, negative byte count, invalid JSON and inconsistent local/remote endpoint inserts; each must fail.
- Attempt cross-owner root/connection references and mismatched job/attempt/lease/checkpoint references; each must fail after composite constraints are finalised. The executable baseline check also creates two owner-scoped transfer fixtures and proves that a canonical event cannot be attached to another owner's job, an attempt cannot be attached to the wrong job, and a second active lease is rejected.
- Verify only one active lease per job; released/revoked leases permit a later generation while historical rows remain.
- Verify deferred current-attempt reference during job/attempt creation and update.
- Verify duplicate attempt number, checkpoint sequence, event sequence, idempotency key and token hash are rejected.
- Verify FK restrictions prevent accidental deletion of resources with retained history.
- Run `PRAGMA foreign_key_check` after fixture operations and migrations.
- Test rollback after deliberate migration failure and confirm the migration ledger is unchanged.
- Test backup/restore with WAL activity, then validate schema, integrity, leases and recovery reconciliation.

**Important:** Owner-scoped resource, command and job/attempt/lease/checkpoint relationships are now represented by composite constraints in the proposed DDL. The migration is still a design artefact rather than an applied production database migration. GitHub Actions execute the DDL in isolated in-memory SQLite and now exercise owner-scoped transfer fixtures, deferred job/attempt references, cross-owner event rejection, lease consistency and restrictive deletion. These checks validate schema mechanics, not production migration orchestration or runtime security.

#### 2.8 Security and failure invariants

1. Every API operation checks session, owner and resource-level authorisation.
2. Every filesystem operation is constrained to registered roots and safe relative paths; canonicalisation alone is insufficient against symlink races.
3. Every outbound connection is subject to destination/IP policy, DNS rebinding protections and protocol-specific trust validation.
4. FTPS validates certificates and encrypts the data channel; SFTP rejects unknown/changed host keys unless the user explicitly completes a secure trust workflow.
5. Secrets are resolved only inside trusted engine code, never sent to the PWA or worker command-line arguments, and are redacted from observability.
6. A worker can update a job only with its current attempt and lease; stale worker messages are rejected.
7. No network or file streaming occurs inside a SQLite transaction or API event loop.
8. Browser closure does not cancel a transfer; engine shutdown checkpoints and reconciles work.
9. A transfer is not marked complete until verification/finalisation rules pass.
10. When outcome is ambiguous after a crash, preserve data and surface a recoverable attention state rather than guessing.
11. Remote-mode filesystem access is limited to roots configured on the remote engine; it does not imply access to the connecting phone/desktop filesystem.
12. Local-mode engine identity and OS permissions must be tested on each target OS before selecting service installation defaults.

#### 2.9 Decisions deliberately left open

| Decision | Current design position | Evidence needed before lock-in |
|---|---|---|
| API framework and async model | FastAPI remains a candidate; application/domain boundaries are framework-independent | Phase 1 local PoC execution, load and blocking-I/O tests |
| Worker process topology and IPC | Bounded isolated workers are leading proposal | Pause/cancel, kill/restart, throughput, memory and lease-recovery tests |
| Protocol adapter signatures | Capability-based common contract proposed | Independent FTP/FTPS/SFTP server matrix and resume evidence |
| WebSocket replay | Snapshot-first reconnect; durable event cursor/outbox still to decide | UX needs and crash/reconnect tests |
| Local engine origin and service identity | Same-origin loopback; per-user desktop process is leading option | Browser matrix and Windows/macOS/Linux identity tests |
| API authentication transport | Same-origin secure cookie preferred; localhost cookie details remain open | Browser PoC and CSRF/session tests |
| SQLite event publication | Transactional state plus simple outbox-style publication is candidate | Atomicity/recovery tests; avoid unnecessary broker |
| Remote filesystem roots | Explicit registered roots, least privilege | Operator setup and traversal/symlink security tests |
| API schema/versioning | Versioned /api/v1 proposal | Complete workflow review and error/idempotency contract |
| Local and remote packaging | Separate platform launch/service integration around shared engine core | OS identity, upgrade and clean-install prototypes |

#### 2.10 Phase 2 acceptance criteria

Phase 2 is not complete until:
- Every engine component has one clear owner and documented dependency direction.
- Create-connection, browse, transfer, pause/cancel/retry, reconnect and restart workflows are specified end to end.
- API request/response/error schemas and idempotency rules are defined for all v1.0 workflows.
- WebSocket authentication, event ownership, versioning, reconnect and gap recovery are defined.
- Protocol, credential, filesystem, persistence and worker interfaces have explicit inputs, outputs, error categories and cancellation behaviour.
- Worker leasing/fencing, IPC authentication, heartbeat, progress checkpoint, pause/cancel acknowledgement, process termination and restart/finalisation reconciliation are specified and testable.
- Data ownership, transaction boundaries and recovery responsibilities are unambiguous.
- A versioned SQLite schema, required constraints/indexes, idempotency/event persistence, migration policy and backup/restore procedure are specified and testable.
- Threat model controls map to specific enforcing components and test cases.
- Open decisions are recorded with evidence required; no Phase 1 candidate is silently promoted to confirmed.
- The design is reviewed for scope and complexity before Phase 3 UX and Phase 4 implementation foundation.

**Current limitation:** This is an architecture baseline. Logical SQLite entities and concrete baseline DDL are drafted in §§2.7A–2.7B; composite ownership/lease constraints, executable migration tests, edge-case sequence diagrams, remaining route schemas, pagination/filter semantics and complete error catalogue still require review. No production API, database migration or engine component has been implemented or tested by this design update.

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
| 0 | Product research and requirements | IN PROGRESS |
| 1 | Technical research and feasibility | RESEARCHING |
| 2 | System architecture and API contracts | IN PROGRESS |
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

## Current task status — Phase 2

| Task | Work | Status | Evidence / next action |
|---|---|---|---|
| P2.1 | Component responsibilities and dependency boundaries | IN PROGRESS | Initial component ownership/dependency map documented; review against real workflows |
| P2.2 | Common protocol adapter contract | IN PROGRESS | Capability-based logical interface drafted; refine after independent server interoperability evidence |
| P2.3 | HTTP API routes, schemas and error contract | IN PROGRESS | OpenAPI consistency decisions incorporated; structural/reference validation, static security-contract checks and Redocly semantic lint passed in GitHub Actions run 46848756765. Only remaining lint warning is the intentional WebSocket 101 upgrade lacking a conventional 2xx response; runtime/browser tests and final contract review remain |
| P2.4 | WebSocket events and reconnect contract | IN PROGRESS | Detailed subprotocol, owner-scoped durable cursor, snapshot barrier, replay/resync, ephemeral progress and backpressure contract documented in api/EVENTS.md; static event-contract guard passes in CI run 46848756765; owner-scoped cursor schema now specified in §2.7A; implement EVT-01–EVT-12 against the engine |
| P2.5 | Data model and entity relationships | IN PROGRESS | Composite owner-scoped event/job, job/attempt and lease constraints pass isolated SQLite fixtures. Migration ledger uniqueness/checksum-format checks pass CI run 46851271607. Detailed MIG-01–20, BAK-01–12 and RST-01–13 acceptance cases are mapped to the new migration-runner, backup, restore-journal, startup-readiness and worker-fencing component contracts in §2.7B.3A; initial database-lifecycle PoC source and Windows/Linux/macOS CI matrix are committed under research/recovery-poc/; OS-lock, WAL-backup and versioned-pointer promotion experiments are committed; the initial promotion/lock/backup suite passed on Ubuntu, Windows and macOS (run 46856612473). Expanded staging, orphan-cleanup and journal-validation tests are now in CI, and the expanded staging/journal suite has now passed on Ubuntu, Windows and macOS (run 46862297586); the process-local handle-registry experiment proves pointer switching alone leaves old SQLite handles attached to the retired database; bounded quiescence blocks new registered handles and gates promotion after closure. This is not cross-process proof; worker shutdown and engine-wide handle closure remain required. subprocess tests now prove stale-worker writes to a retired generation, cooperative shutdown/checkpoint, and recovery of a killed worker's committed uncheckpointed WAL; a restore-coordinator PoC serializes shutdown, external-handle confirmation, local quiescence and promotion under the OS engine lock. The expanded 42-test suite passed Ubuntu and Windows (run 46868157041); macOS remains queued. Failure-injection tests prove a shutdown request timeout leaves a live worker running and blocks promotion; an unconfirmed worker exit after a committed WAL write also blocks promotion and preserves the old database. Repeated journal recovery converges idempotently across pre-/post-pointer boundaries, and recovery after pointer swap but before journal completion leaves a retired generation's open WAL state intact. A worker that exits while an external reader still holds a WAL snapshot cannot trigger promotion until that handle closes. Existing tests also verify lock acquisition precedes worker shutdown and WAL TRUNCATE checkpoint waits for reader handles to close. The latest increment makes the restore coordinator independently run and verify `wal_checkpoint(TRUNCATE)` after shutdown/quiescence, closes its own checkpoint handle before promotion, and fails closed on a busy checkpoint. An additional worker subprocess test now kills a process with an uncommitted WAL transaction open and verifies SQLite restart recovery preserves committed data while discarding the uncommitted write, without application-side independent sidecar deletion; CI is pending. A new fault-injection test interrupts after verified checkpoint but before pointer promotion, verifies the old generation remains active, runs journal recovery and retries the restore. A subprocess test now forcibly kills the coordinator at this exact post-checkpoint/pre-pointer boundary and verifies startup recovery preserves the old active generation and committed data; cross-platform CI is pending. A prototype flaw was corrected: activation digest identifies the verified candidate, not mutable live DB bytes. The restore coordinator now uses one monotonic end-to-end deadline across engine-lock acquisition, worker shutdown, external-handle confirmation, local quiescence and the SQLite checkpoint, passing only the remaining budget to each stage. Previously each stage could consume the full timeout independently. A regression test verifies that a slow early stage reduces the budget available to the next stage and that expiry preserves the old active database. This is committed but awaits fresh cross-platform CI. The OS-lock acquisition path now closes its file handle on every unsuccessful exit, including KeyboardInterrupt/cancellation during retry; regression tests cover interrupted acquisition, timeout cleanup and safe reuse after failure. This avoids leaving an unowned descriptor open when `acquire()` never returns. Fresh cross-platform Actions verification is pending. The newest hardening increment rejects a symlinked database-store root and requires `active.json` and `restore-journal.json` to be regular non-symlink files before parsing; regression cases cover pointer, journal and root symlinks (where the runner permits symlink creation). These changes are committed, but GitHub Actions has not started a run for the latest commits, so their cross-platform result is unverified. Production migration/restore components remain outstanding |
| P2.6 | Transfer state machine and legal transitions | IN PROGRESS | API command mapping in §2.5A and worker pause/cancel/finalisation acknowledgement in §2.5B; complete edge-case transition review |
| P2.7 | Local and remote trust boundaries | RESEARCHING | Phase 1 architecture/security research incorporated; validate with browser and deployment tests |
| P2.8 | Threat model and component-level controls | IN PROGRESS | Security acceptance test design completed in tests/security/ACCEPTANCE-PLAN.md; static API invariant guard scripts/validate_security_contract.py passes in CI; implement runtime harness and execute against real engine before security gate can pass |
| P2.9 | Architecture simplicity and migration review | NOT STARTED | Review broker/event sourcing, process topology and future extension costs before Phase 2 approval |
| P2.10 | Worker IPC, leases, checkpoints and crash recovery | IN PROGRESS | Detailed worker-to-engine message contract, fencing, control acknowledgements, restart and finalisation reconciliation drafted in §2.5B; validate via failure-injection prototype |

## Current task status — Phase 1

| Task | Work | Status | Evidence / next action |
|---|---|---|---|
| P1.1 | PWA installation/update support | RESEARCHING | Documentation-level matrix; test current stable browsers and install flows |
| P1.2 | Service Worker/offline behaviour | RESEARCHING | Lifecycle limits documented; verify cache/update implementation assumptions |
| P1.3 | File System Access API | RESEARCHING | Cross-browser gaps documented; implement feature-detection test |
| P1.4 | Local filesystem restrictions | RESEARCHING | Engine-owned desktop filesystem + picker fallback recommended; PoC pending |
| P1.5 | Browser background execution | RESEARCHING | Long-running transfer limitations documented; engine ownership confirmed |
| P1.6 | Platform/browser capability matrix | RESEARCHING | Preliminary matrix added; device/version testing pending |
| P1.7 | Secure-context requirements for localhost | RESEARCHING | Documentation reviewed; validate in browser PoC |
| P1.8 | Origin controls, CORS and Local Network Access | RESEARCHING | Chrome/Edge and Firefox permission changes identified; validate versions |
| P1.9 | Local HTTPS and certificate approaches | IN PROGRESS | Same-origin `http://localhost` local mode is implemented with loopback-peer checks; validate browsers/cookies on real devices |
| P1.10 | Engine discovery and first-time pairing | IN PROGRESS | Same-origin local first-owner proof bootstrap implemented; remote provisioning and polished pairing remain |
| P1.11 | Token/session and WebSocket protection | RESEARCHING | Security requirements drafted; implement in PoC |
| P1.12 | Minimal browser proof of concept | IN PROGRESS | Local PWA/API now share localhost origin with first-run setup; real browser, cookie, restart and IPv4/IPv6 matrix still outstanding |
| P1.13 | VPS/home-server/Docker comparison | RESEARCHING | Linux service primary, Docker optional; smoke test pending |
| P1.14 | HTTPS/reverse proxy | RESEARCHING | Reverse proxy TLS termination recommended; validate deployment |
| P1.15 | Startup/restart/health | RESEARCHING | systemd service and recovery requirements documented; test pending |
| P1.16 | Persistent storage/backup/restore | RESEARCHING | Durable volumes and consistent SQLite backup required; test pending |
| P1.17 | Remote authentication/network exposure | RESEARCHING | HTTPS, auth, firewall and outbound restrictions documented |
| P1.18 | FTP library comparison | IN PROGRESS | Read-only/write-opt-in protocol harness committed; execute against controlled FTP servers and complete protocol matrix |
| P1.19 | Explicit FTPS | IN PROGRESS | Harness uses verified TLS context and PROT P; run valid/invalid certificate and data-channel tests |
| P1.20 | SFTP library comparison | IN PROGRESS | Paramiko harness requires known_hosts and rejects unknown keys; run host-key/auth/transfer tests and compare AsyncSSH if needed |
| P1.21 | Multi-server compatibility | NOT STARTED | Harness available; provision independent server fixtures and run PROTO-01–18 matrix |
| P1.22 | Protocol library decision | NOT STARTED | Final decision blocked on repeatable interoperability, security and performance evidence |
| P1.23 | Transfer states/transitions | RESEARCHING | Provisional state machine documented; formal review pending |
| P1.24 | Worker/concurrency model | RESEARCHING | Bounded worker-process proposal documented in formal design; no implementation/load test yet; review and prototype validation pending |
| P1.25 | Durable jobs/restart recovery | RESEARCHING | SQLite durable queue and reconciliation recommended; crash test pending |
| P1.26 | FTP/FTPS/SFTP resume semantics | RESEARCHING | Protocol-specific caveats documented; server tests pending |
| P1.27 | Partial-file/finalisation | RESEARCHING | Temporary files, validation and rename strategy documented |
| P1.28 | Retry/backoff | RESEARCHING | Bounded backoff and permanent/transient error split documented |
| P1.29 | Conflict handling | RESEARCHING | Ask/overwrite/skip/rename policies retained; race/atomicity design pending |
| P1.30 | Platform secret stores | RESEARCHING | Platform-by-platform backend strategy, identity constraints and fail-closed behaviour documented; provider availability/package tests pending |
| P1.31 | SQLite metadata/secret references | RESEARCHING | Opaque owner/connection-scoped references, lifecycle, replacement/deletion, restore and orphan-cleanup rules documented; implementation/schema tests pending |
| P1.32 | Authentication/session/revocation | RESEARCHING | Single-owner model, local pairing, remote owner bootstrap, password hashing, opaque rotating sessions, CSRF, Origin/Host and WebSocket authorisation designed; implementation and attack tests pending |
| P1.33 | Threat model | RESEARCHING | Trust boundaries, SSRF/DNS rebinding, malicious protocol data, WebSocket abuse, resource exhaustion and leakage controls specified; threat testing pending |
| P1.34 | Destination/filesystem boundaries | RESEARCHING | Engine-enforced outbound address policy, operator CIDR exceptions, root-scoped filesystem authority and symlink-race protections specified; implementation tests pending |
| P1.35 | Database migration/backup/retention | RESEARCHING | Versioned migrations, SQLite-consistent backups, separate secret-store recovery, job reconciliation and provisional retention/RPO/RTO defined; restore tests pending |

## Research decision register

| Decision | Current position | Status |
|---|---|---|
| Phase 1 architecture review | PWA + persistent engine, local/remote modes, engine-owned transfers and security boundaries | REVIEWED — gate not passed; Phase 2 design may proceed, implementation awaits execution evidence |
| Local engine process identity | Per-user desktop process is the leading option; machine-wide service requires explicit roots and secret identity | OPEN — validate Windows, macOS and Linux service models |
| Protocol libraries | stdlib FTP/FTPS and Paramiko SFTP remain candidates only | OPEN — select after independent-server interoperability tests |
| Worker model | Bounded worker processes remain the leading proposal | OPEN — validate crash recovery, cancellation and resource limits |
| Database | Single-host SQLite remains the v1 candidate | PROVISIONAL — validate migrations, contention, backup and restore |
| Phase 1 gate | Not passed | BLOCKED ON TEST EVIDENCE — local/browser, protocol, worker, secrets, security and recovery tests remain |
| Cross-platform PWA | Approved | CONFIRMED |
| Separate persistent engine | Approved | CONFIRMED |
| Local and remote deployment | Required | CONFIRMED |
| GaugeIQ-inspired interface | Approved | CONFIRMED |
| FTP / FTPS / SFTP | Required | CONFIRMED |
| Python | Provisional engine language; validate packaging/runtime | RESEARCHING |
| FastAPI | Provisional API candidate; validate async/worker integration | RESEARCHING |
| Paramiko | Preferred SFTP prototype candidate; interoperability pending | RESEARCHING |
| SQLite | Preferred single-host initial database; WAL/network-filesystem limits noted | RESEARCHING |
| Local-engine communication | Same-origin local delivery is leading candidate; PoC pending | RESEARCHING |
| Local filesystem strategy | Engine-side desktop access; browser picker fallback for mobile/cross-browser | RESEARCHING |
| Credential storage per platform | OS keyring desktop; protected headless secret store remote | RESEARCHING |
| Transfer recovery semantics | Durable SQLite state; protocol-specific resume only after validation | RESEARCHING |
| Final browser support matrix | Preliminary capability matrix documented; real device/browser validation pending | RESEARCHING |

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


The recovery PoC now includes expanded journal-restart tests: repeated recovery across pre-/post-pointer boundaries, stale CANDIDATE_VERIFIED and SWAP_STARTED states, strict journal shape validation, and fail-closed handling of altered candidate files. The implementation and tests are committed; the latest cross-platform Actions runs are queued, so this is not yet recorded as a passing platform matrix. Phase 1 remains NOT PASSED and production recovery components remain outstanding.


The recovery PoC now tests abrupt coordinator termination while a WAL TRUNCATE checkpoint is blocked by an outstanding reader snapshot. It verifies old-generation preservation, committed-data recovery, no independent WAL/SHM deletion, engine-lock release, and successful retry after the reader closes. The test is committed and CI is pending; this does not prove hard power-loss durability. Phase 1 remains NOT PASSED.



The latest recovery-PoC increment hardens SQLite path handling: read-only validation now builds a URI-encoded file URI from the resolved path, so valid paths containing `#`, `?` or `%` are handled correctly, and symlinked candidate database inputs are rejected. Regression tests and the PoC notes are committed (implementation `461cb6e`, tests `4522eb3`, PoC notes `c7c35bc`). GitHub Actions has not triggered runs for these commits, so this increment is **committed but not cross-platform verified**. The Phase 1 gate remains NOT PASSED; no production recovery strategy is approved.


The process-local SQLite handle registry now decrements its active-handle count and notifies quiescence waiters in a nested `finally` block, even if `sqlite3.Connection.close()` raises. Without this, a close error could strand the registry's count and cause restore quiescence to time out indefinitely. A regression test injects a close failure, confirms accounting returns to zero, and verifies quiescence can subsequently be entered. Implementation and test are committed; fresh cross-platform CI is pending.


The engine-lock opener now uses a low-level file descriptor, requests `O_NOFOLLOW` where the platform provides it, and verifies the opened object is a regular file before attempting the OS lock. This prevents a symlinked lock path from redirecting the lock to an unrelated file on supporting platforms and rejects non-regular lock targets. Regression tests cover symlink preservation on POSIX and non-regular paths. Windows does not expose the same `O_NOFOLLOW` flag through this Python path, so the engine lock directory must remain private to the engine identity and Windows-specific reparse-point handling remains a platform gate. Changes are committed; fresh cross-platform CI is pending. 

Recovery metadata reads now open `active.json` and `restore-journal.json` through file descriptors, request `O_NOFOLLOW` where available, and validate the opened descriptor with `fstat()` before parsing. This closes the prior lstat-then-read path replacement window on supporting platforms and rejects FIFOs/devices without blocking. A POSIX FIFO regression test verifies rejection. Windows reparse-point semantics still require dedicated platform hardening and remain an explicit gate; the change is committed but awaits cross-platform CI. 

The OS lock's `release()` cleanup now clears the lock object's ownership reference in a nested `finally`, even if closing the underlying file handle raises. A regression test injects a close failure, verifies the reference is cleared, and confirms a subsequent process can acquire the OS lock. This is committed; fresh cross-platform CI is pending. 

Failed lock acquisition cleanup is now exception-safe even if closing the newly opened file handle itself raises: the lock object's ownership reference is cleared in a nested `finally`. A regression test injects both an interrupted acquisition and a close failure, then verifies the object does not retain a stale handle reference. This complements the release-path cleanup test. The changes are committed; fresh cross-platform CI is pending. 

Atomic restore-metadata publication now tracks ownership of the raw temporary-file descriptor until descriptor wrapping succeeds. If wrapping fails, the raw descriptor is closed; if serialization or file fsync fails, the temporary file is removed and the previously published pointer/journal remains unchanged. Regression tests inject each failure and verify descriptor/temp-file cleanup and preservation of the old metadata. A failure after atomic replacement during directory fsync is different: the new file may already be visible, so recovery must validate the journal/pointer rather than assume rollback. This increment is committed; cross-platform CI is pending, and it does not establish hard power-loss durability.


Directory durability handling is now stricter on POSIX: directory sync opens with O_DIRECTORY and O_NOFOLLOW where available, then verifies the opened descriptor is a directory before syncing. New failure-injection tests distinguish three publication boundaries: an os.replace failure leaves the previous metadata intact; a directory-fsync failure occurs after replacement, so the new metadata may already be visible and must be reconciled during recovery; and symlinked directory targets are rejected where POSIX flags support it. Windows directory fsync remains unavailable through this implementation and is explicitly not claimed. Cross-platform CI is pending.


Recovery now fails closed if the active pointer and restore journal name the same database version but carry different SHA-256 identities. This is distinct from an unactivated candidate: the directory may already be the live database, so recovery must preserve it and leave the pointer untouched. Regression tests cover both `CANDIDATE_VERIFIED` and `SWAP_STARTED` journal phases and assert the active database remains readable. Implementation `fd81a6c` and tests `d66d15c` are committed; cross-platform CI evidence is pending. This is prototype crash-recovery evidence, not a hard power-loss durability claim.


Recovery now treats a missing restore journal as an unrecoverable metadata-integrity condition, not as a clean state. The promotion protocol writes `SWAP_STARTED` before publishing `active.json`, so a missing journal after a pointer switch cannot safely be interpreted as success. Recovery validates the active SQLite database, then fails closed without changing the pointer or deleting either database version. A regression test simulates interruption immediately after pointer publication, deletes the journal, and verifies both versions and the active pointer remain intact. Implementation `fce5bd3` and test `b757925` are committed; cross-platform CI is pending. Manual recovery is required in this exceptional state; no automatic reconstruction of the missing journal is claimed.


Added post-pointer corruption coverage for the restore journal. Tests now simulate empty, truncated JSON, truncated phase fields, and structurally invalid journal content after `active.json` has switched to the new database. Recovery must fail closed while preserving the exact active pointer bytes and both old and new database versions. The missing-journal policy and malformed-journal policy are therefore both exercised on the post-switch side of the boundary. Test commit `2c3305d` is committed; cross-platform CI is pending. No automatic journal reconstruction or hard power-loss guarantee is claimed.


### Promotion publication-order review

Reviewed the metadata sequence in `promotion.py`: write and sync the `CANDIDATE_VERIFIED` journal, publish the verified version directory, write and sync `SWAP_STARTED`, atomically replace `active.json`, then write and sync `COMPLETE`. The atomic active-pointer replacement is the commit point: before it, the previous database remains active; after it, recovery must retain and validate the new database. Reordering the journal after the pointer would make the crash window less safe, not more safe.

Added end-to-end failure-injection tests for failures while publishing `SWAP_STARTED`, while replacing `active.json`, and while publishing `COMPLETE`. They assert recovery chooses the old database before pointer publication and the new database after pointer publication, while preserving the old version. This tests atomic publication failures, not sudden power-loss durability. Directory fsync is still platform-dependent; the Windows implementation currently has no directory-fsync equivalent, so cross-platform durability remains an explicit gate. The journal remains required evidence under the current fail-closed policy; this review does not relax missing/corrupt-journal handling.


### Windows metadata publication adapter

The promotion PoC now uses a platform-specific publication helper. POSIX retains `os.replace` followed by parent-directory `fsync`. Windows uses the Win32 `MoveFileExW` API with `MOVEFILE_WRITE_THROUGH`; metadata replacement additionally sets `MOVEFILE_REPLACE_EXISTING`. The staged metadata file itself is flushed with Python `os.fsync` before publication. The same write-through move adapter is used to publish the verified version directory. The Windows-specific integration test exercises both replacement of an existing pointer file and same-volume staging-directory publication on the Windows CI runner.

This is a documented Windows durability improvement, not proof of equivalence to POSIX directory `fsync` or a universal power-loss guarantee. Actual persistence depends on the filesystem, storage stack, device cache and hardware honoring flush requests. The implementation must fail closed if the Win32 move call fails; it does not silently fall back to ordinary replacement. Microsoft documents `MOVEFILE_WRITE_THROUGH` as waiting for the move to be completed on disk, and documents write-through metadata handling for NTFS operations. References: [MoveFileExW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-movefileexw), [CreateFile and write-through flags](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [FlushFileBuffers](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers). Hard power-loss testing on supported Windows filesystems and physical storage remains a release gate.


### Windows reparse-point path screening

The recovery and engine-lock PoCs now inspect Windows `st_file_attributes` for `FILE_ATTRIBUTE_REPARSE_POINT`, in addition to POSIX symlink checks. This catches junctions and other reparse-tagged entries during path screening for the database-store root, version/database paths, recovery metadata, staging cleanup and engine lock file. Regression tests inject both the reparse-point attribute and a combined attribute value; the lock test verifies the lock is rejected before opening it.

**Security boundary still open:** this is an `lstat`-based preflight, not an atomic handle-level guarantee against a hostile process replacing a path between inspection and open/use. Windows production hardening still requires opening security-sensitive paths with appropriate Win32 flags (including `FILE_FLAG_OPEN_REPARSE_POINT` and directory backup semantics), querying the opened handle's attributes/tag, validating each parent under a private ACL-controlled engine directory, and retaining handles where appropriate. The POSIX `O_NOFOLLOW` path is stronger at the final-component open boundary; Windows junction and ancestor traversal races are not declared solved. Windows reparse-point handling remains a release gate.


### Handle-level Windows final-component validation

Added `windows_paths.py` as a Windows-specific file-opening adapter. It opens the final path component with `FILE_FLAG_OPEN_REPARSE_POINT`, queries `FileAttributeTagInfo` on the returned handle, rejects reparse points and directories, and only then converts the verified handle into a Python file descriptor. The engine lock and recovery metadata reader now use this adapter on Windows; POSIX retains its existing `O_NOFOLLOW` open path. Windows-only tests cover opening a regular file, rejecting a directory, and rejecting a final-component symlink when the runner permits symlink creation.

This narrows the final-component replacement race for lock and metadata files. It does **not** make the entire path chain race-proof: ancestor directory junctions and hostile concurrent modification still require a private ACL-controlled engine root and a fuller handle-relative directory traversal strategy. The adapter needs execution on the Windows CI runner before it can be considered validated. No claim of complete Windows path security is made.


### Windows ancestor-directory screening

The Windows adapter now walks the absolute path's parent components from the volume/share root, opens each directory with `FILE_FLAG_OPEN_REPARSE_POINT`, checks its handle attributes, and retains those handles without `FILE_SHARE_DELETE` while opening the final file. This detects junctions/reparse points in ancestor components and makes ordinary rename/replacement of already-opened parent directories harder during the operation. A Windows-only junction regression test was added.

This remains defence in depth, **not** a fully race-free handle-relative traversal: the path is still resolved by Win32 for each open, and an attacker with sufficient control over ancestors may race the walk. The engine data root must be created with restrictive ACLs owned by the engine identity, and production should use a properly handle-relative/native traversal strategy before claiming protection against a hostile local user. Windows CI execution is still required.


### Windows engine-root ACL provisioning

Added `windows_acl.py` with a native Windows ACL provisioner and verifier. Provisioning is deliberately limited to a **new** engine-state directory: it applies a protected DACL granting inheritable full control only to LocalSystem, local Administrators and the explicitly supplied engine identity SID, then reads the resulting security descriptor back and rejects unexpected principals, non-full-control ACEs, missing inheritance flags or an unprotected DACL. Existing directories are not silently adopted because their descendants may already have broader permissions.

Windows-only tests provision and verify a private root, then deliberately add an Everyone ACE and confirm verification fails. The engine installer must obtain the actual service/user SID, create a fresh root under a trusted parent, run this provisioning before creating database, journal, lock or credential-store files, and fail closed if verification fails. The PoC does not yet integrate this into a production installer or recursively repair existing trees. Windows CI execution remains required.


## Windows engine identity and installation boundary

Added `research/windows-engine-identity.md` to connect the ACL proof of concept to installation and runtime identity. It documents the preferred per-user desktop engine and the separately configured machine-wide Windows Service option, exact SID-resolution/startup-match requirements, credential and filesystem implications, and acceptance tests for install, upgrade, logoff, service restart and recovery. The choice remains **research in progress**: no production installer or identity enforcement is claimed. The current ACL PoC still needs handle-based security-descriptor verification and effective-access review before production approval.


## Desktop engine lifecycle comparison

Added `research/desktop-engine-lifecycle.md` with an evidence-based comparison of Windows per-user startup, Linux systemd user units/lingering, and macOS LaunchAgents/LaunchDaemons. Recommendation: the normal desktop engine runs independently of the PWA under the interactive user's identity; closing the PWA does not stop transfers, while logout/reboot triggers durable recovery rather than a promise of uninterrupted transfer. Unattended operation remains an explicit opt-in with a separately configured service identity and filesystem/credential boundary. Platform adapters, installers and lifecycle tests are not implemented; exact startup mechanisms and supported-version behavior remain open research items.


## Mobile transfer lifecycle and capability boundaries

Added `research/mobile-transfer-lifecycle.md` after reviewing current Android and Apple platform guidance. Recommendation: Android/iOS PWAs are primarily control and monitoring clients for a persistent desktop/remote engine; closing or backgrounding the phone UI must not affect jobs already owned by that engine. PWA-only direct FTP/FTPS/SFTP transfers are not promised to continue while backgrounded. Native Android may later use user-initiated transfer jobs/WorkManager within OS quotas and restrictions. Apple's background URLSession supports HTTP/HTTPS transfers, not FTP/FTPS/SFTP, and does not create a general-purpose persistent socket service. Native mobile execution is deferred pending separate feasibility and real-device testing. No mobile implementation or platform validation is claimed.


## Local file access and platform permission boundaries

Added `research/local-file-access.md` to define the separation between browser/PWA file selection, engine OS filesystem authority, and transfer handoff. The local desktop engine accesses files under its own non-elevated user identity and exposes owner-scoped opaque root IDs plus relative paths, never arbitrary client absolute paths. Remote engines access only configured server roots; files on the user's phone/desktop must be handed off through authenticated resumable upload/download operations. Platform findings cover browser File System Access API permissions, Windows OS ACLs/packaged-app distinctions, Linux XDG portals, macOS security-scoped bookmarks, Android Storage Access Framework URI grants and iOS document-picker security scopes/temporary imports. No adapters or device validation are implemented; packaging and browser support remain open decisions.


## Resumable transfer, integrity and finalisation architecture

Added `research/resumable-transfer-design.md`. It separates resumable PWA/native-client-to-engine staging from engine-to-remote FTP/FTPS/SFTP resume. Client staging uses a tus-inspired committed-offset contract, per-chunk and optional whole-file SHA-256, idempotent retries, durable acknowledgement ordering, quotas and expiry. Remote resume is capability- and identity-dependent: FTP REST STREAM must be detected and used with its specified sequencing; SFTP offset I/O does not itself prove remote file identity. HTTP handoff downloads use Range with strong validators where available. Transfers target temporary objects, verify before finalisation, and preserve an existing destination if safe promotion cannot be established. Chunk sizes, concurrency, expiry and retry limits remain benchmark decisions. This is a design contract, not a production implementation or proof of universal server compatibility.


## Transfer concurrency, scheduling and bandwidth policy

Added `research/transfer-scheduling-and-concurrency.md`. Recommendation: a durable database-backed queue feeds bounded workers; jobs are claimed with owner-scoped leases and fencing generations so stale workers cannot commit after reassignment. Concurrency is limited independently at engine, owner, remote host/account, saved connection, parent-directory and protocol-channel scopes. Initial prototype values (global 4, owner 3, host 2, connection 2, parent job 2) are explicitly provisional and require load benchmarks. The design also covers fair scheduling, FTP control/data connection costs, SFTP channel multiplexing, token-bucket bandwidth limits, bounded resources, retry/backoff, per-host circuit breakers and acceptance tests. No production scheduler is implemented.

## Connection management and Site Manager

Added `research/connection-management.md` to define the Site Manager profile model, strict separation of profile metadata and credentials, secret-free import/export, FTP and explicit-FTPS negotiation, protected passive data channels, SFTP host-key trust and changed-key handling, TLS certificate validation, staged asynchronous connection tests, safe reconnect/retry rules, server capability discovery, UX behaviour and CM-01–CM-14 acceptance tests. The design requires no silent FTPS downgrade, no automatic SSH host-key replacement, no blind replay of ambiguous destructive operations, and no secret exposure through APIs or diagnostics. This is a research/design contract only; no connection-management runtime implementation or passing test suite is claimed.


## Remote file browsing and directory model

Added research/remote-file-browsing.md to define the normalized remote-entry model, safe path/navigation semantics, FTP MLSD → LIST → NLST fallback, SFTP attribute handling, byte-safe filename identity, Unicode-safe display, large-directory streaming and snapshot paging, bounded caching, sorting/filtering, mutation consistency and RB-01–RB-15 acceptance tests. The design explicitly avoids pretending FTP/SFTP provide universal server-side pagination, preserves the last known-good view after refresh failure, treats symlinks and ambiguous mutation outcomes carefully, and keeps protocol paths separate from local OS path handling. This is a research/design contract only; no remote browser, listing adapter or runtime cache is claimed.


## Remote file operations and safe mutation model

Added research/remote-file-operations.md defining the common durable operation lifecycle, idempotency and stale-state checks, conflict policies, safe upload/download finalisation, mkdir/rename/delete/permissions semantics, bounded recursive operations, partial-result handling and FO-01–FO-16 acceptance tests. The design explicitly treats ambiguous disconnects as reconciliation cases, distinguishes server-side rename from copy-verify-delete, protects existing destinations during replacement, and makes recursive deletion non-atomic and opt-in. This is a research/design contract only; no production file-operation runtime is claimed.



## Transfer queue and job controls

Added `research/transfer-queue-and-job-controls.md` defining the PWA's engine-authoritative queue model, durable job states, versioned/idempotent controls, pause/resume/cancel/retry semantics, honest progress and ETA reporting, batch aggregation, restart reconciliation, accessibility and TQ-01–TQ-18 acceptance tests. This remains a research/design contract; no production queue UI or runtime job controller is claimed.


## Transfer integrity and verification

Added `research/transfer-integrity-and-verification.md` defining SHA-256 verification levels, bounded-memory hashing, source identity checks, chunk acknowledgement integrity, protocol checksum limitations, optional remote read-back, safe finalisation, mismatch handling and IV-01–IV-16 acceptance tests. This is a design contract only; no production integrity subsystem is claimed.


## Transfer notifications and activity alerts

Added `research/transfer-notifications-and-alerts.md` defining durable in-app activity, optional Web Push and desktop notifications, mobile capability boundaries, owner/device preferences, quiet hours, privacy-safe payloads, deduplication, retries/rate limits and NA-01–NA-15 acceptance tests. Notifications remain best-effort signals over the durable engine event log; no production notification service is claimed.


## Engine diagnostics, logging and observability

Added `research/engine-diagnostics-and-observability.md` defining separate liveness/readiness dimensions, structured redacted logging, safe user-controlled diagnostic bundles, bounded metrics/tracing, retention, correlation IDs and DG-01–DG-18 acceptance tests. This is a design contract only; no production observability stack is claimed.


## Transfer history, audit trail and retention

Added `research/transfer-history-and-audit.md` defining separate job history, operational events, security audit records and diagnostic logs; owner-scoped access, append-oriented audit semantics, safe export, bounded retention cleanup, UTC ordering and HA-01–HA-15 acceptance tests. The design explicitly avoids claiming local SQLite audit data is tamper-proof. No production history/audit subsystem is claimed.


## PWA interface and interaction system

Added `research/pwa-interface-and-ux.md` defining the responsive application shell, desktop dual-pane and mobile layouts, local/remote engine identity, file-pane interactions, transfer confirmation, Site Manager trust surfaces, queue/activity views, settings, accessibility and offline behaviour, with UI-01–UI-18 acceptance tests. This is a UX contract, not a completed visual design or implemented PWA.


## Installation, packaging and update lifecycle

Added `research/installation-packaging-and-updates.md` defining per-user Windows/Linux/macOS deployment, optional managed service modes, signed release channels, engine/API compatibility, staged verified updates, transfer-safe restarts, rollback boundaries, uninstall/data preservation and supply-chain controls. Includes PK-01–PK-18 acceptance tests. This remains a design contract; no installer or updater is claimed implemented.


#### Protocol harness offline validation

Added `research/protocol-poc/test_protocol_harness.py` and `.github/workflows/protocol-poc.yml`. CI compiles the FTP/explicit-FTPS/SFTP harness, checks its help/argument surface without contacting a server, and runs offline unit tests for required configuration, chunked SHA-256 hashing and pass/fail reporting. This validates the harness mechanics only; it does not establish FTP/FTPS/SFTP interoperability. Live protocol tests remain pending controlled test-server access and explicit test credentials.


#### Local-engine transport PoC automated contract tests

Hardened the local-engine research PoC so its bootstrap pairing code is consumed by the first successful pairing and cannot be replayed. Added automated tests for health, untrusted-origin rejection, single-use pairing, authenticated status access, expired-session rejection and authenticated WebSocket ping/pong. Added a dedicated GitHub Actions workflow to compile and test the PoC on changes. The test suite exercises the ASGI application in-process only: real browser/PWA behaviour, browser permissions, OS-level isolation and TLS remain unverified. No filesystem or transfer operations are exposed, and this is not production authentication.


The local-engine transport PoC now has six passing automated ASGI tests in GitHub Actions (run #3, Python 3.12). The suite caught and resolved a test-host mismatch before passing. It covers single-use pairing and HTTP/WebSocket authentication contracts only; browser and OS-level validation remain open.
