# Local file access and platform permission boundaries

**Status:** Architecture recommendation implemented in part — private root bindings, revocation, POSIX no-follow browsing/opening, same-directory staging and a local-only native folder-picker flow are implemented. The picker issues a five-minute, owner-bound, single-use selection handle; the browser exchanges it for a least-privilege root grant. Selection handles are stored hashed and the absolute path stays private to the engine. Windows secure filesystem support, native pairing polish, installers and device validation remain outstanding.

## Executive recommendation

Keep three separate concepts explicit:
1. **PWA selection permission:** what the user has allowed the browser/app interface to select or read.
2. **Engine filesystem authority:** what the process running the transfer engine can actually open, read, write, rename and delete under its OS identity.
3. **Transfer handoff:** how bytes move between a device selected in the PWA and the engine that performs the protocol transfer.

A browser File/Directory handle is not an operating-system path or a transferable permission for the backend engine. Do not pass browser paths to the engine and assume it can access them. Do not give the engine unrestricted filesystem access merely because the user selected one file.

## Core architecture model

### Desktop local mode
- The local engine runs as the signed-in OS user by default and owns actual local filesystem I/O.
- The user selects or authorises one or more local roots through a trusted OS/browser picker flow. The current local POSIX engine now opens a native Tk directory chooser from the authenticated localhost PWA; the engine itself receives the selected path and registers an opaque root. The initial grant is list/read/create/rename (no delete).
- The engine stores its own validated root grants and exposes opaque root IDs and relative paths to the PWA; it does not accept arbitrary absolute paths from the browser.
- A browser File System Access API handle may be used for browser-mediated import/export where supported, but it is not the engine's authority and must not be confused with an engine root grant.
- Root grants must be revocable. Every operation revalidates the root ID, owner, operation, relative path and current OS access.

### Remote engine mode
- The remote engine can access only its own configured server-side roots and OS-authorised directories.
- A remote engine cannot browse a phone or desktop's local disk merely because the PWA is open there.
- Local-to-remote transfer requires the PWA/native client to stream or stage the selected local file to an authenticated engine upload endpoint, or use a future native agent.
- Remote-to-local transfer requires the client to receive/download the bytes and save them through a user-authorised file picker or native file provider.
- Remote server-side copy/move operations remain inside the remote engine and do not need to route bytes through the PWA.

### Transfer handoff design
- Prefer resumable, chunked upload/download operations for large files, with per-job ownership, integrity checks, bounded temporary storage, expiry and cleanup.
- A client disconnect must not cause a partially uploaded object to be treated as a completed source file.
- Promote staged uploads atomically only after size/hash/metadata validation; never expose unverified staging files as completed transfers.
- Browser-selected files may become unreadable if the page is closed, permission is revoked, or a provider's temporary resource expires. Persist only opaque handles where supported and re-check permission at use time.
- Do not place file contents, long-lived file URLs, credentials or access tokens in logs, diagnostics or push notifications.

## Browser/PWA capabilities

The web File System Access API can expose user-selected file and directory handles in supporting secure-context browsers. Access is permission-gated; permission can be revoked or require renewal, and support differs by browser and platform. The app must feature-detect APIs and provide a fallback using ordinary file input, drag/drop and browser download/save flows.

Design constraints:
- Invoke file and directory pickers only in direct response to a user action.
- Request the minimum access needed: read for upload sources, write for download destinations, and directory scope only where the user explicitly selects it.
- Check/query permission before every long operation and handle denial/revocation without losing the job record.
- Do not assume permission persists after all tabs close, across browsers, or across operating systems.
- Store browser handles only as convenience state in origin-scoped storage; they are not engine-side grants and must be revalidated.
- Treat browser support for directory pickers, writable handles, drag/drop handles and persistence as capability-specific rather than universal PWA support.

## Platform comparison

### Windows desktop
- The proposed local Python engine runs under a dedicated per-user identity by default; ordinary OS ACLs determine its actual access.
- The engine must not rely on a broad Windows packaged-app filesystem capability unless the product is deliberately packaged as that app type.
- If packaged WinUI/MSIX components are later used, Windows file pickers and declared capabilities have their own access rules; this is not the same model as an unpackaged Python process.
- User-selected roots should be converted into engine-owned grants only after the engine validates the selected location and its own access.
- Never elevate the engine or run it as Administrator just to make transfers work. Explain access-denied errors and let the user deliberately choose another permitted location.

### Linux desktop
- An ordinary per-user engine process is governed by Unix ownership, mode bits, ACLs, mount options and any sandbox policy.
- If packaged in a sandbox such as Flatpak, use the XDG Desktop Portal FileChooser and Document Portal rather than assuming host paths are directly visible.
- Portal-selected documents are exposed through a controlled document mount with granted permissions; this differs from unrestricted host filesystem access.
- Do not assume all Linux distributions use the same desktop portal backend or that every file chooser returns identical URI/path behavior.

### macOS desktop
- An unsandboxed per-user engine is governed by the user's OS permissions and privacy controls.
- If the product is sandboxed, user-selected files/directories require security-scoped access; persistent access uses security-scoped bookmarks and must be started/stopped correctly.
- Coordinate access to external documents using the platform file-coordination mechanisms where required.
- Decide the distribution/sandbox model before claiming that a selected directory remains accessible to the engine after restart.

### Android
- A native app should use the Storage Access Framework for document and directory selection.
- `ACTION_OPEN_DOCUMENT` grants access to selected document URIs; `ACTION_OPEN_DOCUMENT_TREE` grants access to a user-selected directory tree.
- Persistable URI permission must be explicitly taken when long-term access is required; URI grants are not arbitrary filesystem paths.
- A PWA can use browser file input and supported web APIs, but it does not receive the native app's SAF URI grants or general storage access.
- For remote-engine transfers, selected phone files must be uploaded through the client handoff path; downloads must be saved through browser/native picker flows.

### iOS and iPadOS
- A native app uses the document picker to access files in Files, iCloud Drive and third-party File Provider locations.
- Open/move operations can return security-scoped URLs; access must be started and stopped correctly, and file coordination used for external documents.
- Import mode returns a temporary copy that is only guaranteed until the app terminates; copy it into durable app-controlled staging if it must survive longer.
- Directory selection can grant access to the selected directory and descendants, and a security-scoped bookmark can support later access where permitted.
- A PWA does not inherit native document-picker security scopes or bookmarks. Browser selection and download behavior must be treated separately.

## API and security implications

- The existing API's filesystem root and relative-path operations should use opaque `root_id` values, never client-supplied absolute paths.
- Root records are owner-scoped and bind to an engine-local canonical directory plus allowed operations (list/read/write/create/rename/delete). The native picker and grant endpoints require an authenticated CSRF-protected session, exact localhost hostname and loopback peer; remote HTTPS hosts cannot invoke them. The selection capability is single-use and expires after five minutes.
- Validate path segments, canonicalise safely, reject traversal, and defend against symlink/reparse-point escape and time-of-check/time-of-use races.
- Revalidate OS access on every operation; permissions can change after a root was registered.
- A selected root is not permission to access its parent, siblings, mount points or network shares outside the granted boundary.
- Use least privilege; do not run as root, LocalSystem or Administrator for ordinary transfers.
- Remote engine root configuration is an administrator/owner action, not a browser-supplied path on each API call.
- Local phone/desktop file handoff must use authenticated, size-limited, rate-limited, resumable operations with quotas and cleanup.
- Enforce destination overwrite policy, atomic finalisation where supported, no-follow/symlink protections, disk-space checks and audit-safe error reporting.

## Recommended user experience

1. The PWA shows **Local device** and **Connected engine** as distinct file locations.
2. In desktop local mode, the user adds a permitted local folder once; the engine returns a named root (for example, `Home`, `Downloads` or a custom label), not an absolute path.
3. In remote mode, the connected engine shows only its configured server roots.
4. To transfer from the phone/computer to a remote engine, the user chooses a local file and the client uploads it to a resumable staging job before the remote protocol transfer begins.
5. To transfer from a remote engine to the phone/computer, the client downloads the completed staged result and prompts the user to save it.
6. Display the source, destination, engine executing the job, permission state and staging/transfer/finalisation phases separately.
7. If access is revoked or a file disappears, pause/fail with a precise recoverable message; never silently substitute another path.

## Acceptance tests

### Browser/PWA
- Feature-detect file input, drag/drop, file/directory picker and writable handle support on each supported browser/OS combination.
- Test denied, revoked, expired and re-requested permissions, including after closing all tabs and reopening the installed PWA.
- Verify a browser handle is never treated as a backend filesystem path or engine root grant.
- Test large file streaming, memory limits, interrupted uploads/downloads, duplicate retries and staged-file cleanup.

### Desktop engines
- Test read/write/list/create/rename/delete against allowed and denied roots under the actual non-elevated engine identity.
- Test symlinks, junctions/reparse points, hard links, traversal, mount points, removable media, network shares and root replacement races.
- Test permission changes after root registration and verify access is rechecked on each operation.
- Test upgrade, restart, logout and recovery with registered root metadata; fail safely if a root is missing or inaccessible.
- Test Windows ACLs, Linux ownership/ACL/sandbox portals and macOS privacy/sandbox bookmarks on real supported configurations.

### Mobile clients
- Android: test SAF document and tree URIs, persistable permission take/revoke, cloud document providers, removable storage and provider disconnection.
- iOS/iPadOS: test import temporary-copy lifetime, open/move security scopes, directory bookmarks, iCloud/provider placeholders, coordination conflicts and app termination.
- Verify remote transfers use explicit upload/download handoff and never claim the remote engine can directly access phone-local paths.

## Decision register
- **Recommended:** engine-owned filesystem access is authoritative; browser picker permissions are a separate client-side capability.
- **Recommended:** expose opaque owner-scoped root IDs and relative paths, not absolute paths.
- **Recommended:** remote engines access only configured server roots; local device files move through an authenticated resumable handoff.
- **Recommended:** default desktop engine identity is the interactive user, without elevation.
- **Recommended:** Android native access uses SAF; iOS native access uses document picker/security-scoped URLs.
- **Deferred:** exact browser API mix and support matrix, to be confirmed by implementation-time device/browser tests.
- **Deferred:** native mobile file-transfer bridge; not required for the initial PWA remote-control model.
- **Open:** exact desktop packaging/sandbox strategy for Windows, Linux and macOS.
- **Open:** whether desktop local mode needs a first-run root picker, per-operation picker, or both; recommend first-run root registration plus per-operation selection for one-off paths.

## Official platform references
- Web, [MDN File System API](https://developer.mozilla.org/en-US/docs/Web/API/File_System_API)
- Chrome, [File System Access API](https://developer.chrome.com/docs/capabilities/web-apis/file-system-access)
- Android, [Access documents and other files from shared storage](https://developer.android.com/training/data-storage/shared/documents-files)
- Android, [Intent ACTION_OPEN_DOCUMENT / ACTION_OPEN_DOCUMENT_TREE](https://developer.android.com/reference/android/content/Intent)
- Apple, [Providing access to directories](https://developer.apple.com/documentation/uikit/providing-access-to-directories)
- Apple, [UIDocumentPickerViewController](https://developer.apple.com/documentation/uikit/uidocumentpickerviewcontroller)
- Apple, [NSURL security-scoped URLs](https://developer.apple.com/documentation/foundation/nsurl)
- Microsoft, [File access permissions for Windows apps](https://learn.microsoft.com/en-us/windows/apps/develop/files/file-access-permissions)
- Microsoft, [Windows file system access and privacy](https://support.microsoft.com/en-us/windows/privacy/windows-file-system-access-and-privacy)
- XDG Desktop Portal, [FileChooser](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.FileChooser.html)
- XDG Desktop Portal, [Documents portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Documents.html)

These references describe platform-specific native and browser mechanisms. Actual TransferIQ access depends on the selected packaging model, browser support, engine identity and explicit user grants; the implementation must verify these at runtime.