#!/bin/bash
# 對稿 Linux 安裝腳本（Ubuntu / Debian 及其他用 apt 的系統）
# 會安裝系統套件、建立 .venv、安裝 Python 套件，並建立桌面與應用程式選單的捷徑。
set -euo pipefail

APP="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$APP"

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
    if command -v sudo >/dev/null 2>&1; then
        SUDO="sudo"
    fi
fi

have_libvlc() {
    if command -v ldconfig >/dev/null 2>&1 && ldconfig -p 2>/dev/null | grep -q 'libvlc\.so'; then
        return 0
    fi
    if [ -x /sbin/ldconfig ] && /sbin/ldconfig -p 2>/dev/null | grep -q 'libvlc\.so'; then
        return 0
    fi
    local multiarch
    multiarch="$(uname -m)-linux-gnu"
    [ -e "/usr/lib/${multiarch}/libvlc.so.5" ] && return 0
    [ -e "/lib/${multiarch}/libvlc.so.5" ] && return 0
    [ -e /snap/vlc/current/usr/lib/libvlc.so.5 ] && return 0
    return 1
}

restore_icon() {
    if [ -f "$APP/對稿.png" ]; then
        return 0
    fi
    if [ -f "$APP/對稿.png.b64" ]; then
        if base64 -d "$APP/對稿.png.b64" > "$APP/對稿.png" && [ -s "$APP/對稿.png" ]; then
            return 0
        fi
        rm -f "$APP/對稿.png"
        echo "    !! 無法從 對稿.png.b64 還原圖示"
        return 1
    fi
    return 0
}

python_has_tk() {
    "$1" -c 'import tkinter' >/dev/null 2>&1
}

fallback_tk_from_debs() {
    # 沒有 sudo 時，把 python3-tk 與其函式庫解壓到 .localdebs，給 run_linux.sh 使用。
    if ! command -v apt-get >/dev/null 2>&1 || ! command -v dpkg-deb >/dev/null 2>&1; then
        return 1
    fi
    echo "    嘗試在不使用 sudo 的情況下解壓 python3-tk..."
    local pyver debdir
    pyver="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
    debdir="$APP/.localdebs/debs"
    mkdir -p "$debdir" "$APP/.localdebs"
    (
        cd "$debdir"
        for pkg in python3-tk "python${pyver}-tk" blt tk8.6-blt2.5 libtcl8.6 libtk8.6 tcl8.6 tk8.6; do
            apt-get download "$pkg" >/dev/null 2>&1 || true
        done
        shopt -s nullglob
        for deb in ./*.deb; do
            dpkg-deb -x "$deb" "$APP/.localdebs"
        done
    )
    if PYTHONPATH="$APP/.localdebs/usr/lib/python${pyver}:$APP/.localdebs/usr/lib/python${pyver}/lib-dynload${PYTHONPATH:+:$PYTHONPATH}" \
        LD_LIBRARY_PATH="$APP/.localdebs/usr/lib/$(uname -m)-linux-gnu:$APP/.localdebs/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
        TK_LIBRARY="$APP/.localdebs/usr/share/tcltk/tk8.6" \
        TCL_LIBRARY="${TCL_LIBRARY:-/usr/share/tcltk/tcl8.6}" \
        python3 -c 'import tkinter' >/dev/null 2>&1; then
        echo "    已把 tkinter 解壓到 .localdebs"
        return 0
    fi
    echo "    !! 無法自行解壓 tkinter，請安裝 python3-tk"
    return 1
}

echo "==> 檢查系統套件"
NEED=()
command -v python3 >/dev/null 2>&1 || NEED+=(python3)
python3 -m venv --help >/dev/null 2>&1 || NEED+=(python3-venv)
python3 -c 'import tkinter' >/dev/null 2>&1 || NEED+=(python3-tk)
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 || NEED+=(ffmpeg)
have_libvlc || NEED+=(vlc)
fc-list :lang=zh 2>/dev/null | grep -q . || NEED+=(fonts-noto-cjk)

if [ "${#NEED[@]}" -gt 0 ]; then
    echo "    需要安裝：${NEED[*]}"
    APT_OK=0
    if command -v apt-get >/dev/null 2>&1; then
        if [ "$(id -u)" -eq 0 ]; then
            APT_OK=1
        elif [ -n "$SUDO" ] && { sudo -n true 2>/dev/null || [ -t 0 ]; }; then
            APT_OK=1
        fi
    fi
    if [ "$APT_OK" -eq 1 ]; then
        $SUDO apt-get update
        $SUDO apt-get install -y "${NEED[@]}"
    else
        echo "    沒辦法自動安裝系統套件，請自己在終端機執行："
        echo "    sudo apt install ${NEED[*]}"
    fi
else
    echo "    系統套件都已經有了"
fi

if ! python3 -c 'import tkinter' >/dev/null 2>&1; then
    fallback_tk_from_debs || true
fi

echo "==> 建立 Python 虛擬環境 .venv"
NEED_VENV=0
if [ ! -x "$APP/.venv/bin/python" ]; then
    NEED_VENV=1
elif ! python_has_tk "$APP/.venv/bin/python"; then
    echo "    現有 .venv 無法載入 tkinter，重新建立"
    rm -rf "$APP/.venv"
    NEED_VENV=1
fi
if [ "$NEED_VENV" -eq 1 ]; then
    # --system-site-packages：讓 venv 也能用系統安裝的 tkinter
    python3 -m venv --system-site-packages "$APP/.venv"
fi
VPY="$APP/.venv/bin/python"
"$VPY" -m pip install --upgrade pip

echo "==> 安裝 Python 套件"
# 先裝不含 torch 的套件，避免 pip 從 PyPI 拉 CUDA 版 torch。
"$VPY" -m pip install -r <(grep -vE '^(torch|torchaudio)([=<>!~]|$)' "$APP/requirements.txt" | grep -vE '^[[:space:]]*(#|$)')
if ! "$VPY" -c 'import torch, torchaudio' >/dev/null 2>&1; then
    # 空窗偵測只需要 CPU 版 torch，比預設的 CUDA 版小很多
    "$VPY" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
fi
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
    echo "    系統沒有 ffmpeg / ffprobe，改裝 static-ffmpeg 當作備援"
    "$VPY" -m pip install static-ffmpeg || true
fi

echo "==> 還原圖示"
restore_icon || true

echo "==> 建立啟動捷徑"
chmod +x "$APP/run_linux.sh" "$APP/對稿.py" "$APP/install_linux.sh"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
ICON_PATH="$APP/對稿.png"
make_desktop() {
    cat > "$1" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=對稿
Comment=匯入影片、轉文字、邊看邊改、匯出字幕
Exec="$APP/run_linux.sh" %f
Icon=$ICON_PATH
Terminal=false
Categories=AudioVideo;Video;
MimeType=video/mp4;video/x-matroska;video/x-msvideo;video/quicktime;video/webm;video/mpeg;audio/mpeg;audio/wav;audio/flac;audio/mp4;
StartupNotify=true
EOF
    chmod +x "$1"
}
make_desktop "$APPS_DIR/duigao.desktop"
if [ -d "$DESKTOP_DIR" ]; then
    make_desktop "$DESKTOP_DIR/對稿.desktop"
    gio set "$DESKTOP_DIR/對稿.desktop" metadata::trusted true 2>/dev/null || true
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPS_DIR" 2>/dev/null || true

echo "==> 檢查"
FAIL=0
if python_has_tk "$VPY"; then
    "$VPY" -c 'import tkinter; print("tkinter OK", tkinter.TkVersion)'
elif [ -d "$APP/.localdebs/usr" ]; then
    echo "tkinter 會在啟動時從 .localdebs 載入"
else
    echo "!! tkinter 還不能用，請安裝 python3-tk"
    FAIL=1
fi
if "$VPY" -c 'import sys; sys.path.insert(0, "."); import faster_whisper, stable_whisper, torch, torchaudio, onnxruntime, opencc; print("Python 套件 OK")'; then
    :
else
    echo "!! Python 套件不完整"
    FAIL=1
fi
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
    echo "ffmpeg OK"
elif "$VPY" -c 'import glob, os, sys; roots=glob.glob(".venv/lib/python3*/site-packages/static_ffmpeg/bin/*/ffmpeg"); sys.exit(0 if any(os.access(p, os.X_OK) for p in roots) else 1)'; then
    echo "ffmpeg OK（使用 .venv 裡的 static-ffmpeg）"
else
    echo "!! 找不到 ffmpeg，轉文字時會讀不到聲音"
fi
have_libvlc && echo "VLC OK" || echo "!! 找不到 libvlc，播放會不能用"
echo
if [ "$FAIL" -ne 0 ]; then
    echo "安裝尚未完成。請依上面的提示補齊套件後，再執行一次 ./install_linux.sh。"
    exit 1
fi
echo "安裝完成。從桌面或應用程式選單點「對稿」，或執行 ./run_linux.sh 開啟。"
if [ ! -f "$APP/fw-turbo/model.bin" ]; then
    echo "提醒：資料夾裡沒有 fw-turbo 模型。第一次按「轉成文字」時會自動下載 large-v3-turbo（約 1.6 GB）。"
fi
