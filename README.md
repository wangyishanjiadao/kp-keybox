# kp-keybox

**纯人工维护、按机型分目录分发**的 Android Keybox 仓库，供附加模块（`automation` / `keybox`）及 `kptool-ksu-cli` 通过 GitHub Raw 及多条加速代理链路自动识别本机或手动选择机型拉取。

> 说明：已移除原 GitHub Actions 自动同步脚本；客户端拉取时先读取 `index.txt`，按本机 `manufacturer / brand / model / device` 自动匹配对应机型 Keybox，**小众机型匹配不到时默认回退拉取 `oneplus`**，也支持在 WebUI 中手动指定任意已收录机型。

---

## 一、仓库目录结构

```text
kp-keybox/
├── index.txt                  # ★ 机型索引表（| 分隔，客户端自动匹配与 WebUI 机型列表唯一数据源）
├── key                        # 兼容旧客户端的默认 Keybox（与 keys/oneplus/key 保持一致）
├── meta.txt                   # 兼容旧客户端的默认元数据（与 keys/oneplus/meta.txt 保持一致）
├── tools/
│   └── import_keybox.py       # 本地一键导入脚本：自动解析 RKP 制造商/有效期/序列号并重建 index.txt
└── keys/
    ├── oneplus/               # 默认兜底机型（OnePlus）
    │   ├── key                # 标准单行 Base64（LF 换行）
    │   └── meta.txt           # 该机型元数据
    └── nubia/                 # 努比亚 / 红魔
        ├── key
        └── meta.txt
```

### `index.txt` 索引协议

`index.txt` 采用纯文本 `|` 分隔（UTF-8 / LF，Android `sh` / `awk` 零依赖解析）：

```text
# 格式: id|显示名|匹配别名(逗号分隔小写)|key路径|meta路径|版本|到期时间|序列号
default=oneplus
oneplus|OnePlus (一加 / 默认)|oneplus|keys/oneplus/key|keys/oneplus/meta.txt|71|2026-12-27T21:33:31Z|19c0253ba1bf9bf62af2d1c20e98f828
nubia|Nubia (努比亚 / 红魔)|nubia,redmagic|keys/nubia/key|keys/nubia/meta.txt|70|2026-12-30T06:55:29Z|e6b9df76915c2fd4d14d50f151b88c13
```

- **`default=oneplus`**：小众机型或未收录品牌在自动模式下均默认回退到 `oneplus`。
- **动态扩展**：只需新增 `keys/<品牌>/key`、`keys/<品牌>/meta.txt` 并在 `index.txt` 增加一行，附加模块 WebUI 刷新列表即可自动显示并支持匹配，无需重新刷入模块。

---

## 二、客户端匹配规则与拉取地址

1. **自动模式（`profile=auto`，默认）**：
   - 读取本机 `ro.product.manufacturer` / `ro.product.brand` / `ro.product.model` / `ro.product.device`（及 `vendor` 对应属性）；
   - 按 `index.txt` 中各机型的 `id` 与 `aliases` 匹配（精确词匹配优先，其次子串匹配）；
   - 未命中任何机型时，默认拉取 `default=oneplus`。
2. **手动模式（`profile=<id>`）**：
   - 直接在 WebUI 选择仓库 `index.txt` 中的指定机型（如 `oneplus`、`nubia` 等），拉取并持久化该选择。
3. **Raw 地址与加速前缀**：
   - 索引：`https://raw.githubusercontent.com/wangyishanjiadao/kp-keybox/main/index.txt`
   - 默认兜底：`https://raw.githubusercontent.com/wangyishanjiadao/kp-keybox/main/key`
   - 加速前缀：`https://gh-proxy.com/`、`https://gh-proxy.org/`、`https://githubproxy.cc/`、`https://gh.llkk.cc/`、`https://api-ghp.fjy.zone/`

---

## 三、人工上传 / 新增机型流程

### 方式 A：使用内置 `tools/import_keybox.py` 一键导入（推荐）

拿到新的明文 `keybox.xml` 后，在仓库根目录执行（自动解析叶证书的 RKP `manufacturer`、序列号、到期时间与 SHA-256，写入 `keys/<id>/`、重建 `index.txt`，若导入 `oneplus` 自动同步根目录 `key` 与 `meta.txt`）：

```bash
# 自动识别 RKP 制造商并导入（例如 OnePlus -> keys/oneplus，nubia -> keys/nubia）
python tools/import_keybox.py "path/to/keybox.xml" --version 72

# 手动指定目录 ID / 显示名 / 别名（适合非 RKP 或自定义分组）
python tools/import_keybox.py "path/to/keybox.xml" --profile xiaomi --version 73 --aliases "xiaomi,redmi,poco"

# 仅根据 keys/ 目录重新生成 index.txt
python tools/import_keybox.py
```

提交并推送：

```bash
git add index.txt key meta.txt keys/
git commit -m "update keybox: <brand> v<ver>"
git push origin main
```

### 方式 B：GitHub 网页端手动上传

1. 本地将 `keybox.xml` 转为**单行无换行 Base64**：
   - PowerShell：`[Convert]::ToBase64String([IO.File]::ReadAllBytes("keybox.xml")) | Set-Clipboard`
   - Linux / macOS：`base64 -w0 keybox.xml`
2. 在 GitHub 网页上传或编辑 `keys/<机型id>/key` 与 `keys/<机型id>/meta.txt`。
3. 编辑根目录 `index.txt` 对应行（更新版本号、到期时间、序列号）；若更新的是 `oneplus`，同步覆盖根目录 `key` 与 `meta.txt`。

---

## 四、注意事项

- 本仓库为公开仓库，严禁提交任何私有凭据或 Token。
- `key` 必须为标准 Base64（`A-Za-z0-9+/`），不含 BOM 与多余空白，保持 `LF` 换行。
- RKP 硬件证书扩展 OID `1.3.6.1.4.1.11129.2.1.30` 携带 `manufacturer`（制造商，如 `OnePlus`、`nubia`），不含具体机型型号名，因此按制造商/品牌级目录管理。
