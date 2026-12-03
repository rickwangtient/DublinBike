#!/usr/bin/env bash
# Run once on the fresh Ubuntu 24.04 VM:  bash deploy/setup_vm.sh
# Installs Docker Engine + Compose plugin from Docker's apt repo and adds you to the docker group.
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then
  echo "Run as your normal user (it uses sudo), not as root." >&2
  exit 1
fi

sudo apt-get update
sudo apt-get install -y ca-certificates curl rsync

sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${UBUNTU_CODENAME:-$VERSION_CODENAME} stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

# Postgres needs some memory headroom on a 4 GB VM; a small swap file helps the image build.
if ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo
echo "Docker installed: $(sudo docker --version)"
echo "Log out and back in (or run: newgrp docker) so 'docker' works without sudo."
