#!/usr/bin/env bash
# test-on.sh "iPhone Duo" iphone-duo: runs the built tests on one simulator, and puts its pictures into pictures/<slug>.
# ONLY=testLampAndLight takes one test alone. "(only Class/testOne Class/testTwo)" in MESSAGE takes these.
# A test that fails gets one more try: these machines lose an app now and then while they start it. The failure stays in the log.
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

# A simulator that has just started keeps all of the machine busy with its own services, and the first test then waits in vain
# for the app's answer. So: start the app once, and wait until it has become quiet, three minutes at most.
xcrun simctl install "$udid" build/Build/Products/Debug-iphonesimulator/Unhatched.app || true
xcrun simctl launch "$udid" io.github.auntiepickle.unhatched -testReset || true
for (( waited = 0; waited < 180; waited += 10 )); do
  sleep 10
  idle="$(top -l 2 -n 0 -s 3 | awk '/^CPU usage/ { idle = $7 } END { print int(idle) }')" || idle=0
  echo "After $((waited + 10)) s the machine is ${idle:-0} % idle"
  if (( waited >= 20 && ${idle:-0} >= 60 )); then break; fi
done
xcrun simctl terminate "$udid" io.github.auntiepickle.unhatched || true

only=(${ONLY:+"-only-testing:UnhatchedUITests/UnhatchedUITests/$ONLY"})
some='\(only ([A-Za-z/ ]+)\)'
if [[ "${MESSAGE:-}" =~ $some ]]; then
  only+=("-only-testing:UnhatchedTests")         # the quick ones always
  for test in ${BASH_REMATCH[1]}; do only+=("-only-testing:UnhatchedUITests/$test"); done
fi
echo "Tests: ${only[*]:-all}"

# An app that hangs says nothing in its log. One that computes for ten seconds and more gets its stack written down.
watch_the_app() {
  local pid busy=0 taken=0
  while (( taken < 8 )); do
    sleep 5
    pid="$(pgrep -nx Unhatched)" || { busy=0; continue; }
    if awk -v cpu="$(ps -o %cpu= -p "$pid" || echo 0)" 'BEGIN { exit !(cpu > 80) }'; then busy=$((busy + 1)); else busy=0; fi
    if (( busy >= 2 )); then
      taken=$((taken + 1)) busy=0
      sample "$pid" 2 -mayDie -file "$pictures/busy-$(date -u +%H.%M.%S).txt" > /dev/null 2>&1 || true
    fi
  done
}
watch_the_app &
watcher=$!
trap 'kill "$watcher" 2> /dev/null || true; xcrun simctl shutdown "$udid" || true' EXIT

passed=0
xcodebuild test-without-building -project ios/Unhatched.xcodeproj -scheme Unhatched \
  -destination "platform=iOS Simulator,id=$udid" -derivedDataPath build \
  ${only[@]+"${only[@]}"} -retry-tests-on-failure -test-iterations 2 -parallel-testing-enabled NO -test-timeouts-enabled YES -default-test-execution-time-allowance 480 \
  -resultBundlePath "$result" 2>&1 | tee "$pictures/xcodebuild.log" | xcbeautify --renderer github-actions || passed=$?

# What the app has written down about its layout.
xcrun simctl spawn "$udid" log show --last 90m --style compact --predicate 'subsystem == "io.github.auntiepickle.unhatched"' \
  > "$pictures/app-log.txt" || true

# What the stand-in was asked so far, to be read next to a test that failed.
cp standin.log "$pictures/" || true

# simctl cannot fold the iPhone Duo, but it takes pictures of each of its screens (1 = outside, 3 = inside).
if [[ "$slug" == iphone-duo && -z "${only[*]-}" ]]; then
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
  # Each test with its result and the words of its failure: the step's own log cannot be read before the whole run is over.
  xcrun xcresulttool get test-results tests --path "$result" > "$pictures/results.json" || true
  xcrun xcresulttool export attachments --path "$result" --output-path "exported/$slug"
  jq -r '.[].attachments[] | [.exportedFileName, .suggestedHumanReadableName] | @tsv' "exported/$slug/manifest.json" |
    while IFS=$'\t' read -r file name; do
      name="$(sed -E 's/_[0-9]+_[0-9A-Fa-f-]{36}//' <<< "$name" | tr -d '":<>|*?/')"      # the upload takes no name with these
      [[ ! -e "$pictures/$name" ]] || name="$file"
      cp "exported/$slug/$file" "$pictures/$name"
    done
fi
exit "$passed"
