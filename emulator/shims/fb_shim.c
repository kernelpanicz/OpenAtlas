/* Emulate a 1920x480 16bpp framebuffer for MandarkLCD.
 * The real MandarkLCD draws its Qt windows through the X server, while its
 * scrolling banner writes directly to /dev/fb0.  This shim maps /dev/fb0
 * onto the Xvfb screen buffer so both paths share one screen.  On
 * FBIOPAN_DISPLAY of the second buffer, the completed frame is copied into
 * the visible Xvfb screen.
 * Load with LD_PRELOAD. */
#include <stdarg.h>
#include <stddef.h>
#include <string.h>
#include <linux/fb.h>
#include <sys/mman.h>
#include <sys/ioctl.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/syscall.h>

extern long syscall(long number, ...);

#define EXPORT __attribute__((visibility("default")))


#define FAKE_W 1920
#define FAKE_H 480
#define FAKE_BPP 16
#define FAKE_LINE (FAKE_W * FAKE_BPP / 8)
#define FAKE_SIZE (8u * 1024u * 1024u)
#define FRAME_BYTES ((size_t)FAKE_LINE * FAKE_H)
#define XVFB_FB "/tmp/xvfb/Xvfb_screen0"
#define BANNER_FLAG "/tmp/banner.started"
#define MAX_FB_FDS 16

static unsigned char *screen_mem = NULL;
static int screen_fd = -1;
static int fb_fds[MAX_FB_FDS];
static int fb_n = 0;
static int announced_banner = 0;

static int is_fb_fd(int fd)
{
    int i;
    if (fd < 0)
        return 0;
    for (i = 0; i < fb_n; i++) {
        if (fb_fds[i] == fd)
            return 1;
    }
    return 0;
}

static void forget_fb_fd(int fd)
{
    int i;
    for (i = 0; i < fb_n; i++) {
        if (fb_fds[i] == fd) {
            fb_fds[i] = fb_fds[--fb_n];
            return;
        }
    }
}

static int open_screen(void)
{
    unsigned char hdr[100];
    unsigned int hsize, ncolors, off;
    void *p;
    if (screen_mem != NULL)
        return 0;
    screen_fd = (int)syscall(SYS_openat, AT_FDCWD, XVFB_FB, O_RDWR, 0);
    if (screen_fd < 0)
        return -1;
    if (syscall(SYS_read, screen_fd, hdr, 100) != 100) {
        syscall(SYS_close, screen_fd);
        screen_fd = -1;
        return -1;
    }
    /* Xvfb writes the framebuffer file in XWD format.  Pixels start after the
     * header (header_size bytes) and the colormap (ncolors * 12 bytes). */
    hsize = ((unsigned int)hdr[0] << 24) | ((unsigned int)hdr[1] << 16) |
            ((unsigned int)hdr[2] << 8) | (unsigned int)hdr[3];
    ncolors = ((unsigned int)hdr[76] << 24) | ((unsigned int)hdr[77] << 16) |
              ((unsigned int)hdr[78] << 8) | (unsigned int)hdr[79];
    off = hsize + ncolors * 12u;
    if (hsize < 100 || hsize > 65536 || ncolors > 4096 || off > 65536) {
        syscall(SYS_close, screen_fd);
        screen_fd = -1;
        return -1;
    }
    p = (void *)syscall(SYS_mmap2, 0, off + FAKE_SIZE,
        PROT_READ | PROT_WRITE, MAP_SHARED, screen_fd, 0);
    if (p == MAP_FAILED) {
        syscall(SYS_close, screen_fd);
        screen_fd = -1;
        return -1;
    }
    screen_mem = (unsigned char *)p + off;
    return 0;
}

static void publish_frame(unsigned int yoff)
{
    if (open_screen() != 0)
        return;
    if (yoff + FAKE_H > FAKE_H * 2)
        yoff = 0;
    if (yoff != 0) {
        memcpy(screen_mem, screen_mem + (size_t)yoff * FAKE_LINE, FRAME_BYTES);
    }
    if (!announced_banner) {
        int fd = (int)syscall(SYS_openat, AT_FDCWD, BANNER_FLAG,
            O_WRONLY | O_CREAT, 0644);
        if (fd >= 0)
            syscall(SYS_close, fd);
        announced_banner = 1;
    }
}

static int same_path(const char *a, const char *b)
{
    while (*a && *b) {
        if (*a++ != *b++)
            return 0;
    }
    return *a == *b;
}

static void fill_var(struct fb_var_screeninfo *v)
{
    unsigned char *p = (unsigned char *)v;
    unsigned int i;
    for (i = 0; i < sizeof(*v); i++)
        p[i] = 0;
    v->xres = FAKE_W;
    v->yres = FAKE_H;
    v->xres_virtual = FAKE_W;
    v->yres_virtual = FAKE_H * 2;
    v->xoffset = 0;
    v->yoffset = 0;
    v->bits_per_pixel = FAKE_BPP;
    v->red.offset = 11; v->red.length = 5;
    v->green.offset = 5; v->green.length = 6;
    v->blue.offset = 0; v->blue.length = 5;
    v->height = 0xffffffffu;
    v->width = 0xffffffffu;
    v->pixclock = 39721;
    v->left_margin = 40; v->right_margin = 24;
    v->upper_margin = 32; v->lower_margin = 11;
    v->hsync_len = 96; v->vsync_len = 2;
}

static void fill_fix(struct fb_fix_screeninfo *f)
{
    unsigned char *p = (unsigned char *)f;
    unsigned int i;
    for (i = 0; i < sizeof(*f); i++)
        p[i] = 0;
    f->id[0] = 'C'; f->id[1] = 'L'; f->id[2] = 'C'; f->id[3] = 'D';
    f->id[4] = ' '; f->id[5] = 'F'; f->id[6] = 'B'; f->id[7] = 0;
    f->smem_start = 0;
    f->smem_len = FAKE_SIZE;
    f->type = FB_TYPE_PACKED_PIXELS;
    f->visual = FB_VISUAL_TRUECOLOR;
    f->line_length = FAKE_LINE;
    f->mmio_len = 4096;
    f->accel = FB_ACCEL_NONE;
}

static int fake_open(const char *path)
{
    if (path && same_path(path, "/dev/fb0")) {
        int fd = (int)syscall(SYS_openat, AT_FDCWD, "/dev/null", O_RDWR, 0);
        if (fd >= 0 && fb_n < MAX_FB_FDS)
            fb_fds[fb_n++] = fd;
        open_screen();
        return fd;
    }
    return -2;
}

EXPORT int open(const char *path, int flags, ...)
{
    int fd = fake_open(path);
    if (fd != -2)
        return fd;
    if (flags & O_CREAT) {
        va_list ap;
        int mode;
        va_start(ap, flags);
        mode = va_arg(ap, int);
        va_end(ap);
        return (int)syscall(SYS_openat, AT_FDCWD, path, flags, mode);
    }
    return (int)syscall(SYS_openat, AT_FDCWD, path, flags, 0);
}

EXPORT int open64(const char *path, int flags, ...)
{
    int fd = fake_open(path);
    if (fd != -2)
        return fd;
    if (flags & O_CREAT) {
        va_list ap;
        int mode;
        va_start(ap, flags);
        mode = va_arg(ap, int);
        va_end(ap);
        return (int)syscall(SYS_openat, AT_FDCWD, path, flags, mode);
    }
    return (int)syscall(SYS_openat, AT_FDCWD, path, flags, 0);
}

EXPORT int close(int fd)
{
    if (is_fb_fd(fd))
        forget_fb_fd(fd);
    return (int)syscall(SYS_close, fd);
}

EXPORT int ioctl(int fd, unsigned long request, ...)
{
    va_list ap;
    void *arg;
    va_start(ap, request);
    arg = va_arg(ap, void *);
    va_end(ap);
    if (is_fb_fd(fd)) {
        if (request == FBIOGET_VSCREENINFO) {
            fill_var((struct fb_var_screeninfo *)arg);
            return 0;
        }
        if (request == FBIOPUT_VSCREENINFO) {
            struct fb_var_screeninfo *v = (struct fb_var_screeninfo *)arg;
            if (v) {
                v->xres = FAKE_W;
                v->yres = FAKE_H;
                v->xres_virtual = FAKE_W;
                v->yres_virtual = FAKE_H * 2;
                v->bits_per_pixel = FAKE_BPP;
            }
            return 0;
        }
        if (request == FBIOGET_FSCREENINFO) {
            fill_fix((struct fb_fix_screeninfo *)arg);
            return 0;
        }
        if (request == FBIOPAN_DISPLAY) {
            struct fb_var_screeninfo *v = (struct fb_var_screeninfo *)arg;
            publish_frame(v ? v->yoffset : 0);
            return 0;
        }
        if (request == FBIO_WAITFORVSYNC)
            return 0;
        return 0;
    }
    return (int)syscall(SYS_ioctl, fd, request, arg);
}

EXPORT void *mmap(void *addr, size_t length, int prot, int flags, int fd, off_t offset)
{
    if (is_fb_fd(fd)) {
        if (open_screen() != 0)
            return MAP_FAILED;
        if (offset < 0 || (size_t)offset > FAKE_SIZE ||
            length > FAKE_SIZE - (size_t)offset)
            return MAP_FAILED;
        return (void *)(screen_mem + offset);
    }
    return (void *)syscall(SYS_mmap2, addr, length, prot, flags, fd, offset >> 12);
}
