#!/usr/bin/env bash
set -euo pipefail

die() {
    printf 'install.sh: %s\n' "$*" >&2
    exit 1
}

if [[ ${1-} == --help && $# == 1 ]]; then
    printf 'Usage: ./install.sh\nBuild and install the two fingerprint packages on Artix/Dinit.\n'
    exit 0
fi

(( $# == 0 )) || die 'Usage: ./install.sh'
(( EUID != 0 )) || die 'Run as your normal user. The script uses sudo for pacman.'

. /etc/os-release
[[ ${ID-} == artix && $(uname -m) == x86_64 && $(< /proc/1/comm) == dinit ]] ||
    die 'This installer requires x86_64 Artix Linux booted with Dinit.'

for command in makepkg pacman sudo; do
    command -v "$command" >/dev/null || die "Missing command: $command"
done

dependencies=(base-devel rust glib2-devel dbus-dinit elogind-dinit python)
if ! missing=$(pacman -T -- "${dependencies[@]}"); then
    [[ -z $missing ]] || printf 'Missing dependencies:\n%s\n' "$missing" >&2
    die 'See the prerequisites in README.md.'
fi

repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
package_dir=$(cd -- "$work" && pwd -P)/packages
mkdir -- "$package_dir"

packages=()
for name in fprintd-clients validity-rs; do
    printf '\nBuilding %s...\n' "$name"
    cp -R -- "$repo_dir/$name" "$work/$name"
    (
        cd -- "$work/$name"
        export PKGDEST="$package_dir"
        makepkg
    )
    package=$(cd -- "$work/$name" && PKGDEST="$package_dir" makepkg --packagelist)
    [[ $package == "$package_dir/"* && -f $package ]] ||
        die "Could not locate the package archive for $name."
    packages+=("$package")
done

sudo pacman -U -- "${packages[@]}"
printf '\nPackages installed. Continue with the Dinit setup in README.md.\n'
