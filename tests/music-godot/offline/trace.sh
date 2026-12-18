#!/bin/sh
# Run inside a fresh, read-only, network=none container, never on the host.
set -eu
test "$(id -u)" = 10001
test "$(echo /sys/class/net/*)" = /sys/class/net/lo
test "$(pwd)" = /game
export HOME=/tmp/user WINEPREFIX=/tmp/user/prefix XDG_RUNTIME_DIR=/tmp/user
mkdir -m 700 "$HOME" "$WINEPREFIX"
echo "ISOLATED $(uname -rm) $(/usr/lib/wine/wine64 --version) $(strace -V | head -n1)"
cat /proc/net/dev
sha256sum /game/*

# -s 0 suppresses buffer contents; -yy resolves descriptor paths. Separate
# per-thread logs avoid treating interleaved or resumed calls as whole reads.
calls=open,openat,openat2,close,dup,dup2,dup3,execve,read,readv,pread64,preadv,preadv2,lseek,mmap
calls=$calls,sendfile,splice,copy_file_range,io_uring_setup,connect,sendto,sendmsg,sendmmsg
# The outer watchdog includes Wine's cold boot under strace and the offline
# multi-score digest passes. It is not the in-game playback deadline.
seconds=${1:-180}
case "$seconds" in 180|300) ;; *) exit 2 ;; esac
# Restrict ptrace stops to the same syscall set in the kernel. Keep Wine's
# entire cold boot and every descendant in scope, including wineserver.
echo "TRACE_START $seconds" >&2
status=0
timeout -k 5s "${seconds}s" strace --seccomp-bpf -ff -qq -yy -s 0 -e signal=none -e status=successful \
    -e trace="$calls" -o /tmp/access /usr/lib/wine/wine64 /game/Game.exe \
    --headless --disable-crash-handler </dev/null 2>&1 || status=$?
echo "TRACE_EXIT $status" >&2
if test "$status" -ne 0; then exit "$status"; fi
for part in /tmp/access.*; do
    echo "THREAD ${part##*.}"
    cat "$part"
done
echo END_TRACE
