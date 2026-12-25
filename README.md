# Rules / Egern

本分支存放 Egern 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为 `.yaml` 规则集，可直接通过 `rule_set` 订阅。
- **IP 规则**：默认启用 `no_resolve: true`，不会触发多余的本地 DNS 解析。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

```yaml
rules:
  - rule_set:
      match: "https://raw.githubusercontent.com/KuGouGo/Rules/egern/domain/cn.yaml"
      policy: DIRECT
  - rule_set:
      match: "https://raw.githubusercontent.com/KuGouGo/Rules/egern/ip/cn.yaml"
      policy: DIRECT
```

## 产物清单

| 列表 | 条目数 |
| --- | ---: |
| domain/ai.yaml | 244 |
| domain/anthropic.yaml | 19 |
| domain/apple-apns.yaml | 2 |
| domain/apple-intelligence.yaml | 9 |
| domain/apple-music.yaml | 12 |
| domain/apple-tvplus.yaml | 8 |
| domain/apple.yaml | 1425 |
| domain/apple@cn.yaml | 304 |
| domain/bahamut.yaml | 5 |
| domain/bilibili.yaml | 53 |
| domain/bing.yaml | 34 |
| domain/cloudflare.yaml | 74 |
| domain/cn.yaml | 6336 |
| domain/cursor.yaml | 5 |
| domain/discord.yaml | 28 |
| domain/disney.yaml | 222 |
| domain/docker.yaml | 6 |
| domain/emby.yaml | 10 |
| domain/epicgames.yaml | 33 |
| domain/facebook.yaml | 394 |
| domain/fakeip-filter.yaml | 105 |
| domain/games-download.yaml | 491 |
| domain/games.yaml | 903 |
| domain/github-copilot.yaml | 5 |
| domain/github.yaml | 60 |
| domain/google-fcm.yaml | 12 |
| domain/google-gemini.yaml | 61 |
| domain/google.yaml | 811 |
| domain/google@cn.yaml | 95 |
| domain/hbo.yaml | 65 |
| domain/httpdns-cn.yaml | 49 |
| domain/icloud.yaml | 53 |
| domain/instagram.yaml | 72 |
| domain/jetbrains.yaml | 23 |
| domain/media.yaml | 2123 |
| domain/microsoft.yaml | 633 |
| domain/microsoft@cn.yaml | 189 |
| domain/netflix.yaml | 28 |
| domain/onedrive.yaml | 11 |
| domain/openai.yaml | 24 |
| domain/oracle.yaml | 16 |
| domain/paypal.yaml | 244 |
| domain/perplexity.yaml | 5 |
| domain/pixiv.yaml | 10 |
| domain/primevideo.yaml | 24 |
| domain/private.yaml | 133 |
| domain/proxy.yaml | 24064 |
| domain/proxy@cn.yaml | 595 |
| domain/reddit.yaml | 13 |
| domain/scholar.yaml | 465 |
| domain/speedtest.yaml | 20 |
| domain/spotify.yaml | 25 |
| domain/steam.yaml | 60 |
| domain/steam@cn.yaml | 17 |
| domain/telegram.yaml | 21 |
| domain/tiktok.yaml | 35 |
| domain/twitch.yaml | 35 |
| domain/twitter.yaml | 23 |
| domain/whatsapp.yaml | 11 |
| domain/xai.yaml | 5 |
| domain/youtube.yaml | 178 |
| ip/apple.yaml | 277 |
| ip/cloudflare.yaml | 22 |
| ip/cn.yaml | 9585 |
| ip/facebook.yaml | 127 |
| ip/google.yaml | 397 |
| ip/netflix.yaml | 122 |
| ip/private.yaml | 28 |
| ip/telegram.yaml | 13 |
| ip/twitter.yaml | 20 |

## 许可与来源

- 项目代码、文档与自维护规则采用 [MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)；完整项目说明与第三方来源列表见 [主 README 的许可与来源](https://github.com/KuGouGo/Rules/blob/main/README.md#许可与来源)。
- **数据来源与许可**：
  - 域名规则（`domain/*`）：[v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
  - 中国大陆 IP（`ip/cn`）：融合 [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)（MIT License）、[misakaio/chnroutes2](https://github.com/misakaio/chnroutes2)（CC BY-SA 4.0）、[ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks)（CC0-1.0），以及 [Clang.CN](https://ispip.clang.cn/)（许可未声明）与 [metowolf/iplist](https://github.com/metowolf/iplist)（许可未声明）。`ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享。
  - 服务 IP 与 ASN 过滤（`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`）：[iptoasn.com](https://iptoasn.com/)（PDDL v1.0）。
  - 官方静态网段：`ip/google`（[Google Official IP Ranges](https://support.google.com/a/answer/10026322)）、`ip/cloudflare`（[Cloudflare IP Ranges](https://www.cloudflare.com/ips/)）、`ip/telegram`（[Telegram CIDR](https://core.telegram.org/resources/cidr.txt)）。
