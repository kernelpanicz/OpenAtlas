/* Send the shared Xvfb/Qt framebuffer to the host viewer over TCP.
 * The guest connects to the QEMU user-net gateway (10.0.2.2) and reads the
 * visible Xvfb screen buffer.  A shared sequence counter signals when
 * MandarkLCD publishes a scrolling banner frame.  Banner frames scroll left
 * by an integer number of pixels, so the sender detects an exact horizontal
 * shift, sends the shift amount and only the newly exposed right strip.
 * Other screen changes use a snapshot diff of changed rows.  Rows are
 * run-length encoded. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <time.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>

#define FB_PATH "/tmp/xvfb/Xvfb_screen0"
#define SEQ_PATH "/tmp/fb.seq"
#define W 1920
#define H 480
#define BPP 16
#define ROW_BYTES (W * BPP / 8)
#define FRAME_BYTES (ROW_BYTES * H)
#define RAW_FLAG 0x8000u
#define PKT_MAX (H * (4 + 2 + ROW_BYTES) + 16)
#define MAX_SHIFT 512
#define NSAMP 10
#define SEG_PIX 768
#define SEG_BYTES (SEG_PIX * 2)
#define SEG_OFF ((W - SEG_PIX) * 2)
#define SCAN_IDLE_TICKS 150
#define SCAN_ACTIVE_TICKS 40
#define SLEEP_US 1000
#define BAND_Y0 64
#define BAND_Y1 368

/* IPXC messages (start, count):
 *   0xFFFF, 0      end of frame
 *   0xFFFE, 0      heartbeat
 *   0xFFFD, dx     shift frame left by dx pixels
 *   0xFFFC, rows   rectangle: uint16 x, y, width, then rows RLE rows
 *   start, count   full-width rows starting at start (existing format) */
#define MSG_END 0xFFFFu
#define MSG_HEARTBEAT 0xFFFEu
#define MSG_SHIFT 0xFFFDu
#define MSG_RECT 0xFFFCu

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

static int open_seq(volatile unsigned int **out)
{
    int fd = open(SEQ_PATH, O_RDONLY);
    void *p;
    if (fd < 0)
        return -1;
    p = mmap(NULL, 4096, PROT_READ, MAP_SHARED, fd, 0);
    close(fd);
    if (p == MAP_FAILED)
        return -1;
    *out = (volatile unsigned int *)p;
    return 0;
}

static int take_snapshot(unsigned char *snap, const unsigned char *screen,
                         volatile unsigned int *seq, unsigned int *seq_out)
{
    unsigned int s1, s2;
    int tries;
    if (!seq) {
        memcpy(snap, screen, FRAME_BYTES);
        if (seq_out)
            *seq_out = 0;
        return 0;
    }
    for (tries = 0; tries < 200; tries++) {
        s1 = *seq;
        if (s1 & 1u) {
            usleep(1000);
            continue;
        }
        __asm__ __volatile__("" ::: "memory");
        memcpy(snap, screen, FRAME_BYTES);
        __asm__ __volatile__("" ::: "memory");
        s2 = *seq;
        if (s1 == s2) {
            if (seq_out)
                *seq_out = s2;
            return 0;
        }
    }
    return -1;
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

/* RLE encoder for a full aligned 1920-pixel row. */
static size_t encode_row(const unsigned char *src, unsigned char *dst,
                         unsigned char *tmp)
{
    const uint32_t *words = (const uint32_t *)src;
    const int nwords = W / 2;
    int wi = 0;
    int run = 0;
    uint16_t val = rd16(src);
    size_t out = 0;

    while (wi < nwords) {
        uint32_t x = words[wi];
        if (x == 0 && val == 0) {
            int start = wi;
            while (wi + 3 < nwords &&
                   (words[wi] | words[wi + 1] | words[wi + 2] | words[wi + 3]) == 0)
                wi += 4;
            while (wi < nwords && words[wi] == 0)
                wi++;
            run += (wi - start) * 2;
            continue;
        }
        {
            uint16_t v0 = (uint16_t)(x & 0xffffu);
            uint16_t v1 = (uint16_t)(x >> 16);
            if (v0 == val) {
                run++;
            } else {
                wr16(tmp + out, (uint16_t)run);
                wr16(tmp + out + 2, val);
                out += 4;
                val = v0;
                run = 1;
                if (out >= ROW_BYTES)
                    goto raw;
            }
            if (v1 == val) {
                run++;
            } else {
                wr16(tmp + out, (uint16_t)run);
                wr16(tmp + out + 2, val);
                out += 4;
                val = v1;
                run = 1;
                if (out >= ROW_BYTES)
                    goto raw;
            }
        }
        wi++;
    }
    wr16(tmp + out, (uint16_t)run);
    wr16(tmp + out + 2, val);
    out += 4;
    if (out < ROW_BYTES) {
        wr16(dst, (uint16_t)out);
        memcpy(dst + 2, tmp, out);
        return 2 + out;
    }
raw:
    wr16(dst, (uint16_t)(RAW_FLAG | ROW_BYTES));
    memcpy(dst + 2, src, ROW_BYTES);
    return 2 + ROW_BYTES;
}

/* RLE encoder for a narrow partial row (possibly unaligned source). */
static size_t encode_row_w(const unsigned char *src, int width,
                           unsigned char *dst, unsigned char *tmp)
{
    size_t raw_len = (size_t)width * 2;
    size_t out = 0;
    int i, run = 1;
    uint16_t val = rd16(src);

    for (i = 1; i < width; i++) {
        uint16_t v = rd16(src + 2 * i);
        if (v == val) {
            run++;
        } else {
            wr16(tmp + out, (uint16_t)run);
            wr16(tmp + out + 2, val);
            out += 4;
            val = v;
            run = 1;
            if (out >= raw_len)
                goto raw;
        }
    }
    wr16(tmp + out, (uint16_t)run);
    wr16(tmp + out + 2, val);
    out += 4;
    if (out < raw_len) {
        wr16(dst, (uint16_t)out);
        memcpy(dst + 2, tmp, out);
        return 2 + out;
    }
raw:
    wr16(dst, (uint16_t)(RAW_FLAG | raw_len));
    memcpy(dst + 2, src, raw_len);
    return 2 + raw_len;
}

/* Try to send frame as a left shift of prev.  Returns 1 if sent, 0 if the
 * frame is not an exact scroll of prev, -1 if the screen changed during the
 * check, or -2 on a socket error. */
static int samp_y(int i)
{
    return 82 + (i * (342 - 82)) / (NSAMP - 1);
}

static void sync_ref(unsigned char *ref, const unsigned char *frame)
{
    int i;
    for (i = 0; i < NSAMP; i++) {
        memcpy(ref + (size_t)i * SEG_BYTES,
               frame + (size_t)samp_y(i) * ROW_BYTES + SEG_OFF,
               SEG_BYTES);
    }
}

static int scroll_matches(const unsigned char *screen,
                          const unsigned char *ref, int dx)
{
    size_t overlap;
    int i;
    if (dx >= SEG_PIX)
        return 0;
    overlap = (size_t)(SEG_PIX - dx) * 2;
    for (i = 0; i < NSAMP; i++) {
        if (memcmp(screen + (size_t)samp_y(i) * ROW_BYTES + SEG_OFF,
                   ref + (size_t)i * SEG_BYTES + (size_t)dx * 2,
                   overlap) != 0)
            return 0;
    }
    return 1;
}

static int try_shift_frame(int sock, const unsigned char *screen,
                           unsigned char *ref, volatile unsigned int *seq,
                           unsigned int expect_seq, unsigned char *pkt,
                           unsigned char *rtmp, unsigned char *strip,
                           unsigned int *sent_seq, int *hint_dx)
{
    unsigned int s1 = *seq;
    unsigned int s2;
    const unsigned char *cur = screen;
    int dx = 0, y, si = -1, i;
    size_t overlap;
    size_t strip_row;

    if ((s1 & 1u) || s1 != expect_seq)
        return -1;
    if (seq[1] == 1u)
        cur = screen + FRAME_BYTES;

    /* Pick a sampled row with enough visible banner pixels. */
    for (i = 0; i < NSAMP; i++) {
        const uint32_t *words = (const uint32_t *)(
            cur + (size_t)samp_y(i) * ROW_BYTES + SEG_OFF);
        int j, nz = 0;
        for (j = 0; j < SEG_PIX / 2; j++) {
            if (words[j] != 0) {
                if (++nz >= 16)
                    break;
            }
        }
        if (nz >= 16) {
            si = i;
            break;
        }
    }
    if (si < 0)
        return 0;

    {
        const unsigned char *srow = cur + (size_t)samp_y(si) * ROW_BYTES + SEG_OFF;
        const unsigned char *rrow = ref + (size_t)si * SEG_BYTES;
        int found = 0;
        if (*hint_dx >= 1 && *hint_dx <= MAX_SHIFT && *hint_dx < SEG_PIX) {
            static const int hint_order[5] = {0, 1, -1, -2, 2};
            int k;
            for (k = 0; k < 5 && !found; k++) {
                int c = *hint_dx + hint_order[k];
                if (c < 1 || c > MAX_SHIFT || c >= SEG_PIX)
                    continue;
                overlap = (size_t)(SEG_PIX - c) * 2;
                if (memcmp(srow, rrow + (size_t)c * 2, overlap) == 0 &&
                    scroll_matches(cur, ref, c)) {
                    dx = c;
                    found = 1;
                }
            }
        }
        if (!found) {
            for (dx = 1; dx <= MAX_SHIFT && dx < SEG_PIX; dx++) {
                overlap = (size_t)(SEG_PIX - dx) * 2;
                if (memcmp(srow, rrow + (size_t)dx * 2, overlap) == 0 &&
                    scroll_matches(cur, ref, dx))
                    break;
            }
            if (dx > MAX_SHIFT || dx >= SEG_PIX)
                return 0;
        }
    }

    strip_row = (size_t)dx * 2;
    for (y = BAND_Y0; y < BAND_Y1; y++) {
        memcpy(strip + (size_t)(y - BAND_Y0) * strip_row,
               cur + (size_t)y * ROW_BYTES + (size_t)(W - dx) * 2,
               strip_row);
    }
    s2 = *seq;
    if (s2 != s1 || (s2 & 1u))
        return -1;

    {
        size_t plen = 0;
        wr16(pkt + plen, MSG_SHIFT);
        wr16(pkt + plen + 2, (uint16_t)dx);
        plen += 4;
        wr16(pkt + plen, MSG_RECT);
        wr16(pkt + plen + 2, (uint16_t)(BAND_Y1 - BAND_Y0));
        plen += 4;
        wr16(pkt + plen, (uint16_t)(W - dx));
        wr16(pkt + plen + 2, (uint16_t)BAND_Y0);
        wr16(pkt + plen + 4, (uint16_t)dx);
        plen += 6;
        for (y = BAND_Y0; y < BAND_Y1; y++) {
            plen += encode_row_w(strip + (size_t)(y - BAND_Y0) * strip_row,
                                 dx, pkt + plen, rtmp);
        }
        wr16(pkt + plen, MSG_END);
        wr16(pkt + plen + 2, 0);
        plen += 4;
        if (send_all(sock, pkt, plen) < 0)
            return -2;
    }

    {
        size_t keep = (size_t)(SEG_PIX - dx) * 2;
        for (i = 0; i < NSAMP; i++) {
            int ry = samp_y(i);
            unsigned char *row = ref + (size_t)i * SEG_BYTES;
            memmove(row, row + strip_row, keep);
            memcpy(row + keep,
                   strip + (size_t)(ry - BAND_Y0) * strip_row, strip_row);
        }
    }
    *hint_dx = dx;
    *sent_seq = s2;
    return 1;
}

int main(int argc, char **argv)
{
    const char *host = argc > 1 ? argv[1] : "10.0.2.2";
    int port = argc > 2 ? atoi(argv[2]) : 1779;
    int fb = open(FB_PATH, O_RDONLY);
    unsigned char *screen, *prev, *snap, *pkt, *rtmp, *strip, *ref, *map;
    unsigned char hdr[100];
    unsigned int hsize, ncolors, off, bpl, xw, xh, xbits;
    volatile unsigned int *seq = NULL;
    unsigned int last_seq = 0;
    int sock = -1;
    int first = 1;
    int have_prev = 0;
    int tick = 0;
    int scan_ticks = SCAN_IDLE_TICKS;
    int hint_dx = 0;
    time_t last_hb = time(NULL);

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
        hsize < 100 || hsize > 65536 || ncolors > 4096 || off > 65536 ||
        (off & 3u) != 0) {
        fprintf(stderr, "fbsend: bad XWD %ux%u %ubpp bpl=%u hdr=%u off=%u\n",
                xw, xh, xbits, bpl, hsize, off);
        return 1;
    }
    map = (unsigned char *)mmap(NULL, off + 2u * FRAME_BYTES, PROT_READ,
                                MAP_SHARED, fb, 0);
    if (map == MAP_FAILED) {
        perror("fbsend: mmap");
        return 1;
    }
    screen = map + off;
    prev = (unsigned char *)calloc(1, FRAME_BYTES);
    snap = (unsigned char *)malloc(FRAME_BYTES);
    pkt = (unsigned char *)malloc(PKT_MAX);
    rtmp = (unsigned char *)malloc(W * 4 + 16);
    strip = (unsigned char *)malloc((size_t)(BAND_Y1 - BAND_Y0) * MAX_SHIFT * 2);
    ref = (unsigned char *)malloc((size_t)NSAMP * SEG_BYTES);
    if (!prev || !snap || !pkt || !rtmp || !strip || !ref) {
        perror("fbsend: alloc");
        return 1;
    }
    open_seq(&seq);

    while (sock < 0) {
        sock = connect_host(host, port);
        if (sock < 0)
            usleep(500000);
    }
    {
        int one = 1;
        setsockopt(sock, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
    }
    while (access("/tmp/banner.started", F_OK) != 0)
        usleep(10000);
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
        unsigned int now_seq = seq ? *seq : 0;
        unsigned int snap_seq = now_seq;
        size_t plen = 0;
        int changed = 0;
        int y;

        if (seq && have_prev && now_seq != last_seq) {
            int r;
            unsigned int sent_seq = last_seq;
            if (now_seq & 1u) {
                usleep(1000);
                continue;
            }
            r = try_shift_frame(sock, screen, ref, seq, now_seq, pkt,
                                rtmp, strip, &sent_seq, &hint_dx);
            if (r == 1) {
                last_seq = sent_seq;
                last_hb = time(NULL);
                scan_ticks = SCAN_ACTIVE_TICKS;
                tick = 0;
                continue;
            }
            if (r == -1)
                continue;
            if (r == -2)
                return 1;
            /* Not a scroll: fall through to the snapshot diff path. */
        } else if (seq && have_prev && now_seq == last_seq) {
            if (now_seq & 1u) {
                usleep(500);
                continue;
            }
            if (++tick < scan_ticks) {
                usleep(SLEEP_US);
                continue;
            }
        } else if (!seq) {
            usleep(20000);
        }

        {
            const unsigned char *snap_src = screen;
            if (seq && (!have_prev || now_seq != last_seq) && seq[1] == 1u)
                snap_src = screen + FRAME_BYTES;
            if (take_snapshot(snap, snap_src, seq, &snap_seq) != 0) {
                usleep(2000);
                continue;
            }
        }
        if (seq)
            last_seq = snap_seq;
        tick = 0;
        scan_ticks = SCAN_IDLE_TICKS;

        y = 0;
        while (y < H) {
            int start, count, r;
            if (!first && memcmp(snap + (size_t)y * ROW_BYTES,
                                 prev + (size_t)y * ROW_BYTES, ROW_BYTES) == 0) {
                y++;
                continue;
            }
            start = y;
            y++;
            while (y < H && (first || memcmp(snap + (size_t)y * ROW_BYTES,
                                             prev + (size_t)y * ROW_BYTES,
                                             ROW_BYTES) != 0))
                y++;
            count = y - start;
            wr16(pkt + plen, (uint16_t)start);
            wr16(pkt + plen + 2, (uint16_t)count);
            plen += 4;
            for (r = start; r < y; r++) {
                const unsigned char *src = snap + (size_t)r * ROW_BYTES;
                plen += encode_row(src, pkt + plen, rtmp);
            }
            changed = 1;
        }
        if (changed) {
            wr16(pkt + plen, MSG_END);
            wr16(pkt + plen + 2, 0);
            plen += 4;
            if (send_all(sock, pkt, plen) < 0)
                return 1;
            last_hb = time(NULL);
            if (first) {
                fprintf(stderr, "fbsend: sent first frame\n");
                first = 0;
            }
        } else if (time(NULL) - last_hb >= 2) {
            uint16_t hb[2] = {MSG_HEARTBEAT, 0};
            last_hb = time(NULL);
            if (send_all(sock, hb, sizeof(hb)) < 0)
                return 1;
        }
        {
            unsigned char *tmpb = snap;
            snap = prev;
            prev = tmpb;
        }
        sync_ref(ref, prev);
        hint_dx = 0;
        have_prev = 1;
    }
    return 0;
}
