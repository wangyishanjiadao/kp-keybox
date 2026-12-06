# kp-keybox

TAKR keybox 镜像，供 Yurikey 模块「TAKR 源 · 仓库加速线路」拉取使用。

## 文件

- `key` — base64 编码的 AndroidAttestation keybox XML（与 Yuri 源 `key` 同格式）。Yuri 模块下载后 `base64 -d` 即可写入 OMK / Tricky Store。
- `meta.txt` — 版本号、serial、到期时间、抓取时间、sha256、条目 ID。
- `catalog.json` — TAKR 目录原始快照。
- `.github/workflows/sync.yml` — 每 6 小时自动从 TAKR 抓取最新版本，有变化才提交。

## 机制

`.github/workflows/sync.py` 复刻了 Yuri 模块 `source_takr.sh` 的逻辑：

1. 拉取 `https://rawbin.dpejoh.com/catalog`
2. 筛选 `source=TAKR`、`revoked=false`、`softbanned=false`、未过期条目
3. 取 version 最大的一条，下载 `key/TAKR/<version>`
4. 用 TAKR 自定义字母表解扰码，得到标准 XML
5. 校验 `<AndroidAttestation>` / `<NumberOfKeyboxes>` / 至少两张证书
6. 标准 base64 编码写入 `key`

抓取失败时 workflow 报错，仓库里保留上一版可用 key，不会写坏。

## 手动触发

GitHub 仓库页面 → Actions → Sync TAKR keybox → Run workflow。

## Totp

本仓库只做镜像，不生产密钥。上游失效后本仓库会保留最后一份有效副本直到下次成功抓取。
