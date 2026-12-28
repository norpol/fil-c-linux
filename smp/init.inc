/* SPDX-License-Identifier: GPL-2.0-only */
#include <sched.h>
#include <sys/wait.h>

enum { SERIAL_BATCHES = 8, PARALLEL_BATCHES = 64, BURST = 16 };

static void pin(int cpu)
{
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    CHECK(!sched_setaffinity(0, sizeof(set), &set));
}

static void read_line(const char *name, char *buf, size_t size)
{
    int fd = open(name, O_RDONLY);
    CHECK(fd >= 0);
    ssize_t n = read(fd, buf, size);
    CHECK(n > 0 && n < (ssize_t)size && buf[n - 1] == '\n');
    buf[n] = 0;
    CHECK(!close(fd));
}

static int parallel_mode(void)
{
    char buf[4096];
    read_line("/proc/cmdline", buf, sizeof(buf));
    for (char *arg = strtok(buf, " \t\n"); arg; arg = strtok(NULL, " \t\n")) {
        if (!strcmp(arg, "--"))
            break;
        if (!strcmp(arg, "fil.parallel"))
            return 1;
    }
    return 0;
}

static void check_hotplug(void)
{
    const char *online = "/sys/devices/system/cpu/cpu1/online";
    CHECK(!mount("sysfs", "/sys", "sysfs", 0, NULL));
    int fd = open(online, O_WRONLY);
    CHECK(fd >= 0);
    CHECK(write(fd, "0\n", 2) == -1 && errno == EBUSY);
    CHECK(!close(fd));
    char state[8];
    read_line(online, state, sizeof(state));
    CHECK(!strcmp(state, "1\n"));
    puts("SMP CPU1 offline rejected EBUSY");
}

static void snapshot(const char *stage)
{
    char line[4096];
    read_line("/proc/fil_smp", line, sizeof(line));
    printf("SMP %s %s", stage, line);
}

static void generation(char *buf, int parallel, int number)
{
    if (parallel)
        snprintf(buf, FILE_BYTES, "Fil-C ext4 generation %03d\n", number);
    else
        strcpy(buf, proof);
}

static void echo_packet(int server, int fd, const char *file, int seq, int parallel)
{
    char payload[FILE_BYTES + 8], reply[sizeof(payload)];
    int len = snprintf(payload, sizeof(payload), "%0*d %s", parallel ? 4 : 3, seq, file);
    CHECK(len > 0 && len < (int)sizeof(payload));
    if (!server)
        CHECK(send(fd, payload, len, 0) == len);
    ssize_t n = recv(fd, reply, sizeof(reply), 0);
    CHECK(n == len && !memcmp(reply, payload, n));
    if (server)
        CHECK(send(fd, reply, len, 0) == len);
    else
        usleep(parallel ? 1000 : 3000);
}

static void stress(int server, int fd, char *file, int parallel, int batches)
{
    char expected[FILE_BYTES], token = '!';
    int go[2], done[2], status;
    pid_t child = 0;
    if (!server) {
        CHECK(!pipe(go) && !pipe(done));
        child = fork();
        CHECK(child >= 0);
        if (!child) {
            pin(3);
            close(fd);
            close(go[1]);
            close(done[0]);
            for (int i = 1; i <= batches; i++) {
                CHECK(read(go[0], &token, 1) == 1);
                generation(expected, parallel, i);
                disk_cycle(file, expected);
                size_t len = strlen(expected);
                CHECK(write(done[1], file, len) == (ssize_t)len);
            }
            _exit(0);
        }
        close(go[0]);
        close(done[1]);
    }
    /* Echo the last verified readback while the child writes the next one.
     * At most one file is in flight. The small pipe write is atomic. */
    for (int i = 0; i < batches; i++) {
        if (server)
            generation(file, parallel, i);
        else
            CHECK(write(go[1], &token, 1) == 1);
        for (int j = 0; j < BURST; j++)
            echo_packet(server, fd, file, i * BURST + j, parallel);
        if (!server) {
            generation(expected, parallel, i + 1);
            size_t len = strlen(expected);
            CHECK(read(done[0], file, FILE_BYTES) == (ssize_t)len);
            CHECK(!memcmp(file, expected, len));
            file[len] = 0;
        }
    }
    if (!server) {
        close(go[1]);
        close(done[0]);
        CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
    }
    if (parallel) {
        if (server)
            generation(file, parallel, batches);
        echo_packet(server, fd, file, batches * BURST, parallel);
        printf("SMP readback generation=%03d UDP=%d\n", batches, batches * BURST + 1);
    }
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    CHECK(argc == 2);
    int server = !strcmp(argv[1], "server");
    CHECK(server || !strcmp(argv[1], "client"));
    CHECK(!mount("proc", "/proc", "proc", 0, NULL));
    pin(2);
    int parallel = parallel_mode();
    int batches = parallel ? PARALLEL_BATCHES : SERIAL_BATCHES;
    if (parallel)
        check_hotplug();
    char file[FILE_BYTES];
    int fd = lan(server);
    if (!server) {
        char expected[FILE_BYTES];
        disk_setup();
        generation(expected, parallel, 0);
        disk_cycle(file, expected);
        CHECK(send(fd, blocked, sizeof(blocked) - 1, 0) == sizeof(blocked) - 1);
        usleep(100000);
    }
    snapshot("begin");
    if (server)
        puts("SERVER ready");
    stress(server, fd, file, parallel, batches);
    snapshot("end");
    printf("PASS %s UDP=%d disk_batches=%d\n", argv[1], batches * BURST + parallel,
           server ? 0 : batches);
    close(fd);
    if (server)
        usleep(500000);
    finish();
}
