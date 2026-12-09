#!/bin/sh
set -eu

SOURCE_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
INSTALL_DIR="$HOME/.local/opt/transferiq"
APPLICATIONS_DIR="$HOME/.local/share/applications"

if [ "$(uname -s)" != "Linux" ]; then
  printf '%s\n' "This installer is for Linux desktop systems." >&2
  exit 1
fi
if [ ! -x "$SOURCE_DIR/transferiq-engine" ] || [ ! -x "$SOURCE_DIR/transferiq-picker" ] || [ ! -x "$SOURCE_DIR/transferiq-updater" ]; then
  printf '%s\n' "The engine and native picker executables must be beside this installer." >&2
  exit 1
fi

mkdir -p "$INSTALL_DIR" "$APPLICATIONS_DIR" "$HOME/.local/share/transferiq"
chmod 0700 "$HOME/.local/share/transferiq"
install -m 0755 "$SOURCE_DIR/transferiq-engine" "$INSTALL_DIR/transferiq-engine"
install -m 0755 "$SOURCE_DIR/transferiq-picker" "$INSTALL_DIR/transferiq-picker"
install -m 0755 "$SOURCE_DIR/transferiq-updater" "$INSTALL_DIR/transferiq-updater"

cat > "$APPLICATIONS_DIR/transferiq.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=TransferIQ
Comment=Secure FTP, FTPS and SFTP file transfer manager
Exec="$INSTALL_DIR/transferiq-engine"
Terminal=true
Categories=Network;FileTransfer;
StartupNotify=true
EOF
chmod 0644 "$APPLICATIONS_DIR/transferiq.desktop"

printf '%s\n' "TransferIQ has been installed for this Linux user."
printf '%s\n' "Launch it from the Applications menu. The local PWA opens automatically."
printf '%s\n' "Application files: $INSTALL_DIR"
printf '%s\n' "Private engine data: $HOME/.local/share/transferiq"
