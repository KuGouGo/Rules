# Rules / Surge

本分支存放 Surge 专用规则，每日随 `main` 分支重新构建并整支覆盖。分支里只有 `README.md`、`domain/` 和 `ip/`。

## 规则说明

- **文件格式**：`domain/` 与 `ip/` 均为 `.list` 规则集，可直接通过 `RULE-SET` 订阅。
- **IP 规则**：已默认附加 `no-resolve`，不会触发多余的本地 DNS 解析。
- **分类说明与顺序**：各规则的适用范围及推荐分流顺序见 [主 README 规则说明](https://github.com/KuGouGo/Rules/blob/main/README.md#规则说明)。

## 配置示例

```ini
[Rule]
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/domain/cn.list,DIRECT
RULE-SET,https://raw.githubusercontent.com/KuGouGo/Rules/surge/ip/cn.list,DIRECT
```

<!-- artifact-table -->

## 许可与来源

- 项目说明与许可范围见 [主 README](https://github.com/KuGouGo/Rules/blob/main/README.md)、[LICENSE](https://github.com/KuGouGo/Rules/blob/main/LICENSE) 与 [THIRD_PARTY_NOTICES](https://github.com/KuGouGo/Rules/blob/main/THIRD_PARTY_NOTICES.md)。
- 域名规则包含或派生自 [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community)（[MIT License](https://github.com/v2fly/domain-list-community/blob/master/LICENSE)）。
