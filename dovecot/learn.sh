#!/bin/sh
set -eu
case "$1" in
  spam|ham) ;;
  *) exit 1 ;;
esac
exec curl --silent --show-error --fail --max-time 8 --connect-timeout 2 \
  -H @/run/mp-rspamd.header -H 'Content-Type: message/rfc822' \
  --data-binary @- --output /dev/null "http://rspamd:11334/learn$1"
