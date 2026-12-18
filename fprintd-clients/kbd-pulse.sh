#!/bin/sh
# Pulse the ThinkPad keyboard backlight until terminated.
B=/sys/class/leds/tpacpi::kbd_backlight/brightness
[ -w "$B" ] || exit 0
orig=$(cat "$B") || exit 0
trap 'echo "$orig" > "$B"; exit 0' TERM INT HUP EXIT

while :; do
  for v in 0 1 2 1; do
    echo "$v" > "$B" || exit 0
    sleep 0.2
  done
done
