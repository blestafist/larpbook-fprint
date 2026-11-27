#include <fcntl.h>
#include <linux/major.h>
#include <linux/vt.h>
#include <security/pam_ext.h>
#include <security/pam_modules.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/sysmacros.h>
#include <unistd.h>

/* A pseudo-terminal can be created by any local process. Only allow sudo
 * fingerprint prompts from the foreground process on the active kernel VT.
 */
static int foreground_vt(void)
{
    int fd = open("/dev/tty", O_RDONLY | O_NOCTTY | O_CLOEXEC);
    unsigned int dev = 0;
    struct vt_stat vt;
    if (fd < 0)
        return 0;
    int ok = ioctl(fd, TIOCGDEV, &dev) == 0
        && major(dev) == TTY_MAJOR && minor(dev) > 0 && minor(dev) < 64
        && ioctl(fd, VT_GETSTATE, &vt) == 0 && minor(dev) == vt.v_active
        && tcgetpgrp(fd) == getpgrp();
    close(fd);
    return ok;
}

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pamh, int flags, int argc, const char **argv)
{
    const char *token = NULL;
    (void)flags;
    if (argc != 1)
        return PAM_IGNORE;
    if (strcmp(argv[0], "foreground-vt") == 0)
        return foreground_vt() ? PAM_SUCCESS : PAM_IGNORE;
    if (strcmp(argv[0], "empty") == 0
        && pam_get_authtok(pamh, PAM_AUTHTOK, &token, NULL) == PAM_SUCCESS
        && token && *token == '\0')
        return PAM_SUCCESS;
    return PAM_IGNORE;
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pamh, int flags, int argc, const char **argv)
{
    (void)pamh;
    (void)flags;
    (void)argc;
    (void)argv;
    return PAM_IGNORE;
}
