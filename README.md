# ThinkPad T470s fingerprint restore for Artix/Dinit

This repository is a restore recipe for an AI agent or a human. The tested target is an x86_64 ThinkPad T470s with USB sensor `138a:0097`, Artix Linux, Dinit and elogind. It contains the local Rust patch for upstream `validity-rs` 0.1.4, two PKGBUILDs, and the PAM configuration used on this laptop. It does not contain firmware, binaries, credentials, or fingerprints.

## 1. Confirm the target and build

Verify `ps -p 1 -o comm=` reports `dinit` and `lsusb -d 138a:0097` finds the internal reader. Do not install systemd, reset the reader, flash firmware, or erase fingerprints. If this is a different laptop, review the USB-port-specific udev rule before proceeding.

Install missing build dependencies with pacman: `base-devel`, `rust`, `glib2-devel`. The running system also needs `dbus-dinit`, `elogind-dinit`, `python` and, for the lock screen, `swaylock`. Use `--needed` and avoid partial upgrades. The clients use the existing `libelogind`; no `libfprint`, `open-fprintd`, or extra Python packages are required.

From the repository root, run this in **Bash** as a regular user (not root):

```bash
set -e
work=$(mktemp -d)
mkdir "$work/packages"
for name in fprintd-clients validity-rs; do
    cp -R "$name" "$work/$name"
    (cd "$work/$name" && PKGDEST="$work/packages" makepkg)
done
sudo pacman -U -- "$work/packages/"*.pkg.tar.zst
rm -rf -- "$work"  # only the temporary directory created above
```

`validity-rs/hardening.patch` is applied by the PKGBUILD. It restricts fingerprint enrollment and deletion to administrators and sends verification results only to the claiming client. Both sources are pinned and checksummed. You can save the resulting package files separately to skip recompilation on a compatible Artix installation.

## 2. Start the driver before touching PAM

The package installs the service, system-bus policy, udev rule and dedicated `validity-rs` user. The reader was already provisioned; the unprivileged driver only needs the machine's DMI serial to open the existing pairing. **Do not print or commit the serial.** On a fresh install, as root:

```bash
set -e
umask 077
install -d -m 700 /etc/validity-rs
test ! -e /etc/validity-rs/serial.env
test ! -e /etc/dinit.d/validity-rs
serial=$(cat /sys/class/dmi/id/product_serial)
[[ $serial =~ ^[a-zA-Z0-9._-]+$ ]]
printf 'VALIDITY_SERIAL=%s\n' "$serial" > /etc/validity-rs/serial.env
install -m 644 /usr/lib/dinit.d/validity-rs /etc/dinit.d/validity-rs
printf 'env-file = /etc/validity-rs/serial.env\n' >> /etc/dinit.d/validity-rs
udevadm control --reload
udevadm trigger --action=change /sys/bus/usb/devices/1-9
udevadm settle --timeout=10
dbus-send --system --print-reply --dest=org.freedesktop.DBus / org.freedesktop.DBus.ReloadConfig
dinit-check -s validity-rs
dinitctl start validity-rs
dinitctl enable validity-rs
```

If the USB bus number has changed, find the matching `138a:0097` sysfs device on physical port 9 of PCI controller `0000:00:14.0` and substitute its path for `1-9`. If a config already exists, inspect it rather than overwriting it. On startup errors run `sudo dinitctl catlog validity-rs`; don't restart D-Bus or factory-reset the reader to troubleshoot.

Run `fprintd-list "$USER"` and `fprintd-verify -f right-index-finger "$USER"`. Ask the user to touch the sensor. Existing enrollment resides on the chip and is associated with the numeric Linux UID (originally `1000`), so it may survive an OS reinstall. If there is no enrollment for this UID, use `sudo fprintd-enroll -f right-index-finger "$USER"` and verify again. Do not replace an occupied finger slot without permission.

## 3. Enable authentication only after `verify-match`

- Keep a privileged shell available for rollback. Back up `/etc/pam.d/{sudo,swaylock,login}` to a root-only directory, such as `/var/backups/artix-fingerprint-pam/`. Back up `/etc/validity-rs/foot-auth.py` too if you are updating an existing setup. Never overwrite an earlier backup.
- Compare `sudo.pam`, `swaylock.pam` and `login.pam` against the current Artix PAM stack. If it differs from the tested stock stack, merge the changes rather than replacing local policy. Preserve password authentication, `pam_faillock`, and the existing account/session checks.
- Install `foot-auth.py` as root-owned mode `0600` at `/etc/validity-rs/foot-auth.py`; install the reviewed PAM files at `/etc/pam.d/{sudo,swaylock,login}` as root-owned mode `0644`. The helper permits sudo fingerprints on the active console or when sudo runs directly under fish in the foreground Foot window in Niri. SSH, redirected input and background jobs remain password-only.
- From the focused Foot window, test `sudo -k; sudo -v` with a finger, then test the password fallback. For swaylock, start `swaylock`, press Enter with no password and touch the reader. A typed password is checked if fingerprint verification fails or times out. Restore the backups if either fallback fails.

## 4. Console login after boot

This machine uses `agetty` on `tty1`, not a display manager. At `login:`, type your normal username, press Enter, and touch the fingerprint reader when prompted. If the driver is unavailable, the scan fails, or the eight-second scan times out, enter the normal password. Only UID `1000` on the active physical `tty1` can use a fingerprint at login. The guard checks the actual `/usr/bin/login` process and console both before and after the scan. If restoring with a different UID, review that restriction and the on-chip enrollment rather than broadening the policy. Other VTs use the original password stack; `Ctrl+Alt+F2` is a recovery option. Do not add the fingerprint module to `system-auth` or change the remote login stack.

On this laptop `~/.config/fish/config.fish` starts the compositor after login:

```fish
if test (tty) = /dev/tty1; and not set -q WAYLAND_DISPLAY
    exec dbus-run-session niri --session
end
```

The original Niri shortcut was `Super+Alt+L { spawn "swaylock"; }` inside `binds { … }`. No change to either file is required to enable console authentication on the existing install. Enrollment, verification, sudo in Foot, swaylock unlock and a Dinit service restart all passed on the original installation. Full console login, suspend and reboot need a separate live test; ask before ending the user's running session, rebooting, or suspending.

To roll back console authentication, restore the backed-up `/etc/pam.d/login`. Before removing the fingerprint packages or helper, restore all three PAM files.
