#!/bin/bash
# macOS only: does Apple's own software accept an encrypted APFS image after Pomona Drive wrote to it?
# Usage: check_written_image.sh original.dmg written.img
set -euo pipefail
password=apfs-TEST   # public test image from log2timeline/dfvfs

attach() {  # attach read-only, unlock, set $disk $store $volume
  disk=$(hdiutil attach -readonly -nomount -imagekey diskimage-class=CRawDiskImage "$1" | awk 'NR==1{print $1}')
  store=$(diskutil list "$disk" | awk '/Apple_APFS/{print $NF; exit}')
  container=$(diskutil info "$store" | awk -F: '/APFS Container:/{gsub(/ /,"",$2); print $2}')
  volume=$(diskutil list "$container" | awk '/APFS Volume/{print $NF; exit}')
  echo "disk=$disk store=$store container=$container volume=$volume"
  diskutil apfs unlockVolume "$volume" -passphrase "$password" -nomount
}

echo "== Baseline: the original image"
attach "$1"
fsck_apfs -n "/dev/r$store" || echo "note: the original image already has complaints (exit $?)"
hdiutil detach "$disk"

echo "== The image Pomona Drive wrote to"
attach "$2"
fsck_apfs -n "/dev/r$store" 2>&1 | tee fsck.log
grep -q "appears to be OK" fsck.log
if grep -iE "^(error|warning):" fsck.log; then echo "FAILED: fsck_apfs reported problems"; exit 1; fi

mnt=$(mktemp -d)
diskutil mount readOnly -mountPoint "$mnt" "$volume"
test "$(cat "$mnt/PomonaTest/saved.txt")" = "test data"
test ! -e "$mnt/PomonaTest/delete"
test -f "$mnt/passwords.txt"
test "$(ls "$mnt/PomonaTest/many" | wc -l | tr -d ' ')" = 30
for i in $(seq 31 60); do test "$(cat "$mnt/PomonaTest/many/note $i.txt")" = "note number $i"; done
test "$(shasum -a 256 "$mnt/PomonaTest/large.bin" | cut -d' ' -f1)" = "$(python3 -c "import hashlib; print(hashlib.sha256(bytes(i * 7 % 251 for i in range(300000))).hexdigest())")"
diskutil unmount "$volume"
hdiutil detach "$disk"
echo "Apple's disk checker accepts the image and macOS reads every file correctly."
