# 對稿

對稿是一個字幕校對工具。匯入影片、把語音轉成文字、一邊播放一邊修改字幕，最後匯出 SRT，全部在同一個視窗裡完成。不用另外開 VLC，也不用在記事本和播放器之間來回切換。

原本是 Windows 上的工具，這個版本整理成 Windows 和 Linux（Ubuntu / Debian）都能直接使用。

## 功能

- **匯入影片或音檔**：支援 mp4、mkv、avi、mov、wmv、webm、flv、ts、m2ts、mpg、mp3、wav、m4a、flac 等常見格式。Linux 可用 `./run_linux.sh /path/to/影片.mp4` 直接開啟；Windows 可以把檔案拖到 `開啟對稿.bat` 上。
- **選擇音軌**：播放列的「音軌」會列出檔案裡的每一條聲音，包含語言、名稱、編碼，以及立體聲或 5.1。選哪一條，播放和轉文字就聽哪一條。影片內建的字幕會先關掉，右邊只顯示你正在改的字幕。
- **語音轉文字**：使用 faster-whisper 搭配 fw-turbo 模型辨識。整段辨識完後，會依照沒有人說話的空窗，把每句字幕的時間對到真正有聲音的地方，再一次列出。
- **自動讀取既有字幕**：影片旁邊如果已經有同名的 txt，會直接載入到右邊。也可以按「打開文字」載入其他 txt 或 srt。
- **邊看邊改**：點右邊某一句，影片會跳到那一句的開頭。下方的大字可以直接修改，開始和結束的秒數也可以直接輸入。「開頭改成現在」「結尾改成現在」會把時間改成目前播放的位置。可以刪除一句或加一句。
- **自動儲存**：修改會自動存進影片旁邊的同名 txt。
- **匯出 SRT**：給其他播放器或剪輯軟體使用。
- **文字轉換**：右上角選擇模式後按「轉換」。
  - 直式：每一句收成大約 10 個字一行，左邊的影片畫面也會跟著收窄。
  - 橫式：把換行收回同一行。
  - 台灣繁體：簡體轉成台灣繁體，連用詞一起改，例如軟體、影片、資訊。
  - 也可以選繁體、香港繁體或簡體。沒按「轉換」就不會自動更改。
- **復原**：刪除、新增、改秒數、轉換都可以用 Ctrl+Z 復原。

## 畫面配置

```
┌──────────────────────────────────────────────────────────────────────┐
│ [匯入影片] [打開文字] [轉成文字] [儲存] [匯出 SRT]     [台灣繁體 ▾] [轉換] │
│ 狀態列：顯示目前進度、儲存的檔名                                        │
├──────────────────────────────────────┬───────────────────────────────┤
│                                      │ 開始    結束    字幕           │
│                                      │ 0.5     2.0     第一句         │
│             影片畫面（VLC）           │ 2.3     4.1     第二句         │
│                                      │ ...                           │
├──────────────────────────────────────┴───────────────────────────────┤
│ [播放] 0:05.2 / 1:30.0  音軌 [1 中文 AAC 立體聲 ▾]  ───●──── [✓] 跟著播放 │
│ 開始 [0.5] 結束 [2.0] [開頭改成現在] [結尾改成現在]     [加一句] [刪除這句] │
│ ┌──────────────────────────────────────────────────────────────────┐ │
│ │ 目前這一句的大字編輯區                                             │ │
│ └──────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────┘
```

使用流程：

1. 按「匯入影片」選檔案。
2. 旁邊沒有同名 txt 的話，按「轉成文字」，等辨識完成。
3. 播放影片，點右邊的句子跳到該處，在下方修改文字或時間。
4. 需要時用右上角的「轉換」調整直式、橫式或繁簡。
5. 按「匯出 SRT」。

## 快速鍵

| 按鍵 | 功能 |
| --- | --- |
| 空白鍵 | 播放或暫停。播完後再按一次會從頭播放 |
| ← / → | 倒轉 / 快轉 2 秒 |
| Ctrl+S | 儲存 |
| Ctrl+Z | 復原 |
| Ctrl+A | 在下方編輯區選取整句 |
| Ctrl+C / Ctrl+X / Ctrl+V | 複製、剪下、貼上 |
| Enter | 在下方編輯區換行（直式字幕用） |
| 滑鼠滾輪 | 在右邊字幕清單捲動時，會暫停自動跟隨；勾回「跟著播放」就回到目前這一句 |

右邊清單裡的每一句也可以用滑鼠拖曳選字後複製或剪下。沒有拖曳、只點一下，就是跳到那一句。

## Linux 安裝（Ubuntu / Debian）

### 方法一：使用安裝腳本

```bash
git clone https://github.com/junwen0521/duigao.git
cd duigao
chmod +x install_linux.sh run_linux.sh
./install_linux.sh
```

`install_linux.sh` 會做這些事：

1. 檢查並安裝系統套件：`python3`、`python3-venv`、`python3-tk`、`ffmpeg`、`vlc`、`fonts-noto-cjk`（需要 sudo 密碼）。
2. 在專案裡建立 `.venv`，並安裝 Python 套件。torch 會安裝 CPU 版，容量比較小。
3. 從 `對稿.png.b64` 還原圖示，並在桌面和應用程式選單建立「對稿」捷徑。

如果沒有 sudo 權限，腳本會列出需要自己安裝的套件。若只是缺少 `python3-tk`，會再嘗試把相關 `.deb` 解壓到 `.localdebs`，讓 `run_linux.sh` 仍能載入 tkinter。

### 方法二：手動安裝

```bash
sudo apt update
sudo apt install python3 python3-venv python3-tk ffmpeg vlc fonts-noto-cjk

git clone https://github.com/junwen0521/duigao.git
cd duigao
python3 -m venv --system-site-packages .venv
.venv/bin/pip install faster-whisper numpy tqdm "opencc-python-reimplemented>=0.1.7" onnxruntime
.venv/bin/pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
```

建立 venv 時加上 `--system-site-packages`，venv 才能使用系統安裝的 tkinter。
不要對整份 `requirements.txt` 加上 `--extra-index-url` 來安裝 torch，因為 pip 仍可能從 PyPI 裝到 CUDA 版。

### 開啟

- 點桌面或應用程式選單裡的「對稿」。
- 或在終端機執行 `./run_linux.sh`。
- 直接開啟某支影片：`./run_linux.sh /path/to/影片.mp4`。

`run_linux.sh` 會自己找到專案裡的 `.venv`，處理 Snap 版 VLC 需要的函式庫路徑，並在系統沒有 ffmpeg 時改用 venv 裡的備援版本。執行紀錄寫在 `~/.local/state/duigao/對稿.log`。從終端機啟動時，同樣的輸出也會顯示在終端機裡。

## Windows 安裝

1. 安裝 Python 3.10 以上版本（安裝時勾選 tcl/tk）。
2. 安裝 [VLC](https://www.videolan.org/vlc/)（64 位元）。
3. 安裝 [ffmpeg](https://ffmpeg.org/)，並確認 `ffmpeg` 和 `ffprobe` 在 PATH 裡。
4. 在專案資料夾開啟命令提示字元，安裝 Python 套件：

   ```bat
   py -m pip install -r requirements.txt
   ```

5. 雙擊「開啟對稿.bat」，或把影片拖到這個 bat 上。

## 語音模型

轉文字預設使用 fw-turbo（faster-whisper 格式的 large-v3-turbo）。模型檔不會放在 GitHub 上，程式會依照下面的順序尋找：

1. 環境變數 `DUIGAO_MODEL`：可以是模型資料夾路徑，也可以是模型名稱（例如 `small`、`medium`、`large-v3`、`large-v3-turbo`）。
2. 程式資料夾裡的 `fw-turbo/`（裡面要有 `model.bin`）。
3. `~/.cache/duigao/fw-turbo/` 或 `~/.local/share/duigao/fw-turbo/`。
4. 都找不到時，使用 `large-v3-turbo`，第一次按「轉成文字」時由 faster-whisper 從 Hugging Face 自動下載（約 1.6 GB），之後就不用再下載。

如果想把 fw-turbo 放在程式資料夾，資料夾內容應該像這樣：

```
fw-turbo/
├── config.json
├── model.bin
├── preprocessor_config.json
├── tokenizer.json
└── vocabulary.json
```

### 運算裝置

預設用 CPU（int8）辨識，一般電腦都能執行。環境變數：

| 變數 | 說明 |
| --- | --- |
| `DUIGAO_MODEL` | 模型資料夾或模型名稱 |
| `DUIGAO_DEVICE` | `cpu`（預設）、`cuda`，或 `auto`（有 NVIDIA 顯示卡就用 CUDA） |
| `DUIGAO_COMPUTE_TYPE` | 例如 `int8`、`float16`、`float32`。不設定時 CPU 用 int8，CUDA 用 float16 |

例如：

```bash
DUIGAO_MODEL=medium DUIGAO_DEVICE=auto ./run_linux.sh
```

第一次轉文字時，stable-ts 會下載 Silero 空窗偵測模型（約 30 MB）到 `~/.cache/torch/hub`，需要網路。

## Linux 疑難排解

**點了捷徑沒有反應**
查看 `~/.local/state/duigao/對稿.log`。若從終端機執行 `./run_linux.sh`，錯誤訊息也會直接印出來。

**出現 `No module named 'tkinter'`**
沒有安裝 tkinter。執行 `sudo apt install python3-tk`。如果 venv 是在安裝 python3-tk 之前建立的，而且沒有加 `--system-site-packages`，請刪除 `.venv` 後重新執行 `./install_linux.sh`。

**「匯入影片」的檔案選擇視窗看不到 mp4**
舊版把副檔名用 Windows 的分號隔開（`*.mp4;*.mkv`），Linux 的 Tk 會把整串當成一個條件，所以什麼都篩不到。這個版本會依照系統改用空白分隔，並同時列出大寫副檔名（例如 `*.MP4`）。匯出 SRT 的視窗也已經一起修正。

**影片畫面是黑的，或沒有嵌在視窗裡**
- 播放是把 VLC 嵌在 Tk 視窗裡，Tk 使用 X11。程式會要求 VLC 使用 X11 畫面輸出（`xcb_x11`）。Wayland 桌面（Ubuntu 預設）會透過 XWayland 顯示，一般可以直接使用。如果畫面異常，可以先登出，在登入畫面改選「Ubuntu on Xorg」。
- 確認有安裝 VLC：`sudo apt install vlc`。如果 VLC 裝在其他位置，可以用環境變數 `VLC_DIR` 指定 libvlc 所在的資料夾。
- Snap 版 VLC 的解碼外掛需要 snap 裡的函式庫。請用 `run_linux.sh` 或桌面捷徑開啟，不要直接執行 `python3 對稿.py`。

**沒有聲音**
確認系統音量沒有靜音，並看看播放列的「音軌」是不是選到了沒有聲音的那一條。

**中文顯示成方框**
安裝中文字型：`sudo apt install fonts-noto-cjk`。程式會依序尋找 Noto Sans CJK TC、Noto Sans CJK JP、文泉驛等字型。

**轉文字時出現找不到 ffmpeg 的錯誤**
執行 `sudo apt install ffmpeg`。

**轉文字出現 `module 'torch.jit' has no attribute 'load'`**
這是 PyTorch 2.9 之後移除 `torch.jit.load` 造成的。這個版本已改用 ONNX 版的 Silero 空窗偵測，請確認有安裝 `onnxruntime`。

**第一次轉文字很久**
第一次需要下載模型，時間看網路速度。CPU 辨識的速度大約和影片長度相當或更久，辨識期間仍然可以播放影片。

## 檔案說明

| 檔案 | 說明 |
| --- | --- |
| `對稿.py` | 主程式 |
| `stable_whisper/` | 內附的 stable-ts 2.19.1，負責時間對齊與空窗偵測 |
| `stable-ts-LICENSE` | stable-ts 的 MIT 授權條款 |
| `run_linux.sh` | Linux 啟動腳本 |
| `install_linux.sh` | Linux 安裝腳本 |
| `開啟對稿.bat` | Windows 啟動檔 |
| `requirements.txt` | Python 套件清單 |
| `對稿.png` | 圖示。GitHub 上以 `對稿.png.b64` 保存；`install_linux.sh`、`run_linux.sh` 和主程式都會在需要時還原成 `對稿.png`。也可以手動執行 `base64 -d 對稿.png.b64 > 對稿.png` |
| `對稿.png.b64` | 圖示的 base64 版本 |
| `使用說明.txt` | 簡短的使用說明（Windows 與 Linux） |

## 授權

時間對齊使用 [stable-ts](https://github.com/jianfch/stable-ts)（MIT 授權，見 `stable-ts-LICENSE`）。語音辨識使用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)，播放使用 [VLC](https://www.videolan.org/)，繁簡轉換使用 [OpenCC](https://github.com/yichen0831/opencc-python)。
