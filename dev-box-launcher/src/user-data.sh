#!/bin/bash
set -euo pipefail
exec > >(tee -a /var/log/user-data.log) 2>&1

# ---- Set these ----
ALLOC_ID="eipalloc-0123456789abcdef0"
PROD_API_SERVER="https://d7i5c62g7weaq.cloudfront.net"
MODEL_ID="us.anthropic.claude-sonnet-4-6"

# ---- Instance details from IMDSv2 ----
TOKEN=$(curl -s -X PUT http://169.254.169.254/latest/api/token \
-H "X-aws-ec2-metadata-token-ttl-seconds: 60")
meta() { curl -s -H "X-aws-ec2-metadata-token: $TOKEN" "http://169.254.169.254/latest/meta-data/$1"; }
INSTANCE_ID=$(meta instance-id)
REGION=$(meta placement/region)

# ---- Attach the Elastic IP and work out the hostname ----
aws ec2 associate-address --region "$REGION" \
--instance-id "$INSTANCE_ID" --allocation-id "$ALLOC_ID" --allow-reassociation
EIP=$(aws ec2 describe-addresses --region "$REGION" --allocation-ids "$ALLOC_ID" \
--query 'Addresses[0].PublicIp' --output text)
HOST="${EIP//./-}.sslip.io"

# Wait (up to ~60s) until the instance actually egresses through that address
for _ in $(seq 1 30); do
[ "$(curl -s --max-time 3 https://checkip.amazonaws.com || true)" = "$EIP" ] && break
sleep 2
done

# ---- dev-box.env (read by the dev servers and the dev-box server) ----
cat > /home/ec2-user/.config/dev-box.env <<EOF
CODING_AGENT_ORIGINS=https://$HOST
CODING_AGENT_BACKEND_URL=http://localhost:3000
CODING_AGENT_USE_SYSTEMD=1
CODING_AGENT_MODEL_ID=$MODEL_ID
VITE_API_SERVER=https://$HOST
VITE_CODING_AGENT_WS_URL=wss://$HOST/ws
VITE_HMR_WSS=1
PROD_API_SERVER=$PROD_API_SERVER
EOF
chown ec2-user:ec2-user /home/ec2-user/.config/dev-box.env
chmod 600 /home/ec2-user/.config/dev-box.env

# ---- git identity for commits made on the box (the coding agent's Commit & Deploy) ----
# Written to the file directly, so it does not depend on which HOME this script runs with.
git config --file /home/ec2-user/.gitconfig user.name "dev-box"
git config --file /home/ec2-user/.gitconfig user.email "dev-box@example.invalid"
chown ec2-user:ec2-user /home/ec2-user/.gitconfig

# ---- Caddy: new Caddyfile, drop the old certificate state, (re)start ----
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
systemctl stop caddy || true
rm -rf /var/lib/caddy/.local/share/caddy
systemctl enable --now caddy

# ---- Caddy certificate watchdog ----
# Caddy gives up on some ACME errors (such as Let's Encrypt's passing "Certificate not found" when it
# downloads a just-issued certificate) and does not retry until it is restarted, which leaves the box
# without HTTPS. This restarts Caddy when it has no certificate after a failed attempt, a few times at most:
# Let's Encrypt allows 5 certificates a week for one hostname. Its log: journalctl -u caddy-cert-watchdog
cat > /usr/local/bin/caddy-cert-watchdog <<'EOF'
#!/bin/bash
# Usage: caddy-cert-watchdog HOST
HOST="$1"
MAX_RESTARTS=3
CHECK_SECONDS=15
RESTART_AFTER_SECONDS=300   # restart even with no failure logged, if there is still no certificate by then
RETRY_DELAY_SECONDS=60      # before a restart, give a passing CA problem time to clear

has_cert() { compgen -G "/var/lib/caddy/.local/share/caddy/certificates/*/$HOST/$HOST.crt" > /dev/null; }

restarts=0
since=$(date +%s)
until has_cert; do
    sleep "$CHECK_SECONDS"
    has_cert && break
    log=$(journalctl -u caddy --no-pager -o cat --since "@$since" 2>/dev/null)
    if grep -q 'rateLimited' <<<"$log"; then
        echo "no certificate for $HOST: Let's Encrypt rate limit reached, not retrying"
        exit 1
    fi
    if grep -q '"msg":"job failed"' <<<"$log" || [ $(( $(date +%s) - since )) -ge "$RESTART_AFTER_SECONDS" ]; then
        if [ "$restarts" -ge "$MAX_RESTARTS" ]; then
            echo "no certificate for $HOST after $restarts restarts of caddy, giving up"
            exit 1
        fi
        restarts=$((restarts + 1))
        echo "no certificate for $HOST yet: restarting caddy ($restarts/$MAX_RESTARTS) in ${RETRY_DELAY_SECONDS}s"
        sleep "$RETRY_DELAY_SECONDS"
        has_cert && break
        since=$(date +%s)
        systemctl restart caddy
    fi
done
echo "certificate for $HOST is in place"
EOF
chmod 755 /usr/local/bin/caddy-cert-watchdog
systemd-run --unit=caddy-cert-watchdog --no-block /usr/local/bin/caddy-cert-watchdog "$HOST" \
    || echo "could not start the caddy certificate watchdog"
