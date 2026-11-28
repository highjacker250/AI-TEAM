#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/AI-TEAM"

if [ -f server.pid ]; then
  PID=$(cat server.pid)
  kill "$PID" 2>/dev/null && echo "Server stopped."
  rm -f server.pid
else
  echo "No saved server PID."
fi
