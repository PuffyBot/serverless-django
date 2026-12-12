#!/bin/bash
# First-boot script of a studio dev box. handle_ec2_creation fills in the values marked below (each one is
# validated first, so none contains a quote, a $ or a newline), and EC2 runs the result once, as root.
set -euo pipefail
exec > >(tee -a /var/log/user-data.log) 2>&1

# ---- Filled in by handle_ec2_creation ----
PROD_API_SERVER="@@PROD_API_SERVER@@"
STUDIO_SUBSCRIPTION="@@STUDIO_SUBSCRIPTION@@"
STUDIO_APP="@@STUDIO_APP@@"
STUDIO_APP_NAME="@@STUDIO_APP_NAME@@"
S3_BUCKET="@@S3_BUCKET@@"
APP_BOUNDARY="@@APP_BOUNDARY@@"
MODEL_ID="@@MODEL_ID@@"
# Only for a box that creates the app (isInitApp); empty on any other box.
STUDIO_EMAIL="@@STUDIO_EMAIL@@"
INIT_PASSWORD="@@INIT_PASSWORD@@"
GITHUB_SOURCE="@@GITHUB_SOURCE@@"

HOME_DIR=/home/ec2-user

# ---- This instance's public IP (IMDSv2: a new token for every call, they expire) ----
meta() {
  local t
  t=$(curl -sf -X PUT http://169.254.169.254/latest/api/token \
      -H "X-aws-ec2-metadata-token-ttl-seconds: 60") || return 1
  curl -sf -H "X-aws-ec2-metadata-token: $t" "http://169.254.169.254/latest/meta-data/$1"
}
PUBLIC_IP=""
for _ in $(seq 1 60); do        # the address can take a moment to show up; wait up to two minutes
  PUBLIC_IP=$(meta public-ipv4 || true)
  [ -n "$PUBLIC_IP" ] && break
  sleep 2
done
if ! [[ "$PUBLIC_IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
  echo "This instance has no public IPv4 address (got '$PUBLIC_IP'), so it cannot serve a web address."
  exit 1
fi
HOST="${PUBLIC_IP//./-}.sslip.io"
echo "Public address: $PUBLIC_IP -> https://$HOST"

# ---- dev-box.env (read by the dev servers, the coding agent and the dev-box server) ----
mkdir -p "$HOME_DIR/.config"
chown ec2-user:ec2-user "$HOME_DIR/.config"
ENV_FILE="$HOME_DIR/.config/dev-box.env"
(
  umask 077
  cat > "$ENV_FILE" <<EOF
CODING_AGENT_ORIGINS=https://$HOST
CODING_AGENT_BACKEND_URL=http://localhost:3000
CODING_AGENT_USE_SYSTEMD=1
CODING_AGENT_MODEL_ID=$MODEL_ID
VITE_API_SERVER=https://$HOST
VITE_CODING_AGENT_WS_URL=wss://$HOST/ws
VITE_HMR_WSS=1
PROD_API_SERVER=$PROD_API_SERVER
STUDIO_SUBSCRIPTION=$STUDIO_SUBSCRIPTION
STUDIO_APP=$STUDIO_APP
STUDIO_APP_NAME=$STUDIO_APP_NAME
S3_BUCKET=$S3_BUCKET
APP_BOUNDARY=$APP_BOUNDARY
EOF
  if [ -n "$INIT_PASSWORD" ]; then
    cat >> "$ENV_FILE" <<EOF
STUDIO_EMAIL=$STUDIO_EMAIL
INIT_PASSWORD=$INIT_PASSWORD
GITHUB_SOURCE=$GITHUB_SOURCE
EOF
  fi
)
chown ec2-user:ec2-user "$ENV_FILE"
chmod 600 "$ENV_FILE"

# ---- git identity for commits made on the box (the coding agent's Commit & Deploy) ----
# Written to the file directly, so it does not depend on which HOME this script runs with.
git config --file "$HOME_DIR/.gitconfig" user.name "dev-box"
git config --file "$HOME_DIR/.gitconfig" user.email "dev-box@example.invalid"
chown ec2-user:ec2-user "$HOME_DIR/.gitconfig"

# ---- Caddy: a Caddyfile for this address, no certificate state from the image, then start it ----
cat > /etc/caddy/Caddyfile <<EOF
$HOST {
    handle /ws* {
        reverse_proxy 127.0.0.1:8765
    }
    handle /dev-box/* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/* {
        reverse_proxy 127.0.0.1:3000
    }
    handle {
        reverse_proxy 127.0.0.1:5173
    }
}
EOF
chown root:caddy /etc/caddy/Caddyfile
chmod 640 /etc/caddy/Caddyfile
systemctl stop caddy || true          # it may have started at boot with the image's old Caddyfile
rm -rf /var/lib/caddy/.local/share/caddy
systemctl enable --now caddy

# ---- The dev-box server probably started at boot, before dev-box.env existed. Restart it so it reads the
# ---- file. (Best effort: if it fails, the server reads the file again the next time it starts.)
runuser -u ec2-user -- env "XDG_RUNTIME_DIR=/run/user/$(id -u ec2-user)" \
  systemctl --user restart dev-box-server || echo "Could not restart dev-box-server"

echo "User data finished"
