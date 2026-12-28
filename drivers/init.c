// SPDX-License-Identifier: GPL-2.0-only
/* Native PID 1 for an isolated pair of QEMU guests. */
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#define CHECK(test)                                                                                \
    do {                                                                                           \
        if (!(test)) {                                                                             \
            printf("FAIL line %d %s (errno %d)\n", __LINE__, #test, errno);                        \
            finish();                                                                              \
        }                                                                                          \
    } while (0)

static const char proof[] = "Fil-C ext4 to virtio-net via UDP\n";
static const char blocked[] = "DROP this datagram";
static const char *path = "/mnt/proof.txt";
enum { FILE_BYTES = 128 };

static void finish(void)
{
    sync();
    reboot(RB_AUTOBOOT);
    for (;;)
        pause();
}

static struct sockaddr_in endpoint(int server)
{
    return (struct sockaddr_in){.sin_family = AF_INET,
                                .sin_port = htons(server ? 39001 : 39002),
                                .sin_addr.s_addr = inet_addr(server ? "10.42.0.2" : "10.42.0.1")};
}

static int lan(int server)
{
    int fd = socket(AF_INET, SOCK_DGRAM, 0);
    CHECK(fd >= 0);
    struct sockaddr_in here = endpoint(server),
                       mask = {.sin_family = AF_INET,
                               .sin_addr.s_addr = inet_addr("255.255.255.0")};
    struct ifreq iface = {.ifr_name = "eth0"};
    memcpy(&iface.ifr_addr, &here, sizeof(here));
    CHECK(!ioctl(fd, SIOCSIFADDR, &iface));
    memcpy(&iface.ifr_netmask, &mask, sizeof(mask));
    CHECK(!ioctl(fd, SIOCSIFNETMASK, &iface));
    CHECK(!ioctl(fd, SIOCGIFFLAGS, &iface));
    iface.ifr_flags |= IFF_UP;
    CHECK(!ioctl(fd, SIOCSIFFLAGS, &iface));
    CHECK(!bind(fd, (void *)&here, sizeof(here)));
    struct sockaddr_in peer = endpoint(!server);
    CHECK(!connect(fd, (void *)&peer, sizeof(peer)));
    struct timeval tv = {.tv_sec = server ? 45 : 5};
    CHECK(!setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv)));
    return fd;
}

static void disk_setup(void)
{
    CHECK(!mount("devtmpfs", "/dev", "devtmpfs", 0, NULL));
    /* Both boots run this identical workload. The host checks the outcome. */
    if (!mount("/dev/vdb", "/mnt", "ext4", 0, NULL)) {
        CHECK(!umount("/mnt"));
        puts("EXT4 vdb mounted");
    } else {
        CHECK(errno == EACCES);
        puts("EXT4 vdb denied EACCES");
    }
}

static void disk_cycle(char *buf, const char *expected)
{
    size_t len = strlen(expected);
    CHECK(len < FILE_BYTES);
    CHECK(!mount("/dev/vda", "/mnt", "ext4", 0, NULL));
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    CHECK(fd >= 0);
    CHECK(write(fd, expected, len) == (ssize_t)len);
    CHECK(!fsync(fd));
    CHECK(!close(fd));
    CHECK(!umount("/mnt"));
    CHECK(!mount("/dev/vda", "/mnt", "ext4", MS_RDONLY, NULL));
    fd = open(path, O_RDONLY);
    CHECK(fd >= 0);
    CHECK(read(fd, buf, len + 1) == (ssize_t)len);
    CHECK(!memcmp(buf, expected, len));
    buf[len] = 0;
    CHECK(!close(fd));
    CHECK(!umount("/mnt"));
    puts("EXT4 vda write fsync remount read OK");
}

#ifdef FIL_SMP
#include "../smp/init.inc"
#else
int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    CHECK(argc == 2);
    int server = !strcmp(argv[1], "server");
    CHECK(server || !strcmp(argv[1], "client"));
    char buf[FILE_BYTES];
    if (!server) {
        disk_setup();
        disk_cycle(buf, proof);
    }
    int fd = lan(server);
    if (server) {
        puts("SERVER ready");
        ssize_t n = recv(fd, buf, sizeof(buf), 0);
        if (n == sizeof(blocked) - 1 && !memcmp(buf, blocked, n)) {
            puts("UDP received DROP datagram");
            n = recv(fd, buf, sizeof(buf), 0);
        }
        CHECK(n == sizeof(proof) - 1 && !memcmp(buf, proof, n));
        CHECK(send(fd, buf, n, 0) == n);
        puts("PASS server echoed file");
        usleep(500000);
    } else {
        CHECK(send(fd, blocked, sizeof(blocked) - 1, 0) == sizeof(blocked) - 1);
        usleep(500000);
        CHECK(send(fd, buf, sizeof(proof) - 1, 0) == sizeof(proof) - 1);
        memset(buf, 0, sizeof(buf));
        ssize_t n = recv(fd, buf, sizeof(buf), 0);
        CHECK(n == sizeof(proof) - 1 && !memcmp(buf, proof, n));
        puts("PASS client received exact file");
    }
    close(fd);
    finish();
}
#endif
