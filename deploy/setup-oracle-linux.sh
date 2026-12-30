#!/bin/sh
# One-time server setup for Oracle Linux 9: git, rsync, Docker + compose plugin, firewall.
# Run from your laptop (nothing is needed on the server beforehand):
#   ssh -i ~/.ssh/<key>.key opc@<IP> 'sh -s' < deploy/setup-oracle-linux.sh
set -eu

sudo dnf install -y dnf-plugins-core git rsync cronie
sudo dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo systemctl enable --now docker crond
sudo usermod -aG docker "$USER"

# firewalld is on and allows only SSH by default
sudo firewall-cmd --permanent --add-service=http --add-service=https
sudo firewall-cmd --reload

sudo docker run --rm hello-world
sudo docker compose version
echo "setup done: log in again so the docker group applies"
