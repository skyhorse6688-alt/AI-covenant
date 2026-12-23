#!/usr/bin/env bash
# AI Covenant health monitor (run every 5 min via /etc/cron.d/ai-covenant)
# Checks: systemd service, public /api/health, TLS cert expiry days, disk usage.
# Logs one line per run to /var/log/ai-covenant/monitor.log; exits non-zero on ALERT.
set -uo pipefail
LOG=/var/log/ai-covenant/monitor.log
mkdir -p /var/log/ai-covenant
TS="$(date -Is)"
fail=0
msg=""
if systemctl is-active --quiet ai-covenant; then msg="$msg service=active"; else msg="$msg service=DOWN"; fail=1; fi
if curl -fsS --max-time 10 https://aicovenant.top/api/health 2>/dev/null | grep -q '"ok": *true'; then msg="$msg health=ok"; else msg="$msg health=FAIL"; fail=1; fi
end=$(echo | timeout 8 openssl s_client -servername aicovenant.top -connect aicovenant.top:443 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
if [ -n "${end:-}" ]; then
  days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
  msg="$msg cert_days=$days"
  if [ "$days" -lt 10 ]; then msg="$msg cert=EXPIRING"; fail=1; fi
fi
du=$(df -P / | awk 'NR==2{print $5}')
msg="$msg disk=$du"
if [ "$fail" -eq 0 ]; then
  echo "$TS OK $msg" >> "$LOG"
else
  echo "$TS ALERT $msg" >> "$LOG"
fi
exit "$fail"
