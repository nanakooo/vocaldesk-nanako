# 清唱 VocalDesk

**本地离线唱歌音视频一键修音**：人声分离、音准修正、均衡压缩、进阶音色与参考音色匹配，全部在本机 CPU 上完成。

![License](https://img.shields.io/badge/license-MIT-green)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)

![VocalDesk 主界面](docs/interface.png)

选择一段录音或唱歌视频，挑一个预设，点击「开始修音」。完成后可直接回放，或打开输出文件夹。默认保留原文件，结果写入旁边的「修音输出」目录。音视频不会上传到任何服务器。

---

## 功能特性

- **人声分离**：MDX-Net 模型分离人声与伴奏，CPU 推理，无需独立显卡。
- **音准修正**：YIN 基音检测 + TD-PSOLA 合成，支持十二平均律、大调、自然小调，力度可调，可完全关闭。
- **基础调音**：高通、降噪、去齿音、三段 EQ、压缩、短房间混响、人声响度，共 9 个可调参数。
- **六项进阶效果**：高频激励、动态 EQ、人声音量自动化、轻微饱和、并行压缩、伴奏动态避让，每项 0–100% 独立可调。
- **参考音色匹配**：内置《元气夏天》参考统计量，也可选自己的参考曲，本机分析并给出调整建议。
- **音频与视频**：支持 MP4、MOV、MKV、WAV、MP3、M4A 等输入；视频复制原画面流，音轨重新编码，成品经过峰值与音画同步复检。
- **双推理后端**：优先 ONNX Runtime CPU，失败时自动切换 OpenVINO CPU，两者共用同一份模型权重。
- **依赖自包含**：FFmpeg 与 FFprobe 由 Python 依赖 `static-ffmpeg` 自动下载，分离模型首次运行自动获取，无需手动配置环境。
- **本地隐私**：模型下载后即可断网处理，源文件、音轨和成品全部留在本机。

## 界面预览

| 进阶效果 | 参考匹配 |
| --- | --- |
| ![进阶效果](docs/effects.png) | ![参考匹配](docs/reference.png) |

## 系统要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10/11 x64，macOS，或带图形会话的 Linux x86-64 |
| Python | 64 位 **3.11 或 3.12**（其他版本会被 `check_env.py` 拒绝） |
| FFmpeg | 由依赖 `static-ffmpeg` 自动提供，首次运行下载约 190 MB；也可把 `ffmpeg` 与 `ffprobe` 放入 `bin/` 或加入 PATH 手动覆盖 |
| 磁盘空间 | 虚拟环境（含 FFmpeg）约 0.9 GB，模型约 64 MiB，处理时建议每分钟音频预留约 240 MB 临时空间 |
| 硬件 | 普通 CPU 即可，无需 CUDA；首次加载和分离需要一些时间 |

> 仓库不包含 Python 运行时、虚拟环境和模型权重。**FFmpeg / FFprobe 与模型都已在代码中接入自动下载**，首次使用只需联网，其余安装由 `repair.bat` 或 pip 完成。
>
> 如果不想让使用者安装任何东西，可以改用下方 [免安装版（Windows 可执行程序）](#免安装版windows-可执行程序)：打包后的 `VocalDesk.exe` 已内置 Python、FFmpeg、模型和 VC++ 运行库，下载解压即可离线运行。

## 免安装版（Windows 可执行程序）

项目可以用 PyInstaller 打包成绿色版 `VocalDesk.exe`：**目标机器无需安装 Python、FFmpeg 或 VC++ 运行库**，解压后双击即用。提供两种打包形式：

- **完整版**（默认）：内置 FFmpeg 与分离模型，解压即用，全程离线。
- **轻量版**：不包含 FFmpeg 与模型，体积约小 250 MB；首次运行时自动联网下载这两项依赖，之后可离线使用。

### 完整版（离线）

打包产物位于 `dist\VocalDesk\`，分发时请把整个文件夹一起压缩或拷贝：

```text
VocalDesk/
├── VocalDesk.exe          # 双击启动，控制台窗口会自动隐藏
├── bin/                   # 内置 ffmpeg.exe、ffprobe.exe
├── models/                # 内置 UVR-MDX-NET-Voc_FT.onnx
└── _internal/             # Python 运行时、PyQt6、ONNX Runtime、OpenVINO、VC++ 运行库与程序资源
```

- **系统要求**：Windows 10/11 x64，约 650 MB 磁盘空间；解压到有写权限的目录即可，不需要管理员权限。
- **使用方式**：双击 `VocalDesk.exe`，或把媒体文件拖到 `VocalDesk.exe` 上。界面和操作与源码版完全一致。
- **命令行自检**：不打开窗口，用 3 秒合成音频跑完分离、音准、EQ、混音全流程：

  ```powershell
  .\VocalDesk.exe --self-test
  ```

- **重新构建**：先在项目目录执行一次 `repair.bat`（准备虚拟环境、依赖、FFmpeg 与模型），再双击 `build_exe.bat`。脚本会安装 PyInstaller、按 `VocalDesk.spec` 打包、把 FFmpeg 与模型复制进产物并运行 `--self-test` 验证。也可以手动执行：

  ```powershell
  .\.venv\Scripts\python.exe -m pip install pyinstaller
  .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean VocalDesk.spec
  ```

- **VC++ 运行库**：打包时会把 `MSVCP140.dll`、`MSVCP140_1.dll`、`MSVCP140_2.dll`、`VCRUNTIME140.dll`、`VCRUNTIME140_1.dll` 一并放入 `_internal/`，并替换掉 PyQt6 自带的旧版运行库，因此目标机器不需要安装 VC++ Redistributable。
- **架构保持**：打包后没有独立解释器进程，推理子进程通过 `VocalDesk.exe --infer-child` 复用自身入口，仍然与 Qt 播放器进程隔离；主引擎不可用时照常切换 OpenVINO。
- **发布建议**：`build/`、`build-lite/`、`dist/` 与 `dist-lite/` 已在 `.gitignore` 中排除。请把 `dist\VocalDesk\`（或轻量版 `dist\VocalDesk-lite\`）压缩为 ZIP 上传到 GitHub Releases，不要把几百 MB 的产物提交进仓库。
- **平台说明**：当前只提供 Windows 打包配置；macOS / Linux 需在对应系统上用 PyInstaller 另行打包。

### 轻量版（不含 FFmpeg 与模型）

如果不想随包分发 FFmpeg 与模型权重（或想减小发布体积），可以构建轻量版：

```powershell
.\build_exe.bat lite
```

产物位于 `dist\VocalDesk-lite\`，只包含 `VocalDesk.exe` 与 `_internal\`（约 390 MB）：

```text
VocalDesk-lite/
├── VocalDesk.exe          # 双击启动，控制台窗口会自动隐藏
└── _internal/             # Python 运行时、PyQt6、ONNX Runtime、OpenVINO、VC++ 运行库与程序资源
```

- **首次运行**：需要联网。程序会先下载 FFmpeg 与 FFprobe（约 190 MB，解压到 `%USERPROFILE%\.vocaldesk\bin\win32\`），再下载人声分离模型（约 64 MiB，保存到 `%USERPROFILE%\.vocaldesk\models\`）。下载完成后即可断网使用，后续启动不会再联网。
- **离线部署**：也可以提前把 `ffmpeg.exe`、`ffprobe.exe` 放进 `VocalDesk-lite\bin\`，把 `UVR-MDX-NET-Voc_FT.onnx` 放进 `VocalDesk-lite\models\`，程序会优先使用这些本地文件。
- **其他行为**：界面、功能、自检命令（`.\VocalDesk-lite\VocalDesk.exe --self-test`）与完整版一致；用户缓存目录同样可通过 `VOCALDESK_HOME` 修改。
- **构建说明**：`build_exe.bat lite` 使用独立的 `build-lite/` 与 `dist-lite/` 目录，不会覆盖已有的完整版 `dist\VocalDesk\`。两种打包共用 `VocalDesk.spec`。

## 快速开始

### Windows 10 / 11（推荐）

1. 安装 [Python](https://www.python.org/downloads/windows/) 3.12 或 3.11 的 64 位版本，安装时勾选加入 PATH。
2. 获取项目：`git clone` 本仓库，或在 GitHub 页面选择 **Code → Download ZIP** 后解压到有写权限的目录（例如 `D:\vocaldesk`），保留文件夹结构。
3. 双击 `repair.bat`（或 `install.bat`）。脚本会自动完成以下步骤，**首次需要联网**：
   - 在项目内创建 `.venv` 并安装 `requirements.txt` 与备用引擎 `requirements-fallback.txt`；
   - 通过 `static-ffmpeg` 下载当前平台的 FFmpeg 与 FFprobe（约 190 MB）；
   - 下载约 64 MiB 的分离模型并校验 SHA-256；
   - 用合成音做一次真实模型推理自检。
4. 自检显示「检查通过」后，双击 `start.bat` 启动。也可以把媒体文件直接拖到 `start.bat` 上打开。

> 无需单独安装 FFmpeg，也不用配置 PATH。若需要固定 FFmpeg 版本，可把 `ffmpeg.exe` / `ffprobe.exe` 放进 `bin/`，程序会优先使用。

如果遇到 `onnxruntime_pybind11_state` 初始化失败或 DLL 加载错误，请先看 [Windows修复说明.txt](Windows修复说明.txt)。`start_compatible.bat` 会强制只用 OpenVINO 分离人声；`diagnose.bat` 生成环境诊断 `diagnostic.txt`，不需要提供媒体文件。

### 手动安装（Windows）

在包含 `main.py` 的目录执行。使用 Python 3.11 时将第一行改成 `py -3.11 -m venv .venv`。`check_env.py` 会同时触发 FFmpeg 与模型的首次下载。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-fallback.txt
.\.venv\Scripts\python.exe check_env.py --fetch-model --smoke
.\.venv\Scripts\python.exe main.py
```

### macOS / Linux

用系统包管理器补齐 Qt 运行所需的系统库即可，FFmpeg 由 `static-ffmpeg` 自动下载，不需要额外安装。下面假设已有 Python 3.12 的完整桌面环境，Linux 上需有图形会话和可用的音频设备。

```bash
# Ubuntu / Debian，可按发行版调整 Python venv 软件包名
sudo apt install python3-venv libxcb-cursor0 libpulse0 libgl1

# macOS 与 Linux 均在项目目录执行以下命令
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -r requirements-fallback.txt   # 可选备用引擎
.venv/bin/python check_env.py --fetch-model --smoke
.venv/bin/python main.py
```

### 首次下载与离线使用

程序需要的两样外部资源都会自动获取，不需要手工安装：

- **FFmpeg 与 FFprobe**：由 `requirements.txt` 中的 [static-ffmpeg](https://pypi.org/project/static-ffmpeg/) 依赖提供。首次调用时自动下载当前平台（Windows x64、macOS x64/ARM64、Linux x64/ARM64）的 FFmpeg 8.0 与 FFprobe 到虚拟环境的 `site-packages/static_ffmpeg/bin/<平台>/`，约 190 MB，之后直接复用。
  查找顺序为：项目 `bin/` → 系统 PATH → `static-ffmpeg`。所以也可以手动放入 `bin/` 或使用系统自带的 FFmpeg 覆盖自动下载版本。
- **人声分离模型**：首次处理或执行 `check_env.py --fetch-model` 时，自动下载约 64 MiB 的 [UVR-MDX-NET-Voc_FT.onnx](https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Voc_FT.onnx) 到用户主目录下的 `.vocaldesk/models`。模型参数可对照 [UVR 模型配置](https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/model_data.json) 中的条目 `77d07b2667ddf05b9e3175941b4454a0`。

补充说明：

- 也可提前在联网电脑上下载模型文件，手动放到项目的 `models/` 目录。程序先检查项目的 `models`，再检查用户主目录下的 `.vocaldesk/models`。
- 模型权重 SHA-256：`534b2070fcc7df514b13ef660dc8cbb328679c2374d04354a5c42bb14ecce111`。校验失败时程序会拒绝使用并提示移走损坏文件。
- 完成一次 `check_env.py --fetch-model --smoke` 或一次正常处理后，FFmpeg 与模型都已缓存到本机，之后可以断网处理。
- 可用环境变量 `VOCALDESK_HOME` 改变用户缓存根目录；`VOCALDESK_ENGINE` 可设为 `auto`、`ort` 或 `openvino`。
- 取消勾选「保留中间缓存」时，每次任务结束后自动清理临时音轨，保留模型。

## 使用指南

### 基本流程

1. 点击「选择文件」或直接把文件拖入窗口。支持常见音频与视频格式，程序通过 FFprobe 检测实际音轨。
2. 选择预设：**流行通用**（默认）、**网感歌手** 或 **自定义**。
3. 需要时打开「进阶效果」或「参考匹配」微调；需要保留中间文件时勾选「保留中间缓存」。
4. 点击「开始修音」。处理期间参数会被锁定，避免重复提交。
5. 完成后在右侧试听/预览，可复制成品路径、调用系统播放器或打开输出文件夹。

### 预设与自定义参数项

| 预设 | 风格 | 音准默认 |
| --- | --- | --- |
| 流行通用 | 自然通透，保留演唱的强弱起伏 | 十二平均律 · 70% |
| 网感歌手 | 突出咬字与光泽，适合耳机和短视频 | 十二平均律 · 70% |
| 自定义 | 人声靠前，轻混响，突出清亮的咬字与气息 | 十二平均律 · 65%，并启用六项进阶效果 |

- **切换自动保存**：在任意预设下调整基础滑块或进阶效果后，切换到其他预设再切回来，刚才的调整会原样保留。每个预设各自记住自己的参数，互不影响。
- **新建自定义参数项**：点击预设行右侧的「新建」，输入名称（最多 12 个字符），会把当前的基础参数和进阶效果保存为一个新的预设按钮并自动选中；之后可以继续调整，切换离开时自动保存。
- **删除自定义参数项**：选中自己新建的预设后点击「删除」并确认即可。内置的「流行通用」「网感歌手」「自定义」三个预设不可删除；删除当前自定义项后会自动回到「流行通用」。
- **恢复默认**：只重置当前选中的预设（自定义项回到创建时的参数），不影响其他预设。
- 音准（调性、主音、力度）属于歌曲级设置，切换预设时按原有规则保留；选「自定义」会载入 65% 十二平均律。
- 自定义参数项在当前运行期间有效，关闭程序后不会写入磁盘。

### 进阶效果（自定义预设）

| 进阶效果 | 自定义 | 处理逻辑和调整方法 |
| --- | ---: | --- |
| 高频激励 | 18% | 从 1.8～5.2 kHz 的声音生成高频泛音，强齿音时减少激励。若手机录音偏尖，先降至 5%～10%，再降低 11 kHz 增益。 |
| 动态 EQ | 40% | 判断 170～385 Hz 与 2.7～5.7 kHz 在人声中的占比，突出的频段才衰减。若声音突然变薄，先把力度降至 20%。 |
| 人声音量自动化 | 35% | 用邻近乐句的有效音量做参照，轻声略抬起、重声略压下。保留更多原始强弱变化时降低。 |
| 轻微饱和 | 10% | 用两倍采样率生成温和的非线性差值。原录音有破音时可关闭。 |
| 并行压缩 | 15% | 混入一条独立的 7∶1 强压缩人声。若气息声或底噪冒出来，降低该项。 |
| 伴奏动态避让 | 35% | 混响前的人声触发伴奏 1.5～4.8 kHz 的局部衰减。此预设最多约 2.1 dB。人声停下后逐渐恢复。 |

各项 0～100%，0% 关闭该项。点击「全部关闭」保留基础处理和音准设置，关闭六个进阶模块。点击「恢复默认」重新加载当前整套预设。原有两套预设的进阶模块默认均为 0%。

### 参考匹配

1. 顶部选择自己的演唱文件。选好基础预设，打开左侧「参考匹配」。
2. 默认目标是内置《元气夏天》。也可以点「选择参考文件」，选一首音色接近目标的歌曲或视频。原始文件和参考文件需要不同。请尽量使用主唱清楚、无大段纯音乐的素材。
3. 点击「分析并生成建议」。本机用同一个分离模型分析两个素材中的人声，使用内置目标时只需分析你的文件。分析不改动现有设置，也不会自动生成成品。
4. 对照「分析时」和「建议值」，决定是否点击「应用建议」。点击「撤销应用」可以回到分析时的参数。更换原始文件、目标、预设或手动调节基础音色和进阶效果后，旧建议会失效。
5. 确认参数后点击「开始修音」。参考曲不会混入成品。若希望调整混响、音高或伴奏响度，请在对应控件中单独设置。

**匹配原理与边界**。程序最多均匀抽取六段人声，每段约 5.2 秒。对你的样本先应用当前降噪、去齿音、EQ、压缩和进阶人声效果，再按 80 ms 分帧统计。用 500～1800 Hz 作相对基准，比较低中频、清晰度、空气感和短时音量起伏。每次三段 EQ 各最多调整 2 dB，压缩力度最多调整约 0.15，保留其余参数。音准、空间感及伴奏不参与匹配。建议值会受不同演唱者、音域、音节、分离质量和选段影响。该功能用于近似音色平衡，不能复制他人声线或原曲旋律。

内置目标只保存从《元气夏天》六个抽样窗口计算的统计量，有效片段合计约 30.08 秒，见 `vocaldesk/summer.json`，不含原曲音频。自选参考曲分析在本机临时目录解码，分析临时文件会在任务结束时清理。勾选「保留中间缓存」后，正式成品工作目录中的 `settings.json` 会记录本次实际使用的基础参数、音准和进阶参数。若开启避让，`06b-ducked.wav` 为处理后的独立伴奏，可与 `03-instrumental.wav` 对照。

### 怎样选择音准设置

| 场景 | 建议 |
| --- | --- |
| 不知道歌的调性 | 保留「十二平均律」，程序就近修到最近的半音。这种模式不需要选主音。 |
| 知道伴奏调性 | 选择「大调」或「自然小调」，再选主音。例如 A 小调选择「自然小调」和 A。卡拉 OK 伴奏移过调时，以实际伴奏为准。 |
| 想保留自然颤音和滑音 | 先尝试 50%～70%。想让稳定音更靠近目标，可提高到 80%～100%。 |
| 合唱、多人重叠、说唱或转调多 | 优先试十二平均律。出现误修时降低力度，或取消勾选「自动纠正跑调」。设为 0% 也会直接跳过音准修正。 |
| 对比音准修正前后 | 勾选「保留中间缓存」。处理后比较 `04-clean.wav` 和 `04b-tuned.wav`。关闭修正时不会生成后者。 |

音准修正只处理分离出的人声，伴奏保持原调。默认就近修正偏音，无法判断原曲旋律或识别唱错的完整音符。若唱成另一个准确的半音，十二平均律模式会保留它。指定调性时也可能误修临时变化音。建议用单人主唱录音，先试听再决定力度。原始录音已削波的部分无法靠限幅恢复。

### 界面分区

| 位置 | 控件和操作 |
| --- | --- |
| 顶部文件区 | 选择文件或拖入单个文件。显示路径、扩展名、可修改的输出目录和「保留中间缓存」。实际媒体类型、音轨编号、编码与采样率在开始后由 FFprobe 检测并写入日志。 |
| 左侧调校区 | 预设按钮（含「新建」「删除」自定义参数项）、参考匹配、六项进阶效果、恢复默认、九个音色滑块、自动纠正跑调开关、音阶、主音和修正力度。悬停查看范围与用途。底部实时显示压缩阈值、比例、补偿。 |
| 右侧成品区 | 音频显示成品波形，视频显示解码画面。支持播放、暂停、拖动定位、调用系统播放器、复制成品路径和打开目录。 |
| 右下任务区 | 开始、取消、步骤、总进度和带时间的日志。处理时锁定参数与文件选择，防止重复提交。关闭窗口会先询问是否取消。 |

## 项目结构

```text
VocalDesk-Fix/
├── main.py                    # 桌面程序入口（含 --infer-child 与 --self-test 模式）
├── check_env.py               # 环境自检、模型下载与真实推理冒烟测试
├── requirements.txt           # 主依赖（PyQt6、NumPy、SciPy、SoundFile、ONNX Runtime、static-ffmpeg）
├── requirements-fallback.txt  # 备用推理引擎（OpenVINO CPU）
├── VocalDesk.spec             # PyInstaller 打包配置
├── build_exe.bat              # Windows 一键打包为免安装 exe
├── repair.bat / install.bat   # Windows 一键安装、下载依赖与自检
├── start.bat                  # Windows 启动脚本（可拖入媒体文件）
├── start_compatible.bat       # 强制使用 OpenVINO 启动
├── diagnose.bat               # 生成 diagnostic.txt 环境诊断
├── Windows修复说明.txt        # Windows 启动 / DLL 问题排查
├── vocaldesk/
│   ├── gui.py / style.qss     # 主窗口与样式
│   ├── settings.py            # 参数范围、预设、模型来源与校验值
│   ├── pipeline.py            # 任务流水线与成品发布
│   ├── worker.py              # QThread 工作线程与信号
│   ├── media.py               # FFmpeg 探测、转码、封装与复检
│   ├── engine.py / infer_child.py  # 独立进程推理引擎（ONNX Runtime / OpenVINO）
│   ├── separate.py            # 模型下载校验与 MDX-Net 分块分离
│   ├── blocks.py / dsp.py     # 分段执行器与纯 DSP 函数
│   ├── pitch.py               # 基音检测、音阶匹配与 TD-PSOLA 合成
│   ├── studio.py              # 六项进阶效果
│   ├── reference.py / summer.json  # 参考音色分析、建议与内置统计量
│   └── player.py              # 内嵌播放器与波形绘制
├── tests/                     # unittest 自动化测试
├── docs/                      # 界面截图
├── bin/                       # 可选：手动放置 ffmpeg / ffprobe，优先级高于 static-ffmpeg
├── models/                    # 可选：手动放置 UVR-MDX-NET-Voc_FT.onnx
├── dist/VocalDesk/            # 完整版打包产物（不提交到仓库，见 build_exe.bat）
└── dist/VocalDesk-lite/       # 轻量版打包产物（不含 FFmpeg 与模型，见 build_exe.bat lite）
```

## 技术架构

**PyQt6** 提供原生桌面窗口、文件对话框、拖放、键盘操作和信号槽。Qt Multimedia 负责本地试听，不需要浏览器或本地 HTTP 服务。**ONNX Runtime CPU 或 OpenVINO CPU** 运行 MDX-Net 模型，普通电脑可用。**NumPy、SciPy 和 SoundFile** 负责时频运算、滤波、分块读写。**FFmpeg 与 FFprobe**（由 `static-ffmpeg` 提供）负责媒体探测、解码、重采样、封装和复检。

| 模块 | 责任与扩展点 |
| --- | --- |
| `main.py`、`vocaldesk/gui.py`、`style.qss` | 程序入口、主线程窗口和样式。提交时复制不可变参数快照。 |
| `vocaldesk/settings.py` | 范围、步长、预设、压缩参数函数、采样率、模型来源与校验值。 |
| `vocaldesk/worker.py` | QThread 执行任务。通过显式队列连接发送进度、完成、错误和取消信号。主线程执行界面更新。 |
| `vocaldesk/pipeline.py` | 串联全部步骤，管理每次独立工作目录，通过检查后才发布成品。可独立于 GUI 调用。 |
| `vocaldesk/media.py` | 探测流、读取 FFmpeg 进度、处理音画偏移、封装与回读。 |
| `vocaldesk/engine.py`、`infer_child.py` | 独立进程加载模型，使用本地匿名管道传递频谱，主引擎不可用时自动切换。 |
| `vocaldesk/separate.py` | 下载校验、时频变换、分块推理、重叠交叉淡化和残差伴奏。 |
| `vocaldesk/studio.py` | 六个进阶效果和双声道联动控制。 |
| `vocaldesk/reference.py`、`summer.json` | 分段人声分析、统计、推荐与内置参考数据。 |
| `vocaldesk/pitch.py` | YIN 基音检测、音符中心估计、音阶匹配和双声道同步 TD-PSOLA 合成。 |
| `vocaldesk/dsp.py`、`blocks.py` | 纯 DSP 函数及分段执行器。新增算法时可分别测试单个函数和整条处理链。 |
| `vocaldesk/player.py` | QMediaPlayer、QAudioOutput、QVideoSink、波形绘制和定位。 |
| `check_env.py`、`tests/` | 环境自检与自动化回归测试。 |

### 处理流程

1. **探测与提轨，0–8%**。忽略专辑封面，优先使用标记为默认的音轨和真实视频轨，否则选择同类首轨。将声音转换为 44,100 Hz、双声道、32 位浮点 WAV。视频保留在原文件中。
2. **人声分离，8–57%**。首次下载或读取本地模型，校验 SHA-256。以 7,680 点 FFT、1,024 点跳距、3,072 个频点、256 帧的双声道复数频谱推理。左右保留上下文，重叠区交叉淡化。人声估计乘以模型补偿 1.021。伴奏等于原轨减去估计人声，两个轨道相加能还原原轨。若人声中残留乐器声，过高的人声增益也会放大这些残留。
3. **高通、降噪与去齿音，57–61%**。二阶 Butterworth 高通先清除低频震动。按频带估计噪声底，使用平滑软掩码，避免突然截断尾音。检测 5–9 kHz 能量占比和绝对强度，仅对突出的齿音频带动态衰减。
4. **音准修正，61–68%**。每 10 ms 从人声估计一次基音，检测范围 65～1050 Hz，基准 A4 = 440 Hz。只处理通过周期性和能量筛选、长度至少 90 ms 的有声段。先平滑音符中心，计算与最近可用音符的差距，再按力度调整，在快速换音处减弱修正。十二平均律就近修正最多 50 音分，指定调内的单次目标偏移最多 100 音分。用时域基音同步叠加改变声带振动周期的排列，双声道使用相同时间映射，保留原采样率、总帧数和音画同步。为避免跨块相位重置，整轨共享基音标记，音频仍按 5 秒分块读写。
5. **均衡与动态，68–75%**。按设置执行音量自动化、静态 EQ、动态 EQ、主压缩与并行压缩，再处理饱和及激励。两个峰值滤波器调节浑浊和咬字，高架滤波器调节空气感。左右声道共用峰值检测与增益包络，减少声像摆动。
6. **短房间混响，75–78%**。对人声卷积合成的双声道房间响应。预延迟约 25 ms，衰减至 −60 dB 约 1 秒。湿声抑制低频轰鸣，干湿按比例线性相加。结尾按源音轨长度截齐，不给视频额外增加一秒。
7. **混音与峰值限制，78–85%**。若启用伴奏避让，先按混响前的人声音量调整伴奏中频。处理后人声乘以 `10^(人声增益dB/20)` 再加伴奏。最后通过双声道联动的 −1.0 dBFS 峰值限制器，前瞻约 5 ms，释放约 90 ms。前瞻通过读取未来采样实现，不延后输出。
8. **合成与复检，85–100%**。音频输出 24 位 PCM WAV。MP4、MOV 复制原视频流，搭配 AAC 256 kb/s。MKV 复制视频流，搭配 FLAC。其他可读取的视频尝试封装为 MKV。按原音画起点偏移合并，不使用 `-shortest` 裁掉较长的流。回读视频成品，检查音轨、画面编码、音画相对起点和音频长度。编码后若采样峰值超限，从无损母带降低电平后重编，最多共三次。各项通过后显示结果。

限制器以数字采样峰值 dBFS 为准，未进行过采样真峰值 dBTP 认证。进度按阶段分配，分离按模型块、DSP 按采样位置、转码按 FFmpeg 时间戳更新，不代表精确剩余时间。取消通过线程安全事件传递，当前 ONNX 推理块、探测或网络读取结束后才能响应。

## 参数参考

| 参数 | 范围 | 步长 | 流行通用 | 网感歌手 | 自定义 |
| --- | --- | --- | --- | --- | --- |
| HPF，Hz | 60～150 | 5 | 85 | 95 | 100 |
| 降噪 | 0～1 | 0.05 | 0.25 | 0.30 | 0.20 |
| 去齿音，5～9 kHz | 0～1 | 0.05 | 0.35 | 0.45 | 0.45 |
| 250 Hz 峰值，Q=1.4，dB | −6～+3 | 0.5 | −2.5 | −3.0 | −3.0 |
| 3.5 kHz 峰值，Q=1.0，dB | −3～+6 | 0.5 | +2.0 | +3.0 | +3.0 |
| 11 kHz 高架，dB | −3～+8 | 0.5 | +2.5 | +3.5 | +4.0 |
| 压缩力度 | 0～1 | 0.05 | 0.35 | 0.48 | 0.50 |
| 混响干湿比 | 0～0.40 | 0.01 | 0.08 | 0.13 | 0.06 |
| 人声相对伴奏，dB | −6～+6 | 0.5 | +1.5 | +2.5 | +2.0 |

「流行通用」默认选中。网感的 0.48 落在 0.45 与 0.50 之间，预设和恢复默认时数值显示与 DSP 都使用 0.48，滑块手柄停在最近刻度。手动操作压缩滑块后按 0.05 刻度取值，调其他滑块不会改变它。

压缩力度记作 c。阈值为 `−10 − 16c` dB，比例为 `(1.5 + 3c) : 1`，补偿为 `3c` dB，起音 15 ms，释放 120 ms。前两套预设分别为 −15.60 dB、2.55∶1、+1.05 dB 和 −17.68 dB、2.94∶1、+1.44 dB。自定义预设为 −18.00 dB、3.00∶1、+1.50 dB。按此映射，c 为 0 时仍有 1.5∶1 的压缩。

**调音建议**。声音偏薄时先把高通降低 5～10 Hz。齿音仍尖时先把 11 kHz 降低 0.5～1 dB，再逐档提高去齿音。出现水声或尾音断续时减小降噪。原录音已有明显混响时把混响设为 0。伴奏压住声音时逐次提高人声 0.5 dB，避免频繁触发限幅。

### 缓存与磁盘

分段推理与分块 DSP 限制内存增长，但中间 WAV 仍占磁盘。建议每分钟音频预留约 240 MB，视频还要留出一份成品画面的空间。针对歌曲长度的素材设计，超长节目可能达到普通 WAV 的单文件容量上限。

勾选「保留中间缓存」后会留下独立的 `VocalDesk-` 开头目录，包含参数快照 `settings.json`、原轨、人声、伴奏、各阶段 WAV 和 FFmpeg 日志。只导出一条主画面和一条处理后音轨；额外音轨、字幕、附件和章节不保证保留。异常时间戳或不兼容的编码封装组合可能触发失败，原文件不受影响。

## 常见问题

| 现象 | 检查与处理 |
| --- | --- |
| 找不到 ffmpeg 或 ffprobe | 正常情况下由 `static-ffmpeg` 自动下载。先确认已安装 `requirements.txt`（`pip show static-ffmpeg`），首次使用需要联网。下载失败时检查网络和代理，或手动下载静态发行包，把同一套 `ffmpeg` / `ffprobe` 放进 `bin/`。可用 `where.exe ffmpeg` 检查 PATH 中的版本。 |
| 安装报 No matching distribution 或 DLL load failed | 检查 64 位 Python 3.11/3.12，确认使用项目虚拟环境。按 [Windows修复说明.txt](Windows修复说明.txt) 检查或修复 Microsoft Visual C++ x64 运行库，运行 `repair.bat`。 |
| 下载超时、证书错误或模型校验失败 | 检查网络、系统时间和代理，手动下载模型放到 `models/`。PowerShell 用 `Get-FileHash .\models\UVR-MDX-NET-Voc_FT.onnx -Algorithm SHA256` 校验。移走损坏或同名错误文件。 |
| 显存不足、内存不足或分离较慢 | 本版固定使用 CPU，无需 CUDA 或独立显卡。若日志出现 CUDA，先确认使用全新的虚拟环境和 requirements 中的 CPU 版运行库。关闭其他程序、释放磁盘空间。可降低 `blocks.py` 的 `BLOCK` 到 5 秒减轻 DSP 内存占用。模型输入尺寸固定，避免随意缩短 FFT 帧数。 |
| 进度暂时不动 | 首次加载和一次模型推理需要时间。观察日志中的块编号。不要在按钮事件中直接调用 `run`，也不要在 UI 主线程执行 `wait` 或 `join`。 |
| 跨线程控件警告、窗口退出崩溃 | 新增处理步骤只调用 `report`。工作线程通过队列信号回主线程修改控件。保持对 Worker 的引用，收到 `finished` 后再释放，避免强制终止正在推理的线程。 |
| 没有匹配建议 | 检查顶部是否已经选择原始录音，参考文件是否有清晰人声。有效片段太短时先换一段完整主歌。当前值已接近目标或触及边界时，无需重复应用。 |
| 采样率不一致、声音变速或左右错位 | 保留提轨的 44,100 Hz 双声道设置。若替换算法，输入输出均须为相同帧数的二维数组，维度为采样帧数 × 2。不要直接覆盖缓存中的 stem。 |
| 视频无声、音画漂移或封装错误 | 先检查原文件默认音轨。程序在音画相对起点变化超过 60 ms、音轨长度变化超过 80 ms 或峰值超限时拒绝发布。勾选保留缓存，检查 `07-master.wav` 和 `ffmpeg.log`。变帧率素材应保留原时间戳，避免强制改帧率。 |
| 内嵌播放器无声、黑屏 | 检查系统输出设备和音量，点「系统播放器」交叉验证。原画直拷可能保留 Qt 在本机不支持的编解码格式。 |
| 写入失败、缓存未清理 | 选择有写权限的本地目录，检查可用空间，关闭正在占用文件的其他程序。只清理已结束任务的临时目录。 |
| 人声分离有串音或声音变薄 | 打开保留缓存，对比 `02-vocal.wav`、`03-instrumental.wav` 和 `07-master.wav`。先降低人声增益、降噪和空气感，避免强化分离伪影。 |
| 免安装版 exe 还需要联网吗 | 完整版不需要，FFmpeg 与模型已内置于 `bin/` 和 `models/`，断网也能处理。轻量版（`dist\VocalDesk-lite\`）首次运行需要联网下载 FFmpeg 与模型，下载完成后即可断网使用。 |
| 免安装版被杀毒软件拦截或启动稍慢 | 程序未做代码签名，PyInstaller 打包的程序偶尔会被安全软件误报，添加信任即可。首次启动需要解压运行时到内存，比后续启动慢几秒。 |

## 测试与二次开发

项目使用标准库 `unittest`。基础测试使用合成音视频，不下载权重，但需要 FFmpeg 可用（`PATH` 或 `bin/`）。开启完整测试会运行真实 ONNX 模型和 Qt 解码器，模型缺失时会联网获取。

```powershell
# Windows
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
$env:VOCALDESK_FULL = "1"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

```bash
# macOS / Linux
.venv/bin/python -m unittest discover -s tests -v
VOCALDESK_FULL=1 .venv/bin/python -m unittest discover -s tests -v
```

仓库共有 45 项测试。已在 Linux x86-64、Python 3.12、FFmpeg 7.1.6、Qt 离屏环境安装两个推理后端后执行全部测试；Windows 11 实机通过 `repair.bat` 自检，ONNX Runtime 与 OpenVINO 两个独立进程均能加载模型并完成真实推理。模拟 ONNX Runtime 导入失败后，备用进程完成了测试 MP4 的分离、修音和合成。

新增测试覆盖各进阶模块、旁通、参考统计、建议边界、撤销、界面预设、切换预设自动保存调整、自定义参数项的新建与删除，以及自选参考曲。独立频谱检查覆盖偏高和偏低、修正力度、不同调性、换音、颤音、静音、左右声道和分块衔接。验证了真实模型、两轨重建、分块边界、峰值、采样率、三种音频输入、三种视频封装的画面包哈希、音画起点、取消与界面播放帧。未在物理扬声器上做主观听评，合成素材也不能替代对真实演唱的主观评价。

### 二次开发提示

- 新增预设时，在 `vocaldesk/settings.py` 的 `PRESETS` 中加入 `Settings` 实例，并在 `DESCRIPTIONS` 和 `EFFECT_PRESETS` 中设置说明文字和进阶效果。
- 新增处理器时，让函数保持输入输出形状一致，在 `blocks.process` 插入 render 阶段并划分进度。
- 音准配置由 `settings.PitchSettings` 独立管理，目标音符与修正量在 `pitch.plan` 计算，可用 `tests/test_pitch.py` 验证调整。

## 开源协议与第三方组件

- 本项目源代码以 [MIT License](LICENSE) 发布。
- 人声分离模型 `UVR-MDX-NET-Voc_FT.onnx` 来自 UVR 社区公开模型仓库（[TRvlvr/model_repo](https://github.com/TRvlvr/model_repo)），**不随本仓库分发**，由程序在首次运行时下载。模型权重的使用与再分发受其原作者及训练数据集的许可约束，与本项目代码许可相互独立。
- **FFmpeg / FFprobe** 不随本仓库分发，由 [static-ffmpeg](https://pypi.org/project/static-ffmpeg/)（MIT 许可）在首次运行时从 [zackees/ffmpeg_bins](https://github.com/zackees/ffmpeg_bins) 下载 gyan.dev 的 FFmpeg 8.0 静态构建；其许可（LGPL/GPL，取决于构建方式）由使用者自行遵守。完整版免安装包内置的 FFmpeg 同样遵循该许可；轻量版免安装包不包含 FFmpeg，首次运行时下载。
- **Microsoft Visual C++ 运行库**（`MSVCP140.dll`、`MSVCP140_1.dll`、`VCRUNTIME140.dll`、`VCRUNTIME140_1.dll`）属于微软可再分发组件，免安装版将其随程序附带，目标机器无需单独安装。
- 其余依赖（PyQt6、NumPy、SciPy、SoundFile、ONNX Runtime、OpenVINO、static-ffmpeg）遵循各自的开源许可。
