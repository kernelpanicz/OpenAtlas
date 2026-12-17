/* Send the shared Xvfb/Qt framebuffer to the host viewer over TCP.
 * The guest connects to the QEMU user-net gateway (10.0.2.2) and polls the
 * visible Xvfb screen buffer.  Only changed rows are sent, run-length
 * encoded. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>

#define FB_PATH "/tmp/xvfb/Xvfb_screen0"
#define W 1920
#define H 480
#define BPP 16
#define ROW_BYTES (W * BPP / 8)
#define FRAME_BYTES (ROW_BYTES * H)
#define RAW_FLAG 0x8000u
#define PKT_MAX (H * (4 + 2 + ROW_BYTES) + 16)

static int send_all(int fd, const void *buf, size_t len)
{
    const char *p = (const char *)buf;
    while (len > 0) {
        ssize_t n = send(fd, p, len, MSG_NOSIGNAL);
        if (n <= 0)
            return -1;
        p += n;
        len -= (size_t)n;
    }
    return 0;
}

static int connect_host(const char *ip, int port)
{
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    struct sockaddr_in sa;
    if (fd < 0)
        return -1;
    memset(&sa, 0, sizeof(sa));
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)port);
    if (inet_pton(AF_INET, ip, &sa.sin_addr) != 1) {
        close(fd);
        return -1;
    }
    if (connect(fd, (struct sockaddr *)&sa, sizeof(sa)) < 0) {
        close(fd);
        return -1;
    }
    return fd;
}

static uint16_t rd16(const unsigned char *p)
{
    return (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
}

static void wr16(unsigned char *p, uint16_t v)
{
    p[0] = (unsigned char)(v & 0xff);
    p[1] = (unsigned char)(v >> 8);
}

static size_t encode_row(const unsigned char *src, unsigned char *dst,
                         unsigned char *tmp)
{
    int i, n = W, run = 1;
    size_t out = 0;
    uint16_t val = rd16(src);
    for (i = 1; i < n; i++) {
        uint16_t v = rd16(src + 2 * i);
        if (v == val) {
            run++;
        } else {
            wr16(tmp + out, (uint16_t)run);
            wr16(tmp + out + 2, val);
            out += 4;
            val = v;
            run = 1;
        }
    }
    wr16(tmp + out, (uint16_t)run);
    wr16(tmp + out + 2, val);
    out += 4;
    if (out < ROW_BYTES) {
        wr16(dst, (uint16_t)out);
        memcpy(dst + 2, tmp, out);
        return 2 + out;
    }
    wr16(dst, (uint16_t)(RAW_FLAG | ROW_BYTES));
    memcpy(dst + 2, src, ROW_BYTES);
    return 2 + ROW_BYTES;
}

int main(int argc, char **argv)
{
    const char *host = argc > 1 ? argv[1] : "10.0.2.2";
    int port = argc > 2 ? atoi(argv[2]) : 1779;
    int fb = open(FB_PATH, O_RDONLY);
    unsigned char *screen, *prev, *pkt, *rtmp, *map;
    unsigned char hdr[100];
    unsigned int hsize, ncolors, off, bpl, xw, xh, xbits;
    int sock = -1;
    int first = 1;
    int idle = 0;

    if (fb < 0) {
        perror("fbsend: open");
        return 1;
    }
    if (read(fb, hdr, sizeof(hdr)) != (ssize_t)sizeof(hdr)) {
        perror("fbsend: read header");
        return 1;
    }
    /* Xvfb framebuffer file is in XWD format. */
    hsize = ((unsigned int)hdr[0] << 24) | ((unsigned int)hdr[1] << 16) |
            ((unsigned int)hdr[2] << 8) | (unsigned int)hdr[3];
    xw = ((unsigned int)hdr[16] << 24) | ((unsigned int)hdr[17] << 16) |
         ((unsigned int)hdr[18] << 8) | (unsigned int)hdr[19];
    xh = ((unsigned int)hdr[20] << 24) | ((unsigned int)hdr[21] << 16) |
         ((unsigned int)hdr[22] << 8) | (unsigned int)hdr[23];
    xbits = ((unsigned int)hdr[44] << 24) | ((unsigned int)hdr[45] << 16) |
            ((unsigned int)hdr[46] << 8) | (unsigned int)hdr[47];
    bpl = ((unsigned int)hdr[48] << 24) | ((unsigned int)hdr[49] << 16) |
          ((unsigned int)hdr[50] << 8) | (unsigned int)hdr[51];
    ncolors = ((unsigned int)hdr[76] << 24) | ((unsigned int)hdr[77] << 16) |
              ((unsigned int)hdr[78] << 8) | (unsigned int)hdr[79];
    off = hsize + ncolors * 12u;
    if (xw != W || xh != H || xbits != BPP || bpl != ROW_BYTES ||
        hsize < 100 || hsize > 65536 || ncolors > 4096 || off > 65536) {
        fprintf(stderr, "fbsend: bad XWD %ux%u %ubpp bpl=%u hdr=%u off=%u\n",
                xw, xh, xbits, bpl, hsize, off);
        return 1;
    }
    map = (unsigned char *)mmap(NULL, off + FRAME_BYTES, PROT_READ,
                                MAP_SHARED, fb, 0);
    if (map == MAP_FAILED) {
        perror("fbsend: mmap");
        return 1;
    }
    screen = map + off;
    prev = (unsigned char *)calloc(1, FRAME_BYTES);
    pkt = (unsigned char *)malloc(PKT_MAX);
    rtmp = (unsigned char *)malloc(W * 4 + 16);
    if (!prev || !pkt || !rtmp) {
        perror("fbsend: alloc");
        return 1;
    }

    while (sock < 0) {
        sock = connect_host(host, port);
        if (sock < 0)
            usleep(500000);
    }
    while (access("/tmp/banner.started", F_OK) != 0)
        usleep(50000);
    fprintf(stderr, "fbsend: connected to %s:%d\n", host, port);

    {
        struct {
            char magic[4];
            uint16_t w, h, bpp;
        } __attribute__((packed)) hdr = {{'I', 'P', 'X', 'C'}, W, H, BPP};
        if (send_all(sock, &hdr, sizeof(hdr)) < 0)
            return 1;
    }

    for (;;) {
        size_t plen = 0;
        int changed = 0;
        int y;
        if (!first && memcmp(screen, prev, FRAME_BYTES) == 0) {
            if (++idle >= 67) {
                uint16_t hb[2] = {0xFFFE, 0};
                idle = 0;
                if (send_all(sock, hb, sizeof(hb)) < 0)
                    return 1;
            }
            usleep(30000);
            continue;
        }
        idle = 0;
        y = 0;
        while (y < H) {
            int start, count, r;
            if (!first && memcmp(screen + (size_t)y * ROW_BYTES,
                                 prev + (size_t)y * ROW_BYTES, ROW_BYTES) == 0) {
                y++;
                continue;
            }
            start = y;
            y++;
            while (y < H && (first || memcmp(screen + (size_t)y * ROW_BYTES,
                                             prev + (size_t)y * ROW_BYTES,
                                             ROW_BYTES) != 0))
                y++;
            count = y - start;
            wr16(pkt + plen, (uint16_t)start);
            wr16(pkt + plen + 2, (uint16_t)count);
            plen += 4;
            for (r = start; r < y; r++) {
                const unsigned char *src = screen + (size_t)r * ROW_BYTES;
                size_t e = encode_row(src, pkt + plen, rtmp);
                plen += e;
                memcpy(prev + (size_t)r * ROW_BYTES, src, ROW_BYTES);
            }
            changed = 1;
        }
        if (changed) {
            wr16(pkt + plen, 0xFFFF);
            wr16(pkt + plen + 2, 0);
            plen += 4;
            if (send_all(sock, pkt, plen) < 0)
                return 1;
            if (first) {
                fprintf(stderr, "fbsend: sent first frame\n");
                first = 0;
            }
        }
        usleep(30000);
    }
    return 0;
}
