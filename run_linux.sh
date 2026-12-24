#!/bin/bash
# 對稿 Linux 啟動腳本。桌面捷徑、檔案管理員「以…開啟」都可以呼叫它，後面可以接影片路徑。
set -u

APP="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

# 優先用 install_linux.sh 建好的 .venv，沒有就用系統 python3
if [ -x "$APP/.venv/bin/python" ]; then
    PY="$APP/.venv/bin/python"
else
    PY="$(command -v python3 || true)"
fi
if [ -z "$PY" ]; then
    MSG="找不到 Python 3，請先執行 install_linux.sh。"
    echo "$MSG" >&2
    command -v zenity >/dev/null 2>&1 && zenity --error --text="$MSG"
    exit 1
fi

# 有些電腦沒辦法用 sudo 裝 python3-tk，當時會把 tkinter 解壓在 .localdebs 裡
L="$APP/.localdebs/usr"
if [ -d "$L" ]; then
    PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    if [ -d "$L/lib/python$PYVER" ]; then
        export PYTHONPATH="$L/lib/python$PYVER/lib-dynload:$L/lib/python$PYVER${PYTHONPATH:+:$PYTHONPATH}"
        export LD_LIBRARY_PATH="$L/lib/$(uname -m)-linux-gnu:$L/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
        [ -d "$L/share/tcltk/tk8.6" ] && export TK_LIBRARY="$L/share/tcltk/tk8.6"
        [ -z "${TCL_LIBRARY:-}" ] && [ -d "/usr/share/tcltk/tcl8.6" ] && export TCL_LIBRARY="/usr/share/tcltk/tcl8.6"
    fi
fi

# Snap 版 VLC 的解碼、音效外掛需要的函式庫放在 snap 裡面，要在啟動前加進 LD_LIBRARY_PATH
for SNAPVLC in /snap/vlc/current/usr/lib; do
    if [ -e "$SNAPVLC/libvlc.so.5" ] && [ ! -e "/usr/lib/$(uname -m)-linux-gnu/libvlc.so.5" ]; then
        export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}$SNAPVLC:$SNAPVLC/vlc:$SNAPVLC/x86_64-linux-gnu"
    fi
done

# 系統沒有 ffmpeg 時，找 .venv 裡 static-ffmpeg 附的版本
if ! command -v ffmpeg >/dev/null 2>&1; then
    for d in "$APP"/.venv/lib/python3*/site-packages/static_ffmpeg/bin/*/; do
        [ -x "$d/ffmpeg" ] && export PATH="$d:$PATH" && break
    done
fi

if ! "$PY" -c 'import tkinter' >/dev/null 2>&1; then
    MSG="缺少 tkinter，請安裝 python3-tk（Ubuntu：sudo apt install python3-tk），或重新執行 install_linux.sh。"
    echo "$MSG" >&2
    command -v zenity >/dev/null 2>&1 && zenity --error --text="$MSG"
    exit 1
fi

LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/duigao"
mkdir -p "$LOGDIR"
cd "$APP" || exit 1
exec "$PY" "$APP/對稿.py" "$@" >>"$LOGDIR/對稿.log" 2>&1
