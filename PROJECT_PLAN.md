# MuseRadio 项目计划

## 产品定位

MuseRadio 不是让大语言模型直接编歌单，而是一个可评测的多模态推荐系统：

`自然语言意图 → Audio/Text 语义召回 → 个性化排序 → 播放序列规划 → 反馈学习 → 动态重排`

AI 分析数据与商业播放服务严格解耦。模型只处理 FMA、Creative Commons 音乐或用户有权分析的本地音频；商业音乐未来只通过官方 Provider/SDK 播放。

## 路线图

| 阶段 | 交付物 | 验收标准 |
| --- | --- | --- |
| V0 核心闭环 | 领域模型、规则意图解析、开发向量编码、召回、排序、序列规划、反馈、CLI、测试 | 无外部服务也能端到端创建电台，反馈后结果变化 |
| V1 真实语义检索 | FMA-small 导入、CLAP 批处理、持久化向量索引、检索评测 | 合法音频可建索引；Recall@K/MRR 可复现 |
| V2 服务化 MVP | FastAPI、Qdrant、PostgreSQL、简单 React 播放器 | 自然语言建台、播放、Like/Skip、动态重排 |
| V3 在线电台 | 多 Provider、网易云候选召回、喜欢列表冷启动、在线播放解析 | 本地与在线曲目可混合重排；播放 URL 按需解析 |
| V4 AI DJ | 时段/天气上下文、结构化节目计划、DJ 串词、可替换 TTS | 无密钥可降级；有密钥可生成并播放自定义音色串词 |
| V5 实时与探索 | 实时指令、探索/利用策略、完整播放历史、前端队列交互 | 可控制陌生歌曲比例；指令只更新后续节目 |
| V6 个性化实验 | 长期画像、Session 画像、消融实验 | baseline/profile/session/planner 指标对比 |
| V7 增强（可选） | CLAP 微调或 MERT 特征融合（二选一） | 与基础 CLAP 公平对比并分析结果 |

## 当前进度（V3–V5 已具备可配置闭环）

- V0 核心闭环已经完成。
- FMA-small 共导入 7,995 首有许可证且音频存在的曲目。
- 已完成 7,989 首有效 FMA 音频的真实 CLAP 音频向量，512 维；6 个损坏文件已记录。
- 已生成 200 首和全量 Catalog 两组可复现的 FMA 流派弱标签检索基线。
- FastAPI 已通过真实 CLAP 文本查询连接 7,989 点本地持久化 Qdrant 并返回真实曲目。
- Qdrant 支持从 Catalog 一键重建，API 启动时可复用已持久化集合。
- 简单 Web 播放器已完成：自然语言建台、真实音频播放、Like/Skip/Complete 和动态重排。
- 用户、Session 与反馈已具备内存/SQLAlchemy 双实现、Alembic 迁移和反馈幂等控制。
- 多音乐源、网易云候选与喜欢列表导入、动态播放地址解析已经完成。
- 结构化口味、新颖度、探索指令和无音频向量在线歌曲反馈已经接入排序。
- 时段、Open-Meteo 天气、Claude 节目策划、本地 fallback 和混合播放队列已经完成。
- 自定义 TTS 网关、浏览器语音降级、实时指令和可点击 Web 队列已经完成。
- V1 工程闭环已完成，质量验收尚缺人工相关性评测；V2 尚需真实 PostgreSQL 部署验证。

## V0 已实现范围

- 统一 `Track`、`MusicIntent`、`FeedbackEvent`、`UserProfile` 实体。
- `EmbeddingEncoder` 与 `VectorStore` 均为端口；开发实现可在无 GPU 环境运行。
- `VectorStore` 已有内存和 Qdrant 两种实现，Qdrant 支持本地持久化及远程服务。
- 中文/英文规则解析器作为离线 fallback；未来 LLM 实现不改变业务层。
- 语义分数、长期偏好、Session 偏好和质量分数融合排序。
- 能量曲线、前后过渡、艺人重复惩罚的贪心序列规划。
- Like、Skip、Complete、Listen 通过 EMA 更新长期和 Session 向量。
- `MusicProvider` 抽象与本地实现；不包含逆向平台接口或音频下载。
- Recall@K、MRR、nDCG、Coverage、Diversity 评测函数。
- FastAPI 适配层和 JSON API 契约（安装 `api` extra 后启用）。

## 产品边界

- 不在 MuseRadio 内实现商业平台签名破解、灰色歌曲解锁或批量下载。
- AI DJ 是推荐系统之上的编排层；LLM 不直接生成或信任播放地址。
- 声音克隆仅接入用户自有或明确授权的音色服务和训练数据。
- 暂不做社交、音乐生成和强化学习。

## 关键风险与对策

- **版权**：ML Catalog 与 Playback Provider 分离，记录音频许可来源。
- **冷启动**：语义召回优先；无画像时个性化分数为中性值。
- **模型/基础设施过重**：端口化设计，开发替身先验证算法闭环，再替换 CLAP/Qdrant。
- **评测失真**：FMA 用于 Demo，MusicCaps 用于检索，Last.fm 用于推荐，不强行拼表。
- **LLM 不稳定**：Schema 校验、规则 fallback、保存原始解析版本。
