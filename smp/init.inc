/* SPDX-License-Identifier: GPL-2.0-only */
#include <sched.h>
#include <sys/wait.h>

enum { BATCHES = 8, BURST = 16 };

static void pin(int cpu)
{
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    CHECK(!sched_setaffinity(0, sizeof(set), &set));
}

static void snapshot(const char *stage)
{
    char line[512];
    int fd = open("/proc/fil_smp", O_RDONLY);
    CHECK(fd >= 0);
    ssize_t n = read(fd, line, sizeof(line) - 1);
    CHECK(n > 0);
    line[n] = 0;
    CHECK(!close(fd));
    printf("SMP %s %s", stage, line);
}

static void stress(int server, int fd, char *file)
{
    char payload[80], reply[80], token = '!';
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
            for (int i = 0; i < BATCHES; i++) {
                CHECK(read(go[0], &token, 1) == 1);
                disk_cycle(file);
                CHECK(write(done[1], &token, 1) == 1);
            }
            _exit(0);
        }
        close(go[0]);
        close(done[1]);
    }
    for (int i = 0; i < BATCHES; i++) {
        if (!server)
            CHECK(write(go[1], &token, 1) == 1);
        for (int j = 0; j < BURST; j++) {
            int seq = i * BURST + j;
            int len = snprintf(payload, sizeof(payload), "%03d %.*s", seq, (int)sizeof(proof) - 1,
                               server ? proof : file);
            CHECK(len == sizeof(proof) + 3);
            if (!server)
                CHECK(send(fd, payload, len, 0) == len);
            ssize_t n = recv(fd, reply, sizeof(reply), 0);
            CHECK(n == len && !memcmp(reply, payload, n));
            if (server)
                CHECK(send(fd, reply, len, 0) == len);
            else
                usleep(3000);
        }
        if (!server)
            CHECK(read(done[0], &token, 1) == 1);
    }
    if (!server)
        CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
}

int main(int argc, char **argv)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    CHECK(argc == 2);
    int server = !strcmp(argv[1], "server");
    CHECK(server || !strcmp(argv[1], "client"));
    CHECK(!mount("proc", "/proc", "proc", 0, NULL));
    pin(2);
    char file[128];
    int fd = lan(server);
    if (!server) {
        disk_setup();
        disk_cycle(file);
        CHECK(send(fd, blocked, sizeof(blocked) - 1, 0) == sizeof(blocked) - 1);
        usleep(100000);
    }
    snapshot("begin");
    if (server)
        puts("SERVER ready");
    stress(server, fd, file);
    snapshot("end");
    printf("PASS %s UDP=%d disk_batches=%d\n", argv[1], BATCHES * BURST, server ? 0 : BATCHES);
    close(fd);
    if (server)
        usleep(500000);
    finish();
}
