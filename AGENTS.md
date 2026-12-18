# Agent recipe for the ThinkPad T470s fingerprint setup

Use [README.md](README.md) for commands in installation order. This file
explains the existing setup and how to compare another installation with the
tested x86_64 ThinkPad T470s running Artix, Dinit, and elogind.

## Components

| Repository path | Role |
| --- | --- |
| `validity-rs/PKGBUILD` | Builds the pinned `validity-rs` 0.1.4 source as a native Rust driver and applies `hardening.patch`. |
| `validity-rs/validity-rs.dinit` | Runs the driver as `validity-rs`. Dinit waits for the `net.reactivated.Fprint` system-bus name. The local service copy supplies `VALIDITY_SERIAL` from `/etc/validity-rs/serial.env`. |
| `validity-rs/65-validity-rs.rules`, `validity-rs/validity-rs.sysusers` | Give the dedicated service account access to the matching USB device. |
| `validity-rs/net.reactivated.Fprint.conf`, `validity-rs/hardening.patch` | Limit ownership of the service bus name to the driver account and enrollment and deletion to root. Enrollment and verification results go to the D-Bus client that claimed the reader. An explicitly selected verification finger must match the saved finger subtype. |
| `fprintd-clients/PKGBUILD` | Builds the pinned fprintd tools and PAM module against `libelogind`, plus the local `pam_fprintd_local.so`. These tools talk to the Rust daemon over D-Bus. The package contains no competing fprintd daemon. While `pam_fprintd` waits for a finger, it runs `/usr/lib/fprintd/kbd-pulse` to pulse the ThinkPad keyboard backlight. |
| `sudo.pam`, `swaylock.pam`, `login.pam`, `foot-auth.py` | Optional per-service PAM policies. The Python guard checks the active console or foreground Foot/Fish/Niri session for sudo and the active physical `tty1` for local login. The swaylock stack uses the local PAM helper to distinguish an empty submission from a typed password. |
| `install.sh`, `register-fingerprint.sh` | Package assembly and installation, and enrollment for the caller's own account, respectively. The enrollment wrapper uses the listing format from the pinned fprintd client. |

## Restore and verify in this order

1. Check the OS, init, architecture, USB topology, current package conflicts,
   and any existing reader setup. Run package builds as the normal user.
2. Reuse the reader's existing firmware and pairing. Obtain the DMI serial only
   in the privileged setup step and keep it in the root-only environment file.
   Avoid logging its value or committing host-specific data. Leave factory
   reset, reflashing, and fingerprint deletion outside this restore procedure.
3. Check the Dinit service, USB permissions, and D-Bus registration before
   changing PAM. Use `sudo dinitctl catlog validity-rs` for service diagnostics.
   The documentation reloads D-Bus policy through `ReloadConfig`, which
   avoids interrupting existing bus connections.
4. Use `fprintd-list` for the target account and verify an existing finger
   first. If the selected slot is empty and the user can touch the reader, run
   `register-fingerprint.sh` as that account. The enrollment call runs via
   sudo with the target username passed explicitly. Direct `fprintd-enroll`
   calls can replace an occupied slot, so use the wrapper for routine
   enrollment. Wait for `verify-match` before enabling PAM integration.
5. Apply only the requested PAM services. Keep a root shell available, back up
   the existing policies, and test fingerprint and password paths before
   ending the recovery session. Keep fingerprint rules scoped to the individual
   PAM services and leave the shared and remote login stacks in place.

## Differences from the tested laptop

| Check | Tested assumption | If it differs |
| --- | --- | --- |
| USB sensor and topology | `138a:0097` on physical port 9 behind PCI controller `0000:00:14.0`. The sysfs name was `1-9`. | Check the vendor and product IDs, `devpath`, and parent controller. A USB bus renumbering only changes the sysfs path used in the trigger. A different physical port or controller requires reviewing the udev rule for that specific device. Treat another USB ID as a different target. |
| Pairing and templates | The reader was already provisioned, and templates were on the chip. | A replacement or unprovisioned reader is outside this restore recipe. An OS reinstall can keep the existing templates if the UID matches. List and verify the account's existing enrollment before adding anything. |
| Host and service stack | Artix, Dinit, elogind, and the stock Artix PAM stacks. | Review the package dependencies, init units, and PAM baselines for that host. The existing Dinit unit and PAM templates are specific to the tested stack. |
| Console login | `agetty` on active physical `tty1`, UID `1000`, and `/usr/bin/login`. | A different VT, account UID, or display manager requires a separate review of the guard and the login PAM service. The stock password path is available outside the configured fingerprint case. |
| Desktop sudo | Focused Foot on Niri, with sudo or `/usr/bin/paru` running as the foreground job of interactive Fish. Only paru's direct `sudo pacman` calls qualify. Direct sudo on the active physical console also qualifies. | Other terminals, shells, or compositors need their own session checks. Retain password authentication for unmatched sessions. |
| swaylock | The PAM transaction starts on Enter. An empty submission triggers fingerprint-only behavior for that attempt. | Review the actual PAM service and password handling if the locker or its stack differs. Keep a separate recovery session while testing. |

On the reference desktop, Fish starts Niri on `tty1` as follows. This is
session context for the guard, and adding it is unnecessary if the existing
session already starts this way.

```fish
if test (tty) = /dev/tty1; and not set -q WAYLAND_DISPLAY
    exec dbus-run-session niri --session
end
```

The original Niri lock-screen shortcut was
`Super+Alt+L { spawn "swaylock"; }` inside `binds { … }`.

The reference laptop passed enrollment, verification, direct sudo in Foot,
swaylock unlock, a Dinit service restart, and fingerprint login on `tty1`
after reboot. Coordinate any disruptive test with the person using the laptop.
