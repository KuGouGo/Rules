# Rules / mihomo

本分支存放 mihomo 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为官方编译生成的 `.mrs` 二进制规则集。
- **规则覆盖说明**：`behavior: domain` 的 `.mrs` 格式不包含 `DOMAIN-KEYWORD` 与无法有限展开或转换为通配符的 `DOMAIN-REGEX` 规则。
- **订阅方式**：在 `rule-providers` 中将 `format` 设为 `mrs`，域名规则使用 `behavior: domain`，IP 规则使用 `behavior: ipcidr`。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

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

## 产物清单

| 列表 | 条目数 |
| --- | ---: |
| domain/ai.mrs | 243 |
| domain/anthropic.mrs | 19 |
| domain/apple-apns.mrs | 2 |
| domain/apple-intelligence.mrs | 9 |
| domain/apple-music.mrs | 12 |
| domain/apple-tvplus.mrs | 8 |
| domain/apple.mrs | 1425 |
| domain/apple@cn.mrs | 304 |
| domain/bahamut.mrs | 5 |
| domain/bilibili.mrs | 53 |
| domain/bing.mrs | 34 |
| domain/cloudflare.mrs | 74 |
| domain/cn.mrs | 6333 |
| domain/cursor.mrs | 5 |
| domain/discord.mrs | 28 |
| domain/disney.mrs | 229 |
| domain/docker.mrs | 6 |
| domain/emby.mrs | 9 |
| domain/epicgames.mrs | 40 |
| domain/facebook.mrs | 394 |
| domain/fakeip-filter.mrs | 105 |
| domain/games-download.mrs | 491 |
| domain/games.mrs | 910 |
| domain/github-copilot.mrs | 5 |
| domain/github.mrs | 60 |
| domain/google-fcm.mrs | 12 |
| domain/google-gemini.mrs | 61 |
| domain/google.mrs | 809 |
| domain/google@cn.mrs | 93 |
| domain/hbo.mrs | 65 |
| domain/httpdns-cn.mrs | 49 |
| domain/icloud.mrs | 53 |
| domain/instagram.mrs | 72 |
| domain/jetbrains.mrs | 23 |
| domain/media.mrs | 2131 |
| domain/microsoft.mrs | 633 |
| domain/microsoft@cn.mrs | 189 |
| domain/netflix.mrs | 24 |
| domain/onedrive.mrs | 11 |
| domain/openai.mrs | 23 |
| domain/oracle.mrs | 16 |
| domain/paypal.mrs | 244 |
| domain/perplexity.mrs | 5 |
| domain/pixiv.mrs | 10 |
| domain/primevideo.mrs | 24 |
| domain/private.mrs | 132 |
| domain/proxy.mrs | 28901 |
| domain/proxy@cn.mrs | 591 |
| domain/reddit.mrs | 13 |
| domain/scholar.mrs | 465 |
| domain/speedtest.mrs | 20 |
| domain/spotify.mrs | 25 |
| domain/steam.mrs | 60 |
| domain/steam@cn.mrs | 17 |
| domain/telegram.mrs | 21 |
| domain/tiktok.mrs | 35 |
| domain/twitch.mrs | 35 |
| domain/twitter.mrs | 23 |
| domain/whatsapp.mrs | 11 |
| domain/xai.mrs | 5 |
| domain/youtube.mrs | 178 |
| ip/apple.mrs | 277 |
| ip/cloudflare.mrs | 22 |
| ip/cn.mrs | 9585 |
| ip/facebook.mrs | 127 |
| ip/google.mrs | 397 |
| ip/netflix.mrs | 122 |
| ip/private.mrs | 28 |
| ip/telegram.mrs | 13 |
| ip/twitter.mrs | 20 |

## 许可与来源

- 项目代码、文档与自维护规则采用 [MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)；完整项目说明与第三方来源列表见 [主 README 的许可与来源](https://github.com/KuGouGo/Rules/blob/main/README.md#许可与来源)。
- **数据来源与许可**：
  - 域名规则（`domain/*`）：[v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
  - 中国大陆 IP（`ip/cn`）：融合 [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)（MIT License）、[misakaio/chnroutes2](https://github.com/misakaio/chnroutes2)（CC BY-SA 4.0）、[ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks)（CC0-1.0），以及 [Clang.CN](https://ispip.clang.cn/)（许可未声明）与 [metowolf/iplist](https://github.com/metowolf/iplist)（许可未声明）。`ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享。
  - 服务 IP 与 ASN 过滤（`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`）：[iptoasn.com](https://iptoasn.com/)（PDDL v1.0）。
  - 官方静态网段：`ip/google`（[Google Official IP Ranges](https://support.google.com/a/answer/10026322)）、`ip/cloudflare`（[Cloudflare IP Ranges](https://www.cloudflare.com/ips/)）、`ip/telegram`（[Telegram CIDR](https://core.telegram.org/resources/cidr.txt)）。
