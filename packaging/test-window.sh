# Starts the AppImage ($1) on the current display, checks that its window shows the page, and ends it.
set -e
export QTWEBENGINE_REMOTE_DEBUGGING=9222
"$1" --appimage-extract-and-run --port 8098 &
for i in $(seq 40); do
  sleep 1
  curl -s http://127.0.0.1:9222/json | grep -q 'USB RF Power Meter' && break
done
curl -fsS http://127.0.0.1:9222/json | grep 'USB RF Power Meter'
xdotool search --name '^RF Power Meter$'
pkill -TERM -f 'AppRun --port 8098'
wait %1
