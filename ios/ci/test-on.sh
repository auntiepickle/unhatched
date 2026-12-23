#!/usr/bin/env bash
# test-on.sh "iPhone Duo" iphone-duo: runs the built tests on one simulator, and puts its pictures into pictures/<slug>.
# ONLY=testLampAndLight takes one test alone.
# For .github/workflows/ios.yml, after build-for-testing with -derivedDataPath build, and with the stand-in Hatch on port 8080.
set -euo pipefail
device=$1 slug=$2
result="build/$slug.xcresult" pictures="pictures/$slug"
mkdir -p "$pictures"

# The newest system that this Xcode knows and that has this phone.
udid="$(xcrun simctl list devices available -j | jq -r --arg device "$device" '
  [ .devices | to_entries[]
    | (.key | capture("iOS-(?<major>[0-9]+)-(?<minor>[0-9]+)")) as $v
    | .value[] | select(.name == $device)
    | {udid, version: [($v.major | tonumber), ($v.minor | tonumber)]}
    | select(.version <= [27, 1]) ]
  | sort_by(.version) | last | .udid // empty')"
if [[ -z "$udid" ]]; then
  echo "::error::This machine has no simulator called $device"
  xcrun simctl list devices available
  exit 1
fi
xcrun simctl bootstatus "$udid" -b
trap 'xcrun simctl shutdown "$udid" || true' EXIT

passed=0
xcodebuild test-without-building -project ios/Unhatched.xcodeproj -scheme Unhatched \
  -destination "platform=iOS Simulator,id=$udid" -derivedDataPath build \
  ${ONLY:+"-only-testing:UnhatchedUITests/UnhatchedUITests/$ONLY"} -parallel-testing-enabled NO -test-timeouts-enabled YES -default-test-execution-time-allowance 240 \
  -resultBundlePath "$result" | xcbeautify --renderer github-actions || passed=$?

# What the app has written down about its layout.
xcrun simctl spawn "$udid" log show --last 90m --style compact --predicate 'subsystem == "io.github.auntiepickle.unhatched"' \
  > "$pictures/app-log.txt" || true

# simctl cannot fold the iPhone Duo, but it takes pictures of each of its screens (1 = outside, 3 = inside).
if [[ "$slug" == iphone-duo ]]; then
  xcrun simctl io "$udid" enumerate > "$pictures/duo-screens.txt" || true
  xcrun simctl install "$udid" build/Build/Products/Debug-iphonesimulator/Unhatched.app || true
  for open in rest sound settings; do       # "rest" opens nothing: the lamp alone
    xcrun simctl launch --terminate-running-process "$udid" io.github.auntiepickle.unhatched \
      -testReset -testHost localhost:8080 -testLogin hatch:test -testOpen "$open" -testRest 600 || true
    sleep 15
    for screen in 1 3; do
      xcrun simctl io "$udid" screenshot --display="$screen" "$pictures/simctl-$open-screen-$screen.png" || true
    done
  done
fi

if [[ -d "$result" ]]; then
  xcrun xcresulttool export attachments --path "$result" --output-path "exported/$slug"
  jq -r '.[].attachments[] | [.exportedFileName, .suggestedHumanReadableName] | @tsv' "exported/$slug/manifest.json" |
    while IFS=$'\t' read -r file name; do
      name="$(sed -E 's/_[0-9]+_[0-9A-Fa-f-]{36}//' <<< "$name" | tr -d '":<>|*?/')"      # the upload takes no name with these
      [[ ! -e "$pictures/$name" ]] || name="$file"
      cp "exported/$slug/$file" "$pictures/$name"
    done
fi
exit "$passed"
