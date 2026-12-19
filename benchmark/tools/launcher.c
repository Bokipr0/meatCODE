/* Last updated: 2026-12-19 UTC · Claude (Fable 5.2) for Lior · tiny launcher for the benchmark auto-commit job.
 *
 * macOS does not let a background (launchd) job read ~/Documents unless the program it starts has Full Disk Access.
 * Granting that to python3 or bash would cover every script on the Mac. This launcher exists so the permission can be
 * given to ONE small program that does one thing: run /usr/bin/python3 on the script path it is given, and wait.
 * It stays the parent of python3 (no exec), so macOS attributes the file access to it.
 * Build and install: tools/install_autocommit.command
 */
#include <spawn.h>
#include <stdio.h>
#include <sys/wait.h>

extern char **environ;

int main(int argc, char **argv) {
    if (argc != 2) { fprintf(stderr, "usage: benchmark-autocommit /path/to/autocommit.py\n"); return 64; }
    char *child[] = {"/usr/bin/python3", argv[1], NULL};
    pid_t pid;
    if (posix_spawn(&pid, child[0], NULL, NULL, child, environ) != 0) { perror("spawn"); return 71; }
    int status = 0;
    waitpid(pid, &status, 0);
    return WIFEXITED(status) ? WEXITSTATUS(status) : 70;
}
