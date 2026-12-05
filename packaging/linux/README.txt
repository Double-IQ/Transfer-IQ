TransferIQ for Linux (x86_64)

INSTALL
1. Extract the downloaded TransferIQ-Linux archive to a folder you own.
2. Double-click Install-TransferIQ.desktop. If Ubuntu marks it untrusted, right-click it and choose "Allow Launching", then open it and confirm "Run in Terminal".
3. After installation, launch TransferIQ from the Applications menu.
4. The engine starts on loopback only and opens http://localhost:8765 in your browser.

IMPORTANT
- Keep transferiq-picker in the same folder as transferiq-engine in the extracted archive. The installer copies both together.
- Do not run the engine as root and do not expose its port to your LAN.
- The local data directory is ~/.local/share/transferiq.
- The application binds to 127.0.0.1 only. Remote protected deployments require HTTPS.
- The first folder picker requires a graphical desktop session and Tk support.
- Stop the engine by closing its terminal window. Active transfers are lease-fenced and may need reconciliation if interrupted.
- FTP/FTPS uploads currently stage safely but do not promote; SFTP uploads and downloads have the implemented promotion paths documented in the project README.

UNINSTALL
Remove the "TransferIQ" application entry from ~/.local/share/applications and the installed binaries from ~/.local/opt/transferiq. Keep ~/.local/share/transferiq if you want to retain your account, profiles and transfer history.
