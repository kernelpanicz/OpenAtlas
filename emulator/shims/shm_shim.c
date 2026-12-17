/* Emulate the IPX /dev/sharedmem device with a file in /dev/shm, and stub the
 * RTP playback calls that need the real DSP/sound hardware.
 * Load with LD_PRELOAD for IPSpeaker. */
typedef unsigned int u32;

extern long syscall(long number, ...);

/* The emulated speaker has no DSP sound device and QEMU user networking does
 * not carry multicast RTP.  Override only the playback start/stop calls so the
 * firmware accepts InformaCast broadcast commands; the real libwrtp still
 * initializes the audio/RTP library at startup.  The server plays the
 * emulator audio monitor on the host. */
int wiStart_RTP_Playback_Stream(void) { return 1; }
int wiStop_RTP_Playback_Stream(void) { return 1; }

static int same_path(const char *a, const char *b)
{
    while (*a && *b) {
        if (*a++ != *b++)
            return 0;
    }
    return *a == *b;
}

int open(const char *path, int flags, int mode)
{
    if (path && same_path(path, "/dev/sharedmem"))
        path = "/dev/shm/sharedmem";
    /* ARM EABI: SYS_openat = 322, AT_FDCWD = -100 */
    return (int)syscall(322, -100, path, flags, mode);
}

int ioctl(int fd, unsigned long request, u32 *arg)
{
    static u32 next_off = 0x1000;
    const u32 shm_size = 16u * 1024u * 1024u;

    if (request == 0xc0045302ul) {
        /* Return the base offset and mapped region size. */
        arg[0] = 0;
        arg[1] = shm_size;
        return 0;
    }
    if (request == 0xc0045300ul) {
        /* Allocate a region; arg[1] is the requested size. */
        u32 size = arg[1];
        if (size == 0)
            size = 16;
        if (next_off + size > shm_size)
            next_off = 0x1000;
        arg[0] = next_off;
        arg[2] = 0;
        next_off += (size + 0xfu) & ~0xfu;
        return 0;
    }
    if (request == 0xc0045301ul) {
        /* Free. */
        return 0;
    }
    /* ARM EABI: SYS_ioctl = 54 */
    return (int)syscall(54, fd, request, arg);
}
