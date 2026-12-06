# Rules / mihomo

本分支存放 mihomo 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为官方编译生成的 `.mrs` 二进制规则集。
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
| domain/ai.mrs | 217 |
| domain/anthropic.mrs | 19 |
| domain/apple-apns.mrs | 2 |
| domain/apple-intelligence.mrs | 9 |
| domain/apple-tvplus.mrs | 8 |
| domain/apple.mrs | 1425 |
| domain/apple@cn.mrs | 302 |
| domain/bahamut.mrs | 5 |
| domain/bilibili.mrs | 53 |
| domain/bing.mrs | 34 |
| domain/cloudflare.mrs | 74 |
| domain/cn.mrs | 6326 |
| domain/discord.mrs | 28 |
| domain/disney.mrs | 221 |
| domain/emby.mrs | 9 |
| domain/epicgames.mrs | 30 |
| domain/facebook.mrs | 394 |
| domain/fakeip-filter.mrs | 100 |
| domain/games-download.mrs | 491 |
| domain/games.mrs | 878 |
| domain/github.mrs | 60 |
| domain/google-fcm.mrs | 12 |
| domain/google-gemini.mrs | 50 |
| domain/google.mrs | 806 |
| domain/google@cn.mrs | 93 |
| domain/hbo.mrs | 65 |
| domain/icloud.mrs | 53 |
| domain/instagram.mrs | 72 |
| domain/media.mrs | 2087 |
| domain/microsoft.mrs | 633 |
| domain/microsoft@cn.mrs | 189 |
| domain/netflix.mrs | 24 |
| domain/onedrive.mrs | 11 |
| domain/openai.mrs | 22 |
| domain/oracle.mrs | 16 |
| domain/paypal.mrs | 244 |
| domain/primevideo.mrs | 24 |
| domain/private.mrs | 132 |
| domain/proxy.mrs | 23847 |
| domain/proxy@cn.mrs | 590 |
| domain/reddit.mrs | 12 |
| domain/speedtest.mrs | 20 |
| domain/spotify.mrs | 25 |
| domain/steam.mrs | 60 |
| domain/steam@cn.mrs | 17 |
| domain/telegram.mrs | 21 |
| domain/tiktok.mrs | 35 |
| domain/twitter.mrs | 23 |
| domain/whatsapp.mrs | 11 |
| domain/xai.mrs | 5 |
| domain/youtube.mrs | 177 |
| ip/apple.mrs | 21 |
| ip/cloudflare.mrs | 22 |
| ip/cn.mrs | 9044 |
| ip/facebook.mrs | 121 |
| ip/google.mrs | 1067 |
| ip/netflix.mrs | 122 |
| ip/private.mrs | 18 |
| ip/telegram.mrs | 13 |
| ip/twitter.mrs | 20 |

## 许可与来源

- 项目说明与许可范围见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- 域名规则包含或派生自 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
