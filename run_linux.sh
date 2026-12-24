#!/bin/bash
# 對稿 Linux 啟動腳本。桌面捷徑、檔案管理員「以…開啟」都可以呼叫它，後面可以接影片路徑。
set -u

APP="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

restore_icon() {
    if [ -f "$APP/對稿.png" ]; then
        return 0
    fi
    if [ -f "$APP/對稿.png.b64" ]; then
        base64 -d "$APP/對稿.png.b64" > "$APP/對稿.png" 2>/dev/null || rm -f "$APP/對稿.png"
    fi
}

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

# 沒有系統 python3-tk 時，install_linux.sh 可能把 tkinter 解壓在 .localdebs
L="$APP/.localdebs/usr"
if [ -d "$L" ]; then
    PYVER="$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    if [ -d "$L/lib/python$PYVER" ]; then
        export PYTHONPATH="$L/lib/python$PYVER:$L/lib/python$PYVER/lib-dynload${PYTHONPATH:+:$PYTHONPATH}"
        MULTIARCH="$(uname -m)-linux-gnu"
        export LD_LIBRARY_PATH="$L/lib/${MULTIARCH}:$L/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
        [ -d "$L/share/tcltk/tk8.6" ] && export TK_LIBRARY="$L/share/tcltk/tk8.6"
        [ -z "${TCL_LIBRARY:-}" ] && [ -d "$L/share/tcltk/tcl8.6" ] && export TCL_LIBRARY="$L/share/tcltk/tcl8.6"
        [ -z "${TCL_LIBRARY:-}" ] && [ -d "/usr/share/tcltk/tcl8.6" ] && export TCL_LIBRARY="/usr/share/tcltk/tcl8.6"
    fi
fi

# Snap 版 VLC 的解碼、音效外掛需要的函式庫放在 snap 裡面，要在啟動前加進 LD_LIBRARY_PATH
SNAPVLC="/snap/vlc/current/usr/lib"
MULTIARCH="$(uname -m)-linux-gnu"
if [ -e "$SNAPVLC/libvlc.so.5" ] && [ ! -e "/usr/lib/${MULTIARCH}/libvlc.so.5" ] && [ ! -e "/lib/${MULTIARCH}/libvlc.so.5" ]; then
    export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}$SNAPVLC:$SNAPVLC/vlc:$SNAPVLC/${MULTIARCH}:$SNAPVLC/x86_64-linux-gnu"
    if [ -d "$SNAPVLC/vlc/plugins" ]; then
        export VLC_PLUGIN_PATH="$SNAPVLC/vlc/plugins"
    fi
fi

# 系統沒有 ffmpeg 時，找 .venv 裡 static-ffmpeg 附的版本
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
    shopt -s nullglob
    for d in "$APP"/.venv/lib/python3*/site-packages/static_ffmpeg/bin/*/; do
        if [ -x "$d/ffmpeg" ]; then
            export PATH="$d:$PATH"
            break
        fi
    done
fi

restore_icon

if ! "$PY" -c 'import tkinter' >/dev/null 2>&1; then
    MSG="缺少 tkinter，請安裝 python3-tk（Ubuntu：sudo apt install python3-tk），或重新執行 install_linux.sh。"
    echo "$MSG" >&2
    command -v zenity >/dev/null 2>&1 && zenity --error --text="$MSG"
    exit 1
fi

LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/duigao"
mkdir -p "$LOGDIR"
cd "$APP" || exit 1
LOGFILE="$LOGDIR/對稿.log"
if [ -t 1 ] || [ -t 2 ]; then
    # 終端機啟動時同時顯示錯誤，方便疑難排解
    set +u
    "$PY" "$APP/對稿.py" "$@" 2>&1 | tee -a "$LOGFILE"
    exit "${PIPESTATUS[0]}"
fi
exec "$PY" "$APP/對稿.py" "$@" >>"$LOGFILE" 2>&1
