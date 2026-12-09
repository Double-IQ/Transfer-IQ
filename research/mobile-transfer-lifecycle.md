# Mobile transfer lifecycle and capability boundaries

**Status:** Architecture recommendation — research in progress; mobile implementation and device validation outstanding.

## Executive recommendation

Treat Android and iOS/iPadOS primarily as **mobile control clients** for a persistent TransferIQ engine running on a desktop or remote host. The mobile PWA can create jobs, monitor progress, browse permitted remote locations and reconnect to the engine, but it must not promise that a browser/PWA can keep arbitrary FTP, FTPS or SFTP sockets alive after the phone is locked or the app is backgrounded.

If direct phone-to-server transfers are required, they need platform-specific native execution adapters or OS-managed transfer APIs. They are not supplied by the shared PWA alone.

## Why the PWA cannot be the mobile transfer engine

- Mobile browsers and installed PWAs are subject to operating-system background suspension and termination.
- A service worker is event-driven and may be stopped when idle; it is not a persistent daemon or a reliable long-running transfer process.
- A web page being hidden, screen locked, browser closed or device placed in low-power conditions can lose execution time and network continuity.
- The browser does not provide unrestricted raw FTP/SFTP sockets. A PWA cannot turn itself into a native FTP/SFTP client by remaining installed.
- Therefore durable transfer ownership, retries, credentials and finalisation must live in the desktop/remote engine or a native mobile component.

## Android

### PWA-only mode
- The PWA is a control/monitoring interface.
- Closing the tab or backgrounding the installed PWA may suspend its JavaScript and network connection.
- The engine continues only if it is running independently on a desktop or remote host.
- On return, the PWA authenticates/reconnects, fetches a fresh transfer snapshot and resumes event replay from its durable cursor.
- Do not use a browser timer, service worker or push notification as the transfer scheduler.

### Direct device transfers (future native capability)
Android provides native mechanisms intended for background work:
- **User-Initiated Data Transfer jobs** for user-started transfers that need visible progress.
- **WorkManager** for deferrable/retryable work that must tolerate interruption.
- **Foreground services** only where a supported service type and current platform restrictions genuinely fit; the user must receive the required ongoing notification.
- Battery optimisation, standby buckets, data saver, app restrictions and Android-version-specific quotas affect execution. No mechanism guarantees uninterrupted operation under every device/vendor policy.

A native adapter could own protocol sockets and persist checkpoints, but must implement cancellation, process death, retry, notification, quota and remote-server compatibility handling. The PWA cannot invoke these APIs directly without a native host/bridge.

## iOS and iPadOS

### PWA-only mode
- Treat background execution as unavailable for arbitrary long-running transfers.
- When backgrounded, ordinary app execution is limited and the system may suspend the process.
- Background fetch and processing tasks are scheduled opportunities, not continuous execution guarantees.
- Push notifications are signals to refresh state, not a mechanism to keep FTP/SFTP sockets alive.
- Consequently, the iOS PWA should control an independently running desktop/remote engine for reliable transfers.

### Native app capability
Apple provides background URLSession for HTTP/HTTPS uploads and downloads, with system-managed execution that can continue while the app is suspended and deliver completion events after relaunch. It has important restrictions:
- Only HTTP and HTTPS protocols are supported by background sessions.
- Background uploads must be file-based; data/stream uploads do not survive app exit.
- The system controls scheduling and may defer discretionary tasks.
- It does not directly provide FTP, FTPS or SFTP transport.

Other background modes and continued-processing APIs are narrowly scoped, require declared capabilities and user-initiated/eligible work, and must not be treated as a general-purpose persistent socket daemon. A native iOS FTP/SFTP adapter would need a separately validated platform-compliant design; do not promise arbitrary transfers continue indefinitely when the app is backgrounded.

## Mobile product behavior

| User action / device state | PWA controlling remote engine | PWA-only direct transfer |
|---|---|---|
| Switch to another app | Remote engine continues | May suspend; no continuity promise |
| Lock screen | Remote engine continues | May suspend; no continuity promise |
| Close PWA/browser | Remote engine continues | UI and transfer execution may stop |
| Lose mobile network | Engine continues; UI reconnects later | Transfer interrupted; recover only if protocol/server supports it |
| Phone reboots | Remote engine continues | Local process ends; reconcile persisted state on next launch |
| Remote engine offline | Queue only if server contract supports durable queued jobs | Not applicable |
| Native Android transfer adapter | Remote engine still preferred | Eligible user-initiated jobs may continue under OS rules |
| Native iOS background URLSession | Remote engine still preferred | HTTP/HTTPS transfers only, subject to URLSession constraints |

The PWA must clearly distinguish **engine transfer state** from **mobile UI connection state**. A disconnected phone does not mean the remote transfer failed.

## Architecture implications
1. Keep the existing PWA as the shared cross-platform interface.
2. Make remote/desktop engine mode the dependable mobile transfer path.
3. On mobile, show whether a job is executing on a named connected engine, queued on that engine, paused, or interrupted.
4. When the mobile UI disconnects, preserve job state server-side and recover with the existing snapshot/cursor event protocol.
5. Never store long-lived FTP/SFTP secrets in service-worker caches, browser local storage or push payloads.
6. Treat local phone file selection as a user-mediated import/export operation; platform file pickers and temporary file grants need separate validation.
7. Add native mobile adapters only as a later, separately scoped phase after protocol, lifecycle, battery, notification and store-policy feasibility tests.
8. Do not claim cross-platform feature parity where the OS does not provide equivalent background execution.

## Acceptance tests

### Shared PWA / remote engine
- Start an FTP, FTPS and SFTP job from Android and iOS PWA clients against a remote engine.
- Background, lock, close and reopen the PWA; verify the engine continues and the UI recovers the correct state.
- Drop and restore mobile connectivity; verify snapshot plus durable event replay, with no duplicate job creation.
- Reboot the mobile device; verify the remote job remains independent of it.
- Confirm UI connection loss is not displayed as transfer failure.
- Confirm credentials and event payloads are not exposed in browser storage, service-worker caches or push notifications.

### Android native adapter (future gate)
- Exercise user-initiated transfer jobs, notification visibility, cancellation, app process death, reboot, battery saver, standby buckets, data saver and vendor battery restrictions across supported Android versions.
- Confirm the adapter uses the right job API and handles quota/defer/retry without falsely reporting completion.
- Test large FTP/FTPS/SFTP transfers and server disconnect/resume behavior.

### iOS native adapter (future gate)
- Test background URLSession HTTP/HTTPS upload/download, file-based upload, relaunch callbacks, discretionary scheduling, cancellation, network changes and device reboot.
- Explicitly verify that FTP, FTPS and SFTP are not incorrectly routed through background URLSession.
- Any alternative native protocol execution must pass App Review/platform capability review and real-device suspension tests before being advertised.

## Decision register
- **Recommended:** mobile PWA is primarily a control/monitoring client for a persistent remote/desktop engine.
- **Recommended:** do not promise PWA-only FTP/FTPS/SFTP transfers continue while backgrounded or screen-locked.
- **Recommended:** remote engine owns durable jobs, credentials, retries, transfer finalisation and event history.
- **Deferred:** native Android transfer execution using platform user-initiated jobs/WorkManager as appropriate.
- **Deferred:** native iOS transfer execution; background URLSession is suitable for HTTP/HTTPS only, not FTP/FTPS/SFTP.
- **Open:** whether a future native mobile product is justified by user demand and app-store/platform feasibility.
- **Open:** mobile file-picker behavior, local file permissions and temporary file lifetime on each supported browser/OS combination.

## Official platform references
- Android, [Data transfer background task options](https://developer.android.com/develop/background-work/background-tasks/data-transfer-options)
- Android, [User-Initiated Data Transfer jobs](https://developer.android.com/develop/background-work/background-tasks/uidt)
- Android, [Power management resource limits](https://developer.android.com/topic/performance/power/power-details)
- Apple, [Configuring background execution modes](https://developer.apple.com/documentation/xcode/configuring-background-execution-modes)
- Apple, [Background download sessions](https://developer.apple.com/documentation/foundation/downloading-files-in-the-background)
- Apple, [Choosing background strategies](https://developer.apple.com/documentation/BackgroundTasks/choosing-background-strategies-for-your-app)

These sources describe native platform capabilities. They do not establish that a PWA receives those capabilities, or that every FTP/FTPS/SFTP implementation is permitted to run continuously in the background.