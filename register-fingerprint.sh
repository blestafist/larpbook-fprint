#!/usr/bin/env bash
set -euo pipefail

die() {
    printf 'register-fingerprint.sh: %s\n' "$*" >&2
    exit 1
}

usage='Usage: ./register-fingerprint.sh [right-index-finger]'
if [[ ${1-} == --help && $# == 1 ]]; then
    printf '%s\nEnroll a finger for the current user.\n' "$usage"
    exit 0
fi

(( $# <= 1 )) || die "$usage"
(( EUID != 0 )) || die 'Run as the user who will use the fingerprint.'
finger=${1-right-index-finger}
[[ $finger =~ ^(left|right)-(thumb|(index|middle|ring|little)-finger)$ ]] ||
    die "Invalid finger name: $finger"

for command in fprintd-list fprintd-enroll flock sudo; do
    command -v "$command" >/dev/null || die "Missing command: $command"
done

username=$(id -un)
runtime_dir=${XDG_RUNTIME_DIR:-/run/user/$EUID}
[[ -d $runtime_dir && -O $runtime_dir ]] || die 'Run from your local elogind session.'
exec 9>> "$runtime_dir/larpbook-fprint-enroll.lock"
flock -n 9 || die 'Enrollment is already running for this user.'

list_fingers() {
    local listing
    if ! listing=$(LC_ALL=C fprintd-list "$username"); then
        printf '%s\n' "$listing" >&2
        die 'Could not list fingerprints. Check the validity-rs service.'
    fi
    # Listing covers all readers, while enrollment uses the default reader.
    [[ $listing == 'found 1 devices'$'\n'* ]] || die 'Expected exactly one fingerprint reader.'
    printf '%s\n' "$listing"
}

has_finger() {
    local line slot="^ - #[0-9]+: ${finger}$"
    while IFS= read -r line; do
        [[ $line =~ $slot ]] && return 0
    done <<< "$1"
    return 1
}

listing=$(list_fingers)
if has_finger "$listing"; then
    printf '%s is already enrolled for %s.\n' "$finger" "$username"
    exit 0
fi

printf 'Enrolling %s for %s. Touch the reader when prompted.\n' "$finger" "$username"
sudo fprintd-enroll -f "$finger" -- "$username"

listing=$(list_fingers)
has_finger "$listing" || die 'The selected finger was not found after enrollment.'
printf 'Enrolled %s for %s.\n' "$finger" "$username"
