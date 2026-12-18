# ThinkPad T470s fingerprint reader on Artix/Dinit

Build and install a fingerprint driver for the ThinkPad T470s with the Validity
`138a:0097` reader on x86_64 Artix Linux with Dinit and elogind. The setup uses an
**already provisioned reader**. Fingerprint authentication for sudo, swaylock,
and local console login is optional.

## 1. Build and install the packages

Check that the first command prints `dinit` and that the second finds the reader.

```sh
ps -p 1 -o comm=
lsusb -d 138a:0097
```

If `lsusb` is missing, it is included in `usbutils` below. Install the
prerequisites and run the installer as your normal user.

```sh
sudo pacman -Syu --needed base-devel git rust glib2-devel dbus-dinit elogind-dinit python usbutils
git clone https://github.com/blestafist/larpbook-fprint.git
cd larpbook-fprint
./install.sh
```

The installer builds `fprintd-clients` and `validity-rs` in a temporary directory
and installs both with one `sudo pacman -U` transaction. It uses the existing
PKGBUILDs and leaves service activation and PAM setup to the steps below.
Review any pacman conflict prompt before proceeding. An existing `fprintd` or
`open-fprintd` installation can conflict with these packages.

## 2. Start the driver

The Dinit service runs as `validity-rs`. It needs the machine's DMI product
serial to open the reader's existing pairing. The commands below keep the
serial in a root-only file. Keep that file out of logs and Git.

This is the **first-time setup**. If either config file already exists, review
it and reuse the existing setup where applicable. The udev rule matches physical
port 9 on USB controller `0000:00:14.0`. If only the USB bus number differs,
replace `1-9` in the block with the matching sysfs device. For another physical
port or controller, see [AGENTS.md](AGENTS.md#differences-from-the-tested-laptop).

Run this block from Bash. If your login shell is Fish, enter `bash` first.

```bash
sudo bash <<'BASH'
set -euo pipefail
umask 077

device=/sys/bus/usb/devices/1-9
if [[ ! -r $device/idVendor || $(< "$device/idVendor") != 138a ||
      $(< "$device/idProduct") != 0097 || $(< "$device/devpath") != 9 ||
      $(readlink -f -- "$device") != */0000:00:14.0/* ]]; then
    printf 'The reader does not match the expected USB path. Check %s.\n' "$device" >&2
    exit 1
fi

serial_file=/etc/validity-rs/serial.env
service_file=/etc/dinit.d/validity-rs
for path in "$serial_file" "$service_file"; do
    if [[ -e $path || -L $path ]]; then
        printf 'Existing file: %s. Review it before continuing.\n' "$path" >&2
        exit 1
    fi
done

serial=$(< /sys/class/dmi/id/product_serial)
if [[ ! $serial =~ ^[a-zA-Z0-9._-]+$ ]]; then
    printf 'The DMI product serial is missing or has an unexpected format.\n' >&2
    exit 1
fi
install -d -m 0700 /etc/validity-rs
printf 'VALIDITY_SERIAL=%s\n' "$serial" > "$serial_file"
install -m 0644 /usr/lib/dinit.d/validity-rs "$service_file"
printf 'env-file = %s\n' "$serial_file" >> "$service_file"

udevadm control --reload
udevadm trigger --action=change "$device"
udevadm settle --timeout=10
dbus-send --system --print-reply --dest=org.freedesktop.DBus / org.freedesktop.DBus.ReloadConfig
dinit-check -s validity-rs
dinitctl start validity-rs
dinitctl enable validity-rs
BASH
```

If startup fails, inspect `sudo dinitctl catlog validity-rs`. Once the config
files exist, fix the failed step and continue from it. Keep the existing
pairing and fingerprints intact during troubleshooting.

## 3. Register or verify a fingerprint

Run these commands as the user who will authenticate. Enrollment is stored
on the reader against the account's numeric UID and may survive an OS reinstall.

```bash
fprintd-list "$(id -un)"
./register-fingerprint.sh
fprintd-verify -f right-index-finger "$(id -un)"
```

The registration script defaults to `right-index-finger`, skips an occupied
slot, and uses sudo for the enrollment call. To use another finger, pass its
name, for example `./register-fingerprint.sh left-index-finger`, and use the
same name with `fprintd-verify`. Touch the sensor when prompted. A successful
verification reports `verify-match`.

## 4. Optional fingerprint authentication

Keep an open root shell for recovery. Compare the repository PAM file with
the installed policy for each service you plan to enable. If the installed
stack is customized, merge the relevant entries and check the numeric PAM
jumps. Preserve the password path, `pam_faillock`, and the existing account
and session checks.

Back up each PAM service you plan to change. This Bash example backs up
`sudo`, `swaylock`, and `login` if present, along with any existing guard.

```bash
sudo mkdir -p /var/backups &&
backup_dir=$(sudo mktemp -d /var/backups/larpbook-fprint-pam.XXXXXXXX) &&
(
    set -e
    for file in /etc/pam.d/{sudo,swaylock,login} /etc/validity-rs/foot-auth.py; do
        if sudo test -e "$file" || sudo test -L "$file"; then
            sudo cp -a -- "$file" "$backup_dir/"
        fi
    done
    printf 'Backups saved in %s\n' "$backup_dir"
)
```

Enable one integration at a time, after `verify-match`. Install the local
guard before enabling sudo or console login.

```sh
sudo install -o root -g root -m 0600 foot-auth.py /etc/validity-rs/foot-auth.py
```

| Integration | Install the reviewed configuration | Test both paths |
| --- | --- | --- |
| sudo | `sudo install -o root -g root -m 0644 sudo.pam /etc/pam.d/sudo` | From the active console or focused Foot window under Niri with Fish, run `sudo -k` and then `sudo -v`. Repeat with the password after the fingerprint attempt times out. |
| swaylock | With swaylock installed, run `sudo install -o root -g root -m 0644 swaylock.pam /etc/pam.d/swaylock` | Press Enter at the lock screen, then touch the reader. Lock again and test a typed password without touching the reader. |
| Console login | `sudo install -o root -g root -m 0644 login.pam /etc/pam.d/login` | At the active physical `tty1` login prompt, enter the username for UID `1000`, then touch the reader. On a separate attempt, wait for the eight-second scan to time out and enter the normal password. |

The table uses the repository templates. If you merged a custom policy, install
your reviewed version. Remote login and other virtual terminals keep their
existing password policies.

The PAM module pulses the ThinkPad keyboard backlight through
`/usr/lib/fprintd/kbd-pulse` while it waits for a fingerprint, restoring the
previous brightness when verification ends. The helper does nothing if the
backlight is unavailable. Rebuild and reinstall `fprintd-clients` with
`./install.sh` to add the helper to an existing installation.

### Sudo from paru in Foot

Run `paru -Syu` directly in Fish in the focused Foot window. The guard checks
that `/usr/bin/paru` is the foreground job and invokes `sudo pacman` itself.
Leave `SudoLoop` disabled and use the default sudo and pacman settings in paru.
Redirected input and background jobs use the password path. On an existing
installation, back up and replace `foot-auth.py` using the steps above; no
package rebuild or service restart is needed.

Run `sudo -k; paru -Qk sudo` in focused Foot to test the fingerprint prompt
with a read-only package file check. If sudo says `Sorry, try again.` without
any prompt, check `faillock --user "$(id -un)"`. With the stock defaults, three
failed passwords block both methods for ten minutes. Wait for the lock to
expire before retesting.

### Roll back

From the recovery shell, restore the backup for each PAM service you enabled.
For example, replace the path below with the one printed during the backup
step and restore the service you changed.

```sh
sudo cp -a -- /var/backups/larpbook-fprint-pam.XXXXXXXX/sudo /etc/pam.d/sudo
```

If you enabled an integration whose PAM file did not previously exist, remove
that added PAM file. Restore any previous `foot-auth.py` along with its
corresponding PAM configuration. Restore all affected PAM services before
removing the helper or either package.

See [AGENTS.md](AGENTS.md) for the implementation map, hardware and session
assumptions, and the recorded hardware checks.
