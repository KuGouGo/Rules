# Rules / Quantumult X

本分支存放 Quantumult X 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为 `.list` 规则集，可直接填入 `[filter_remote]` 订阅。
- **策略指定**：请通过 `force-policy` 指定实际分流策略（如 `direct` 或代理策略组名）。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

```ini
[filter_remote]
https://raw.githubusercontent.com/KuGouGo/Rules/quanx/domain/cn.list, tag=CN-DOMAIN, force-policy=direct, enabled=true
https://raw.githubusercontent.com/KuGouGo/Rules/quanx/ip/cn.list, tag=CN-IP, force-policy=direct, enabled=true
```

## 产物清单

| 列表 | 条目数 |
| --- | ---: |
| domain/ai.list | 219 |
| domain/anthropic.list | 19 |
| domain/apple-apns.list | 2 |
| domain/apple-intelligence.list | 9 |
| domain/apple-tvplus.list | 8 |
| domain/apple.list | 1425 |
| domain/apple@cn.list | 302 |
| domain/bahamut.list | 5 |
| domain/bilibili.list | 53 |
| domain/bing.list | 34 |
| domain/cloudflare.list | 74 |
| domain/cn.list | 6325 |
| domain/discord.list | 28 |
| domain/disney.list | 221 |
| domain/emby.list | 10 |
| domain/epicgames.list | 30 |
| domain/facebook.list | 394 |
| domain/fakeip-filter.list | 66 |
| domain/games-download.list | 491 |
| domain/games.list | 878 |
| domain/github.list | 60 |
| domain/google-fcm.list | 12 |
| domain/google-gemini.list | 50 |
| domain/google.list | 806 |
| domain/google@cn.list | 93 |
| domain/hbo.list | 65 |
| domain/icloud.list | 53 |
| domain/instagram.list | 72 |
| domain/media.list | 2087 |
| domain/microsoft.list | 633 |
| domain/microsoft@cn.list | 189 |
| domain/netflix.list | 24 |
| domain/onedrive.list | 11 |
| domain/openai.list | 22 |
| domain/oracle.list | 16 |
| domain/paypal.list | 244 |
| domain/primevideo.list | 24 |
| domain/private.list | 132 |
| domain/proxy.list | 23849 |
| domain/proxy@cn.list | 590 |
| domain/reddit.list | 12 |
| domain/speedtest.list | 20 |
| domain/spotify.list | 25 |
| domain/steam.list | 60 |
| domain/steam@cn.list | 17 |
| domain/telegram.list | 21 |
| domain/tiktok.list | 35 |
| domain/twitter.list | 23 |
| domain/whatsapp.list | 11 |
| domain/xai.list | 5 |
| domain/youtube.list | 177 |
| ip/apple.list | 21 |
| ip/cloudflare.list | 22 |
| ip/cn.list | 9031 |
| ip/facebook.list | 121 |
| ip/google.list | 1067 |
| ip/netflix.list | 122 |
| ip/private.list | 18 |
| ip/telegram.list | 13 |
| ip/twitter.list | 20 |

## 许可与来源

- 项目说明与许可范围见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- 域名规则包含或派生自 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
