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

echo "==> 檢查系統套件"
NEED=()
command -v python3 >/dev/null 2>&1 || NEED+=(python3)
python3 -m venv --help >/dev/null 2>&1 || NEED+=(python3-venv)
python3 -c 'import tkinter' >/dev/null 2>&1 || NEED+=(python3-tk)
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 || NEED+=(ffmpeg)
if ! $(command -v ldconfig || echo /sbin/ldconfig) -p 2>/dev/null | grep -q 'libvlc\.so' && ! ls /snap/vlc/current/usr/lib/libvlc.so.5 >/dev/null 2>&1; then
    NEED+=(vlc)
fi
fc-list :lang=zh 2>/dev/null | grep -q . || NEED+=(fonts-noto-cjk)

if [ "${#NEED[@]}" -gt 0 ]; then
    echo "    需要安裝：${NEED[*]}"
    if command -v apt-get >/dev/null 2>&1 && { [ -z "$SUDO" ] || [ "$(id -u)" -eq 0 ] || sudo -n true 2>/dev/null || [ -t 0 ]; }; then
        $SUDO apt-get update
        $SUDO apt-get install -y "${NEED[@]}"
    else
        echo "    沒辦法自動安裝系統套件，請自己在終端機執行："
        echo "    sudo apt install ${NEED[*]}"
    fi
else
    echo "    系統套件都已經有了"
fi

echo "==> 建立 Python 虛擬環境 .venv"
if [ ! -x "$APP/.venv/bin/python" ]; then
    # --system-site-packages：讓 venv 也能用系統安裝的 tkinter
    python3 -m venv --system-site-packages "$APP/.venv"
fi
VPY="$APP/.venv/bin/python"
"$VPY" -m pip install --upgrade pip

echo "==> 安裝 Python 套件"
"$VPY" -m pip install faster-whisper "numpy" tqdm "opencc-python-reimplemented>=0.1.7" onnxruntime
if ! "$VPY" -c 'import torch, torchaudio' >/dev/null 2>&1; then
    # 空窗偵測只需要 CPU 版 torch，比預設的 CUDA 版小很多
    "$VPY" -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
fi
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "    系統沒有 ffmpeg，改装 static-ffmpeg 當作備援"
    "$VPY" -m pip install static-ffmpeg || true
fi

# GitHub 上的圖示以 base64 保存，這裡還原成 對稿.png
if [ ! -f "$APP/對稿.png" ] && [ -f "$APP/對稿.png.b64" ]; then
    base64 -d "$APP/對稿.png.b64" > "$APP/對稿.png"
fi

echo "==> 建立啟動捷徑"
chmod +x "$APP/run_linux.sh" "$APP/對稿.py"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
APPS_DIR="$HOME/.local/share/applications"
mkdir -p "$APPS_DIR"
make_desktop() {
    cat > "$1" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=對稿
Comment=匯入影片、轉文字、邊看邊改、匯出字幕
Exec="$APP/run_linux.sh" %f
Icon=$APP/對稿.png
Terminal=false
Categories=AudioVideo;Video;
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
"$VPY" -c 'import tkinter; print("tkinter OK", tkinter.TkVersion)' || echo "!! tkinter 還不能用，請安裝 python3-tk"
"$VPY" -c 'import sys; sys.path.insert(0, "."); import faster_whisper, stable_whisper, torch, opencc; print("Python 套件 OK")'
command -v ffmpeg >/dev/null 2>&1 && echo "ffmpeg OK" || echo "!! 找不到 ffmpeg，轉文字時會讀不到聲音"
echo
echo "安裝完成。從桌面或應用程式選單點「對稿」，或執行 ./run_linux.sh 開啟。"
if [ ! -f "$APP/fw-turbo/model.bin" ]; then
    echo "提醒：資料夾裡沒有 fw-turbo 模型。第一次按「轉成文字」時會自動下載 large-v3-turbo（約 1.6 GB）。"
fi
