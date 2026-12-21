#!/bin/sh
# Export the newest VidBee cookies.txt bilibili entries for RSSHub's BILIBILI_COOKIE_* config.
set -eu

latest=$(ls -t /cookies/*-cookies.txt 2>/dev/null | head -n 1 || true)
if [ -n "$latest" ]; then
  cookie=$(awk -F'\t' '
    $0 ~ /^#/ && $0 !~ /^#HttpOnly_/ { next }
    {
      d = $1
      sub(/^#HttpOnly_/, "", d)
      if (d !~ /(^|\.)bilibili\.com$/) next
      n = $6
      v = $7
      if (n == "" || v == "") next
      if (!(n in seen)) {
        order[++count] = n
        seen[n] = 1
      }
      val[n] = v
    }
    END {
      sep = ""
      for (i = 1; i <= count; i++) {
        n = order[i]
        printf "%s%s=%s", sep, n, val[n]
        sep = "; "
      }
    }
  ' "$latest")
  if [ -n "$cookie" ]; then
    export BILIBILI_COOKIE_VIDBEE="$cookie"
  fi
fi

exec npm run start
