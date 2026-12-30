# VoTeaching · 让板书跟着讲解走

一套能在浏览器中离线播放的数学白板。讲到分式，笔尖先写分母，读到“分之”再画横线。讲到约分，白板会划掉相同的因子。拖回上一秒，板书、批注和语音一起回到那一步。

**[在线试听 12 月 25 日示范课](https://voteaching.netlify.app/)**　·　[下载离线包 · ZIP 约 30 MB](https://github.com/arisubluearchive0630-source/Learning_rebuilt/releases/download/v1.0.0/VoTeaching-Calculus-1225-v1.0.0.zip)　·　[发布说明](https://github.com/arisubluearchive0630-source/Learning_rebuilt/releases/tag/v1.0.0)　·　[部署教程](#部署教程)　·　[备课工作流](WORKFLOW.md)

# 白板工作台实机演示

![示范课第 4 帧，分子和分母中的 1+x 随讲解依次被划去](docs/reduction.png)

# 语音工作台实机演示，实际讲课时间与生成时间大约成1:1的关系

![语音工作台在 5060 移动端表现](docs/VoiceTable.png)

## 试听一节课

**[在线听课](https://voteaching.netlify.app/)**　点「开始试听」，或先用菜单选择起始步骤。再次点「课程目录」可跳转到其他步骤。手机建议横屏。

**离线听课**　下载上面的听课包，完整解压，用桌面 Chrome 或 Edge 打开 `白板.html`，点击「打开课程目录」，选择解压后的 **课程** 文件夹。如果浏览器阻止自动播放，点一下播放。无需安装 Python、CUDA 或模型。

- 这节课讲分部积分、假分式、部分分式和循环积分。全程 14 帧，52 段合成讲解，板书时间约 14 分 13 秒，另有换页倒计时。
- 第 4 帧看约分，第 8 帧看代入与消项，第 13 帧看右边的 −4I 如何变成左边的 +4I。可拖动进度、切换倍速或点「不理解？」暂停查看提示。
- 底栏的环境音模拟教室底噪和落笔摩擦声，可单独关闭。扬声器按钮同时静音语音和环境音。
- GitHub 自动生成的 Source code 压缩包只有源码和无声示例。有声课请下载带 `Calculus-1225` 的附件。单独导入 JSON 无法读取旁边的录音。

<details>
<summary>演示：展开看第 13 帧的移项过程</summary>

![原式保留在上方，负四倍 I 被圈出，移项时标记变为正四倍 I](docs/transpose.png)

</details>

## 部署教程

### 1. 只改播放器或预览课程

下载仓库源码或用 Git 克隆。双击 `白板.html` 即可运行，内置「换元法」和「小车」演示。KaTeX、字体和脚本随仓库提供。安装 [Node.js](https://nodejs.org/) 后可运行课程检查。

```powershell
git clone https://github.com/arisubluearchive0630-source/Learning_rebuilt.git
Set-Location Learning_rebuilt
node 检查课程.cjs 最小课程.json 换元积分.json 比例控制.json
```

### 2. 在 Windows 上配置配音环境

以下步骤仅供制作有声课。安装 [PowerShell 7](https://github.com/PowerShell/PowerShell/releases)、[uv](https://docs.astral.sh/uv/getting-started/installation/) 和支持 CUDA 12.8 的 NVIDIA 驱动。请在项目根目录运行，模型、环境和安装缓存建议预留至少 25 GB 可用空间。首次安装需要联网。

下列命令适用于全新目录。已有可用环境请跳过重建，避免同步时替换已安装的包。项目使用本仓库内经过适配的 `indextts` 源码。

```powershell
uv python install 3.10
uv sync --project IndexTTS2 --python 3.10 --frozen --no-install-project --no-install-package torch --no-install-package torchaudio
$py = '.\IndexTTS2\.venv\Scripts\python.exe'
uv pip install --python $py --no-deps torch==2.11.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python $py --no-deps --target .alignment/lib funasr==1.2.7 hydra-core==1.3.2 kaldiio==2.18.1 torch-complex==0.4.4 editdistance==0.8.1 jaconv==0.5.0 pypinyin==0.56.0
& $py -X utf8 -c "import torch,torchaudio; print(torch.__version__, torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')"
```

上游锁文件固定了 PyTorch 2.8，命令中单独安装本项目实测的 2.11 CUDA 版。后续用 `$py` 或启动脚本运行，避免直接执行不带排除参数的 `uv sync`。字级对齐只使用 FunASR 的时间戳模块，额外依赖放在 `.alignment/lib`。无需安装 Triton 或 FlashAttention。

### 3. 下载模型

在同一个 PowerShell 窗口执行。脚本只下载缺少的文件，自动将 MaskGCT 的文件名转换成工作台要求的名称。第二行只做离线文件检查。遇到网络中断可以重新运行第一行。

```powershell
& $py -X utf8 准备模型.py
& $py -X utf8 准备模型.py --check
```

| 下载来源 | 作用 | 本地位置 |
| --- | --- | --- |
| [IndexTTS-2](https://huggingface.co/IndexTeam/IndexTTS-2/tree/main) | 语音生成、分词器及特征 | `IndexTTS2/checkpoints_2/` |
| [W2V-BERT 2.0](https://huggingface.co/facebook/w2v-bert-2.0/tree/main) | 参考音特征 | `hf_cache/w2v-bert-2.0/` |
| [MaskGCT](https://huggingface.co/amphion/MaskGCT/tree/main/semantic_codec) | 语义编码 | `hf_cache/semantic_codec_model.safetensors` |
| [CAMPPlus](https://huggingface.co/funasr/campplus/tree/main) | 说话人特征 | `hf_cache/campplus_cn_common.bin` |
| [BigVGAN](https://huggingface.co/nvidia/bigvgan_v2_22khz_80band_256x/tree/main) | 声码器 | `hf_cache/bigvgan/` |
| [FunASR 时间戳预测](https://modelscope.cn/models/iic/speech_timestamp_prediction-v1-16k-offline) | CPU 逐字对齐 | `.alignment/model/` |

表中的 `hf_cache/` 均位于 `IndexTTS2/checkpoints_2/` 内。手动下载时按 [准备模型.py](准备模型.py) 中的文件清单放置，避免混用 IndexTTS 2.5 权重。检查器核对文件是否存在及主要权重的字节数，不验证模型内容。请使用可信上游来源。

### 4. 配置自己的参考音并试讲

创建 `IndexTTS2/试音/`，放入已获授权的清晰单人录音 `voice.wav`。可另放一份 `style.wav` 作为语气参考。只有音色参考时，每次生成都带上 `--style none`。示范课和源码均不提供原始参考音。

```powershell
pwsh -File ./启动语音工作台.ps1 --text "先看分子，再看分母。" --name 首次试讲 --style none --hold-seconds 5
```

在 `配音输出/首次试讲/` 查看 WAV。首次准备快速加载权重可以运行 `pwsh -File ./启动语音工作台.ps1 --build-cache --style none`。显存吃紧时先关闭其他占用显存的程序，CUDA Graph 不兼容时添加 `--no-accel`。

### 5. 制作并打包自己的课程

先按[备课工作流](WORKFLOW.md)写完整口述稿，保存在 `课程/示例课/示例课.json`。每页白板是一帧，把翻页前的全部讲解写在一条 `cues` 中。工作台按帧合成，每帧一份 WAV。

```powershell
$d = '课程/示例课'
$v1 = "$d/示例课.json"
$v2 = "$d/示例课_V2_完整版.json"
$check = './.agents/skills/voteaching/校验课程.py'
& $py -X utf8 $check --draft $v1
if ($LASTEXITCODE) { throw '请先修正讲稿' }
pwsh -File ./启动语音工作台.ps1 --course $v1 --style none --hold-seconds 5
```

**先听完整节课，再做动画。** 打开 `课程/示例课/audio_hide/示例课_整帧/示例课_完整讲课.wav`，按[听课记录示例](WORKFLOW.md#3-通听并记录讲解)逐句记录实际说法、强调和停顿。核对无误后，按记录补全 V1 公式和布局，运行整帧字级对齐。

```powershell
& $py -X utf8 语音对齐.py $v1 .alignment/示例课.json
```

在 `课程/示例课/动作.json` 中将 `name` 设为「完整版」。AI 通听后按[语义切分帧内讲解](WORKFLOW.md#4-ai-按语义切分帧内讲解)，写入 `segments`，为每段编排动作。编译器生成语义段时间轴，播放时全帧共用一份录音。

```powershell
& $py -X utf8 $check --source $v1 "$d/动作.json"
if ($LASTEXITCODE) { throw '请先修正动作源' }
& $py -X utf8 编译课程.py $v1 .alignment/示例课.json "$d/动作.json"
if ($LASTEXITCODE) { throw '编译失败' }
& $py -X utf8 $check --source $v1 $v2
```

[结构校验](WORKFLOW.md#json-结构校验)通过后，用白板「打开课程目录」有声回放整节课，确认板书和批注跟得上讲解后再打包。

```powershell
& $py -X utf8 打包听课.py $v2
```

成品在 `听课包/`。只改语义分界或板书时可复用录音和对齐缓存。讲稿、分帧或音色变化后请备份原课，再配音、通听并对齐。旧版逐句录音仍可播放。需要 Agent 协助备课时，请参阅 [VoTeaching 技能](.agents/skills/voteaching/SKILL.md)。

## 配置与性能

| 任务 | 所需环境 |
| --- | --- |
| 听课、暂停、倍速、环境音 | 普通电脑、现代桌面浏览器和音频输出设备。集显即可。 |
| 调整板书、重新编译、打包 | Python 3.10、Node.js，已有对齐缓存时无需运行模型。 |
| 重新估计字级时间 | 项目 Python 环境、FunASR 及时间戳模型。脚本使用 CPU。 |
| 批量生成语音 | 本项目实测环境为 Windows、PowerShell 7、Python 3.10、PyTorch 2.11.0+cu128、可运行该版本的 NVIDIA 驱动。优先使用支持 CUDA 的 NVIDIA 显卡，建议 8 GB 或更多显存。 |

### 配音实测与限制

- **实测基准** 为 RTX 5060 Laptop GPU 8 GB。历史试音中，低显存模式下整卡占用约 5.36 / 7.93 GB。这个数值包含当时的系统占用，不能据此保证 6 GB 显卡可用。8 GB 是已跑通的参考配置，尚未测定最低显存。其他程序占用、句长、参考音和缓存状态都会影响余量。
- **加速与等待**。工作台默认使用 cuda:0、FP16、PyTorch SDPA 和 CUDA Graph。首句有录图开销。原机曾测得模型初始化约 5.87 秒，迁移后一次加载约 9.11 秒，均不含完整生成过程。历史第二句耗时 10.07 秒，生成 10.46 秒录音。
- **旧版逐句配音实测** 取自一次完整配音的分段记录。52 段 synthesis_sec 合计 776.84 秒，录音合计 830.82 秒，实时率约 0.94。每分钟录音约用 56 秒生成。统计包含分段读写，未计入模型启动和最终拼接。板书时间轴含间隔，共 852.57 秒，另有翻页倒计时。整帧模式减少了工作台调用次数，IndexTTS2 内部仍可能拆分长文本，实际耗时需单独测量。
- **显存紧张** 时保留默认低显存模式，关闭其他占用显存较多的程序。若 CUDA Graph 不兼容，可传 `--no-accel` 回退常规推理。工作台也提供 `--device cpu`，整课速度及可用性尚未在纯 CPU 机器验证。没有针对 AMD、Intel 独显或 Apple GPU 的加速适配。
- **本机依赖**。本地制作目录约 12 GB，含模型、参考音与运行环境。开发机使用外部 Python 环境中的部分依赖，换电脑时请按上文重新安装。听课包没有这项依赖。
- 默认音色来自本地参考音，情绪使用语气参考 WAV。工作台关闭 QwenEmotion 文本情绪模型，未包含其独立权重。语音合成可能出现数学读法、停顿或音色偏差，需要试听。更换音色会触发参考特征重算。
- 字级时间来自 FunASR 的声学估计。相同录音重新运行也可能得到略有变化的边界，尤其注意英文缩写和密集的分式。短语内多个字形共用有限时长，个别复杂公式仍可能写得较快。动态变形由作者明确编排，程序不会自动判定数学等价性。

## 网页版自动部署

推送到 `main` 后，Netlify 自动运行 [构建脚本](web/build.py)，仅发布生成的 `public/`。播放器从当前提交构建，示范课固定取自 GitHub Releases 的 v1.0.0 附件。脚本核对 ZIP 的 SHA-256 和每段 WAV 的哈希，构建完成后网站独立提供音频。更新示范课时，先发布新的公开听课包，再更新脚本中的 URL 和 DIGEST。

## 发布新版本

在 GitHub 仓库打开 **Actions → 发布 VoTeaching → Run workflow**，选择 `main` 并填写版本号，例如 `v1.1.0`。工作流会把版本号写入 `version.txt` 和离线白板的版本标记，提交到 `main`，再为该提交创建标签和 Release。已有标签的版本号会被拒绝。

白板联网时会检查 GitHub 最新 Release。检测到版本差异后会显示发布说明和「前往 GitHub 更新」链接，用户可从 Release 下载新版。

发布说明列出上一个可追溯版本标签之后的提交，并附有完整历史 `COMMITS.md`，其中每条记录都链接到对应提交。每次发布还会附上由当前播放器和公开示范课录音组成的离线 ZIP，以及校验文件 `SHA256SUMS.txt`。工作流定义见 [release.yml](.github/workflows/release.yml)。

本地运行 `python web/build.py` 后，用 `python -m http.server 8080 --bind 127.0.0.1 --directory public` 预览，访问 `http://127.0.0.1:8080/`。如果已下载指定版本的听课包，可将 ZIP 文件路径作为构建脚本的第一个参数。无需在仓库中填写平台令牌。

## 本地资源与 Git

| 路径 | 用途 |
| --- | --- |
| 白板.html、katex/、公式书写.js、教师动作.js、动态推导.js、环境音.js | 离线播放和板书 |
| IndexTTS2/indextts/、IndexTTS2/checkpoints_2/ | 本地推理代码、主模型、声码器、语义模型和快速加载权重 |
| IndexTTS2/试音/、IndexTTS2/.hf-cache/ | 参考音和辅助缓存 |
| IndexTTS2/.venv/ | 制作环境 |
| .alignment/model/、.alignment/lib/ | FunASR 时间戳模型与依赖 |
| 配音输出/、听课包/ | 逐字表、试音结果、可复制的离线包 |

仓库默认只收录列出的源码、文档、播放器资源、公开演示和推理引擎源码。新建文件一般会被忽略，新增公开文件时请在 [.gitignore](.gitignore) 里按需放行。个人课程放入 `课程/`，不要直接在公开演示中填写私人内容。**备份制作环境时需另存录音、模型、课程和对齐缓存。**

发布前运行 `git status --short --untracked-files=all`，暂存后用 `git diff --cached --name-only` 和 `git diff --cached` 检查内容。忽略规则无法保护已跟踪文件，也不隐藏提交者姓名和邮箱，请核对 `git var GIT_AUTHOR_IDENT` 与 `git var GIT_COMMITTER_IDENT`。请避免强制添加资料或直接压缩整个工作目录上传。

## 许可与来源

VoTeaching 原创部分采用 [MITNC-1.0 · MIT + No Claude](LICENSE)，模板来自 [the-shop/mitnc v1.0](https://github.com/the-shop/mitnc/tree/v1.0)。[IndexTTS2](IndexTTS2/LICENSE)、[KaTeX](katex/LICENSE)、各模型和相关衍生内容保留各自条款。修改说明及上游声明见 [NOTICE.md](NOTICE.md)。
