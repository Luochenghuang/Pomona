#!/bin/bash
# Create and verify a disposable encrypted APFS fixture on the macOS CI runner.
# The old 4 MiB dfVFS sample fails fsck_apfs with EX_NOINPUT before any writes.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == macOS ]]
work=$(mktemp -d)
disk=
cleanup() {
  if [[ -n "$disk" ]]; then hdiutil detach "$disk"; fi
  rmdir "$work/mnt" "$work"
}
trap cleanup EXIT
mkdir "$work/mnt"

# No device argument: only initialize the APFS partition in this newly created image.
hdiutil create -size 256m -layout GPTSPUD -partitionType 7C3457EF-0000-11AA-AA11-00306543ECAC "$work/fixture.dmg"
disk=$(hdiutil attach -nomount -imagekey diskimage-class=CRawDiskImage "$work/fixture.dmg" | awk 'NR==1{print $1}')
[[ "$disk" =~ ^/dev/disk[0-9]+$ ]]
store=$(diskutil list "$disk" | awk '/Apple_APFS/{print $NF; exit}')
[[ "$store" =~ ^${disk#/dev/}s[0-9]+$ ]]
[[ $(diskutil info -plist "$disk" | plutil -extract BusProtocol raw -) == 'Disk Image' ]]
diskutil apfs createContainer "$store"
container=$(diskutil info "$store" | awk -F: '/APFS Container:/{gsub(/ /,"",$2); print $2}')
[[ "$container" =~ ^disk[0-9]+$ ]]
diskutil apfs addVolume "$container" APFS SingleVolume -passphrase apfs-TEST -mountpoint "$work/mnt"
volume=$(diskutil info -plist "$work/mnt" | plutil -extract DeviceIdentifier raw -)
[[ "$volume" =~ ^${container}s[0-9]+$ ]]
printf 'from macOS' > "$work/mnt/original.txt"
diskutil info -plist "$volume" | plutil -extract VolumeUUID raw - > volume-uuid.txt
diskutil unmount "$volume"
hdiutil detach "$disk"
disk=
mv "$work/fixture.dmg" original.dmg
bash tools/check_written_image.sh original.dmg
