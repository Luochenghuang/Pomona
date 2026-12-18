#!/bin/bash
# Usage: check_written_image.sh image [--written]
# Run once on the fresh macOS runner and again after the Windows round trip.
set -euo pipefail
image=${1:?Missing image}
mode=${2:---original}
[[ $mode == --original || $mode == --written ]]
before=$(shasum -a 256 "$image")
tmp=$(mktemp -d)
disk=
volume=
cleanup() {
  if [[ -n "$disk" ]]; then diskutil eject "$disk" || return 1; fi
  rm -f "$tmp/fsck.log"
  rmdir "$tmp"
}
trap cleanup EXIT

disk=$(hdiutil attach -readonly -nomount -imagekey diskimage-class=CRawDiskImage "$image" | awk 'NR==1{print $1}')
[[ "$disk" =~ ^/dev/disk[0-9]+$ ]]
store=$(diskutil list "$disk" | awk '/Apple_APFS/{print $NF; exit}')
[[ "$store" =~ ^${disk#/dev/}s[0-9]+$ ]]
container=$(diskutil info "$store" | awk -F: '/APFS Container:/{gsub(/ /,"",$2); print $2}')
[[ "$container" =~ ^disk[0-9]+$ ]]
volume=$(diskutil list "$container" | awk '/APFS Volume/{print $NF; exit}')
[[ "$volume" =~ ^${container}s[0-9]+$ ]]
echo "$mode: disk=$disk store=$store container=$container volume=$volume"
# macOS can cache the unlock when reattaching the image we just created.
if ! result=$(diskutil apfs unlockVolume "$volume" -passphrase apfs-TEST -nomount 2>&1); then
  echo "$result" >&2
  [[ "$result" == *'(-69589)'* ]] || exit 1
  diskutil apfs lockVolume "$volume"
  diskutil apfs unlockVolume "$volume" -passphrase apfs-TEST -nomount
fi

# Disk Utility unmounts the unlocked volume for fsck_apfs -n -x and restores
# the read-only mount. Require the volume itself and its decrypted trees, not
# just a successful check of the enclosing container or a skipped locked volume.
diskutil mount readOnly "$volume"
diskutil verifyVolume "$volume" 2>&1 | tee "$tmp/fsck.log"
grep -Fq "Checking volume /dev/r$volume" "$tmp/fsck.log"
grep -Fq 'Checking the fsroot tree' "$tmp/fsck.log"
grep -Fq 'Checking the extent ref tree' "$tmp/fsck.log"
grep -Fq 'Verifying allocated space' "$tmp/fsck.log"
grep -Eq "The volume /dev/r$volume .*appears to be OK" "$tmp/fsck.log"
grep -Fq 'File system check exit code is 0' "$tmp/fsck.log"
if grep -iE '(^|[[:space:]])(error|warning):' "$tmp/fsck.log"; then exit 1; fi
mnt=$(diskutil info -plist "$volume" | plutil -extract MountPoint raw -)
[[ "$mnt" == /Volumes/SingleVolume* && -d "$mnt" ]]
test "$(cat "$mnt/original.txt")" = 'from macOS'
if [[ $mode == --written ]]; then
  test "$(cat "$mnt/PomonaTest/saved.txt")" = 'test data'
  test ! -e "$mnt/PomonaTest/delete"
  test "$(ls "$mnt/PomonaTest/many" | wc -l | tr -d ' ')" = 30
  for i in $(seq 31 60); do test "$(cat "$mnt/PomonaTest/many/note $i.txt")" = "note number $i"; done
  expected=$(python3 -c 'import hashlib; print(hashlib.sha256(bytes(i * 7 % 251 for i in range(300000))).hexdigest())')
  test "$(shasum -a 256 "$mnt/PomonaTest/large.bin" | cut -d' ' -f1)" = "$expected"
else
  test ! -e "$mnt/PomonaTest"
fi
diskutil eject "$disk"
volume=
disk=
[[ $(shasum -a 256 "$image") == "$before" ]]
echo "Apple's disk checker accepts the image and macOS reads every file correctly."
