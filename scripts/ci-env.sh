# Source in a disposable CI runner only. Never persist generated values.
set -euo pipefail
for name in MYSQL_ROOT_PASSWORD ANALYTICS_PASSWORD APP_PASSWORD JWT_SECRET MCP_SECRET; do
  value=$(openssl rand -hex 32)
  echo "::add-mask::$value"
  export "$name=$value"
done
unset value
