#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/AI-TEAM"

if [ -f server.pid ] && kill -0 "$(cat server.pid)" 2>/dev/null; then
  echo "AI Team server already running."
else
  nohup python app.py > server.log 2>&1 &
  echo $! > server.pid
  sleep 1
fi

echo
echo "================================"
echo " AI TEAM COMMAND CENTER"
echo "================================"
echo "Panel: http://127.0.0.1:8765"
echo "Logs:  ~/AI-TEAM/server.log"
echo
