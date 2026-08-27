# MuseRadio Web Player

本地 Web 播放器，通过 `http://127.0.0.1:8000` 连接 MuseRadio FastAPI。

## 功能

- 自然语言创建电台
- 展示规则解析后的情绪、流派、乐器、场景与能量曲线
- 播放真实 FMA 本地音频，支持进度拖动和自动下一首
- Like、Skip、Complete 反馈后获取动态重排队列
- 反馈请求携带稳定的幂等键，网络失败后重试不会重复更新画像
- 为浏览器保留本机匿名用户 ID，使同一设备上的长期画像可持续更新

## 本地开发

先启动根目录中的 MuseRadio API，再启动前端：

```powershell
corepack enable
corepack prepare pnpm@11.19.0 --activate
pnpm install
pnpm dev
```

打开 `http://localhost:3000`。生产构建和检查：

```powershell
pnpm lint
pnpm build
pnpm test
```

播放器目前是本地产品面：音频、模型和 Qdrant 均来自本机，不适合在没有公开后端的情况下单独部署。
