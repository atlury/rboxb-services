#!/bin/bash
# Compile this fixture against the target headers in every worker test run.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
source "$here/../build.sh"
case $1 in
    x86_64) arch=x86_64; column=3 ;;
    arm64|aarch64) arch=arm64; column=4 ;;
    *) fail_build "Unknown target $1" ;;
esac
tmp=$(mktemp -d)
trap 'trap "" HUP INT TERM; rm -rf -- "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
stage_policy "$tmp" rbd-seat "$arch" seat
cat "$here/worker_fixture.c"
sed -nE 's/^const ([A-Z_]+):u64=([0-9]+)$/#define STAGED_\1 \2U/p' "$tmp/arch.blood"
awk -v n="$column" 'BEGIN {print "#include <sys/syscall.h>"}
    !/^#/ && $1!="abi" && $n!="-" {print "_Static_assert(SYS_"$2"=="$n", \""$2"\");"}' \
    "$service_root/src/syscalls.tsv"
cat <<'ABI'
#include <linux/audit.h>
#include <sys/resource.h>
#ifdef __x86_64__
_Static_assert(STAGED_AUDIT == AUDIT_ARCH_X86_64, "x86-64 audit architecture");
#elif defined(__aarch64__)
_Static_assert(STAGED_AUDIT == AUDIT_ARCH_AARCH64, "AArch64 audit architecture");
#else
#error Unsupported worker target
#endif
_Static_assert(STAGED_PRCTL_NR == SYS_prctl && STAGED_MAP_NR == SYS_mmap && STAGED_PROTECT_NR == SYS_mprotect,
               "filter argument checks");
_Static_assert(STAGED_PRIORITY_NR == SYS_setpriority && PRIO_PROCESS == 0, "priority syscall");
_Static_assert(STAGED_EXEC == SYS_execve && STAGED_EXEC_AT == SYS_execveat, "execution syscall numbers");
ABI
