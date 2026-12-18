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

<!-- artifact-table -->

## 许可与来源

- 项目代码、文档与自维护规则采用 [MIT License](https://github.com/KuGouGo/Rules/blob/main/LICENSE)；项目说明与完整第三方声明见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- **数据来源与许可**：
  - 域名规则（`domain/*`）：[v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
  - 中国大陆 IP（`ip/cn`）：融合 [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip)（MIT License）、[misakaio/chnroutes2](https://github.com/misakaio/chnroutes2)（CC BY-SA 4.0）、[ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks)（CC0-1.0），以及 [Clang.CN](https://ispip.clang.cn/)（许可未声明）与 [metowolf/iplist](https://github.com/metowolf/iplist)（许可未声明）。`ip/cn` 包含 CC BY-SA 4.0 数据，二次分发时须署名并以相同协议共享。
  - 服务 IP 与 ASN 过滤（`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`）：[iptoasn.com](https://iptoasn.com/)（PDDL v1.0）。
  - 官方静态网段：`ip/google`（[Google Official IP Ranges](https://support.google.com/a/answer/10026322)）、`ip/cloudflare`（[Cloudflare IP Ranges](https://www.cloudflare.com/ips/)）、`ip/telegram`（[Telegram CIDR](https://core.telegram.org/resources/cidr.txt)）。
