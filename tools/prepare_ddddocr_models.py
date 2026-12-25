"""把 ddddocr 自带的 onnx 模型复制到项目内，供离线使用和本地加载。

ddddocr 通常把模型放在 site-packages/ddddocr 下：
    common_det.onnx   检测模型（找文字框）
    common_old.onnx   默认识别模型

只复制这两个必需模型，不复制 beta 识别模型 common.onnx（约 51.6 MB），
避免本地模型目录冗余。若目录里还留有旧的 common.onnx，准备脚本会将其移除。

复制后 clickword_pointjson.py 会用 ``tools/../models/ddddocr`` 里的副本，
不再依赖 site-packages 的安装位置；升级或重装 ddddocr 后重新跑一次即可。

用法：
    python tools/prepare_ddddocr_models.py
    python tools/prepare_ddddocr_models.py --dir models/ddddocr --force
    python tools/prepare_ddddocr_models.py --check
"""

import argparse
import hashlib
import importlib.util
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL_FILES = ("common_det.onnx", "common_old.onnx")
OBSOLETE_MODEL_FILES = ("common.onnx",)
DEFAULT_DIR = ROOT / "models" / "ddddocr"


def package_dir() -> Path:
    spec = importlib.util.find_spec("ddddocr")
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit("没有安装 ddddocr：pip install ddddocr")
    return Path(list(spec.submodule_search_locations)[0])


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def describe(path: Path) -> dict:
    return {"name": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256(path)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR,
                        help="模型输出目录（默认 models/ddddocr）")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的文件")
    parser.add_argument("--check", action="store_true",
                        help="只检查本地副本是否齐全且与安装包一致")
    args = parser.parse_args(argv)

    target = args.dir if args.dir.is_absolute() else (ROOT / args.dir)
    source = package_dir()

    entries = []
    for name in MODEL_FILES:
        src = source / name
        if not src.is_file():
            raise SystemExit(f"ddddocr 缺模型文件：{src}")
        entries.append({"name": name, "source": src,
                        "bytes": src.stat().st_size, "sha256": sha256(src)})

    if args.check:
        missing = [e["name"] for e in entries
                   if not (target / e["name"]).is_file()]
        mismatched = []
        for e in entries:
            local = target / e["name"]
            if local.is_file() and sha256(local) != e["sha256"]:
                mismatched.append(e["name"])
        obsolete = [name for name in OBSOLETE_MODEL_FILES
                    if (target / name).is_file()]
        total = sum((target / e["name"]).stat().st_size
                    for e in entries if (target / e["name"]).is_file())
        print(f"目录：{target}")
        print(f"缺失：{missing or '无'}；与安装包不一致：{mismatched or '无'}")
        print(f"冗余的 beta 模型：{obsolete or '无'}")
        print(f"本地合计：{total / 1024 / 1024:.2f} MB")
        return 0 if not missing and not mismatched and not obsolete else 1

    target.mkdir(parents=True, exist_ok=True)
    manifest_files = []
    for e in entries:
        dst = target / e["name"]
        if dst.is_file() and not args.force and sha256(dst) == e["sha256"]:
            print(f"[skip] {e['name']} 已存在且一致")
        else:
            shutil.copy2(e["source"], dst)
            print(f"[copy] {e['name']}  <-  {e['source']}")
        manifest_files.append(describe(dst))

    for name in OBSOLETE_MODEL_FILES:
        stale = target / name
        if stale.is_file():
            stale.unlink()
            print(f"[rm]   {name} 为用不到的 beta 模型，已移除")

    manifest = {
        "package": "ddddocr",
        "source": str(source),
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "totalBytes": sum(f["bytes"] for f in manifest_files),
        "files": manifest_files,
    }
    (target / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("\n模型体积：")
    for item in manifest_files:
        print(f"  {item['name']:<20} {item['bytes'] / 1024 / 1024:6.2f} MB")
    print(f"  {'合计':<20} {manifest['totalBytes'] / 1024 / 1024:6.2f} MB")
    print(f"\n已写入 {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
