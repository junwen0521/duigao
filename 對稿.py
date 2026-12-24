# 對稿：同一個視窗匯入影片、轉文字、邊看邊改、匯出。
# 播放用這台電腦已安裝的 VLC，不用另外打開 VLC。

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

ROOT = os.path.dirname(os.path.abspath(__file__))
IS_WINDOWS = sys.platform.startswith("win")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_FFMPEG_PROCS = set()
_FFMPEG_LOCK = threading.Lock()


def _tool_names(tool):
    if IS_WINDOWS:
        return (tool + ".exe", tool)
    return (tool,)


def _usable_bin(path):
    if not path or not os.path.isfile(path):
        return False
    if IS_WINDOWS:
        return True
    return os.access(path, os.X_OK)


def _tool_fallbacks(tool):
    """ffmpeg / ffprobe 不在 PATH 時的備援位置：專案 .venv 裡的 static-ffmpeg，或專案旁的 ffmpeg 資料夾。"""
    import glob

    found = []
    for name in _tool_names(tool):
        found.append(os.path.join(ROOT, "ffmpeg", "bin", name))
        found.append(os.path.join(ROOT, "ffmpeg", name))
        found.extend(sorted(glob.glob(os.path.join(ROOT, ".venv", "lib", "python3*", "site-packages", "static_ffmpeg", "bin", "*", name))))
        found.extend(sorted(glob.glob(os.path.join(ROOT, ".venv", "Lib", "site-packages", "static_ffmpeg", "bin", "*", name))))
    return found


def _register_ffmpeg(proc):
    with _FFMPEG_LOCK:
        _FFMPEG_PROCS.add(proc)


def _unregister_ffmpeg(proc):
    with _FFMPEG_LOCK:
        _FFMPEG_PROCS.discard(proc)


def stop_ffmpeg_procs():
    with _FFMPEG_LOCK:
        procs = list(_FFMPEG_PROCS)
    for proc in procs:
        if proc.poll() is not None:
            continue
        try:
            proc.terminate()
        except OSError:
            pass
    for proc in procs:
        if proc.poll() is not None:
            continue
        try:
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except OSError:
                pass

MEDIA_EXTENSIONS = (
    ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv",
    ".ts", ".m2ts", ".mts", ".mpg", ".mpeg", ".vob", ".ogv",
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus", ".wma",
)
# Windows Tk separates patterns with ";", Linux Tk with spaces.
_PAT_SEP = ";" if IS_WINDOWS else " "
def _patterns(*exts):
    pats = []
    for ext in exts:
        pats.append("*" + ext)
        if not IS_WINDOWS:
            pats.append("*" + ext.upper())
    return _PAT_SEP.join(pats)
_ALL_FILES = "*.*" if IS_WINDOWS else "*"
MEDIA_TYPES = (
    ("影片或音檔", _patterns(*MEDIA_EXTENSIONS)),
    ("全部", _ALL_FILES),
)
TEXT_CONVERSIONS = (
    ("台灣繁體", "s2twp"),
    ("繁體", "s2t"),
    ("香港繁體", "s2hk"),
    ("簡體", "t2s"),
    ("直式", "portrait"),
    ("橫式", "landscape"),
)
_CONVERTERS = {}


class Stopped(Exception):
    pass


class Line:
    def __init__(self, start, end, text):
        self.start = float(start)
        self.end = float(end)
        self.text = text


def parse_transcript(text):
    import re

    pattern = re.compile(r"^\[(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\]\s*(.*)$")
    rows = text.splitlines()
    lines = []
    index = 0
    while index < len(rows):
        raw = rows[index].strip()
        match = pattern.match(raw)
        if match:
            lines.append(Line(float(match.group(1)), float(match.group(2)), match.group(3).strip()))
            index += 1
            continue
        if lines and raw:
            lines[-1].text = lines[-1].text + "\n" + raw
        elif lines and not raw and lines[-1].text and not lines[-1].text.endswith("\n"):
            ahead = index + 1
            while ahead < len(rows) and not rows[ahead].strip():
                ahead += 1
            next_is_cue = ahead < len(rows) and pattern.match(rows[ahead].strip())
            if not next_is_cue:
                lines[-1].text += "\n"
        index += 1
    return lines


def parse_srt(text):
    import re

    stamp = re.compile(
        r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)"
    )

    def seconds(hours, minutes, secs, millis):
        millis = (millis + "000")[:3]
        return int(hours) * 3600 + int(minutes) * 60 + int(secs) + int(millis) / 1000

    lines = []
    for block in re.split(r"\n\s*\n", text.strip()):
        rows = [row.strip("\ufeff") for row in block.splitlines()]
        rows = [row for row in rows if row.strip()]
        if len(rows) < 2:
            continue
        time_row = 0 if stamp.search(rows[0]) else 1
        if time_row >= len(rows):
            continue
        match = stamp.search(rows[time_row])
        if not match:
            continue
        body = "\n".join(row.strip() for row in rows[time_row + 1:]).strip()
        if not body:
            continue
        lines.append(Line(seconds(*match.group(1, 2, 3, 4)), seconds(*match.group(5, 6, 7, 8)), body))
    return lines


PORTRAIT_WIDTH = 10
PORTRAIT_BREAKS = "，。！？、；：,.!?; "


def format_txt(lines):
    chunks = []
    for line in lines:
        parts = line.text.split("\n")
        chunks.append(f"[{line.start:.1f}-{line.end:.1f}] {parts[0]}\n")
        for extra in parts[1:]:
            chunks.append(extra + "\n")
    return "".join(chunks)


def wrap_portrait(text, width=PORTRAIT_WIDTH):
    compact = text.replace("\r", "").replace("\n", "").strip()
    if len(compact) <= width:
        return compact
    rows = []
    rest = compact
    while rest:
        if len(rest) <= width:
            rows.append(rest)
            break
        cut = width
        best = -1
        for index, char in enumerate(rest[:width]):
            if char in PORTRAIT_BREAKS:
                best = index + 1
        if best >= 4:
            cut = best
        piece = rest[:cut].strip()
        rest = rest[cut:].strip()
        if piece:
            rows.append(piece)
    return "\n".join(rows)


def unwrap_landscape(text):
    return text.replace("\r", "").replace("\n", "").strip()


def format_srt(lines):
    blocks = []
    for index, line in enumerate(lines, start=1):
        blocks.append(f"{index}\n{srt_time(line.start)} --> {srt_time(line.end)}\n{line.text}\n")
    return "\n".join(blocks)


def srt_time(seconds):
    milliseconds = max(0, int(round(float(seconds) * 1000)))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


def clock(seconds):
    seconds = max(0.0, float(seconds))
    whole = int(seconds)
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    tenth = int((seconds - whole) * 10)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}.{tenth}"
    return f"{minutes}:{secs:02d}.{tenth}"


def line_at(lines, now):
    found = None
    limit = now + 0.2
    for index, line in enumerate(lines):
        if line.start <= limit:
            found = index
    return found


def preview_of(text):
    return text.replace("\n", " / ")


def preview_map(text):
    spans = []
    preview_at = 0
    for text_at, char in enumerate(text):
        piece = " / " if char == "\n" else char
        spans.append((preview_at, preview_at + len(piece), text_at, text_at + 1))
        preview_at += len(piece)
    return spans


def preview_range_to_text(text, start, end):
    if start > end:
        start, end = end, start
    found_start = None
    found_end = None
    for preview_start, preview_end, text_start, text_end in preview_map(text):
        if preview_end <= start or preview_start >= end:
            continue
        if found_start is None:
            found_start = text_start
        found_end = text_end
    if found_start is None:
        return None
    return found_start, found_end


def preview_point_to_text(text, preview_index):
    if preview_index <= 0:
        return 0
    last = 0
    for preview_start, preview_end, text_start, text_end in preview_map(text):
        last = text_end
        if preview_index <= preview_start:
            return text_start
        if preview_start < preview_index < preview_end:
            return text_end
    return last


def sibling_txt(media):
    base, _ext = os.path.splitext(media)
    for suffix in (".txt", ".TXT"):
        path = base + suffix
        if os.path.isfile(path):
            return path
    return None


def read_text(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        return handle.read()


def ffmpeg_bin():
    found = shutil.which("ffmpeg")
    if found:
        return found
    for candidate in _tool_fallbacks("ffmpeg"):
        if _usable_bin(candidate):
            return candidate
    return None


def ffprobe_bin():
    found = shutil.which("ffprobe")
    if found:
        return found
    ffmpeg = ffmpeg_bin()
    if ffmpeg:
        for name in _tool_names("ffprobe"):
            candidate = os.path.join(os.path.dirname(ffmpeg), name)
            if _usable_bin(candidate):
                return candidate
    for candidate in _tool_fallbacks("ffprobe"):
        if _usable_bin(candidate):
            return candidate
    return None


def display_size(path):
    probe = ffprobe_bin()
    if not probe:
        return 0, 0
    try:
        proc = subprocess.run(
            [probe, "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", path],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=CREATE_NO_WINDOW,
            timeout=20,
        )
        payload = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    except (json.JSONDecodeError, subprocess.TimeoutExpired, OSError):
        return 0, 0
    streams = payload.get("streams") or []
    if not streams:
        return 0, 0
    stream = streams[0]
    try:
        width = int(stream.get("width") or 0)
        height = int(stream.get("height") or 0)
    except (TypeError, ValueError):
        return 0, 0
    rotation = 0
    raw_rotate = _stream_tag(stream, "rotate")
    if raw_rotate:
        try:
            rotation = int(float(raw_rotate))
        except ValueError:
            rotation = 0
    for item in stream.get("side_data_list") or []:
        if "rotation" not in item:
            continue
        try:
            rotation = int(float(item["rotation"]))
        except (TypeError, ValueError):
            continue
    if abs(rotation) % 180 == 90:
        width, height = height, width
    return width, height


def _stream_tag(stream, key):
    tags = stream.get("tags") or {}
    for name, value in tags.items():
        if str(name).lower() == key and value:
            return str(value).strip()
    return ""


def language_label(code):
    code = (code or "").strip().lower().replace("_", "-")
    table = {
        "jpn": "日語", "ja": "日語", "jp": "日語",
        "eng": "英語", "en": "英語",
        "kor": "韓語", "ko": "韓語",
        "yue": "粵語",
        "nan": "台語",
        "zho": "中文", "chi": "中文", "cmn": "中文", "zh": "中文",
        "zh-tw": "中文", "zh-cn": "中文", "zh-hans": "中文", "zh-hant": "中文",
    }
    if code in table:
        return table[code]
    if code.startswith("zh"):
        return "中文"
    if code in ("", "und", "mul"):
        return ""
    return code


def channel_label(channels, layout):
    layout = (layout or "").lower()
    try:
        count = int(channels or 0)
    except (TypeError, ValueError):
        count = 0
    if "7.1" in layout or count == 8:
        return "7.1"
    if "5.1" in layout or count == 6:
        return "5.1"
    if "quad" in layout or count == 4:
        return "四聲道"
    if count == 1 or layout == "mono":
        return "單聲道"
    if count == 2 or layout == "stereo":
        return "立體聲"
    if count:
        return f"{count} 聲道"
    return ""


def track_label(order, stream):
    parts = [str(order + 1)]
    language = language_label(_stream_tag(stream, "language"))
    title = _stream_tag(stream, "title")
    if language:
        parts.append(language)
    if title and title != language:
        parts.append(title)
    codec = (stream.get("codec_name") or "").upper()
    if codec:
        parts.append(codec)
    channels = channel_label(stream.get("channels"), stream.get("channel_layout"))
    if channels:
        parts.append(channels)
    return "　".join(parts)


class AudioTrack:
    def __init__(self, stream_index, order, label):
        self.stream_index = int(stream_index)
        self.order = int(order)
        self.label = label


def probe_audio_tracks(path):
    probe = ffprobe_bin()
    if not probe:
        return [], 0
    try:
        proc = subprocess.run(
            [
                probe, "-v", "error", "-show_streams", "-select_streams", "a",
                "-of", "json", path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=CREATE_NO_WINDOW,
            timeout=20,
        )
        payload = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    except (json.JSONDecodeError, subprocess.TimeoutExpired, OSError):
        return [], 0
    streams = payload.get("streams") or []
    tracks = []
    chosen = 0
    saw_default = False
    for order, stream in enumerate(streams):
        if stream.get("codec_type") not in (None, "audio"):
            continue
        tracks.append(AudioTrack(stream.get("index", order), len(tracks), track_label(len(tracks), stream)))
        if not saw_default and (stream.get("disposition") or {}).get("default"):
            chosen = len(tracks) - 1
            saw_default = True
    if not tracks:
        return [], 0
    return tracks, min(chosen, len(tracks) - 1)


def load_audio(path, stream_index=None, stop_event=None):
    import numpy as np

    ffmpeg = ffmpeg_bin()
    if not ffmpeg:
        raise RuntimeError("找不到 ffmpeg，沒辦法讀聲音。")
    command = [ffmpeg, "-nostdin", "-threads", "0", "-i", path]
    if stream_index is not None:
        command.extend(["-map", f"0:{int(stream_index)}"])
    command.extend(["-f", "s16le", "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-"])
    proc = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=CREATE_NO_WINDOW,
    )
    _register_ffmpeg(proc)
    stdout = b""
    stderr = b""
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except Exception:
                    proc.kill()
                raise Stopped()
            try:
                stdout, stderr = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        _unregister_ffmpeg(proc)
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
    if proc.returncode != 0 or not stdout:
        detail = (stderr or b"").decode("utf-8", "replace").strip().splitlines()
        hint = detail[-1] if detail else ""
        raise RuntimeError("讀不到這支檔案的聲音。" + ((" " + hint) if hint else ""))
    return np.frombuffer(stdout, np.int16).astype(np.float32) / 32768.0


def convert_chinese(text, config):
    converter = _CONVERTERS.get(config)
    if converter is None:
        import opencc

        converter = opencc.OpenCC(config)
        _CONVERTERS[config] = converter
    return converter.convert(text)


DEFAULT_MODEL_NAME = "large-v3-turbo"


def _is_model_folder(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, "model.bin"))


def model_dir():
    """回傳要載入的模型：本機模型資料夾路徑，或 faster-whisper 的模型名稱（第一次會自動下載）。

    順序：
    1. 環境變數 DUIGAO_MODEL（資料夾路徑或模型名稱，例如 small、medium、large-v3-turbo）
    2. 程式資料夾裡的 fw-turbo
    3. 使用者資料夾 ~/.cache/duigao/fw-turbo 或 ~/.local/share/duigao/fw-turbo
    4. 都沒有時用 large-v3-turbo，交給 faster-whisper 從 Hugging Face 下載到它的快取
    """
    wanted = os.environ.get("DUIGAO_MODEL", "").strip().strip('"')
    if wanted:
        wanted = os.path.expanduser(wanted)
        if _is_model_folder(wanted):
            return wanted
        if os.path.isdir(wanted):
            return None
        return wanted
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(ROOT, "fw-turbo"),
        os.path.join(home, ".cache", "duigao", "fw-turbo"),
        os.path.join(home, ".local", "share", "duigao", "fw-turbo"),
    ]
    for folder in candidates:
        if _is_model_folder(folder):
            return folder
    return DEFAULT_MODEL_NAME



def transcribe_device():
    """DUIGAO_DEVICE=auto 時有 NVIDIA 顯示卡就用 CUDA，否則用 CPU（預設）。"""
    device = os.environ.get("DUIGAO_DEVICE", "cpu").strip().lower() or "cpu"
    if device == "auto":
        try:
            import ctranslate2

            if ctranslate2.get_cuda_device_count() > 0:
                device = "cuda"
            else:
                device = "cpu"
        except Exception:
            device = "cpu"
    compute = os.environ.get("DUIGAO_COMPUTE_TYPE", "").strip()
    if not compute:
        compute = "float16" if device == "cuda" else "int8"
    return device, compute


def _has_libvlc(folder):
    if not folder or not os.path.isdir(folder):
        return False
    if os.path.isfile(os.path.join(folder, "libvlc.dll")):
        return True
    try:
        return any(name.startswith("libvlc.so") for name in os.listdir(folder))
    except OSError:
        return False


def _linux_multiarch():
    try:
        machine = os.uname().machine
    except Exception:
        return ""
    return {
        "x86_64": "x86_64-linux-gnu",
        "amd64": "x86_64-linux-gnu",
        "aarch64": "aarch64-linux-gnu",
        "arm64": "aarch64-linux-gnu",
        "armv7l": "arm-linux-gnueabihf",
        "armv6l": "arm-linux-gnueabihf",
        "i386": "i386-linux-gnu",
        "i686": "i386-linux-gnu",
    }.get(machine, "")


def _ldconfig_libvlc_dir():
    ldconfig = shutil.which("ldconfig") or "/sbin/ldconfig"
    if not os.path.exists(ldconfig):
        return None
    try:
        output = subprocess.check_output(
            [ldconfig, "-p"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for line in output.splitlines():
        if "libvlc.so" not in line or "=>" not in line:
            continue
        folder = os.path.dirname(line.split("=>", 1)[1].strip())
        if _has_libvlc(folder):
            return folder
    return None


def find_vlc():
    candidates = [
        os.environ.get("VLC_DIR"),
        os.path.join(ROOT, "vlc"),
        r"C:\Program Files\VideoLAN\VLC",
        r"C:\Program Files (x86)\VideoLAN\VLC",
    ]
    if not IS_WINDOWS:
        multiarch = _linux_multiarch()
        if multiarch:
            candidates.append(os.path.join("/usr/lib", multiarch))
            candidates.append(os.path.join("/lib", multiarch))
        candidates.extend([
            "/usr/lib",
            "/usr/local/lib",
            "/usr/lib64",
            "/lib64",
            "/snap/vlc/current/usr/lib",
            "/usr/lib/vlc",
        ])
        ld_dir = _ldconfig_libvlc_dir()
        if ld_dir:
            candidates.append(ld_dir)
    found = shutil.which("vlc")
    if found:
        bindir = os.path.dirname(os.path.realpath(found))
        candidates.append(bindir)
        candidates.append(os.path.join(os.path.dirname(bindir), "lib"))
    for folder in candidates:
        if _has_libvlc(folder):
            return folder
        if folder:
            nested = os.path.join(folder, "vlc")
            if _has_libvlc(nested):
                return nested
    return None


def _vlc_plugin_dir(vlc_dir):
    candidates = [
        os.path.join(vlc_dir, "plugins"),
        os.path.join(vlc_dir, "vlc", "plugins"),
        os.path.join(os.path.dirname(vlc_dir), "vlc", "plugins"),
        "/usr/lib/vlc/plugins",
    ]
    multiarch = _linux_multiarch()
    if multiarch:
        candidates.append(os.path.join("/usr/lib", multiarch, "vlc", "plugins"))
        candidates.append(os.path.join("/lib", multiarch, "vlc", "plugins"))
    snap = "/snap/vlc/current/usr/lib/vlc/plugins"
    candidates.append(snap)
    for path in candidates:
        if path and os.path.isdir(path):
            return path
    return None


def _find_lib(folder, base):
    dll = os.path.join(folder, base + ".dll")
    if os.path.isfile(dll):
        return dll
    names = sorted(n for n in os.listdir(folder) if n.startswith(base + ".so"))
    # prefer the soname link (libvlc.so.5) over libvlc.so.5.6.1
    names.sort(key=lambda n: (n.count("."), len(n)))
    if not names:
        raise RuntimeError("這個資料夾裡找不到 " + base)
    return os.path.join(folder, names[0])



def enable_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class _TrackDescription(ctypes.Structure):
    pass


_TrackDescription._fields_ = [
    ("i_id", ctypes.c_int),
    ("psz_name", ctypes.c_char_p),
    ("p_next", ctypes.POINTER(_TrackDescription)),
]


class Player:
    """用已安裝的 VLC 在指定視窗裡播放。時間單位是秒。"""

    def __init__(self, vlc_dir):
        plugins = _vlc_plugin_dir(vlc_dir)
        if plugins:
            os.environ["VLC_PLUGIN_PATH"] = plugins
        os.environ["PATH"] = vlc_dir + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            self._dll_dir = os.add_dll_directory(vlc_dir)
        if not IS_WINDOWS:
            # Tk uses X11/XWayland; keep VLC on the X11 video output so it can embed.
            os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
        loader = ctypes.WinDLL if IS_WINDOWS else ctypes.CDLL
        core_path = _find_lib(vlc_dir, "libvlccore")
        lib_path = _find_lib(vlc_dir, "libvlc")
        if not IS_WINDOWS:
            # libvlc needs libvlccore; load it first so it is found even without LD_LIBRARY_PATH
            self._core = loader(core_path, mode=getattr(ctypes, "RTLD_GLOBAL", 0))
        else:
            self._core = loader(core_path)
        self.lib = loader(lib_path)
        self._bind()
        args = [
            "--quiet",
            "--no-video-title-show",
            "--no-sub-autodetect-file",
            "--avcodec-hw=none",
        ]
        if IS_WINDOWS:
            args.append("--vout=direct3d11")
        else:
            args.extend(["--no-xlib", "--no-video-deco", "--vout=xcb_x11"])
        self.instance = self._new_instance(args)
        if not self.instance and not IS_WINDOWS:
            fallback = [item for item in args if item != "--vout=xcb_x11"]
            self.instance = self._new_instance(fallback)
        if not self.instance:
            raise RuntimeError(self.error() or "VLC 沒有啟動")
        self.player = None
        self._hwnd = 0
        self._audio_index = None
        self._audio_ready = True
        self._pending_ms = None

    def _new_instance(self, args):
        encoded = [item.encode("utf-8") for item in args]
        argv = (ctypes.c_char_p * len(encoded))(*encoded)
        self._keep = (encoded, argv)
        return self.lib.libvlc_new(len(encoded), argv)

    def _bind(self):
        lib = self.lib
        lib.libvlc_new.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
        lib.libvlc_new.restype = ctypes.c_void_p
        lib.libvlc_release.argtypes = [ctypes.c_void_p]
        lib.libvlc_errmsg.argtypes = []
        lib.libvlc_errmsg.restype = ctypes.c_char_p
        lib.libvlc_media_new_path.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.libvlc_media_new_path.restype = ctypes.c_void_p
        lib.libvlc_media_release.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_new_from_media.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_new_from_media.restype = ctypes.c_void_p
        lib.libvlc_media_player_release.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_play.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_play.restype = ctypes.c_int
        lib.libvlc_media_player_set_pause.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libvlc_media_player_stop.argtypes = [ctypes.c_void_p]
        if IS_WINDOWS:
            lib.libvlc_media_player_set_hwnd.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        else:
            lib.libvlc_media_player_set_xwindow.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.libvlc_media_player_get_time.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_get_time.restype = ctypes.c_longlong
        lib.libvlc_media_player_set_time.argtypes = [ctypes.c_void_p, ctypes.c_longlong]
        lib.libvlc_media_player_get_length.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_get_length.restype = ctypes.c_longlong
        lib.libvlc_media_player_get_state.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_get_state.restype = ctypes.c_int
        lib.libvlc_media_player_is_playing.argtypes = [ctypes.c_void_p]
        lib.libvlc_media_player_is_playing.restype = ctypes.c_int
        lib.libvlc_video_set_key_input.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        lib.libvlc_video_set_mouse_input.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        lib.libvlc_video_get_size.argtypes = [
            ctypes.c_void_p, ctypes.c_uint,
            ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
        ]
        lib.libvlc_video_get_size.restype = ctypes.c_int
        lib.libvlc_media_new_location.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.libvlc_media_new_location.restype = ctypes.c_void_p
        lib.libvlc_media_add_option.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lib.libvlc_audio_get_track_description.argtypes = [ctypes.c_void_p]
        lib.libvlc_audio_get_track_description.restype = ctypes.POINTER(_TrackDescription)
        lib.libvlc_track_description_list_release.argtypes = [ctypes.POINTER(_TrackDescription)]
        lib.libvlc_audio_get_track.argtypes = [ctypes.c_void_p]
        lib.libvlc_audio_get_track.restype = ctypes.c_int
        lib.libvlc_audio_set_track.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.libvlc_audio_set_track.restype = ctypes.c_int

    def error(self):
        raw = self.lib.libvlc_errmsg()
        if not raw:
            return ""
        return raw.decode("utf-8", "replace")

    def set_hwnd(self, hwnd):
        self._hwnd = int(hwnd or 0)
        if self.player and self._hwnd:
            if IS_WINDOWS:
                self.lib.libvlc_media_player_set_hwnd(self.player, ctypes.c_void_p(self._hwnd))
            else:
                self.lib.libvlc_media_player_set_xwindow(self.player, ctypes.c_uint32(self._hwnd))

    def open(self, path, audio_index=None):
        self.close_media()
        self._audio_index = audio_index
        self._audio_ready = audio_index is None
        self._pending_ms = None
        media = self._open_media(path)
        if not media:
            raise RuntimeError(self.error() or "打不開這支影片")
        if audio_index is not None:
            self.lib.libvlc_media_add_option(media, f":audio-track={int(audio_index)}".encode("ascii"))
        self.lib.libvlc_media_add_option(media, b":sub-track=-1")
        player = self.lib.libvlc_media_player_new_from_media(media)
        self.lib.libvlc_media_release(media)
        if not player:
            raise RuntimeError(self.error() or "播放器沒有起來")
        self.player = player
        self.lib.libvlc_video_set_key_input(player, 0)
        self.lib.libvlc_video_set_mouse_input(player, 0)
        if self._hwnd:
            self.set_hwnd(self._hwnd)

    def _open_media(self, path):
        path = os.path.abspath(path)
        media = self.lib.libvlc_media_new_location(self.instance, Path(path).as_uri().encode("utf-8"))
        if media:
            return media
        for encoding in ("mbcs", "utf-8"):
            try:
                raw = path.encode(encoding)
            except (LookupError, UnicodeEncodeError):
                continue
            media = self.lib.libvlc_media_new_path(self.instance, raw)
            if media:
                return media
        return None

    def audio_track_ids(self):
        if not self.player:
            return []
        head = self.lib.libvlc_audio_get_track_description(self.player)
        if not head:
            return []
        found = []
        node = head
        while node:
            item = node.contents
            if item.i_id >= 0:
                found.append(int(item.i_id))
            node = item.p_next
        self.lib.libvlc_track_description_list_release(head)
        return found

    def choose_audio(self, index):
        self._audio_index = index
        self._audio_ready = index is None
        self.apply_audio()

    def apply_audio(self):
        if self._audio_ready or self._audio_index is None or not self.player:
            return True
        ids = self.audio_track_ids()
        if self._audio_index < 0 or self._audio_index >= len(ids):
            return False
        target = ids[self._audio_index]
        if int(self.lib.libvlc_audio_get_track(self.player)) != target:
            self.lib.libvlc_audio_set_track(self.player, target)
            if int(self.lib.libvlc_audio_get_track(self.player)) != target:
                return False
        self._audio_ready = True
        return True

    def close_media(self):
        if self.player:
            self.lib.libvlc_media_player_stop(self.player)
            self.lib.libvlc_media_player_release(self.player)
            self.player = None

    def _restart(self):
        if not self.player:
            return
        self.lib.libvlc_media_player_stop(self.player)
        if self._hwnd:
            self.set_hwnd(self._hwnd)
        self._audio_ready = self._audio_index is None
        self.lib.libvlc_media_player_play(self.player)

    def play(self):
        if not self.player:
            return
        if self.state() in (6, 7):
            self._pending_ms = 0
            self._restart()
            return
        self.lib.libvlc_media_player_play(self.player)

    def pause(self):
        if self.player:
            self.lib.libvlc_media_player_set_pause(self.player, 1)

    def toggle(self):
        if not self.player:
            return
        if self.is_playing():
            self.pause()
        else:
            self.play()

    def is_playing(self):
        return bool(self.player) and bool(self.lib.libvlc_media_player_is_playing(self.player))

    def state(self):
        if not self.player:
            return 0
        return int(self.lib.libvlc_media_player_get_state(self.player))

    def can_seek(self):
        return self.state() in (3, 4, 6) and self.length() > 0

    def get_time(self):
        if not self.player:
            return 0.0
        value = self.lib.libvlc_media_player_get_time(self.player)
        if value < 0:
            return 0.0
        return value / 1000.0

    def video_size(self):
        if not self.player:
            return 0, 0
        width = ctypes.c_uint()
        height = ctypes.c_uint()
        if self.lib.libvlc_video_get_size(self.player, 0, ctypes.byref(width), ctypes.byref(height)) != 0:
            return 0, 0
        return int(width.value), int(height.value)

    def length(self):
        if not self.player:
            return 0.0
        value = self.lib.libvlc_media_player_get_length(self.player)
        if value < 0:
            return 0.0
        return value / 1000.0

    def set_time(self, seconds):
        if not self.player:
            return
        ms = int(max(0.0, float(seconds)) * 1000)
        if self.state() in (6, 7):
            self._pending_ms = ms
            self._restart()
            return
        if self.state() not in (3, 4):
            self._pending_ms = ms
            return
        self._pending_ms = None
        self.lib.libvlc_media_player_set_time(self.player, ms)

    def flush_pending_time(self):
        if self._pending_ms is None or not self.player:
            return
        if self.state() not in (3, 4):
            return
        ms = self._pending_ms
        self._pending_ms = None
        self.lib.libvlc_media_player_set_time(self.player, ms)

    def release(self):
        self.close_media()
        if self.instance:
            self.lib.libvlc_release(self.instance)
            self.instance = None


class App:
    def __init__(self, root, initial=None):
        self.root = root
        self.media = None
        self.lines = []
        self.edit_index = None
        self.current_index = None
        self.follow = tk.BooleanVar(value=True)
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.scrubbing = False
        self.updating_scale = False
        self.pending_seek = None
        self._history = []
        self._session_marked = False
        self._restoring = False
        self._filling_editor = False
        self._suppress_checkpoint = False
        self._editor_epoch = 0
        self._filled_epoch = -1
        self._editor_dirty = False
        self._undo_serial = None
        self._script_down = None
        self._script_dragged = False
        self._writing_script = False
        self.save_after = None
        self.model = None
        self.audio_tracks = []
        self._filling_audio = False
        self.frame_width = 0
        self.frame_height = 0
        self.portrait = False
        self._pane_fitted = False
        self.worker = None
        self.job = 0
        self.stop_transcribe = threading.Event()
        self.events = []
        self.event_lock = threading.Lock()
        self.player = None
        self.player_error = ""
        vlc_dir = find_vlc()
        if vlc_dir:
            try:
                self.player = Player(vlc_dir)
            except Exception as exc:
                self.player_error = str(exc)
        else:
            self.player_error = "這台電腦找不到 VLC。"
        self._build()
        self._apply_icon()
        self._render_status()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        if not IS_WINDOWS:
            # Linux fonts (Noto Sans CJK) are taller; make sure the bottom editor is not cut off
            self.root.update_idletasks()
            need_h = self.root.winfo_reqheight()
            need_w = self.root.winfo_reqwidth()
            if need_h > self.root.winfo_height() or need_w > self.root.winfo_width():
                height = min(max(760, need_h), self.root.winfo_screenheight() - 90)
                width = min(max(1180, need_w), self.root.winfo_screenwidth() - 40)
                self.root.geometry(f"{width}x{height}")
            self.root.minsize(960, min(max(620, need_h), self.root.winfo_screenheight() - 90))
        self.root.after(200, self._tick)
        if initial and os.path.isfile(initial):
            self.root.after(150, lambda: self.import_path(initial))

    def _font(self):
        family = "Microsoft JhengHei UI"
        try:
            names = set(tkfont.families())
        except tk.TclError:
            names = set()
        for candidate in ("Microsoft JhengHei UI", "Microsoft JhengHei", "PMingLiU",
                          "Noto Sans CJK TC", "Noto Sans CJK JP", "Noto Sans TC",
                          "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "AR PL UMing TW", "Droid Sans Fallback"):
            if candidate in names:
                return candidate
        if not IS_WINDOWS:
            for name in sorted(names):
                if any(key in name for key in ("CJK", "WenQuanYi", "UMing", "UKai", "Hei")):
                    return name
            try:
                return tkfont.nametofont("TkDefaultFont").actual("family")
            except tk.TclError:
                pass
        return family

    def _apply_icon(self):
        icon = ensure_icon()
        if not icon:
            return
        try:
            image = tk.PhotoImage(file=icon)
        except tk.TclError:
            return
        try:
            self.root.iconphoto(True, image)
        except tk.TclError:
            return
        self._icon = image

    def _build(self):
        family = self._font()
        self.ui = (family, 11)
        self.body = (family, 12)
        self.edit_font = (family, 16)
        style = ttk.Style()
        style.configure("TLabel", font=self.ui)
        style.configure("TButton", font=self.ui)
        style.configure("TCheckbutton", font=self.ui)
        style.configure("TEntry", font=self.body)
        style.configure("TCombobox", font=self.ui)
        style.configure("Treeview", font=self.body, rowheight=30)
        style.configure("Treeview.Heading", font=self.ui)

        self.root.title("對稿")
        self.root.geometry("1180x760")
        self.root.minsize(960, 620)

        bar = ttk.Frame(self.root, padding=(12, 10, 12, 6))
        bar.pack(fill="x")
        ttk.Button(bar, text="匯入影片", command=self._import).pack(side="left")
        ttk.Button(bar, text="打開文字", command=self._open_txt).pack(side="left", padx=(8, 0))
        self.transcribe_button = ttk.Button(bar, text="轉成文字", command=self._transcribe)
        self.transcribe_button.pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="儲存", command=self.save_txt).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="匯出 SRT", command=self._export_srt).pack(side="left", padx=(8, 0))
        convert_bar = ttk.Frame(bar)
        convert_bar.pack(side="right")
        self.convert_box = ttk.Combobox(
            convert_bar,
            state="readonly",
            width=10,
            values=[name for name, _config in TEXT_CONVERSIONS],
        )
        self.convert_box.pack(side="left")
        self.convert_box.current(0)
        ttk.Button(convert_bar, text="轉換", command=self._convert_lines).pack(side="left", padx=(6, 0))

        self.status = ttk.Label(self.root, justify="left", anchor="w", padding=(12, 0, 12, 6))
        self.status.pack(fill="x")

        self.paned = ttk.Panedwindow(self.root, orient="horizontal")
        self.paned.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        left = ttk.Frame(self.paned)
        self.paned.add(left, weight=3)
        self.video = tk.Frame(left, bg="black", height=420)
        self.video.pack(fill="both", expand=True)

        right = ttk.Frame(self.paned)
        self.paned.add(right, weight=2)
        header = ttk.Frame(right)
        header.pack(fill="x")
        self.script_head = tk.Text(
            header, height=1, font=self.body, wrap="none", padx=4, pady=2,
            tabs=(80, 160), highlightthickness=0, borderwidth=0, cursor="arrow",
        )
        self.script_head.insert("1.0", "開始\t結束\t字幕")
        self.script_head.pack(side="left", fill="x", expand=True)
        ttk.Frame(header, width=18).pack(side="right", fill="y")
        script_body = ttk.Frame(right)
        script_body.pack(fill="both", expand=True)
        self.script = tk.Text(
            script_body,
            font=self.body,
            wrap="none",
            undo=False,
            cursor="xterm",
            padx=4,
            pady=4,
            tabs=(80, 160),
            highlightthickness=0,
            borderwidth=0,
        )
        scroll = ttk.Scrollbar(script_body, command=self.script.yview)
        self.script.configure(yscrollcommand=scroll.set)
        self.script.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.script_head.configure(
            background=self.script.cget("background"),
            foreground=self.script.cget("foreground"),
            state="disabled",
        )
        self.script.tag_configure("playing", background="#ffe08a")
        self.script.tag_configure("editing", background="#e7f0ff")
        self.script.bind("<Key>", self._script_key)
        self.script.bind("<<Copy>>", lambda event: self._script_clip(event, self._copy_in_script))
        self.script.bind("<<Paste>>", lambda event: self._script_clip(event, self._paste_in_script))
        self.script.bind("<<Cut>>", lambda event: self._script_clip(event, self._cut_in_script))
        self.script.bind("<<PasteSelection>>", lambda _event: "break")
        self.script.bind("<ButtonPress-1>", self._script_press, add=True)
        self.script.bind("<B1-Motion>", self._script_drag, add=True)
        self.script.bind("<ButtonRelease-1>", self._script_release, add=True)
        self.script.bind("<MouseWheel>", self._user_scrolled, add=True)
        if not IS_WINDOWS:
            self.script.bind("<Button-4>", self._user_scrolled, add=True)
            self.script.bind("<Button-5>", self._user_scrolled, add=True)
        scroll.bind("<B1-Motion>", self._user_scrolled, add=True)

        transport = ttk.Frame(self.root, padding=(12, 0, 12, 4))
        transport.pack(fill="x")
        self.play_button = ttk.Button(transport, text="播放", command=self.toggle_play, width=8)
        self.play_button.pack(side="left")
        self.time_label = ttk.Label(transport, text="0:00.0 / 0:00.0", width=22)
        self.time_label.pack(side="left", padx=(8, 8))
        ttk.Label(transport, text="音軌").pack(side="left")
        self.audio_box = ttk.Combobox(transport, state="disabled", width=32)
        self.audio_box.pack(side="left", padx=(4, 8))
        self.audio_box.bind("<<ComboboxSelected>>", self._on_audio_pick)
        self.scale = ttk.Scale(transport, from_=0, to=1000, command=self._on_scale)
        self.scale.pack(side="left", fill="x", expand=True)
        self.scale.bind("<ButtonPress-1>", lambda _event: self._set_scrubbing(True))
        self.scale.bind("<ButtonRelease-1>", self._scrub_done)
        ttk.Checkbutton(transport, text="跟著播放", variable=self.follow).pack(side="left", padx=(8, 0))

        editor = ttk.Frame(self.root, padding=(12, 4, 12, 12))
        editor.pack(fill="x")
        times = ttk.Frame(editor)
        times.pack(fill="x")
        ttk.Label(times, text="開始").pack(side="left")
        self.start_entry = ttk.Entry(times, textvariable=self.start_var, width=8)
        self.start_entry.pack(side="left", padx=(4, 12))
        ttk.Label(times, text="結束").pack(side="left")
        self.end_entry = ttk.Entry(times, textvariable=self.end_var, width=8)
        self.end_entry.pack(side="left", padx=(4, 12))
        ttk.Button(times, text="開頭改成現在", command=lambda: self._stamp("start")).pack(side="left")
        ttk.Button(times, text="結尾改成現在", command=lambda: self._stamp("end")).pack(side="left", padx=(8, 0))
        ttk.Button(times, text="刪除這句", command=self._delete_line).pack(side="right")
        ttk.Button(times, text="加一句", command=self._add_line).pack(side="right", padx=(0, 8))
        self.start_entry.bind("<Return>", self._apply_times)
        self.start_entry.bind("<FocusOut>", self._apply_times)
        self.end_entry.bind("<Return>", self._apply_times)
        self.end_entry.bind("<FocusOut>", self._apply_times)

        self.editor = tk.Text(
            editor, height=4, font=self.edit_font, wrap="word", undo=True, maxundo=200,
            padx=8, pady=6, highlightthickness=1, highlightbackground="#d0d0d0",
        )
        self.editor.pack(fill="x", pady=(8, 0))
        self.editor.bind("<KeyPress>", self._mark_editor_dirty)
        self.editor.bind("<KeyRelease>", self._apply_text)
        self.editor.bind("<FocusOut>", self._apply_text)
        self.editor.bind("<<Paste>>", self._editor_clipboard)
        self.editor.bind("<<Cut>>", self._editor_clipboard)
        self.editor.bind("<<Undo>>", self._undo_shortcut)
        self.editor.bind("<<SelectAll>>", self._select_all_editor)

        self.root.bind("<Configure>", self._rewrap)
        self.root.bind_all("<space>", self._on_space)
        self.root.bind_all("<Left>", lambda event: self._nudge(event, -2))
        self.root.bind_all("<Right>", lambda event: self._nudge(event, 2))
        self.root.bind_all("<Control-s>", self._save_shortcut)
        self.root.bind_all("<Control-Key-z>", self._undo_shortcut)
        self.root.bind_all("<Control-Key-Z>", self._undo_shortcut)
        self.root.bind_all("<Control-Lock-Key-Z>", self._undo_shortcut)

    def _rewrap(self, event):
        if event.widget is not self.root:
            return
        width = max(320, event.width - 24)
        if getattr(self, "_wrap", None) == width:
            return
        self._wrap = width
        self.status.configure(wraplength=width)

    def _typing(self, widget):
        if widget is getattr(self, "script", None):
            return True
        return widget.winfo_class() in ("Text", "Entry", "TEntry")

    def _on_space(self, event):
        if event.widget is getattr(self, "script", None):
            self.toggle_play()
            return "break"
        if self._typing(event.widget):
            return None
        self.toggle_play()
        return "break"

    def _nudge(self, event, delta):
        if self._typing(event.widget):
            return None
        self.seek_to(self.now() + delta)
        return "break"

    def _save_shortcut(self, _event):
        self.save_txt()
        return "break"

    def _select_all_editor(self, _event=None):
        self.editor.tag_add("sel", "1.0", "end-1c")
        self.editor.mark_set("insert", "end-1c")
        self.editor.see("insert")
        return "break"

    def _capture(self):
        lines = tuple((line.start, line.end, line.text) for line in self.lines)
        return (lines, self.edit_index, self.current_index)

    def _checkpoint(self, force=False):
        if self._restoring or self._suppress_checkpoint or self._filling_editor:
            return
        if self._session_marked and not force:
            return
        state = self._capture()
        if self._history and self._history[-1] == state:
            self._session_marked = True
            return
        self._history.append(state)
        if len(self._history) > 100:
            del self._history[:-100]
        self._session_marked = True
        if force:
            try:
                self.editor.edit_reset()
            except tk.TclError:
                pass

    def _reset_history(self):
        self._history.clear()
        self._session_marked = False

    def _flush_pending_save(self):
        if self.save_after is None:
            return
        self.root.after_cancel(self.save_after)
        self.save_after = None
        self.save_txt(announce=False)

    def _undo_shortcut(self, event):
        serial = getattr(event, "serial", None)
        if serial is not None and serial == self._undo_serial:
            return "break"
        self._undo_serial = serial
        self._undo_once()
        return "break"

    def _undo_once(self):
        focused = self.root.focus_get()
        if focused is self.editor and self._undo_editor():
            return
        self._restore_history()

    def _undo_editor(self):
        try:
            self.editor.edit_undo()
        except tk.TclError:
            return False
        self._editor_dirty = True
        self._suppress_checkpoint = True
        try:
            self._apply_text()
        finally:
            self._suppress_checkpoint = False
        return True

    def _restore_history(self):
        current = self._capture()
        while self._history and self._history[-1] == current:
            self._history.pop()
        if not self._history:
            return False
        lines, edit_index, current_index = self._history.pop()
        self._restoring = True
        try:
            self.lines = [Line(start, end, text) for start, end, text in lines]
            self.edit_index = edit_index
            self.current_index = current_index
            if self.edit_index is not None and not (0 <= self.edit_index < len(self.lines)):
                self.edit_index = len(self.lines) - 1 if self.lines else None
            if self.current_index is not None and not (0 <= self.current_index < len(self.lines)):
                self.current_index = None
            self.rebuild(select=self.edit_index if self.lines else None)
            self._schedule_save()
        finally:
            self._restoring = False
        return True

    def _user_scrolled(self, _event):
        self.follow.set(False)

    def _set_scrubbing(self, value):
        self.scrubbing = value

    def _on_scale(self, _value):
        if self.updating_scale or not self.scrubbing:
            return
        length = self.player.length() if self.player else 0
        if length <= 0:
            return
        self.seek_to(float(self.scale.get()) / 1000.0 * length, remember=False)

    def _scrub_done(self, _event):
        self.scrubbing = False
        length = self.player.length() if self.player else 0
        if length > 0:
            self.seek_to(float(self.scale.get()) / 1000.0 * length)

    def _attach(self):
        if not self.player:
            return
        hwnd = self.video.winfo_id()
        if hwnd:
            self.player.set_hwnd(hwnd)

    def _close(self):
        self.stop_transcribe.set()
        stop_ffmpeg_procs()
        if self.save_after is not None:
            self.root.after_cancel(self.save_after)
            self.save_txt(announce=False)
        if self.worker and self.worker.is_alive():
            self.worker.join(timeout=1.0)
        if self.player:
            self.player.release()
            self.player = None
        self.root.destroy()

    def _post(self, kind, payload=None):
        with self.event_lock:
            self.events.append((kind, payload))

    def _import(self):
        initial = os.path.dirname(self.media) if self.media else os.path.expanduser("~")
        path = filedialog.askopenfilename(title="匯入影片", initialdir=initial, filetypes=MEDIA_TYPES)
        if path:
            self.import_path(path)

    def import_path(self, path):
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            self._set_status("找不到檔案。")
            return
        if path.lower().endswith((".txt", ".srt")):
            self._load_txt(path, record_undo=bool(self.media))
            return
        self._apply_text()
        if self.media:
            self._flush_pending_save()
            self._reset_history()
        self._editor_epoch += 1
        self.media = path
        self.frame_width, self.frame_height = display_size(path)
        self.portrait = self.frame_height > self.frame_width > 0
        self._pane_fitted = False
        self.root.title("對稿 — " + os.path.basename(path))
        audio_index = self._fill_audio_tracks(path)
        self._load_sibling()
        if not self.player:
            self._set_status(self.player_error + " 文字還是可以改、可以匯出。")
            return
        try:
            self._attach()
            self.player.open(path, audio_index=audio_index)
            self._attach()
            self.player.play()
            self.root.after(300, self._attach)
        except Exception as exc:
            self._set_status(str(exc))
            return
        self._render_status()

    def _load_sibling(self):
        path = sibling_txt(self.media) if self.media else None
        if not path:
            self.lines = []
            self.edit_index = None
            self.rebuild()
            return
        self._load_txt(path, keep_media=True)

    def _open_txt(self):
        initial = os.path.dirname(self.media) if self.media else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            title="打開文字檔",
            initialdir=initial,
            filetypes=(("字幕", _patterns(".txt", ".srt")), ("全部", _ALL_FILES)),
        )
        if path:
            self._load_txt(path, keep_media=True, record_undo=True)

    def _load_txt(self, path, keep_media=False, record_undo=False):
        try:
            text = read_text(path)
        except OSError as exc:
            self._set_status(f"讀不到文字檔：{exc}")
            return
        if path.lower().endswith(".srt"):
            lines = parse_srt(text)
            empty = "這份 srt 裡沒有時間軸。"
        else:
            lines = parse_transcript(text)
            empty = "這份 txt 裡沒有 [秒數-秒數] 這種行。"
        if not lines:
            self._set_status(empty)
            return
        if not keep_media and not self.media:
            guess = os.path.splitext(path)[0]
            for ext in MEDIA_EXTENSIONS:
                if os.path.isfile(guess + ext):
                    self.import_path(guess + ext)
                    return
        if record_undo:
            self._apply_text()
            self._flush_pending_save()
            self._checkpoint(force=True)
        self._editor_epoch += 1
        self.lines = lines
        self.edit_index = 0 if lines else None
        self.rebuild(select=0 if lines else None)
        self._render_status()

    def rebuild(self, select=None):
        self._rewrite_script()
        if select is not None and self.lines:
            self._select(select, seek=False)
        else:
            self._fill_editor()
            self._paint_current()

    def _row_text(self, line):
        return f"{line.start:.1f}\t{line.end:.1f}\t{preview_of(line.text)}\n"

    def _rewrite_script(self):
        view = self.script.yview()[0] if self.script.get("1.0", "end-1c") else 0
        self._writing_script = True
        try:
            self.script.delete("1.0", "end")
            for line in self.lines:
                self.script.insert("end", self._row_text(line))
        finally:
            self._writing_script = False
        self._paint_current()
        if not self.follow.get():
            self.script.yview_moveto(view)

    def _refresh_row(self, index):
        if self._writing_script or not (0 <= index < len(self.lines)):
            return
        start = f"{index + 1}.0"
        end = f"{index + 2}.0"
        self._writing_script = True
        try:
            self.script.delete(start, end)
            self.script.insert(start, self._row_text(self.lines[index]))
        finally:
            self._writing_script = False
        self._paint_current()

    def _paint_current(self):
        self.script.tag_remove("playing", "1.0", "end")
        self.script.tag_remove("editing", "1.0", "end")
        if self.edit_index is not None and 0 <= self.edit_index < len(self.lines):
            row = self.edit_index + 1
            self.script.tag_add("editing", f"{row}.0", f"{row}.end")
        if self.current_index is not None and 0 <= self.current_index < len(self.lines):
            row = self.current_index + 1
            self.script.tag_add("playing", f"{row}.0", f"{row}.end")
            if self.follow.get():
                self.script.see(f"{row}.0")
        self.script.tag_raise("editing")
        self.script.tag_raise("playing")
        self.script.tag_raise("sel")

    def _select(self, index, seek):
        if not self._restoring:
            self._apply_text()
        if not self.lines:
            self.edit_index = None
            self._fill_editor()
            self._paint_current()
            return
        index = max(0, min(index, len(self.lines) - 1))
        self.edit_index = index
        self._fill_editor()
        self._paint_current()
        if seek:
            self.seek_to(self.lines[index].start)

    def _script_key(self, event):
        key = event.keysym
        ctrl = (event.state & 0x4) != 0
        if key == "space":
            self.toggle_play()
            return "break"
        if key in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next"):
            return None
        lowered = key.lower()
        if ctrl and lowered == "c":
            self._copy_in_script()
            return "break"
        if ctrl and lowered == "a":
            return None
        if ctrl and lowered == "x":
            self._cut_in_script()
            return "break"
        if ctrl and lowered == "v":
            self._paste_in_script()
            return "break"
        if ctrl and lowered == "z":
            self._undo_once()
            return "break"
        return "break"

    def _script_clip(self, event, action):
        serial = getattr(event, "serial", None)
        if serial is not None and serial == self._undo_serial:
            return "break"
        self._undo_serial = serial
        action()
        return "break"

    def _copy_in_script(self):
        text = self._script_selection_text()
        if text is None:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _script_selection_text(self):
        try:
            first = self.script.index("sel.first")
            last = self.script.index("sel.last")
        except tk.TclError:
            return None
        line_a = int(first.split(".")[0]) - 1
        line_b = int(last.split(".")[0]) - 1
        col_a = int(first.split(".")[1])
        col_b = int(last.split(".")[1])
        chunks = []
        for index in range(line_a, line_b + 1):
            if not (0 <= index < len(self.lines)):
                continue
            row = self.script.get(f"{index + 1}.0", f"{index + 1}.end")
            start = col_a if index == line_a else 0
            end = col_b if index == line_b else len(row)
            prefix = self._script_prefix(index)
            if prefix is None:
                chunks.append(row[start:end])
                continue
            literal = row[start:min(end, prefix)] if start < prefix else ""
            text_part = ""
            if end > prefix:
                span = preview_range_to_text(
                    self.lines[index].text,
                    max(start, prefix) - prefix,
                    max(end, prefix) - prefix,
                )
                if span:
                    text_part = self.lines[index].text[span[0]:span[1]]
            chunks.append(literal + text_part)
        return "\n".join(chunks)

    def _script_press(self, event):
        self._script_down = (event.x, event.y)
        self._script_dragged = False

    def _script_drag(self, event):
        if not self._script_down:
            return
        x, y = self._script_down
        if abs(event.x - x) > 3 or abs(event.y - y) > 3:
            self._script_dragged = True

    def _script_release(self, event):
        dragged = self._script_dragged
        self._script_down = None
        self._script_dragged = False
        if dragged:
            self.follow.set(False)
            return
        where = self.script.index(f"@{event.x},{event.y}")
        row = int(where.split(".")[0]) - 1
        if 0 <= row < len(self.lines):
            self._select(row, seek=True)

    def _script_prefix(self, index):
        if not (0 <= index < len(self.lines)):
            return None
        row = self.script.get(f"{index + 1}.0", f"{index + 1}.end")
        parts = row.split("\t", 2)
        if len(parts) < 3:
            return None
        return len(parts[0]) + len(parts[1]) + 2

    def _script_target(self):
        try:
            first = self.script.index("sel.first")
            last = self.script.index("sel.last")
        except tk.TclError:
            first = last = self.script.index("insert")
        line_a = int(first.split(".")[0]) - 1
        line_b = int(last.split(".")[0]) - 1
        if line_a != line_b or not (0 <= line_a < len(self.lines)):
            return None
        prefix = self._script_prefix(line_a)
        if prefix is None:
            return None
        return (
            line_a,
            prefix,
            int(first.split(".")[1]),
            int(last.split(".")[1]),
        )

    def _cut_in_script(self):
        target = self._script_target()
        if not target:
            return
        index, prefix, col_a, col_b = target
        if col_a == col_b:
            return
        text = self.lines[index].text
        span = preview_range_to_text(text, col_a - prefix, col_b - prefix)
        if not span:
            return
        start, end = span
        removed = text[start:end]
        if not removed:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(removed)
        self._set_line_text(index, text[:start] + text[end:])

    def _paste_in_script(self):
        try:
            clip = self.root.clipboard_get()
        except tk.TclError:
            return
        target = self._script_target()
        if not target:
            return
        index, prefix, col_a, col_b = target
        text = self.lines[index].text
        if col_a == col_b:
            if col_a < prefix:
                return
            at = preview_point_to_text(text, col_a - prefix)
            new_text = text[:at] + clip + text[at:]
        else:
            span = preview_range_to_text(text, max(col_a, prefix) - prefix, max(col_b, prefix) - prefix)
            if not span:
                return
            start, end = span
            new_text = text[:start] + clip + text[end:]
        self._set_line_text(index, new_text)

    def _set_line_text(self, index, new_text):
        if not (0 <= index < len(self.lines)) or self.lines[index].text == new_text:
            return
        self._checkpoint(force=True)
        self.lines[index].text = new_text
        self._refresh_row(index)
        if index == self.edit_index:
            self._suppress_checkpoint = True
            try:
                self._fill_editor()
            finally:
                self._suppress_checkpoint = False
        self._schedule_save()

    def _fill_editor(self):
        line = self._edited()
        self._filling_editor = True
        try:
            self.editor.delete("1.0", "end")
            if not line:
                self.start_var.set("")
                self.end_var.set("")
            else:
                self.editor.insert("1.0", line.text)
                self.start_var.set(f"{line.start:.1f}")
                self.end_var.set(f"{line.end:.1f}")
            self.editor.edit_reset()
            self._session_marked = False
            self._filled_epoch = self._editor_epoch
            self._editor_dirty = False
        finally:
            self._filling_editor = False

    def _mark_editor_dirty(self, _event=None):
        self._editor_dirty = True

    def _editor_clipboard(self, _event=None):
        self._editor_dirty = True
        self.root.after_idle(self._apply_text)

    def _edited(self):
        if self.edit_index is None or not (0 <= self.edit_index < len(self.lines)):
            return None
        return self.lines[self.edit_index]

    def _apply_text(self, _event=None):
        if self._filling_editor or self._filled_epoch != self._editor_epoch or not self._editor_dirty:
            return
        line = self._edited()
        if not line:
            return
        raw = self.editor.get("1.0", "end-1c")
        text = raw.replace("\r\n", "\n").replace("\r", "\n")
        if text == line.text:
            self._editor_dirty = False
            return
        if not self._suppress_checkpoint:
            self._checkpoint()
        line.text = text
        self._editor_dirty = False
        self._refresh_row(self.edit_index)
        self._schedule_save()

    def _apply_times(self, _event=None):
        line = self._edited()
        if not line:
            return
        try:
            start = round(max(0.0, float(self.start_var.get())), 1)
            end = round(float(self.end_var.get()), 1)
        except ValueError:
            self._fill_editor()
            return
        if end <= start:
            end = round(start + 0.1, 1)
        if start == line.start and end == line.end:
            return
        self._checkpoint(force=True)
        line.start = start
        line.end = end
        self.start_var.set(f"{start:.1f}")
        self.end_var.set(f"{end:.1f}")
        self._refresh_row(self.edit_index)
        self._schedule_save()

    def _stamp(self, which):
        line = self._edited()
        if not line:
            self._set_status("先點一句字幕。")
            return
        now = round(self.now(), 1)
        self._checkpoint(force=True)
        if which == "start":
            line.start = now
            if line.end <= line.start:
                line.end = round(line.start + 0.5, 1)
        else:
            line.end = round(max(now, line.start + 0.1), 1)
        self._refresh_row(self.edit_index)
        self._fill_editor()
        self._schedule_save()

    def _delete_line(self):
        if self._edited() is None:
            return
        self._checkpoint(force=True)
        index = self.edit_index
        del self.lines[index]
        if self.current_index is not None:
            if self.current_index == index:
                self.current_index = None
            elif self.current_index > index:
                self.current_index -= 1
        next_index = min(index, len(self.lines) - 1) if self.lines else None
        self.edit_index = next_index
        self.rebuild(select=next_index)
        self.save_txt()

    def _add_line(self):
        self._checkpoint(force=True)
        if self._edited() is not None:
            start = self.lines[self.edit_index].end
            insert_at = self.edit_index + 1
        else:
            start = round(self.now(), 1)
            insert_at = len(self.lines)
        self.lines.insert(insert_at, Line(start, round(start + 1.0, 1), ""))
        if self.current_index is not None and self.current_index >= insert_at:
            self.current_index += 1
        self.edit_index = insert_at
        self.rebuild(select=insert_at)
        self.save_txt()
        self.editor.focus_set()

    def _schedule_save(self):
        if self.save_after is not None:
            self.root.after_cancel(self.save_after)
        self.save_after = self.root.after(400, self.save_txt)

    def save_txt(self, announce=True):
        self.save_after = None
        if not self.media:
            if announce:
                self._set_status("要先匯入影片，才知道文字檔存哪裡。")
            return
        path = os.path.splitext(self.media)[0] + ".txt"
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(format_txt(self.lines))
        except OSError as exc:
            self._set_status(f"儲存失敗：{exc}")
            return
        if announce:
            self._render_status(saved=os.path.basename(path))

    def _fit_video_pane(self):
        if not hasattr(self, "paned"):
            return False
        self.root.update_idletasks()
        total = self.paned.winfo_width()
        height = self.video.winfo_height()
        if total < 200 or height < 200:
            return False
        if self.portrait and self.frame_width and self.frame_height:
            aspect = self.frame_width / self.frame_height
            width = int(height * aspect) + 8
            width = max(220, min(width, total - 320))
        else:
            width = max(480, min(int(total * 0.58), total - 280))
        try:
            self.paned.sashpos(0, width)
        except tk.TclError:
            return False
        return True

    def _note_video_size(self):
        if not self.player:
            return
        width, height = self.player.video_size()
        if width <= 0 or height <= 0:
            return
        if (width, height) == (self.frame_width, self.frame_height):
            return
        self.frame_width = width
        self.frame_height = height
        portrait = height > width
        if portrait != self.portrait:
            self.portrait = portrait
            self._pane_fitted = False

    def _convert_lines(self):
        self._apply_text()
        if not self.lines:
            self._set_status("還沒有字幕可以轉換。")
            return
        picked = self.convert_box.current()
        if picked < 0:
            picked = 0
        label, config = TEXT_CONVERSIONS[picked]
        try:
            converted_text = []
            for line in self.lines:
                if config == "portrait":
                    converted_text.append(wrap_portrait(line.text))
                elif config == "landscape":
                    converted_text.append(unwrap_landscape(line.text))
                else:
                    converted_text.append(convert_chinese(line.text, config))
        except Exception as exc:
            self._set_status(f"轉換失敗：{exc}")
            return
        changed = sum(1 for line, text in zip(self.lines, converted_text) if line.text != text)
        if changed:
            self._checkpoint(force=True)
            for line, text in zip(self.lines, converted_text):
                line.text = text
            self.rebuild(select=self.edit_index)
            self.save_txt(announce=False)
        if config == "portrait":
            detail = f"，每行約 {PORTRAIT_WIDTH} 個字。換行可以在下面再調。"
        elif config == "landscape":
            detail = "，換行已收成一行。"
        else:
            detail = "。"
        self._set_status(f"已把 {changed} 句轉成{label}{detail}")

    def _export_srt(self):
        if not self.lines:
            self._set_status("還沒有字幕可以匯出。")
            return
        initial = os.path.splitext(self.media)[0] + ".srt" if self.media else "字幕.srt"
        path = filedialog.asksaveasfilename(
            title="匯出 SRT",
            initialfile=os.path.basename(initial),
            initialdir=os.path.dirname(initial) or os.path.expanduser("~"),
            defaultextension=".srt",
            filetypes=(("SRT 字幕", _patterns(".srt")), ("全部", _ALL_FILES)),
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(format_srt(self.lines))
        except OSError as exc:
            self._set_status(f"匯出失敗：{exc}")
            return
        self._set_status("已匯出 " + os.path.basename(path))

    def _transcribe(self):
        if self.worker and self.worker.is_alive():
            self.stop_transcribe.set()
            self.transcribe_button.configure(text="正在停止")
            return
        if not self.media:
            self._set_status("先匯入影片或音檔。")
            return
        folder = model_dir()
        if not folder:
            self._set_status("DUIGAO_MODEL 指到的資料夾裡沒有 model.bin，請確認模型路徑。")
            return
        if self.lines:
            if not messagebox.askyesno("對稿", "現在的字幕會被蓋過。確定要重新轉文字？"):
                return
        self._apply_text()
        if self.lines:
            self._checkpoint(force=True)
        self._editor_epoch += 1
        self.lines = []
        self.edit_index = None
        self.current_index = None
        self.rebuild()
        self.stop_transcribe = threading.Event()
        self.job += 1
        job = self.job
        self.transcribe_button.configure(text="停止轉文字")
        if os.path.isdir(folder):
            self._set_status("正在載入模型...")
        else:
            self._set_status(f"正在載入模型 {folder}（第一次使用會先從網路下載，請稍等）...")
        label = self._selected_audio_label()
        self.worker = threading.Thread(
            target=self._transcribe_worker,
            args=(self.media, folder, job, self._selected_stream_index(), label),
            daemon=True,
        )
        self.worker.start()

    def _fill_audio_tracks(self, path):
        tracks, chosen = probe_audio_tracks(path)
        self.audio_tracks = tracks
        self._filling_audio = True
        if tracks:
            self.audio_box.configure(values=[track.label for track in tracks], state="readonly")
            self.audio_box.current(chosen)
            picked = tracks[chosen].order
        else:
            self.audio_box.configure(values=("預設音軌",), state="disabled")
            self.audio_box.current(0)
            picked = None
        self._filling_audio = False
        return picked

    def _selected_audio_track(self):
        if not self.audio_tracks:
            return None
        index = self.audio_box.current()
        if index < 0 or index >= len(self.audio_tracks):
            return None
        return self.audio_tracks[index]

    def _selected_audio_order(self):
        track = self._selected_audio_track()
        if track is None:
            return None
        return track.order

    def _selected_stream_index(self):
        track = self._selected_audio_track()
        if track is None:
            return None
        return track.stream_index

    def _selected_audio_label(self):
        track = self._selected_audio_track()
        if track is None:
            return ""
        return track.label

    def _on_audio_pick(self, _event=None):
        if self._filling_audio:
            return
        label = self._selected_audio_label()
        if self.player:
            self.player.choose_audio(self._selected_audio_order())
        if label:
            self._set_status(f"播放和轉文字都改用 {label}。")

    def _transcribe_worker(self, path, folder, job, stream_index, label):
        try:
            import stable_whisper

            if self.model is None:
                device, compute = transcribe_device()
                threads = max(1, min(8, os.cpu_count() or 4))
                self.model = stable_whisper.load_faster_whisper(
                    folder, device=device, compute_type=compute, cpu_threads=threads
                )
            self._post("status", (job, "正在讀聲音..."))
            audio = load_audio(path, stream_index, stop_event=self.stop_transcribe)
            duration = len(audio) / 16000.0 if len(audio) else 0
            heard = f"「{label}」" if label else "這條音軌"
            self._post(
                "status",
                (job, f"開始辨識{heard}，音檔約 {duration:.0f} 秒。整段辨識完，會依沒人說話的空窗把時間對回去，再一次列出字幕。"),
            )
            shown = -1

            def on_progress(done, total):
                nonlocal shown
                if self.stop_transcribe.is_set():
                    raise Stopped()
                second = int(done)
                if second == shown:
                    return
                shown = second
                self._post(
                    "status",
                    (job, f"辨識中 {second}/{int(total)} 秒。完成後會依空窗把字幕對到有聲音的地方。"),
                )

            result = self.model.transcribe(
                audio,
                language="zh",
                task="transcribe",
                beam_size=1,
                condition_on_previous_text=False,
                word_timestamps=True,
                # 用 ONNX 版 Silero 偵測空窗。PyTorch 2.9 之後拿掉了 torch.jit.load，
                # 原本的 JIT 版會出現「module 'torch.jit' has no attribute 'load'」。
                vad=dict(onnx=True),
                suppress_silence=True,
                suppress_word_ts=True,
                regroup=True,
                verbose=None,
                progress_callback=on_progress,
            )
            count = 0
            for segment in result.segments:
                text = (segment.text or "").strip()
                if not text:
                    continue
                start = float(segment.start)
                end = float(segment.end)
                if end <= start:
                    end = start + 0.1
                count += 1
                self._post("line", (start, end, text, job))
            self._post("status", (job, f"轉完了，共 {count} 句。時間已依空窗對過。"))
        except Stopped:
            self._post("status", (job, "已停。這次還沒對完時間，所以不列出字幕。"))
        except Exception as exc:
            if self.stop_transcribe.is_set():
                self._post("status", (job, "已停。這次還沒對完時間，所以不列出字幕。"))
            else:
                self._post("error", (job, str(exc)))
        finally:
            self._post("idle", job)

    def _apply_worker_event(self, kind, payload):
        if kind == "status":
            job, text = payload
            if job != self.job:
                return
            self._set_status(text)
        elif kind == "error":
            job, text = payload
            if job != self.job:
                return
            self._set_status(text)
        elif kind == "line":
            start, end, text, job = payload
            if job != self.job:
                return
            self.lines.append(Line(start, end, text))
            index = len(self.lines) - 1
            self.script.insert("end", self._row_text(self.lines[index]))
            self._paint_current()
            if self.edit_index is None:
                self._select(0, seek=False)
            self._set_status(f"轉文字中，已有 {len(self.lines)} 句。影片可以同時播。")
            self.save_txt(announce=False)
        elif kind == "idle":
            if payload != self.job:
                return
            self.transcribe_button.configure(text="轉成文字")

    def now(self):
        if self.player:
            return self.player.get_time()
        return 0.0

    def seek_to(self, seconds, remember=True):
        seconds = max(0.0, float(seconds))
        if not self.player:
            return
        if self.player.can_seek():
            self.player.set_time(seconds)
            self.pending_seek = None
        elif remember:
            self.pending_seek = seconds

    def toggle_play(self):
        if not self.player or not self.player.player:
            self._set_status(self.player_error or "先匯入影片。")
            return
        self.player.toggle()

    def _tick(self):
        with self.event_lock:
            pending = self.events[:]
            self.events.clear()
        for kind, payload in pending:
            self._apply_worker_event(kind, payload)
        if self.player and self.player.player:
            self._note_video_size()
            if not self._pane_fitted:
                self._pane_fitted = self._fit_video_pane()
            self.player.apply_audio()
            self.player.flush_pending_time()
            if self.pending_seek is not None and self.player.can_seek():
                self.player.set_time(self.pending_seek)
                self.pending_seek = None
            now = self.player.get_time()
            length = self.player.length()
            self.time_label.configure(text=f"{clock(now)} / {clock(length)}")
            self.play_button.configure(text="暫停" if self.player.is_playing() else "播放")
            if length > 0 and not self.scrubbing:
                self.updating_scale = True
                self.scale.set(max(0, min(1000, now / length * 1000)))
                self.updating_scale = False
            if self.lines:
                index = line_at(self.lines, now)
                if index != self.current_index:
                    self.current_index = index
                    self._paint_current()
        if self.root.winfo_exists():
            self.root.after(200, self._tick)

    def _set_status(self, text):
        self.status.configure(text=text)

    def _render_status(self, saved=""):
        if self.player_error and not self.player:
            lead = self.player_error + " "
        else:
            lead = ""
        if not self.media:
            self._set_status(lead + "按「匯入影片」。有同名 txt 會直接載入，沒有就按「轉成文字」。點一句會跳到那裡，下面可以直接改。")
            return
        name = os.path.basename(self.media)
        bits = [lead + name, f"{len(self.lines)} 句"]
        if saved:
            bits.append("已儲存 " + saved)
        elif sibling_txt(self.media) or self.lines:
            bits.append("改完會寫進旁邊的 txt")
        self._set_status("　".join(bit for bit in bits if bit))


def decode_cli_path(raw):
    if not raw:
        return None
    if raw.lower().startswith("file:"):
        from urllib.parse import unquote, urlparse
        from urllib.request import url2pathname

        parsed = urlparse(raw)
        if parsed.scheme.lower() != "file":
            return None
        host = (parsed.netloc or "").lower()
        if host not in ("", "localhost"):
            return None
        path = url2pathname(unquote(parsed.path))
        if IS_WINDOWS and path.startswith("/") and len(path) > 2 and path[2] == ":":
            path = path[1:]
        return path
    return raw


def initial_path(argv):
    for raw in argv[1:]:
        path = decode_cli_path(raw)
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    return None


def ensure_icon():
    png = os.path.join(ROOT, "對稿.png")
    if os.path.isfile(png):
        return png
    encoded = os.path.join(ROOT, "對稿.png.b64")
    if not os.path.isfile(encoded):
        return None
    try:
        import base64

        data = base64.b64decode(open(encoded, "rb").read())
        if not data.startswith(b"\x89PNG"):
            return None
        with open(png, "wb") as handle:
            handle.write(data)
        return png
    except (OSError, ValueError):
        return None


def main():
    enable_dpi()
    ensure_icon()
    root = tk.Tk()
    App(root, initial=initial_path(sys.argv))
    root.mainloop()


if __name__ == "__main__":
    main()
