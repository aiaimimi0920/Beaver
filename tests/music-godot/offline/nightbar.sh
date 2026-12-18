#!/bin/sh
# For a known Windows export of the bundled template. No script is injected
# into the game. Use a disposable container and an empty /out for each run.
set -eu
test "$(id -u)" = 10001
test "$(echo /sys/class/net/*)" = /sys/class/net/lo
test "$(pwd)" = /game
case "${1:-music}" in
    music) files=4 ;;
    reverted) files=1 ;;
    *) exit 2 ;;
esac
test "$(find /game -type f | wc -l)" = "$files"
test -z "$(ls -A /out)"
export HOME=/tmp/user WINEPREFIX=/tmp/user/prefix XDG_RUNTIME_DIR=/tmp/user
export DISPLAY=:77 LANG=C.UTF-8
mkdir -m 700 "$HOME" "$WINEPREFIX"
mkdir -m 1777 /tmp/.X11-unix
cat /proc/net/dev
sha256sum /game/*
Xvfb "$DISPLAY" -screen 0 1600x960x24 -nolisten tcp >/out/display.log 2>&1 &
timeout 10 sh -c 'until test -S /tmp/.X11-unix/X77; do sleep .1; done'

# Keep separate descriptor traces per thread, not read buffers.
calls=open,openat,openat2,close,dup,dup2,dup3,execve,read,readv,pread64,preadv,preadv2,lseek,mmap
calls=$calls,sendfile,splice,copy_file_range,io_uring_setup,connect,sendto,sendmsg,sendmmsg
# A cold prefix is initialized under strace too. Its startup budget is
# separate from the bar waits and the game's own mixer shutdown deadline.
timeout -k 5s 300s strace -ff -qq -yy -s 0 -e signal=none -e status=successful \
    -e trace="$calls" -o /tmp/access /usr/lib/wine/wine64 /game/Game.exe \
    --disable-crash-handler --audio-driver Dummy --verbose --max-fps 30 \
    </dev/null >/out/game.log 2>&1 &
pid=$!
# Wine may destroy a setup window while XQueryTree is enumerating it.
# Retry only that race, before any interaction and within the same timeout.
win=$(timeout 240 sh -c '
    for attempt in 1 2 3; do
        if xdotool search --sync --onlyvisible --name "夜航调饮室" 2>/tmp/search.err; then
            exit 0
        fi
        cat /tmp/search.err >&2
        grep -q BadWindow /tmp/search.err || exit 1
    done
    exit 1
' | head -n1)
if test -z "$win"; then
    echo "Nightbar window not found; check game.log and display.log" >&2
    exit 1
fi
xdotool windowfocus "$win"
xdotool getwindowgeometry "$win"

picture() {
    xwd -silent -id "$win" | xwdtopnm | pnmtopng >"/out/$1.png"
    test -s "/out/$1.png"
}
click() {
    xdotool mousemove --window "$win" "$1" "$2" click 1
    sleep .25
}
salt() { click 110 490; }
lime() { click 273 490; }
ember() { click 435 490; }
serve() { click 110 556; }
next() { click 435 556; }

# Let the scene finish loading and observe each transition across a bar.
sleep 3
picture start
serve; serve
sleep 2.5
picture mistake
salt; lime; lime; serve
sleep 2.5
picture satisfied
serve; ember; next
lime; ember; ember; serve
sleep 2.5
picture second
next; salt; lime; ember; serve
sleep 2.5
next; next
sleep 2.5
picture dawn
if test "$files" = 4; then
    click 920 556
else
    click 594 556
fi
picture saved
xdotool key alt+F4
wait "$pid"
if grep -E 'SCRIPT ERROR|ERROR:|Parse Error|ObjectDB instances leaked|Leaked instance:|电台等待混音释放超时|^strace:' /out/game.log; then exit 1; fi
if test "$files" = 4; then
    test "$(find "$WINEPREFIX" -type f -name '*.btake' | wc -l)" = 1
    find "$WINEPREFIX" -type f -name '*.btake' -exec cp '{}' /out/export.btake \;
    sha256sum /out/export.btake
else
    test "$(find "$WINEPREFIX" -type f -name '*.btake' | wc -l)" = 0
    find "$WINEPREFIX" -type f -name 'nightbar.save' -exec cp '{}' /out/nightbar.save \;
    sha256sum /out/nightbar.save
fi
for part in /tmp/access.*; do
    echo "THREAD ${part##*.}"
    cat "$part"
done >/out/access.log
sha256sum /out/access.log
echo NIGHTBAR_OK
