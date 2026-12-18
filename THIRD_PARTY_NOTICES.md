# 第三方数据来源与许可说明

本仓库的代码、文档及自维护规则（[`sources/custom/`](sources/custom)）采用 [MIT License](LICENSE) 授权。其中 [`sources/custom/ip/cloudflare.list`](sources/custom/ip/cloudflare.list) 收录 [Cloudflare 官方公开 IP 范围](https://www.cloudflare.com/ips/)，[`sources/custom/ip/telegram.list`](sources/custom/ip/telegram.list) 收录 [Telegram 官方公开 CIDR](https://core.telegram.org/resources/cidr.txt) 及相关网络段。

外部上游数据及其转换产物仍遵循原项目的版权与许可条款，如需二次分发请自行核实对应协议。

## 上游数据源

| 规则类别 | 上游来源 | 说明与许可 |
| --- | --- | --- |
| 域名规则 (`domain/*`) | [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) | 社区维护的域名分流规则库（MIT License） |
| 中国大陆 IP (`ip/cn`) | [Clang.CN](https://ispip.clang.cn/) | [中国 IPv4/IPv6 合并列表](https://ispip.clang.cn/all_cn_ipv46.txt)与 [APNIC 分配基线](https://ispip.clang.cn/all_cn_ipv46_apnic.txt)（未找到许可声明） |
| 中国大陆 IP (`ip/cn`) | [gaoyifan/china-operator-ip](https://github.com/gaoyifan/china-operator-ip) | 每日更新的中国运营商 IP 段（MIT License） |
| 中国大陆 IP (`ip/cn`) | [misakaio/chnroutes2](https://github.com/misakaio/chnroutes2) | 中国大陆路由 IP 段（CC-BY-SA-4.0） |
| 中国大陆 IP (`ip/cn`) | [metowolf/iplist](https://github.com/metowolf/iplist) | 中国内地 IPv4 补充列表（`data/special/china.txt`，未找到许可声明） |
| 中国大陆 IP (`ip/cn`) | [ipverse/country-ip-blocks](https://github.com/ipverse/country-ip-blocks) | 中国 IPv6 聚合列表（`country/cn/ipv6-aggregated.txt`，CC0-1.0） |
| Google 服务 IP (`ip/google`) | [Google Official IP Ranges](https://support.google.com/a/answer/10026322) | Google 官方公开网段（`goog.json` 剔除 GCP 客户段 `cloud.json`） |
| 服务 IP 与出海云过滤 (`ip/apple`、`ip/facebook`、`ip/netflix`、`ip/twitter`、`ip/cn`) | [iptoasn.com](https://iptoasn.com/) | IP 与 ASN 归属数据库（PDDL v1.0） |
