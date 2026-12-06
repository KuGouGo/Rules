# Rules / sing-box

本分支存放 sing-box 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为官方编译生成的 `.srs` 二进制规则集。
- **订阅方式**：在 `route.rule_set` 中将 `type` 设为 `remote`、`format` 设为 `binary` 即可直接引用。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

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

## 产物清单

| 列表 | 条目数 |
| --- | ---: |
| domain/ai.srs | 218 |
| domain/anthropic.srs | 19 |
| domain/apple-apns.srs | 2 |
| domain/apple-intelligence.srs | 9 |
| domain/apple-tvplus.srs | 8 |
| domain/apple.srs | 1425 |
| domain/apple@cn.srs | 302 |
| domain/bahamut.srs | 5 |
| domain/bilibili.srs | 53 |
| domain/bing.srs | 34 |
| domain/cloudflare.srs | 74 |
| domain/cn.srs | 6329 |
| domain/discord.srs | 28 |
| domain/disney.srs | 222 |
| domain/emby.srs | 10 |
| domain/epicgames.srs | 33 |
| domain/facebook.srs | 394 |
| domain/fakeip-filter.srs | 100 |
| domain/games-download.srs | 491 |
| domain/games.srs | 881 |
| domain/github.srs | 60 |
| domain/google-fcm.srs | 12 |
| domain/google-gemini.srs | 50 |
| domain/google.srs | 808 |
| domain/google@cn.srs | 95 |
| domain/hbo.srs | 65 |
| domain/icloud.srs | 53 |
| domain/instagram.srs | 72 |
| domain/media.srs | 2097 |
| domain/microsoft.srs | 633 |
| domain/microsoft@cn.srs | 189 |
| domain/netflix.srs | 28 |
| domain/onedrive.srs | 11 |
| domain/openai.srs | 23 |
| domain/oracle.srs | 16 |
| domain/paypal.srs | 244 |
| domain/primevideo.srs | 24 |
| domain/private.srs | 133 |
| domain/proxy.srs | 23998 |
| domain/proxy@cn.srs | 595 |
| domain/reddit.srs | 12 |
| domain/speedtest.srs | 20 |
| domain/spotify.srs | 25 |
| domain/steam.srs | 60 |
| domain/steam@cn.srs | 17 |
| domain/telegram.srs | 21 |
| domain/tiktok.srs | 35 |
| domain/twitter.srs | 23 |
| domain/whatsapp.srs | 11 |
| domain/xai.srs | 5 |
| domain/youtube.srs | 177 |
| ip/apple.srs | 21 |
| ip/cloudflare.srs | 22 |
| ip/cn.srs | 9044 |
| ip/facebook.srs | 121 |
| ip/google.srs | 1067 |
| ip/netflix.srs | 122 |
| ip/private.srs | 18 |
| ip/telegram.srs | 13 |
| ip/twitter.srs | 20 |

## 许可与来源

- 项目说明与许可范围见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- 域名规则包含或派生自 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
