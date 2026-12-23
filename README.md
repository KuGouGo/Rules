# Rules

<p align="center">
  <a href="https://github.com/KuGouGo/Rules/actions/workflows/build.yml"><img alt="Sync Rules" src="https://github.com/KuGouGo/Rules/actions/workflows/build.yml/badge.svg?branch=main"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Surge%20%7C%20Quantumult%20X%20%7C%20Egern%20%7C%20sing--box%20%7C%20mihomo-2f6f6f">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-blue">
</p>

每日自动更新的多平台分流规则集，支持 **Surge**、**Quantumult X**、**Egern**、**sing-box** 和 **mihomo**。

> 请从下方对应的客户端分支订阅规则，各分支的 `README.md` 均提供完整的文件列表与实时条目数。

## 订阅指南

| 客户端 | 订阅分支 | 格式 |
| --- | --- | --- |
| Surge | [`surge`](https://github.com/KuGouGo/Rules/tree/surge) | `.list` |
| Quantumult X | [`quanx`](https://github.com/KuGouGo/Rules/tree/quanx) | `.list` |
| Egern | [`egern`](https://github.com/KuGouGo/Rules/tree/egern) | `.yaml` |
| sing-box | [`sing-box`](https://github.com/KuGouGo/Rules/tree/sing-box) | `.srs` |
| mihomo | [`mihomo`](https://github.com/KuGouGo/Rules/tree/mihomo) | `.mrs` |

订阅地址格式：

```text
https://raw.githubusercontent.com/KuGouGo/Rules/{分支}/{domain|ip}/{名称}.{后缀}
```

<details>
<summary>查看各客户端配置示例</summary>

**Surge**

```ini
[Rule]
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/domain/cn.list,DIRECT
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/ip/cn.list,DIRECT
```

**Quantumult X**

```ini
[filter_remote]
https://raw.githubusercontent.com/KuGouGo/Rules/quanx/domain/cn.list, tag=CN-DOMAIN, force-policy=direct, enabled=true
https://raw.githubusercontent.com/KuGouGo/Rules/quanx/ip/cn.list, tag=CN-IP, force-policy=direct, enabled=true
```

**Egern**

```yaml
rules:
  - rule_set:
      match: "https://raw.githubusercontent.com/KuGouGo/Rules/egern/domain/cn.yaml"
      policy: DIRECT
  - rule_set:
      match: "https://raw.githubusercontent.com/KuGouGo/Rules/egern/ip/cn.yaml"
      policy: DIRECT
```

**sing-box**

```json
{
  "route": {
    "rule_set": [
      { "tag": "cn", "type": "remote", "format": "binary", "url": "https://raw.githubusercontent.com/KuGouGo/Rules/sing-box/domain/cn.srs" },
      { "tag": "cn-ip", "type": "remote", "format": "binary", "url": "https://raw.githubusercontent.com/KuGouGo/Rules/sing-box/ip/cn.srs" }
    ]
  }
}
```

**mihomo**

```yaml
rule-providers:
  cn:
    type: http
    behavior: domain
    format: mrs
    url: https://raw.githubusercontent.com/KuGouGo/Rules/mihomo/domain/cn.mrs
    interval: 86400
  cn-ip:
    type: http
    behavior: ipcidr
    format: mrs
    url: https://raw.githubusercontent.com/KuGouGo/Rules/mihomo/ip/cn.mrs
    interval: 86400
```

</details>

## 规则说明

> 除专门用于拦截的 `domain/httpdns-cn` 外，其余域名规则均已剔除广告与统计域名，避免广告流量误走代理。

### 1. 基础规则

| 规则 | 说明 | 建议策略 |
| --- | --- | --- |
| `domain/cn` | 中国大陆常见网站与服务域名 | 直连 |
| `domain/proxy` | 境外常见网站与服务域名总集 | 代理 |
| `domain/proxy@cn` | 境外服务设在国内的可直连域名（不含已在 `domain/cn` 中的条目） | 直连（置于 `domain/proxy` 之前） |
| `domain/private` | 局域网、本机与路由器等内网域名 | 直连 |
| `domain/fakeip-filter` | Fake-IP 跳过列表（局域网设备、系统时间同步、网络检测、游戏语音及本地登录回调域名） | Fake-IP 过滤 / 直连 |
| `ip/cn` | 中国大陆 IPv4 / IPv6 地址段。融合多源国内运营商路由并补齐云上贵州等大陆落地网段，同时排除中资云厂商海外机房 IP，避免香港、新加坡等境外节点误判为直连 | 直连 |
| `ip/private` | 局域网、本机环回与保留内网 IP 地址段 | 直连 |

> **Fake-IP 说明**：mihomo（`fake-ip-filter` rule-provider）与 sing-box DNS 规则可直接订阅 `domain/fakeip-filter` 返回真实 IP；Surge 中 `RULE-SET` 仅作用于分流，跳过 Fake-IP 解析仍需在 `[General]` 中配置 `always-real-ip`。Surge 与 Quantumult X 的通配符降级规则中 `*` 可跨点号匹配，会略微放宽单段正则范围（适用于 Fake-IP 过滤场景）。

### 2. 场景分类规则

| 规则 | 说明 | 建议策略与位置 |
| --- | --- | --- |
| `domain/ai` | 海外主流 AI 与大模型平台（OpenAI、Claude、Gemini、Grok、Perplexity、Cursor、Poe 等，不含国内 AI） | 代理（AI 专用节点） |
| `domain/media` | 海外综合流媒体、影视、音乐与娱乐平台合集 | 代理（置于 `netflix`、`youtube` 等独立流媒体规则**之后**作为兜底） |
| `domain/games` | 海外主机、PC 与手游平台（PlayStation、Xbox、Nintendo、Roblox、EA、暴雪、拳头、育碧等） | 代理（置于 `games-download` 与 `steam@cn` **之后**） |
| `domain/games-download` | 主流游戏平台客户端与更新包下载域名（Steam、Epic、PlayStation、Xbox、暴雪、EA 等，不含商店与登录页） | **直连（建议放在游戏规则最前面）**，跑满本地宽带且省流量 |
| `domain/scholar` | 国际学术文献与科研数据库合集（IEEE、Springer、Elsevier、arXiv 等） | 代理（高校校园网可设直连，校外走代理） |

### 3. 常用独立服务规则

以下服务建议单独放在对应大厂或基础地理规则**之前**，避免被更宽泛的规则提前命中：

| 规则 | 说明 | 建议策略与位置 |
| --- | --- | --- |
| `domain/bilibili` | 哔哩哔哩完整域名（主站、客户端、视频及港澳台/东南亚相关域名） | 独立分组（日常直连，看港澳台番剧切港台节点；置于 `domain/cn` **之前**） |
| `domain/httpdns-cn` | 国内主流 App HTTPDNS 接口域名（阿里、腾讯、百度、字节等） | 按需 `REJECT` 拦截（置于最前，防止国内 App 绕过域名/Fake-IP 分流） |
| `domain/apple-music` | Apple Music 流媒体音乐域名 | 代理（跨区订阅节点；置于 `apple` 系列规则**之前**） |
| `domain/apple-tvplus` | Apple TV+ 影视服务与视频流域名 | 代理（解锁地区节点；置于 `apple` 系列规则**之前**） |
| `domain/apple-intelligence` | Apple Intelligence 与 Siri 云端推理相关域名 | 代理（支持地区节点；置于 `apple` **之前**） |
| `domain/apple-apns` | Apple 系统消息推送域名 | 直连（置于 `apple` **之前**） |
| `domain/github-copilot` | GitHub Copilot 代码补全与工作区域名 | 代理（低延迟节点；置于 `github`、`microsoft` **之前**） |
| `domain/onedrive` | 微软 OneDrive 个人云盘域名 | 按需直连或代理（置于 `microsoft` **之前**） |
| `domain/bing` | 微软必应搜索域名，固定海外节点可避免跳转国内版 | 代理（置于 `microsoft` 系列规则**之前**） |
| `domain/google-fcm` | Google 消息推送（FCM）域名，单独直连或固定节点可减少安卓推送断连 | 直连或稳定节点（置于 `google` 系列规则**之前**） |
| `domain/google-gemini` | Google Gemini 相关服务域名 | 代理（AI 节点；置于 `google` **之前**） |
| `domain/apple@cn`、`google@cn`、`microsoft@cn`、`steam@cn` | 对应平台在国内可直连的服务与下载子集 | 直连（置于对应主规则**之前**） |

其他已发布的独立服务域名规则：

- **AI 平台**：`anthropic`、`openai`、`xai`、`cursor`、`perplexity`
- **常用生态与工具**：`apple`、`icloud`、`google`、`microsoft`、`github`、`docker`、`jetbrains`、`cloudflare`、`oracle`、`paypal`、`speedtest`
- **影音娱乐**：`youtube`、`netflix`、`disney`、`primevideo`、`hbo`、`spotify`、`tiktok`、`twitch`、`pixiv`、`bahamut`、`emby`
- **社交与游戏**：`telegram`、`discord`、`twitter`、`facebook`、`instagram`、`whatsapp`、`reddit`、`steam`、`epicgames`

### 4. 服务专用 IP 规则

部分应用的语音通话或客户端连接会直接访问 IP 而不经过域名，搭配以下规则可补全分流（Egern 规则默认不触发额外 DNS 解析；Surge 如需跳过解析可在外层 `RULE-SET` 附加 `,no-resolve`）：

| 规则 | 说明 |
| --- | --- |
| `ip/telegram` | Telegram 消息、媒体与语音通话直连 IP |
| `ip/netflix` | Netflix 视频流与 `fast.com` 测速 IP |
| `ip/facebook` | Facebook、Instagram、Messenger 及 WhatsApp 语音/视频通话 IP |
| `ip/twitter` | X（Twitter）客户端与媒体连接 IP |
| `ip/google` | Google 官方第一方核心服务 IP（基于官方 `goog.json` 剔除 GCP 第三方客户云主机段） |
| `ip/apple` | Apple 海外核心服务 IP（已剔除云上贵州等大陆直连网段，可安全置于 ip/cn 之前） |
| `ip/cloudflare` | Cloudflare 官方节点 IP（因大量国内外网站共用 Cloudflare，仅建议有特定路由需求时按需使用，勿盲目全局代理） |

### 5. 推荐分流顺序

> 原则：越精细的特例和国内直连子集越靠前，大厂、场景兜底与地理规则依次靠后，最后放置 IP 规则与兜底策略。

```text
1. 局域网与私有地址（及可选拦截）：domain/private、ip/private（直连）；domain/httpdns-cn（按需 REJECT）
2. 游戏大文件下载：domain/games-download（直连）
3. 细分独立服务：domain/apple-music、domain/apple-tvplus、domain/apple-intelligence、domain/apple-apns、
                domain/github-copilot、domain/google-gemini、domain/google-fcm、domain/onedrive、domain/bing
4. 大厂国内直连子集：domain/apple@cn、domain/google@cn、domain/microsoft@cn、domain/steam@cn（直连）
5. 按需切换服务：domain/bilibili（独立分组，默认直连，看港澳台番剧切港台节点）、domain/scholar（校内直连 / 校外代理）
6. 独立境外服务：domain/openai、domain/anthropic、domain/cursor、domain/perplexity、domain/docker、domain/jetbrains、
                domain/netflix、domain/youtube、domain/twitch、domain/pixiv、domain/telegram、
                domain/apple、domain/google、domain/microsoft、domain/steam 等
7. 场景兜底分类：domain/ai、domain/games、domain/media
8. 地理域名分流：domain/proxy@cn（直连）→ domain/proxy（代理）→ domain/cn（直连）
9. IP 规则与兜底：ip/telegram、ip/netflix、ip/facebook、ip/twitter、ip/google、ip/apple（按需）→ ip/cn（直连）→ 兜底策略
```

## 开发与自动化

<details>
<summary>查看本地开发、构建命令与 CI 自动化说明</summary>

### 目录结构

- `rules/domain/`、`rules/ip/`：自维护自定义规则列表
- `config/`：上游源配置、发布策略、平台能力矩阵与分支 README 模板
- `scripts/`：同步、构建、校验、发布脚本与自动化测试

### 环境要求

- **Bash ≥ 5**（macOS 自带 Bash 3.2，请先 `brew install bash` 并确保其在 `PATH` 中位于 `/bin/bash` 之前）
- **Python ≥ 3.11**
- **Git ≥ 2.31**
- **shellcheck**（本地可选，CI 中强制；macOS 可通过 `brew install shellcheck` 安装）
- **ruff / mypy**（本地可选，CI 中强制；`make dev-tools` 会按 `pyproject.toml` 中 `dev` 依赖组的固定版本安装到 `.venv`）

### 常用命令

```bash
make dev-tools                 # 安装固定版本的 ruff 与 mypy 到 .venv
make lint                      # 运行 shell、Python（含 ruff / mypy）、配置与自定义规则检查
make test                      # 运行全部 shell 与 Python 单元测试
make validate                  # 运行 lint + test
make build-custom-rules        # 构建自定义规则（含二进制编译）
make build-custom-rules-text   # 仅构建自定义文本规则，不下载二进制编译器
make clean                     # 清理生成产物与临时目录
```

本地完整构建上游与自定义规则并校验产物：

```bash
./scripts/commands/sync-upstream.sh
./scripts/commands/build-custom-rules.sh
./scripts/commands/check-artifacts.sh
```

### 自动化机制

- **每日构建**：定时任务先以纯文本模式同步上游并计算输入指纹（构建代码树 + 规范化规则数据）。若与各发布分支提交信息中记录的 `[inputs …]` 一致，则跳过完整验证、编译与发布；手动触发和 push 始终完整构建。
- **依赖更新**：每日检查 sing-box / mihomo 编译器、GitHub Actions（自动跟随新大版本；配置 PAT 后连 `actions/checkout` 一并升级）与 ruff / mypy 的新版本，生成 PR 并触发完整验证，通过后自动合并。
- **失败告警**：定时同步或依赖更新失败时自动创建 `automation-failure` Issue，后续运行成功后自动关闭。

</details>

## 许可与来源

仓库代码、脚本、文档及自维护规则（[`rules/`](rules)）采用 [MIT License](LICENSE) 授权。其中 [`rules/ip/cloudflare.list`](rules/ip/cloudflare.list) 收录 [Cloudflare 官方公开 IP 范围](https://www.cloudflare.com/ips/)，[`rules/ip/telegram.list`](rules/ip/telegram.list) 收录 [Telegram 官方公开 CIDR](https://core.telegram.org/resources/cidr.txt) 及相关网络段。

生成的规则数据及其转换产物仍遵循各上游项目的版权与许可条款（其中 `ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享），如需二次分发请自行核实对应协议。

<details>
<summary>查看完整上游数据源与许可清单</summary>

| 规则类别 | 上游来源 | 说明与许可 |
| --- | --- | --- |
| 域名规则 (`domain/*`) | [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) | 社区维护的域名分流规则库（MIT License） |
| 中国大陆 IP (`ip/cn`) | [Clang.CN](https://ispip.clang.cn/) | [中国 IPv4/IPv6 合并列表](https://ispip.clang.cn/all_cn_ipv46.txt)与 [APNIC 分配基线](https://ispip.clang.cn/all_cn_ipv46_apnic.txt)（未找到许可声明） |
| 中国大陆 IP (`ip/cn`) | [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip) | 每日更新的中国运营商 IP 段（MIT License） |
| 中国大陆 IP (`ip/cn`) | [misakaio/chnroutes2](https://github.com/misakaio/chnroutes2) | 中国大陆路由 IP 段（CC-BY-SA-4.0） |
| 中国大陆 IP (`ip/cn`) | [metowolf/iplist](https://github.com/metowolf/iplist) | 中国内地 IPv4 补充列表（`data/special/china.txt`，未找到许可声明） |
| 中国大陆 IP (`ip/cn`) | [ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks) | 中国 IPv6 聚合列表（`country/cn/ipv6-aggregated.txt`，CC0-1.0） |
| Google 服务 IP (`ip/google`) | [Google Official IP Ranges](https://support.google.com/a/answer/10026322) | Google 官方公开网段（`goog.json` 剔除 GCP 客户段 `cloud.json`） |
| 服务 IP 与出海云过滤 (`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`) | [iptoasn.com](https://iptoasn.com/) | IP 与 ASN 归属数据库（PDDL v1.0） |

</details>
