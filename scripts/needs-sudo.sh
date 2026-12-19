#!/bin/bash
# Commands that need root. Argus works without them because each one has a fallback that is already in place.
set -e
# ripgrep, fd-find, ffmpeg and xvfb: system-wide copies that receive security updates.
# Fallback in use: the Ubuntu packages are unpacked into ~/.local/share/argus/pkgs, where they do not update themselves.
apt-get install -y ripgrep fd-find ffmpeg xvfb
