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
# Observe provisioning and display before launch; strict gate.
python3 ci/postboot_probe.py
printf 'L0 boot, shell and settings activity observed. No private app tested.\n'
if [[ "${RUN_L12:-0}" == 1 ]]; then
  python3 ci/l12_probe.py "$pid" "$FIXTURE_APK"
fi
if [[ "${RUN_L3:-0}" == 1 ]]; then
  [[ "${RUN_L12:-0}" == 1 ]]
  python3 ci/l3_probe.py "$pid"
fi
