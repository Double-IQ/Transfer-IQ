TransferIQ for Linux (x86_64)

INSTALL
1. Extract the downloaded TransferIQ-Linux archive to a folder you own.
2. Double-click Install-TransferIQ.desktop. If Ubuntu asks whether to trust or launch it, choose "Allow Launching" or "Run as a Program".
3. If it opens in a text editor, right-click the file, choose Properties > Permissions, enable "Allow executing file as a program", close Properties, then launch it again.
4. After installation, launch TransferIQ from the Applications menu.
5. The engine starts on loopback only and opens http://localhost:8765 in your browser.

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
