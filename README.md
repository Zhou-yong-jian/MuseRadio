# MuseRadio

MuseRadio 是一个面向自然语言音乐需求的多模态个性化电台。它把 LLM 限定在意图理解层，把可解释、可评测的算法用于语义召回、个性化排序、反馈学习和播放序列规划。

当前仓库已经实现第一轮可运行垂直切片：

```text
自然语言 → 结构化 MusicIntent → 向量召回 → 个性化排序
        → 能量曲线序列规划 → Like/Skip/Complete → 画像更新 → 动态重排
```

完整阶段规划、验收标准和风险控制见 [PROJECT_PLAN.md](PROJECT_PLAN.md)。

## 已实现

- 中文/英文规则意图解析 fallback，支持情绪、流派、乐器、场景、避开项和能量曲线。
- 可替换的 `EmbeddingEncoder`、`VectorStore`、`IntentParser` 与 `MusicProvider` 端口。
- 内存向量检索和可持久化的本地/远程 Qdrant 向量检索。
- 零依赖哈希编码器用于快速开发；真实 Hugging Face CLAP 音频/文本编码器用于模型实验。
- 语义、长期画像、Session 画像和质量融合排序。
- 能量曲线、歌曲过渡、艺人重复和避开项约束的序列规划。
- Like、Skip、Complete、Listen 反馈通过 EMA 更新长期与短期画像。
- FastAPI 建台与反馈 API、CLI、样例 Catalog。
- Recall@K、MRR、nDCG、Coverage、Intra-list Diversity 指标。
- CLAP 离线 embedding 脚本及单元/API 测试。

样例 Catalog 只有元数据和虚拟音频路径，用于验证业务闭环，不包含音乐文件，也不代表真实 CLAP 效果。

## 环境

已在本机创建 Conda 环境 `museradio`（Python 3.11）。以后可这样激活：

```powershell
& 'C:\workspace\personal\anaconda3\Scripts\activate.ps1'
conda activate museradio
```

如果 PowerShell 执行策略阻止 `activate.ps1`，无需修改系统策略，直接运行环境内程序：

```powershell
& 'C:\Users\zyj\.conda\envs\museradio\python.exe' -m pytest -q
```

在其他机器复现：

```powershell
conda env create -f environment.yml
conda activate museradio
```

## 快速运行

完成环境与依赖安装后，可在项目根目录一键启动 API 和 Web：

```powershell
.\scripts\dev.ps1
```

脚本会加载 `.env`、解析本机 Conda/Node 运行时、把日志写入 `data/logs/`，并输出
`/v1/readiness` 集成预检结果。传入 `-OpenBrowser` 可在服务就绪后打开页面。按
`Ctrl+C` 会同时关闭两个服务。

也可以分别启动：

CLI：

```powershell
museradio "今晚写论文，想听安静的钢琴和轻电子，后面慢慢有精神" --length 6 --like-first
```

API：

```powershell
& 'C:\Users\zyj\.conda\envs\museradio\Scripts\uvicorn.exe' `
  museradio.api:app --reload `
  --reload-dir 'C:\workspace\personal\MuseRadio'
```

这条命令可从任意目录运行。默认 Catalog 根据项目代码位置解析，不依赖当前工作目录；`--reload-dir` 也确保只监视项目，而不是启动命令时所在的目录。

打开 `http://127.0.0.1:8000/docs` 查看交互式接口文档。

主要接口：

- `POST /v1/radio`：创建电台 Session。
- `POST /v1/sessions/{session_id}/feedback`：提交反馈并返回重排队列。
- `POST /v1/sessions/{session_id}/instructions`：用实时指令重做后续节目。
- `POST /v1/users/{user_id}/providers/netease/import`：从网易云喜欢列表初始化画像。
- `GET /v1/providers`：查看本地和网易云音乐源的配置与登录状态。
- `GET /v1/tracks/{track_id}/audio`：解析并返回本地或在线曲目音频。
- `GET /v1/speech/{filename}`：返回已生成并缓存的 DJ 串词音频。
- `GET /health`：健康检查。

两个请求中的 `length` 都表示返回队列包含多少首歌：创建电台时是初始队列长度；提交反馈时是重排后的后续队列长度。默认 8 首，允许 1–50 首。

`POST /v1/radio` 除传统 `queue` 外还会返回 `context`、结构化 `plan` 和混合
`playback_queue`。混合队列以 DJ 开场串词开始，并会在节目分段之间插入转场串词；前端在
串词结束后自动继续播放音乐。未配置 TTS 时使用浏览器语音作为降级，也可以点击播放键跳过串词。

## 在线 AI 电台能力

MuseRadio 可以在保留本地 FMA/CLAP 检索的同时接入用户自建、只读的网易云网关：

```powershell
$env:MUSERADIO_NETEASE_BASE_URL = 'http://127.0.0.1:3000'
$env:MUSERADIO_NETEASE_COOKIE = 'MUSIC_U=你的登录会话'
$env:MUSERADIO_NETEASE_LEVEL = 'standard'
```

适配器使用 `/login/status`、`/likelist`、`/song/detail`、`/cloudsearch`、
`/personal_fm` 和 `/song/url/v1` 形态的网关接口。MuseRadio 不实现平台签名、解锁或
批量下载；网关只能返回账号有权播放的内容。在线歌曲通过网易云召回后，由 MuseRadio
结合结构化口味、Session 反馈和新颖度重新排序，临时播放地址在播放前解析。同步账号时，
喜欢列表用于生成正向口味，播放历史只用于标记“听过”，不会被误当成喜欢；前端提供连接
状态和“同步喜欢与历史”入口。

可选的天气与 Claude 节目策划：

```powershell
$env:MUSERADIO_LATITUDE = '31.2304'
$env:MUSERADIO_LONGITUDE = '121.4737'
$env:MUSERADIO_LOCATION = '上海'
$env:MUSERADIO_ANTHROPIC_API_KEY = '你的 API Key'
$env:MUSERADIO_ANTHROPIC_MODEL = '账号可用的模型 ID'
```

未设置 Claude 时使用确定性的本地节目计划；天气通过 Open-Meteo 获取且失败时自动降级。
Claude 只生成开场串词和音乐分段计划，不直接指定歌曲或控制播放地址。

自定义 DJ 音色通过独立语音网关接入：

```powershell
$env:MUSERADIO_TTS_ENDPOINT = 'http://127.0.0.1:9880/v1/synthesize'
$env:MUSERADIO_TTS_VOICE_ID = 'authorized-dj-voice'
```

语音网关接收 `{"text": "...", "voice_id": "..."}`，返回音频字节或
`{"audio_url": "..."}`。只应使用自己拥有或获得明确授权的训练数据和音色。

## 使用真实 CLAP

默认 `MUSERADIO_ENCODER=hashing`，仅用于不下载模型也能调通全链路。真实数据必须使用同一个 CLAP 模型分别生成音频和文本向量，不能与哈希向量混用。

准备具有合法分析权限的音频和 Catalog 后：

```powershell
$env:MUSERADIO_ENCODER = 'clap'
$env:MUSERADIO_CATALOG = 'C:\workspace\personal\MuseRadio\data\catalog_with_embeddings.json'
$env:MUSERADIO_CLAP_MODEL = 'laion/clap-htsat-unfused'
$env:MUSERADIO_CLAP_DEVICE = 'cpu'
$env:MUSERADIO_CLAP_OFFLINE = '1'
uvicorn museradio.api:app
```

首次实例化会从 Hugging Face 下载 `laion/clap-htsat-unfused` 权重。CPU 可运行但批处理较慢；有 CUDA 时自动使用 GPU。

离线批量写出 CLAP 音频向量：

```powershell
python offline/build_clap_embeddings.py `
  datasets/fma/museradio_catalog.json `
  datasets/fma/clap_balanced_20.json `
  --limit 20 --balanced-by-genre --batch-size 2 --device cpu
```

首次运行会下载模型；下载完成后可追加 `--offline`，只使用本地缓存。每首成功结果会立即写入 `.jsonl` checkpoint，同一命令重跑会断点续传。失败歌曲写入单独的 failure log，不会中断整个任务。

对生成的真实 CLAP Catalog 进行多查询检索：

```powershell
python offline/search_clap.py `
  datasets/fma/clap_balanced_20.json `
  "calm electronic music for studying" `
  "energetic rock with distorted electric guitars" `
  "relaxing acoustic folk guitar" `
  --top-k 5 --device cpu --offline
```

20 首真实音频的首轮运行记录见 [CLAP smoke report](evaluation/clap_smoke/README.md)。
200 首分层样本的弱标签结果见
[CLAP 200-track baseline](evaluation/clap_weak_label/README.md)。FMA 流派只是粗粒度代理标签，
不是人工相关性真值，因此这些数字不能当作最终语义检索质量。
7,989 首有效音频的全量结果见
[CLAP full-catalog baseline](evaluation/clap_full/README.md)。

生成同样的弱标签评测报告：

```powershell
python offline/evaluate_genre_retrieval.py `
  datasets/fma/clap_balanced_200.json `
  --device cpu --offline `
  --output datasets/fma/genre_weak_label_report_200.json
```

## 使用 Qdrant

默认仍使用内存向量索引。启用本地持久化 Qdrant 不需要单独运行服务器：

先从带 embedding 的 Catalog 建立索引：

```powershell
python offline/build_qdrant_index.py `
  datasets/fma/clap_full_7995.json `
  datasets/qdrant_clap_full_7989 `
  --collection clap_full_7989
```

然后启动 API：

```powershell
$env:MUSERADIO_ENCODER = 'clap'
$env:MUSERADIO_CATALOG = 'C:\workspace\personal\MuseRadio\datasets\fma\clap_full_7995.json'
$env:MUSERADIO_CLAP_MODEL = 'laion/clap-htsat-unfused'
$env:MUSERADIO_CLAP_OFFLINE = '1'
$env:MUSERADIO_VECTOR_STORE = 'qdrant'
$env:MUSERADIO_QDRANT_PATH = 'C:\workspace\personal\MuseRadio\datasets\qdrant_clap_full_7989'
$env:MUSERADIO_QDRANT_COLLECTION = 'clap_full_7989'
uvicorn museradio.api:app
```

连接远程 Qdrant 时设置 `MUSERADIO_QDRANT_URL`，需要认证时再设置
`MUSERADIO_QDRANT_API_KEY`；设置 URL 后会忽略本地路径。一个集合只能保存同一维度的向量，
更换编码模型时应使用新的集合名。API 默认设置 `MUSERADIO_QDRANT_REUSE_EXISTING=1`：
当集合点数与 Catalog 一致时直接复用持久化索引，避免每次启动都重写全部向量。
需要强制刷新相同集合时将其设为 `0`。

## 持久化用户、Session 与反馈

默认状态存储仍是内存实现，适合测试和快速体验。设置 `MUSERADIO_DATABASE_URL` 后，API
会改用 SQLAlchemy 保存用户长期画像、Session 意图与短期画像、已播放曲目和原始反馈事件。
曲目向量仍由 Qdrant 管理；用户与 Session 向量只按主键读取，不需要 pgvector。

PostgreSQL 示例：

```powershell
$env:MUSERADIO_DATABASE_URL = `
  'postgresql+psycopg://museradio:change-me@127.0.0.1:5432/museradio'
alembic upgrade head
uvicorn museradio.api:app --reload
```

没有本地 PostgreSQL 时，可先用 SQLite 开发同一套持久化接口和迁移：

```powershell
$env:MUSERADIO_DATABASE_URL = `
  'sqlite+pysqlite:///E:/workspace/MuseRadio/data/museradio.sqlite3'
alembic upgrade head
uvicorn museradio.api:app --reload
```

生产和共享环境应始终执行 Alembic 迁移。`MUSERADIO_DATABASE_AUTO_CREATE=1` 只用于一次性
本地实验或测试，它会根据当前 ORM metadata 自动建表，不能替代迁移历史。

反馈请求支持可选的 `event_id`。客户端重试同一条 Like/Skip/Complete 时应复用该值，服务端
会将其作为幂等键，避免画像被重复更新。不传时仍兼容旧客户端，由服务端生成事件 ID。

## Web 播放器

播放器位于 `web/`，支持自然语言建台、真实 FMA 音频播放、DJ 开场和中场转场、进度拖动、
自动下一首、Like、Skip，以及反馈后的动态重排。

先按上面的 CLAP + Qdrant 环境变量启动 API：

```powershell
& 'C:\Users\JerryZhou\.conda\envs\museradio\Scripts\uvicorn.exe' `
  museradio.api:app --host 127.0.0.1 --port 8000 --env-file .env
```

另开一个 PowerShell 窗口启动前端：

```powershell
cd C:\workspace\personal\MuseRadio\web
corepack enable
corepack prepare pnpm@11.19.0 --activate
pnpm install
pnpm dev
```

打开 `http://localhost:3000`。后端音频接口支持浏览器 Range 请求；默认只允许
`localhost:3000` 和 `127.0.0.1:3000` 跨域访问。需要其他本地来源时，可用逗号分隔设置
`MUSERADIO_CORS_ORIGINS`。

## 测试

```powershell
pytest -q
ruff check .
```

当前已经完成 V0、V1 的 7,989 首真实 CLAP/Qdrant 工程闭环，以及 V2 的 Web 播放器、
用户/Session/反馈持久化端口、SQLAlchemy 实现和 Alembic 迁移。在此基础上已经加入在线
Provider、网易云喜欢列表冷启动、探索式推荐、时段/天气上下文、Claude 结构化节目计划、
DJ 串词混合队列、可替换 TTS、自定义音色边界、实时节目指令和可点击队列。真实网易云、
Claude 与声音模型的最终联调需要配置各自账号或服务凭证；推荐质量仍需补充人工相关性评测。

## FMA-small 数据导入

下载并解压官方 `fma_small.zip` 与 `fma_metadata.zip` 到 `datasets/fma/` 后运行：

```powershell
python offline/import_fma.py `
  --root datasets/fma `
  --output datasets/fma/museradio_catalog.json
```

导入器会流式解析 FMA 的多级 CSV 表头，只选择 `small` 子集，检查每首 MP3 是否存在，映射流派、标签和许可证，并默认排除缺失许可证的条目。生成的音频路径相对 Catalog 保存，换目录后仍可加载。`datasets/` 整体被 Git 忽略。

网络无法稳定访问官方归档时，也可以使用保留逐曲许可证信息的 Hugging Face Parquet
重打包版本。将 15 个 `train-*.parquet` 分片放到 `datasets/fma/` 后运行：

```powershell
pip install -e '.[data]'
python offline/import_fma_parquet.py `
  --root datasets/fma `
  --output datasets/fma/museradio_catalog.json
```

该导入器从内嵌音频路径恢复原始 FMA 曲目 ID，把 MP3 解包到 `datasets/fma/audio/`，
并映射流派、标签和具体许可证。已存在且大小一致的 MP3 会被复用，因此中断后可以重跑。
