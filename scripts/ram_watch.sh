#!/bin/bash
# Print the model server's total memory and VRAM every 3 s while a command runs. Usage: scripts/ram_watch.sh <command ...>
"$@" & job=$!; peak=0; vram=0
while kill -0 $job 2>/dev/null; do
  now=0; for p in $(cat /sys/fs/cgroup$(systemctl --user show -p ControlGroup --value argus-ollama)/cgroup.procs); do
    r=$(awk '/^RssAnon/{print $2}' /proc/$p/status 2>/dev/null); now=$((now + ${r:-0})); done
  v=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  [ $now -gt $peak ] && peak=$now; [ $v -gt $vram ] && vram=$v; sleep 0.5
done; wait $job; code=$?
echo "model server peak: $((peak / 1024)) MB of RAM (anonymous), VRAM in use $vram MiB"; exit $code
