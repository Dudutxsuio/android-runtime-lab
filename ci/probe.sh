#!/usr/bin/env bash
set -euo pipefail
export PATH="$ANDROID_HOME/emulator:$ANDROID_HOME/platform-tools:$PATH"
serial=emulator-5554
qemu="$ANDROID_HOME/emulator/qemu/linux-x86_64/qemu-system-x86_64"
test -x "$qemu"
LD_LIBRARY_PATH="$ANDROID_HOME/emulator/lib64:$ANDROID_HOME/emulator/lib64/qt/lib:$ANDROID_HOME/emulator/lib64/gles_swiftshader" ldd "$qemu" > /tmp/l0-ldd.txt
if grep -q 'not found' /tmp/l0-ldd.txt; then cat /tmp/l0-ldd.txt; exit 1; fi
emulator -version
emulator -accel-check
export ANDROID_AVD_HOME="$(mktemp -d)"
pid=''
ad(){ timeout 8 adb -s "$serial" "$@"; }
cleanup(){
  rc=$?; trap - EXIT
  if [[ -n "$pid" ]]; then
    ps -o pid,stat,rss,etime,comm -p "$pid" || true
    ad emu kill >/dev/null 2>&1 || true
    if kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
  fi
  exit "$rc"
}
trap cleanup EXIT
printf 'no\n' | avdmanager create avd --force --name generic-l0 --device pixel_6 --package 'system-images;android-35;google_apis;x86_64'
start=$(date +%s%3N)
emulator -avd generic-l0 -port 5554 -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader -accel on -memory 3072 -cores 2 >/tmp/l0-emulator.txt 2>&1 & pid=$!
ready=0
for ((i=0;i<45;i++)); do
  kill -0 "$pid" || { echo 'emulator exited'; exit 1; }
  if [[ "$(ad shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" == 1 ]] && ad shell pm path android >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
((ready==1))
echo "boot_ms=$(( $(date +%s%3N)-start ))"
for ((i=1;i<=10;i++)); do
  t=$(date +%s%3N); [[ "$(ad shell echo synthetic | tr -d '\r')" == synthetic ]]
  echo "adb_sample=$i ms=$(( $(date +%s%3N)-t ))"
done
ad shell am start -W -a android.settings.SETTINGS
# Bounded observation: preserve the command status, latency and byte count,
# not the raw activity dump in the public console.
foreground_probe(){
  local dump attempt t rc bytes matches
  dump=$(mktemp)
  for ((attempt=1;attempt<=5;attempt++)); do
    t=$(date +%s%3N)
    if ad shell dumpsys activity activities > "$dump" 2>&1; then rc=0; else rc=$?; fi
    bytes=$(wc -c < "$dump")
    matches=0
    if ((rc==0)); then
      matches=$(grep -E '(^|[[:space:]])(topResumedActivity|mResumedActivity|ResumedActivity)[[:space:]:=]' "$dump" | grep -Ec '(^|[[:space:]])com[.]android[.]settings/' || true)
    fi
    printf 'foreground_attempt=%s rc=%s ms=%s bytes=%s matches=%s\n' "$attempt" "$rc" "$(( $(date +%s%3N)-t ))" "$bytes" "$matches"
    if ((rc==0 && matches>0)); then rm -f "$dump"; return 0; fi
    if ((attempt<5)); then sleep 2; fi
  done
  rm -f "$dump"
  echo 'foreground_not_verified (no ANR inference)' >&2
  return 1
}
foreground_probe
printf 'L0 boot, shell and settings activity observed. No private app tested.\n'
