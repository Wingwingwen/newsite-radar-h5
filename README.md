# 新站雷达日报（静态 H5 + iOS Bark 推送）

零服务器成本、零第三方依赖的自动化新站监控方案：
- **每天自动抓取** [New Site Radar](https://newsiteradar.app/) 高分与已接支付新站 + 近 7 天暴涨热词（Rising Niches）
- **三层过滤 + 中文简介**：硬规则初筛（质量分/品类/黑名单词）→ 30 天域名去重 + 标题相似去重 → 自动生成中文项目介绍（免 Key 也能出中文；配了 `LLM_API_KEY` 则进一步生成 AI 切入点精评）
- **极简静态 H5 展示**：专为 iOS Safari 优化的清爽无图卡片流，默认展示中文介绍（可按需展开原文），支持「添加到主屏幕」、近 14 天历史回看、本机收藏/隐藏、Markdown 一键导出
- **iOS Bark 门铃**：每天更新完自动发 1 条 iOS 系统推送，点通知直接跳进你的 H5 页面

---

## 3 分钟上线步骤

### 1. 手机安装 Bark（iOS）
1. 在 App Store 搜索安装 **Bark**（免费开源）。
2. 打开 Bark，复制首页显示的推送地址里的 **Key**（形如 `https://api.day.app/你的Key/...` 中的 `你的Key`，也可以直接填整段 `https://api.day.app/你的Key`）。

### 2. 推送本目录到一个 GitHub 仓库并开启 Pages
把 `newsite-radar-h5` 作为独立仓库推送到 GitHub（公开或私有仓库均可；免费账号若想用 GitHub Pages 需设为 Public，或者用 **Cloudflare Pages** 绑定私有仓库，同样免费）：
- **GitHub Pages**：仓库 `Settings → Pages → Build and deployment` 选择 `Deploy from a branch`，分支选 `main`，目录选 `/docs`，保存后获得你的 H5 地址（如 `https://<用户名>.github.io/<仓库名>/`）。
- **Cloudflare Pages**（支持私有仓库）：连接仓库，构建命令留空，输出目录填 `docs`。

### 3. 配置 GitHub Secrets
进入仓库 `Settings → Secrets and variables → Actions → New repository secret`：

| Secret 名称 | 是否必填 | 说明 |
| :--- | :--- | :--- |
| `BARK_KEY` | **必填** | 你的 Bark Key（或完整 `https://api.day.app/你的Key`） |
| `SITE_URL` | **必填** | 你的 H5 访问地址（点击 Bark 通知后跳转的 URL） |
| `LLM_API_KEY` | 可选 | 填了就会自动启用 AI 中文精评与打分（兼容 OpenAI / DeepSeek / OpenRouter / Gemini OpenAI 接口） |
| `LLM_BASE_URL` | 可选 | 默认 `https://api.openai.com/v1`；用 DeepSeek 填 `https://api.deepseek.com/v1`，用 Gemini 填 `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_MODEL` | 可选 | 默认 `gpt-4o-mini`；可按需填 `deepseek-chat`、`gemini-2.5-flash` 等 |

配完后去仓库 `Actions → Daily New Site Radar → Run workflow` 手动点一次即可立刻测试收到 iOS 推送！之后每天北京时间 **09:00** 自动运行。

---

## 本地调试与自定义筛选

1. 修改 [`config.json`](config.json) 里的品类、质量分阈值、`boost_keywords`（关注词）、`exclude_keywords`（屏蔽词）和 `llm.user_focus`（你的个人关注方向）。
2. 本地跑一次抓取并预览 Bark 推送内容（不真正发推送）：
   ```bash
   python3 scripts/fetch_and_push.py --dry-run --ignore-seen
   ```
3. 本地预览 H5 页面：
   ```bash
   python3 -m http.server 8080 --directory docs
   # 浏览器打开 http://localhost:8080
   ```
4. 本地实测一次 Bark 推送：
   ```bash
   BARK_KEY="你的Key" SITE_URL="https://你的h5地址" python3 scripts/fetch_and_push.py --push-only
   ```
