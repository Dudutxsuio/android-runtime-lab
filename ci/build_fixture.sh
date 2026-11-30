#!/usr/bin/env bash
set -euo pipefail
sdk="$ANDROID_HOME"
bt="$sdk/build-tools/35.0.0"
jar="$sdk/platforms/android-35/android.jar"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/classes" "$work/dex"
"$bt/aapt2" link -I "$jar" --manifest webview-fixture/AndroidManifest.xml -o "$work/base.apk"
javac -source 8 -target 8 -classpath "$jar" -d "$work/classes" webview-fixture/src/lab/synthetic/webview/MainActivity.java
jar cf "$work/classes.jar" -C "$work/classes" .
"$bt/d8" --lib "$jar" --min-api 26 --output "$work/dex" "$work/classes.jar"
(cd "$work/dex" && zip -q "$work/base.apk" classes.dex)
"$bt/zipalign" -f 4 "$work/base.apk" "$work/aligned.apk"
keytool -genkeypair -keystore "$work/fixture.jks" -storepass android -keypass android -alias fixture -keyalg RSA -keysize 2048 -validity 30 -dname 'CN=Synthetic disposable fixture' >/dev/null 2>&1
"$bt/apksigner" sign --ks "$work/fixture.jks" --ks-pass pass:android --key-pass pass:android --out "$1" "$work/aligned.apk"
"$bt/apksigner" verify "$1"
