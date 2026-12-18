#!/bin/bash
# Create and verify a disposable encrypted APFS fixture on the macOS CI runner.
# The old 4 MiB dfVFS sample fails fsck_apfs with EX_NOINPUT before any writes.
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == macOS ]]
work=$(mktemp -d)
disk=
cleanup() {
  if [[ -n "$disk" ]]; then diskutil eject "$disk" || return 1; fi
  rm -f "$work/fixture.dmg"
  rmdir "$work"
}
trap cleanup EXIT

# No device argument: only initialize the APFS partition in this newly created image.
# Leave the partition unformatted and not yet marked Apple_APFS. Otherwise
# createContainer refuses it as already in use by APFS (-69614).
hdiutil create -size 256m -layout GPTSPUD -partitionType Apple_HFS "$work/fixture.dmg"
disk=$(hdiutil attach -nomount -imagekey diskimage-class=CRawDiskImage "$work/fixture.dmg" | awk 'NR==1{print $1}')
[[ "$disk" =~ ^/dev/disk[0-9]+$ ]]
store=$(diskutil list "$disk" | awk '/Apple_HFS/{print $NF; exit}')
[[ "$store" =~ ^${disk#/dev/}s[0-9]+$ ]]
[[ $(diskutil info -plist "$disk" | plutil -extract BusProtocol raw -) == 'Disk Image' ]]
diskutil apfs createContainer "$store"
container=$(diskutil info "$store" | awk -F: '/APFS Container:/{gsub(/ /,"",$2); print $2}')
[[ "$container" =~ ^disk[0-9]+$ ]]
diskutil apfs addVolume "$container" APFS SingleVolume -passphrase apfs-TEST
volume=$(diskutil list "$container" | awk '/APFS Volume/{print $NF; exit}')
[[ "$volume" =~ ^${container}s[0-9]+$ ]]
mnt=$(diskutil info -plist "$volume" | plutil -extract MountPoint raw -)
[[ "$mnt" == /Volumes/SingleVolume* && -d "$mnt" ]]
printf 'from macOS' > "$mnt/original.txt"
diskutil info -plist "$volume" | plutil -extract VolumeUUID raw - > volume-uuid.txt
# Let Disk Arbitration coordinate the unmount and eject as one operation.
# A separate hdiutil detach can race the APFS container releasing its store.
diskutil eject "$disk"
disk=
mv "$work/fixture.dmg" original.dmg
bash tools/check_written_image.sh original.dmg
