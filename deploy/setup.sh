#!/usr/bin/env bash
# One-time setup on a fresh Ubuntu 24.04 server. Re-run it any time to rebuild after `git pull`.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Installing Docker"
if ! command -v docker >/dev/null; then
  sudo apt-get update -y
  sudo apt-get install -y docker.io docker-compose-v2
  sudo systemctl enable --now docker
fi

echo "==> Adding 2 GB swap (small servers run out of memory while building)"
if ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

if [ ! -f .env.prod ]; then
  echo "==> First-time configuration"
  read -r -p "Domain name for HTTPS (leave blank to use plain HTTP on the server IP): " DOMAIN
  read -r -p "Dashboard username [admin]: " BASIC_USER; BASIC_USER=${BASIC_USER:-admin}
  read -r -s -p "Dashboard password: " PW; echo
  read -r -s -p "Groq API key (optional, only needed for the Replay button): " GROQ; echo

  HASH=$(sudo docker run --rm caddy:2-alpine caddy hash-password --plaintext "$PW")
  SITE=${DOMAIN:-:80}
  sed -e "s|SITE|$SITE|" -e "s|BASIC_USER|$BASIC_USER|g" -e "s|BASIC_HASH|$HASH|g" deploy/Caddyfile.template > deploy/Caddyfile

  API_KEY=$(openssl rand -hex 24)
  umask 077
  cat > .env.prod <<ENV
DB_PASSWORD=$(openssl rand -hex 16)
AGENTSCOPE_API_KEY=$API_KEY
GROQ_API_KEY=$GROQ
ENV
  echo "$SITE" > deploy/.site
  echo
  echo "Save this API key. Your agents and CI need it:  $API_KEY"
fi

echo "==> Building and starting (the first build takes 5-10 minutes)"
sudo docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build

SITE=$(cat deploy/.site)
echo
echo "Done. Open:  $([ "$SITE" = ":80" ] && echo "http://<your server IP>" || echo "https://$SITE")"
echo "Point your agents at it:  AGENTSCOPE_ENDPOINT=<that URL>   AGENTSCOPE_API_KEY=<the key above>"
