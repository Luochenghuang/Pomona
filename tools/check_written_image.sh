#!/bin/bash
# macOS only: does Apple's own software accept an encrypted APFS image after Pomona Drive wrote to it?
# Usage: check_written_image.sh original.dmg written.img
set -euo pipefail
password=apfs-TEST   # public test image from log2timeline/dfvfs

tmp=$(mktemp -d)
disk=
mnt=
cleanup() {
  if [[ -n "$mnt" ]]; then
    diskutil unmount "$volume" || true
    rmdir "$mnt" || true
  fi
  if [[ -n "$disk" ]]; then hdiutil detach "$disk" || return 1; fi
  rm -f "$tmp/original.shadow" "$tmp/written.shadow"
  rmdir "$tmp"
}
trap cleanup EXIT

attach() {
  # Present a writable device to APFS without allowing changes to either input.
  # Each attach needs its own fresh shadow: both images have the same UUID.
  disk=$(hdiutil attach -nomount -shadow "$tmp/$2.shadow" -imagekey diskimage-class=CRawDiskImage "$1" | awk 'NR==1{print $1}')
  [[ "$disk" =~ ^/dev/disk[0-9]+$ ]]
  store=$(diskutil list "$disk" | awk '/Apple_APFS/{print $NF; exit}')
  container=$(diskutil info "$store" | awk -F: '/APFS Container:/{gsub(/ /,"",$2); print $2}')
  [[ "$container" =~ ^disk[0-9]+$ ]]
  volume=$(diskutil list "$container" | awk '/APFS Volume/{print $NF; exit}')
  [[ "$volume" =~ ^${container}s[0-9]+$ ]]
  echo "disk=$disk store=$store container=$container volume=$volume"
  # Both images have the same UUID. macOS can reuse the first unlock on reattach.
  # Always exercise the password, never ignore an unlock error or accept a plaintext volume.
  local result
  if ! result=$(diskutil apfs unlockVolume "$volume" -passphrase "$password" -nomount 2>&1); then
    echo "$result" >&2
    [[ "$result" == *'(-69589)'* ]] || return 1
    diskutil apfs lockVolume "$volume"
    diskutil apfs unlockVolume "$volume" -passphrase "$password" -nomount
  fi
}

check() {
  # Check the unlocked raw volume (and its container), not the backing GPT partition.
  # -n forbids repairs, -F requires decryption and -W fails on warnings.
  local rc
  sudo -n /sbin/fsck_apfs -n -F -W "/dev/r$volume" && return 0
  rc=$?
  if [[ $rc == 66 ]]; then
    # EX_NOINPUT means fsck couldn't open the device. Collect geometry and
    # Disk Utility's verification log, but never hide the original failure.
    diskutil info "$container" >&2 || true
    diskutil info "$volume" >&2 || true
    diskutil verifyVolume "$volume" >&2 || true
  fi
  return "$rc"
}

inputs=$(shasum -a 256 "$1" "$2")
echo "== Baseline: the original image"
attach "$1" original
check
diskutil apfs lockVolume "$volume"
hdiutil detach "$disk"
disk=

echo "== The image Pomona Drive wrote to"
attach "$2" written
check 2>&1 | tee fsck.log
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
rmdir "$mnt"
mnt=
hdiutil detach "$disk"
disk=
[[ $(shasum -a 256 "$1" "$2") == "$inputs" ]] || { echo 'An input image changed during verification' >&2; exit 1; }
echo "Apple's disk checker accepts the image and macOS reads every file correctly."
