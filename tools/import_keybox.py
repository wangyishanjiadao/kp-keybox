#!/usr/bin/env python3
"""kp-keybox 人工导入工具：解析 keybox.xml 证书与 RKP 制造商信息，归档至 keys/<profile>/ 并重建 index.txt。

用法示例：
  python tools/import_keybox.py "g:\\下载\\keybox (1).xml" --version 71
  python tools/import_keybox.py "g:\\下载\\keybox (3).xml" --version 70 --profile nubia
"""
import argparse
import base64
import datetime as dt
import hashlib
import pathlib
import re
import sys

DEFAULT_PROFILE = "oneplus"

# 常见 OEM 预设显示名与匹配别名（逗号分隔小写）
PRESETS = {
    "oneplus": ("OnePlus (一加 / 默认)", "oneplus"),
    "nubia": ("Nubia (努比亚 / 红魔)", "nubia,redmagic"),
    "xiaomi": ("Xiaomi (小米 / 红米 / POCO)", "xiaomi,redmi,poco"),
    "oppo": ("OPPO", "oppo"),
    "realme": ("realme (真我)", "realme"),
    "vivo": ("vivo / iQOO", "vivo,iqoo"),
    "lenovo": ("Lenovo (联想 / 拯救者)", "lenovo,legion"),
    "motorola": ("Motorola (摩托罗拉)", "motorola,moto"),
    "samsung": ("Samsung (三星)", "samsung"),
    "google": ("Google Pixel", "google,pixel"),
    "honor": ("Honor (荣耀)", "honor"),
    "huawei": ("Huawei (华为)", "huawei"),
    "meizu": ("Meizu (魅族)", "meizu"),
    "nothing": ("Nothing", "nothing"),
    "sony": ("Sony (索尼)", "sony"),
    "asus": ("ASUS (华硕 / ROG)", "asus,rog"),
}


def read_tlv(data: bytes, off: int):
    tag = data[off]
    off += 1
    length = data[off]
    off += 1
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[off : off + n], "big")
        off += n
    return tag, data[off : off + length], off + length


def parse_oid(b: bytes) -> str:
    out = [b[0] // 40, b[0] % 40]
    val = 0
    for x in b[1:]:
        val = (val << 7) | (x & 0x7F)
        if not (x & 0x80):
            out.append(val)
            val = 0
    return ".".join(map(str, out))


def cbor_decode(buf: bytes, off: int = 0):
    ib = buf[off]
    off += 1
    major = ib >> 5
    ai = ib & 0x1F

    def read_uint(a, p):
        if a < 24:
            return a, p
        if a == 24:
            return buf[p], p + 1
        if a == 25:
            return int.from_bytes(buf[p : p + 2], "big"), p + 2
        if a == 26:
            return int.from_bytes(buf[p : p + 4], "big"), p + 4
        if a == 27:
            return int.from_bytes(buf[p : p + 8], "big"), p + 8
        raise ValueError(f"unsupported CBOR ai={a}")

    if major == 0:
        return read_uint(ai, off)
    if major == 1:
        v, off = read_uint(ai, off)
        return -1 - v, off
    if major == 2:
        n, off = read_uint(ai, off)
        return buf[off : off + n], off + n
    if major == 3:
        n, off = read_uint(ai, off)
        return buf[off : off + n].decode("utf-8", "replace"), off + n
    if major == 4:
        n, off = read_uint(ai, off)
        arr = []
        for _ in range(n):
            v, off = cbor_decode(buf, off)
            arr.append(v)
        return arr, off
    if major == 5:
        n, off = read_uint(ai, off)
        d = {}
        for _ in range(n):
            k, off = cbor_decode(buf, off)
            v, off = cbor_decode(buf, off)
            d[k] = v
        return d, off
    if major == 6:
        t, off = read_uint(ai, off)
        v, off = cbor_decode(buf, off)
        return ("tag", t, v), off
    if major == 7:
        if ai == 20:
            return False, off
        if ai == 21:
            return True, off
        if ai == 22:
            return None, off
        v, off = read_uint(ai, off)
        return ("simple", v), off
    raise ValueError(f"unknown CBOR major={major}")


def parse_x509_time(tag: int, b: bytes) -> str:
    s = b.decode("ascii")
    if tag == 0x17:
        yy = int(s[:2])
        yr = 1900 + yy if yy >= 50 else 2000 + yy
        return f"{yr}-{s[2:4]}-{s[4:6]}T{s[6:8]}:{s[8:10]}:{s[10:12]}Z"
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}:{s[12:14]}Z"


def inspect_keybox(raw: bytes) -> dict:
    xml = raw.decode("utf-8", errors="replace")
    if "<AndroidAttestation>" not in xml or "<NumberOfKeyboxes>" not in xml:
        raise ValueError("缺少 AndroidAttestation/NumberOfKeyboxes 结构")
    certs = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", xml, re.S)
    if len(certs) < 2:
        raise ValueError(f"证书数量不足（{len(certs)} < 2）")

    m_dev = re.search(r'DeviceID="([^"]+)"', xml)
    dev_id = m_dev.group(1) if m_dev else ""

    der = base64.b64decode("".join(certs[0].split()))
    _, cert_seq, _ = read_tlv(der, 0)
    _, tbs, _ = read_tlv(cert_seq, 0)
    p = 0
    tag, val, p = read_tlv(tbs, p)
    if tag == 0xA0:
        tag, val, p = read_tlv(tbs, p)
    serial = val.hex().lstrip("0") or "0"
    _, _, p = read_tlv(tbs, p)  # sigalg
    _, _, p = read_tlv(tbs, p)  # issuer
    _, validity, p = read_tlv(tbs, p)
    _, _, vp = read_tlv(validity, 0)
    vt2, v2, _ = read_tlv(validity, vp)
    expires = parse_x509_time(vt2, v2)
    _, _, p = read_tlv(tbs, p)  # subject
    _, _, p = read_tlv(tbs, p)  # spki

    manufacturer = ""
    form_factor = ""
    while p < len(tbs):
        tag, val, p = read_tlv(tbs, p)
        if tag == 0xA3:
            _, ext_seq, _ = read_tlv(val, 0)
            ep = 0
            while ep < len(ext_seq):
                _, ext, ep = read_tlv(ext_seq, ep)
                _, eoid_b, xp = read_tlv(ext, 0)
                eoid = parse_oid(eoid_b)
                t2, v2, xp = read_tlv(ext, xp)
                if t2 == 0x01:
                    t2, v2, xp = read_tlv(ext, xp)
                if eoid == "1.3.6.1.4.1.11129.2.1.30":
                    obj, _ = cbor_decode(v2, 0)
                    if isinstance(obj, dict):
                        manufacturer = str(obj.get(3, "") or "").strip()
                        sub = obj.get(5)
                        if isinstance(sub, dict):
                            form_factor = str(sub.get(6, "") or "").strip()

    return {
        "serial": dev_id or serial,
        "expires": expires,
        "manufacturer": manufacturer,
        "form_factor": form_factor,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "certs": len(certs),
    }


def norm_profile_id(name: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "", name.strip().lower())
    return s


def read_meta(path: pathlib.Path) -> dict:
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def rebuild_index(repo_root: pathlib.Path, default_profile: str = DEFAULT_PROFILE):
    keys_dir = repo_root / "keys"
    rows = []
    if keys_dir.is_dir():
        for d in sorted(keys_dir.iterdir()):
            if not d.is_dir():
                continue
            key_file = d / "key"
            meta_file = d / "meta.txt"
            if not key_file.is_file():
                continue
            pid = norm_profile_id(d.name)
            if not pid:
                continue
            meta = read_meta(meta_file)
            preset_label, preset_aliases = PRESETS.get(pid, (pid.capitalize(), pid))
            label = meta.get("label") or preset_label
            aliases = meta.get("aliases") or preset_aliases
            ver = meta.get("version") or "manual"
            exp = meta.get("expires") or ""
            ser = meta.get("serial") or ""
            rows.append((pid, label, aliases, f"keys/{pid}/key", f"keys/{pid}/meta.txt", ver, exp, ser))

    # 默认机型排第一，其余按字母序
    rows.sort(key=lambda r: (0 if r[0] == default_profile else 1, r[0]))

    lines = [
        "# kp-keybox 机型索引表（纯人工维护，字段以 | 分隔）",
        "# 格式: id|显示名|匹配别名(逗号分隔小写)|key路径|meta路径|版本|到期时间|序列号",
        f"default={default_profile}",
    ]
    for r in rows:
        lines.append("|".join(x.replace("|", "/") for x in r))

    (repo_root / "index.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))

    # 同步根目录 key / meta.txt 指向默认机型，保持对旧客户端的完全兼容
    def_dir = keys_dir / default_profile
    if (def_dir / "key").is_file():
        (repo_root / "key").write_bytes((def_dir / "key").read_bytes())
    if (def_dir / "meta.txt").is_file():
        (repo_root / "meta.txt").write_bytes((def_dir / "meta.txt").read_bytes())

    return len(rows)


def main():
    ap = argparse.ArgumentParser(description="导入 keybox.xml 至 kp-keybox 多机型目录并重建 index.txt")
    ap.add_argument("xml", nargs="?", help="明文 keybox.xml 路径（省略时仅重建 index.txt）")
    ap.add_argument("--profile", default="", help="指定机型目录 ID（默认自动从 RKP manufacturer 推导）")
    ap.add_argument("--label", default="", help="自定义显示名称")
    ap.add_argument("--aliases", default="", help="自定义匹配别名（逗号分隔小写）")
    ap.add_argument("--version", default="", help="版本号（例如 71）")
    ap.add_argument("--source", default="TAKR", help="来源标记（默认 TAKR）")
    ap.add_argument("--force", action="store_true", help="强制覆盖（忽略旧版/重复检查）")
    args = ap.parse_args()

    repo_root = pathlib.Path(__file__).resolve().parent.parent

    if not args.xml:
        n = rebuild_index(repo_root)
        print(f"Rebuilt index.txt ({n} profiles)")
        return 0

    xml_path = pathlib.Path(args.xml)
    raw = xml_path.read_bytes()
    info = inspect_keybox(raw)

    pid = norm_profile_id(args.profile or info["manufacturer"])
    if not pid:
        print("ERROR: 无法从证书自动识别 manufacturer，请使用 --profile 指定（如 --profile oneplus）", file=sys.stderr)
        return 2

    preset_label, preset_aliases = PRESETS.get(pid, (info["manufacturer"] or pid.capitalize(), pid))
    label = args.label or preset_label
    aliases = args.aliases or preset_aliases
    version = args.version or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d")
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    prof_dir = repo_root / "keys" / pid
    prof_dir.mkdir(parents=True, exist_ok=True)

    # 每个机型仅保留最新 1 份：同哈希跳过，旧到期时间默认拒绝覆盖
    old_meta = read_meta(prof_dir / "meta.txt")
    if not args.force and old_meta:
        old_sha = old_meta.get("sha256", "")
        old_exp = old_meta.get("expires", "")
        if old_sha == info["sha256"]:
            n = rebuild_index(repo_root)
            print(f"SKIP duplicate profile={pid} sha256={info['sha256'][:16]} (total_profiles={n})")
            return 0
        if old_exp and info["expires"] and info["expires"] < old_exp:
            print(
                f"SKIP older profile={pid}: new expires={info['expires']} < current expires={old_exp} (use --force to override)"
            )
            return 0

    b64 = base64.b64encode(raw).decode("ascii") + "\n"
    (prof_dir / "key").write_bytes(b64.encode("ascii"))

    # 往返校验
    assert base64.b64decode((prof_dir / "key").read_text(encoding="ascii").strip()) == raw

    meta = (
        f"profile={pid}\n"
        f"label={label}\n"
        f"aliases={aliases}\n"
        f"source={args.source}\n"
        f"version={version}\n"
        f"serial={info['serial']}\n"
        f"manufacturer={info['manufacturer'] or pid}\n"
        f"form_factor={info['form_factor']}\n"
        f"expires={info['expires']}\n"
        f"updated={now}\n"
        f"sha256={info['sha256']}\n"
    )
    (prof_dir / "meta.txt").write_bytes(meta.encode("utf-8"))

    n = rebuild_index(repo_root)
    print(
        f"OK profile={pid} label='{label}' version={version} serial={info['serial']} "
        f"expires={info['expires']} sha256={info['sha256'][:16]} (total_profiles={n})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
