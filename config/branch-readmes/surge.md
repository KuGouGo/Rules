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

<!-- artifact-table -->

<!-- license-footer -->
