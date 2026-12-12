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
| domain/ai.yaml | 220 |
| domain/anthropic.yaml | 19 |
| domain/apple-apns.yaml | 2 |
| domain/apple-intelligence.yaml | 9 |
| domain/apple-tvplus.yaml | 8 |
| domain/apple.yaml | 1425 |
| domain/apple@cn.yaml | 302 |
| domain/bahamut.yaml | 5 |
| domain/bilibili.yaml | 53 |
| domain/bing.yaml | 34 |
| domain/cloudflare.yaml | 74 |
| domain/cn.yaml | 6328 |
| domain/discord.yaml | 28 |
| domain/disney.yaml | 222 |
| domain/emby.yaml | 10 |
| domain/epicgames.yaml | 33 |
| domain/facebook.yaml | 394 |
| domain/fakeip-filter.yaml | 100 |
| domain/games-download.yaml | 491 |
| domain/games.yaml | 881 |
| domain/github.yaml | 60 |
| domain/google-fcm.yaml | 12 |
| domain/google-gemini.yaml | 50 |
| domain/google.yaml | 808 |
| domain/google@cn.yaml | 95 |
| domain/hbo.yaml | 65 |
| domain/icloud.yaml | 53 |
| domain/instagram.yaml | 72 |
| domain/media.yaml | 2097 |
| domain/microsoft.yaml | 633 |
| domain/microsoft@cn.yaml | 189 |
| domain/netflix.yaml | 28 |
| domain/onedrive.yaml | 11 |
| domain/openai.yaml | 23 |
| domain/oracle.yaml | 16 |
| domain/paypal.yaml | 244 |
| domain/primevideo.yaml | 24 |
| domain/private.yaml | 133 |
| domain/proxy.yaml | 24000 |
| domain/proxy@cn.yaml | 595 |
| domain/reddit.yaml | 12 |
| domain/speedtest.yaml | 20 |
| domain/spotify.yaml | 25 |
| domain/steam.yaml | 60 |
| domain/steam@cn.yaml | 17 |
| domain/telegram.yaml | 21 |
| domain/tiktok.yaml | 35 |
| domain/twitter.yaml | 23 |
| domain/whatsapp.yaml | 11 |
| domain/xai.yaml | 5 |
| domain/youtube.yaml | 177 |
| ip/apple.yaml | 21 |
| ip/cloudflare.yaml | 22 |
| ip/cn.yaml | 9031 |
| ip/facebook.yaml | 121 |
| ip/google.yaml | 1067 |
| ip/netflix.yaml | 122 |
| ip/private.yaml | 18 |
| ip/telegram.yaml | 13 |
| ip/twitter.yaml | 20 |

## 许可与来源

- 项目说明与许可范围见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- 域名规则包含或派生自 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
