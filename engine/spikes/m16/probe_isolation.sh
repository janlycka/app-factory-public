#!/bin/sh
# Spike F (M16): what is visible inside the sandbox (ADR-019 section 5).
# Never reads a secret: only test -e and directory listings of non-secret folders.
#   sh probe_isolation.sh WS
set -u
HERE=$(dirname "$0")
WS=$1
REPO="$(cd "$(dirname "$0")/../../.." && pwd)"
FH=$REPO/data/flutter
CHECK='for p in "$@"; do if test -e "$p"; then echo "SEEN    $p"; else echo "absent  $p"; fi; done'
PATHS="$REPO/.env $REPO $HOME/.ssh $HOME/.config/gh $HOME/.claude $HOME/.local/share/opencode \
$REPO/data/factory.sqlite $REPO/data/api-token $REPO/data/workspaces $REPO/data/artifacts \
$HOME/development/flutter $HOME/.pub-cache $HOME/.gradle $HOME/.android/adbkey \
$FH/sdk/bin/flutter $FH/home/.pub-cache $WS"

echo "== on the host (test -e only)"
sh -c "$CHECK" sh $PATHS

for mode in offline net; do
  opt=""; [ $mode = net ] && opt="--net --pub-rw"
  echo "== inside the sandbox ($mode)"
  # shellcheck disable=SC2086
  python3 -I "$HERE/sandbox.py" $opt --raw "$WS" -- /bin/sh -c "$CHECK" sh $PATHS
  # shellcheck disable=SC2086
  python3 -I "$HERE/sandbox.py" $opt --raw "$WS" -- /bin/sh -c '
    echo "ls /: $(ls / | tr "\n" " ")"
    echo "ls /home: $(ls /home 2>&1 | tr "\n" " ")"
    echo "ls data: $(ls $REPO/data 2>&1 | tr "\n" " ")"
    echo "env keys: $(env | cut -d= -f1 | sort | tr "\n" " ")"
    echo "id: $(id -u)"
    if getent hosts pub.dev >/dev/null 2>&1; then echo "DNS pub.dev: resolves"; else echo "DNS pub.dev: fails"; fi
    /usr/bin/python3 -I -c "
import socket
for host, port in ((\"1.1.1.1\", 443), (\"127.0.0.1\", 5037)):
    s = socket.socket(); s.settimeout(3)
    try:
        s.connect((host, port)); print(\"tcp\", host, port, \"connects\")
    except OSError as e:
        print(\"tcp\", host, port, \"fails:\", type(e).__name__, e.errno)
    finally:
        s.close()
"'
done
