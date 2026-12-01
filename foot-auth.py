"""Allow biometrics only for foreground sudo or the local tty1 login."""

import json
import os
from pathlib import Path
import pwd
import socket
import stat
import struct


PROC = Path("/proc")


def proc_fields(pid):
    tail = (PROC / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
    return tuple(map(int, tail[1:6]))  # parent, group, session, tty, foreground group


def executable(pid, path):
    return (PROC / str(pid) / "exe").samefile(path)


def has_terminal_input(pid, tty):
    stdin = (PROC / str(pid) / "fd/0").stat()
    return stat.S_ISCHR(stdin.st_mode) and stdin.st_rdev == tty


def allowed_login():
    if os.environ.get("PAM_RHOST") or os.environ.get("PAM_TTY") != "/dev/tty1":
        return False
    if pwd.getpwnam(os.environ["PAM_USER"]).pw_uid != 1000:
        return False
    login = os.getppid()
    if not executable(login, "/usr/bin/login"):
        return False
    _, group, _, tty, foreground = proc_fields(login)
    if tty != os.makedev(4, 1) or group <= 0 or group != foreground:
        return False
    return (
        has_terminal_input(login, tty)
        and Path("/sys/class/tty/tty0/active").read_text().strip() == "tty1"
    )


def peer_windows(address, uid, seat_tty, seat_session):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(0.25)
        connection.connect(str(address))
        pid, peer_uid, _ = struct.unpack(
            "3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        if peer_uid != uid or not executable(pid, "/usr/bin/niri"):
            return []
        _, group, session, tty, _ = proc_fields(pid)
        if tty != seat_tty or session != seat_session or group != session:
            return []
        connection.sendall(b'"Windows"\n')
        with connection.makefile("rb") as reply:
            line = reply.readline(131072)
        if not line.endswith(b"\n"):
            return []
        return json.loads(line)["Ok"]["Windows"]


def allowed():
    if os.geteuid() != 0:
        return False
    service = os.environ.get("PAM_SERVICE")
    if service == "login":
        return allowed_login()
    if service != "sudo":
        return False
    if os.environ.get("PAM_RHOST") not in (None, "", "localhost"):
        return False
    uid = pwd.getpwnam(os.environ["PAM_USER"]).pw_uid
    sudo = os.getppid()
    if not executable(sudo, "/usr/bin/sudo"):
        return False
    parent, group, session, tty, foreground = proc_fields(sudo)
    if not tty or group <= 0 or foreground != group:
        return False
    session_dir = PROC / str(session)
    if session_dir.stat().st_uid != uid:
        return False
    if not has_terminal_input(sudo, tty):
        return False

    active = Path("/sys/class/tty/tty0/active").read_text().strip()
    if not active.startswith("tty") or not active[3:].isascii() or not active[3:].isdigit():
        return False
    seat_tty = os.makedev(4, int(active[3:]))
    direct_sudo = parent == session and group == sudo
    if tty == seat_tty:
        return direct_sudo

    # Paru itself must be the shell's foreground job and start sudo directly
    # for pacman. Its usual background refresh (`sudo -v`) is ineligible.
    job_fields = (session, group, session, tty, foreground)
    if not direct_sudo:
        if parent != group or proc_fields(parent) != job_fields:
            return False
        if not executable(parent, "/usr/bin/paru") or (PROC / str(parent)).stat().st_uid != uid:
            return False
        if not has_terminal_input(parent, tty):
            return False
        args = (PROC / str(sudo) / "cmdline").read_bytes().split(b"\0", 2)
        if len(args) < 2 or args[1] not in (b"pacman", b"/usr/bin/pacman"):
            return False

    # Check that the job belongs to fish in the actual focused Foot window.
    if not executable(session, "/usr/bin/fish"):
        return False
    foot, _, _, shell_tty, fg = proc_fields(session)
    if shell_tty != tty or fg != group or not executable(foot, "/usr/bin/foot"):
        return False
    if (PROC / str(foot)).stat().st_uid != uid:
        return False
    _, _, seat_session, foot_tty, _ = proc_fields(foot)
    if foot_tty != seat_tty:
        return False

    runtime = Path(f"/run/user/{uid}")
    if runtime.stat().st_uid != uid:
        return False
    for address in runtime.glob("niri.*.sock"):
        try:
            windows = peer_windows(address, uid, seat_tty, seat_session)
            matching = [item for item in windows if item.get("pid") == foot]
            if len(matching) == 1 and matching[0].get("is_focused") is True:
                return (
                    proc_fields(sudo) == (parent, group, session, tty, foreground)
                    and (direct_sudo or proc_fields(parent) == job_fields)
                )
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            continue
    return False


try:
    permitted = allowed()
except (OSError, ValueError, KeyError):
    permitted = False
raise SystemExit(0 if permitted else 1)
