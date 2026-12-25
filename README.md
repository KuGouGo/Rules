# Rules / Surge

本分支存放 Surge 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为 `.list` 规则集，可直接通过 `RULE-SET` 订阅。
- **IP 规则**：默认不附加 `no-resolve`，便于放在域名规则之后按 IP 兜底分流；如某条规则需跳过本地 DNS 解析（例如前置 `ip/private`），可在 `RULE-SET` 末尾自行附加 `,no-resolve`，或直接使用 Surge 内置 `RULE-SET,LAN,DIRECT,no-resolve`。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

```ini
[Rule]
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/domain/cn.list,DIRECT
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/ip/cn.list,DIRECT
```

## 产物清单

| 列表 | 条目数 |
| --- | ---: |
| domain/ai.list | 243 |
| domain/anthropic.list | 19 |
| domain/apple-apns.list | 2 |
| domain/apple-intelligence.list | 9 |
| domain/apple-music.list | 12 |
| domain/apple-tvplus.list | 8 |
| domain/apple.list | 1425 |
| domain/apple@cn.list | 304 |
| domain/bahamut.list | 5 |
| domain/bilibili.list | 53 |
| domain/bing.list | 34 |
| domain/cloudflare.list | 74 |
| domain/cn.list | 6333 |
| domain/cursor.list | 5 |
| domain/discord.list | 28 |
| domain/disney.list | 229 |
| domain/docker.list | 6 |
| domain/emby.list | 10 |
| domain/epicgames.list | 40 |
| domain/facebook.list | 394 |
| domain/fakeip-filter.list | 102 |
| domain/games-download.list | 491 |
| domain/games.list | 910 |
| domain/github-copilot.list | 5 |
| domain/github.list | 60 |
| domain/google-fcm.list | 12 |
| domain/google-gemini.list | 61 |
| domain/google.list | 809 |
| domain/google@cn.list | 93 |
| domain/hbo.list | 65 |
| domain/httpdns-cn.list | 49 |
| domain/icloud.list | 53 |
| domain/instagram.list | 72 |
| domain/jetbrains.list | 23 |
| domain/media.list | 2131 |
| domain/microsoft.list | 633 |
| domain/microsoft@cn.list | 189 |
| domain/netflix.list | 24 |
| domain/onedrive.list | 11 |
| domain/openai.list | 23 |
| domain/oracle.list | 16 |
| domain/paypal.list | 244 |
| domain/perplexity.list | 5 |
| domain/pixiv.list | 10 |
| domain/primevideo.list | 24 |
| domain/private.list | 132 |
| domain/proxy.list | 28901 |
| domain/proxy@cn.list | 591 |
| domain/reddit.list | 13 |
| domain/scholar.list | 465 |
| domain/speedtest.list | 20 |
| domain/spotify.list | 25 |
| domain/steam.list | 60 |
| domain/steam@cn.list | 17 |
| domain/telegram.list | 21 |
| domain/tiktok.list | 35 |
| domain/twitch.list | 35 |
| domain/twitter.list | 23 |
| domain/whatsapp.list | 11 |
| domain/xai.list | 5 |
| domain/youtube.list | 178 |
| ip/apple.list | 277 |
| ip/cloudflare.list | 22 |
| ip/cn.list | 9585 |
| ip/facebook.list | 127 |
| ip/google.list | 397 |
| ip/netflix.list | 122 |
| ip/private.list | 28 |
| ip/telegram.list | 13 |
| ip/twitter.list | 20 |

## 许可与来源

- 项目代码、文档与自维护规则采用 [MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)；完整项目说明与第三方来源列表见 [主 README 的许可与来源](https://github.com/KuGouGo/Rules/blob/main/README.md#许可与来源)。
- **数据来源与许可**：
  - 域名规则（`domain/*`）：[v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
  - 中国大陆 IP（`ip/cn`）：融合 [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)（MIT License）、[misakaio/chnroutes2](https://github.com/misakaio/chnroutes2)（CC BY-SA 4.0）、[ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks)（CC0-1.0），以及 [Clang.CN](https://ispip.clang.cn/)（许可未声明）与 [metowolf/iplist](https://github.com/metowolf/iplist)（许可未声明）。`ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享。
  - 服务 IP 与 ASN 过滤（`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`）：[iptoasn.com](https://iptoasn.com/)（PDDL v1.0）。
  - 官方静态网段：`ip/google`（[Google Official IP Ranges](https://support.google.com/a/answer/10026322)）、`ip/cloudflare`（[Cloudflare IP Ranges](https://www.cloudflare.com/ips/)）、`ip/telegram`（[Telegram CIDR](https://core.telegram.org/resources/cidr.txt)）。
