#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
VENV_DIR="$PROJECT_DIR/.venv"

echo "Setting up whisper-flow-local..."

# Check and install apt packages
echo "Checking system dependencies..."
packages_to_install=()
for pkg in wl-clipboard wtype ydotool libnotify-bin libportaudio2; do
    if ! dpkg -l | grep -q "^ii  $pkg"; then
        packages_to_install+=("$pkg")
    fi
done

if [ ${#packages_to_install[@]} -gt 0 ]; then
    echo "Installing packages: ${packages_to_install[*]}"
    sudo apt install -y "${packages_to_install[@]}"
fi

# Check and configure input group
echo "Checking input group membership..."
if ! id -nG "$USER" | grep -qw input; then
    echo "Adding $USER to input group"
    sudo usermod -aG input "$USER"
fi

# Check and configure udev rule
echo "Checking udev rule for /dev/uinput..."
if [ ! -f /etc/udev/rules.d/60-uinput.rules ]; then
    echo "Installing udev rule"
    echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/60-uinput.rules > /dev/null
fi

# Check and configure modules-load
echo "Checking uinput module loading..."
if [ ! -f /etc/modules-load.d/uinput.conf ]; then
    echo "Installing modules-load.d entry for uinput"
    echo 'uinput' | sudo tee /etc/modules-load.d/uinput.conf > /dev/null
fi

# Reload udev rules if any changes were made
echo "Reloading udev rules..."
sudo udevadm control --reload
sudo udevadm trigger

# Create Python virtual environment and install package
echo "Setting up Python environment..."
if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
fi

# Activate venv and install package (with CUDA libs if an NVIDIA GPU is present)
source "$VENV_DIR/bin/activate"
if command -v nvidia-smi &> /dev/null; then
    pip install -e "$PROJECT_DIR[cuda]"
else
    pip install -e "$PROJECT_DIR"
fi

# Install and enable a ydotoold user service (the apt package ships none)
if command -v ydotoold &> /dev/null; then
    echo "Installing ydotoold user service..."
    mkdir -p ~/.config/systemd/user/
    cat > ~/.config/systemd/user/ydotoold.service <<'EOF'
[Unit]
Description=ydotool user daemon (uinput virtual keyboard)

[Service]
ExecStart=/usr/bin/ydotoold --socket-path=%t/.ydotool_socket --socket-own=%U:%G
Restart=on-failure

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable ydotoold.service || true
    systemctl --user restart ydotoold.service || true
fi

# Install systemd user unit
echo "Installing systemd user unit..."
mkdir -p ~/.config/systemd/user/
cp "$SCRIPT_DIR/whisper-flow-local.service" ~/.config/systemd/user/
systemctl --user daemon-reload

echo ""
echo "Setup complete!"
echo "IMPORTANT: Log out and back in for group changes to take effect."
echo ""
echo "Next steps:"
echo "  1. Log out and back in"
echo "  2. Run: flow doctor"
echo "  3. Run: flow init-config (if config doesn't exist)"
echo "  4. Run: flow start (or enable with: systemctl --user enable whisper-flow-local)"
