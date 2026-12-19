#!/bin/bash
# Sample the RSS and CPU of the daemon and of the idle model server for 60 s (or $1 seconds).
D=$(systemctl --user show -p MainPID --value argus); O=$(systemctl --user show -p MainPID --value argus-ollama)
ticks() { awk '{print $14+$15}' /proc/$1/stat; }
N=${1:-60}; d0=$(ticks $D); o0=$(ticks $O); max=0
for _ in $(seq $((N / 5))); do sleep 5; r=$(ps -o rss= -p $D); [ "$r" -gt "$max" ] && max=$r; done
echo "argus daemon: max RSS $((max / 1024)) MB, CPU $(echo "scale=3; ($(ticks $D)-$d0)/$N" | bc)%"
echo "ollama server, no model: RSS $(($(ps -o rss= -p $O) / 1024)) MB, CPU $(echo "scale=3; ($(ticks $O)-$o0)/$N" | bc)%"
