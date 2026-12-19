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
| domain/ai.srs | 240 |
| domain/anthropic.srs | 19 |
| domain/apple-apns.srs | 2 |
| domain/apple-intelligence.srs | 9 |
| domain/apple-music.srs | 12 |
| domain/apple-tvplus.srs | 8 |
| domain/apple.srs | 1425 |
| domain/apple@cn.srs | 304 |
| domain/bahamut.srs | 5 |
| domain/bilibili.srs | 53 |
| domain/bing.srs | 34 |
| domain/cloudflare.srs | 74 |
| domain/cn.srs | 6332 |
| domain/cursor.srs | 5 |
| domain/discord.srs | 28 |
| domain/disney.srs | 222 |
| domain/docker.srs | 6 |
| domain/emby.srs | 10 |
| domain/epicgames.srs | 33 |
| domain/facebook.srs | 394 |
| domain/fakeip-filter.srs | 105 |
| domain/games-download.srs | 491 |
| domain/games.srs | 881 |
| domain/github-copilot.srs | 5 |
| domain/github.srs | 60 |
| domain/google-fcm.srs | 12 |
| domain/google-gemini.srs | 58 |
| domain/google.srs | 810 |
| domain/google@cn.srs | 95 |
| domain/hbo.srs | 65 |
| domain/httpdns-cn.srs | 49 |
| domain/icloud.srs | 53 |
| domain/instagram.srs | 72 |
| domain/jetbrains.srs | 23 |
| domain/media.srs | 2099 |
| domain/microsoft.srs | 633 |
| domain/microsoft@cn.srs | 189 |
| domain/netflix.srs | 28 |
| domain/onedrive.srs | 11 |
| domain/openai.srs | 24 |
| domain/oracle.srs | 16 |
| domain/paypal.srs | 244 |
| domain/perplexity.srs | 5 |
| domain/pixiv.srs | 10 |
| domain/primevideo.srs | 24 |
| domain/private.srs | 133 |
| domain/proxy.srs | 24027 |
| domain/proxy@cn.srs | 597 |
| domain/reddit.srs | 12 |
| domain/scholar.srs | 465 |
| domain/speedtest.srs | 20 |
| domain/spotify.srs | 25 |
| domain/steam.srs | 60 |
| domain/steam@cn.srs | 17 |
| domain/telegram.srs | 21 |
| domain/tiktok.srs | 35 |
| domain/twitch.srs | 35 |
| domain/twitter.srs | 23 |
| domain/whatsapp.srs | 11 |
| domain/xai.srs | 5 |
| domain/youtube.srs | 178 |
| ip/apple.srs | 277 |
| ip/cloudflare.srs | 22 |
| ip/cn.srs | 9608 |
| ip/facebook.srs | 121 |
| ip/google.srs | 397 |
| ip/netflix.srs | 122 |
| ip/private.srs | 28 |
| ip/telegram.srs | 13 |
| ip/twitter.srs | 20 |

## 许可与来源

- 项目代码、文档与自维护规则采用 [MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)；完整项目说明与第三方来源列表见 [主 README 的许可与来源](https://github.com/KuGouGo/Rules/blob/main/README.md#许可与来源)。
- **数据来源与许可**：
  - 域名规则（`domain/*`）：[v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
  - 中国大陆 IP（`ip/cn`）：融合 [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)（MIT License）、[misakaio/chnroutes2](https://github.com/misakaio/chnroutes2)（CC BY-SA 4.0）、[ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks)（CC0-1.0），以及 [Clang.CN](https://ispip.clang.cn/)（许可未声明）与 [metowolf/iplist](https://github.com/metowolf/iplist)（许可未声明）。`ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享。
  - 服务 IP 与 ASN 过滤（`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`）：[iptoasn.com](https://iptoasn.com/)（PDDL v1.0）。
  - 官方静态网段：`ip/google`（[Google Official IP Ranges](https://support.google.com/a/answer/10026322)）、`ip/cloudflare`（[Cloudflare IP Ranges](https://www.cloudflare.com/ips/)）、`ip/telegram`（[Telegram CIDR](https://core.telegram.org/resources/cidr.txt)）。
