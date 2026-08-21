#!/usr/bin/env python3
"""
三层图谱全链路编排器
阶段0 产品文档导出 → 阶段1 命令层构建 → 阶段1' 特性层构建 → 打包 zip

流程：
  0. product_doc_md_exporter_optimized  归档/已解压目录/resources 目录 → md 文件树（--exported-dir 可跳过）
  1. 从 md 树里自动定位 MML命令 / 特性指南 / License描述 三个源目录（可用参数覆盖）
  2. command/scripts/build_all.py  → {storage}/{Command,ConfigObject}/{nf}/{version}/
  3. feature/scripts/build_all.py  → {storage}/{Feature,License}/{nf}/{version}/
  4. 上述四个目录打成一个 zip（zip 内保持 {Type}/{nf}/{version}/… 结构，可直接解压覆盖到资产根）

用法:
  # A. 从原始归档跑全程
  python build_pipeline.py --nf UDG --version 20.15.2 \
      --product-doc "UDG_Product_Documentation_CH_20.15.2.hwics" --storage "三层图谱资产"

  # B. 归档已解压过，直接给里面的 resources/ 目录（含 navi.xml）
  python build_pipeline.py --nf UDG --version 20.15.2 \
      --resources-dir "output/extracted_UDG_Product_Documentation_CH_20.15.2/resources" \
      --storage "三层图谱资产"

  # C. 已导出过 md 树，跳过阶段0
  python build_pipeline.py --nf UDG --version 20.15.2 \
      --exported-dir "_export/UDG_20.15.2" --storage "三层图谱资产"

  # D. 先看自动定位到哪三个目录，不真跑构建
  python build_pipeline.py --nf UDG --version 20.15.2 --exported-dir "_export/UDG_20.15.2" --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent  # 三层图谱构建规范/
CMD_BUILD_ALL = ROOT / "command" / "scripts" / "build_all.py"
FEA_BUILD_ALL = ROOT / "feature" / "scripts" / "build_all.py"

PIPELINE_VERSION = "1.0.0"
# 打包范围：命令层产出 Command/ConfigObject，特性层产出 Feature/License
ASSET_DIRS = ("Command", "ConfigObject", "Feature", "License")


def hr(title: str) -> None:
    print(f"\n{'=' * 64}\n{title}\n{'=' * 64}")


def run(cmd: list[str], label: str) -> float:
    """跑子构建脚本；失败即中止（不给下游喂半成品）。返回耗时秒。"""
    print(f"\n>> [{label}] " + " ".join(cmd))
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"  # 子脚本打中文日志，避免被重定向时 GBK 编码报错
    t0 = time.time()
    proc = subprocess.run(cmd, env=env)
    dt = time.time() - t0
    if proc.returncode != 0:
        sys.exit(f"\n[{label}] 失败，退出码 {proc.returncode}，管线中止。")
    print(f"[{label}] 完成，用时 {dt:.1f}s")
    return dt


# ============ 阶段0：导出 ============
def export_product_doc(product_doc: str, export_dir: Path) -> Path:
    """归档(.hwics/.hdx) 或已解压产品文档目录 → md 文件树。返回导出根目录。"""
    sys.path.insert(0, str(HERE))
    import product_doc_md_exporter_optimized as exp  # 延迟导入（需 chardet/bs4）

    src = Path(product_doc).resolve()
    if not src.exists():
        sys.exit(f"--product-doc 不存在：{src}")
    export_dir.mkdir(parents=True, exist_ok=True)
    if src.is_file():
        exp.main(str(src), str(export_dir))
    else:
        # 指到了 resources/ 自身（而非它的父目录）：导出器会在 {src}/resources/navi.xml 扑空，先给可操作提示
        if not (src / "resources" / "navi.xml").is_file() and (src / "navi.xml").is_file():
            sys.exit(f'--product-doc 指向的是 resources 目录自身：{src}\n'
                     f'请改用 --resources-dir "{src}"')
        exp.main_from_extracted(str(src), str(export_dir))
    return export_dir


def export_from_resources(resources_dir: str, export_dir: Path) -> Path:
    """已解压产品文档里的 resources/ 目录（含 navi.xml）→ md 文件树。返回导出根目录。

    导出器认死 {extracted_root}/resources/navi.xml，而 extracted_root 同时是 mapping 里
    html_rel_path 的基准；故 extracted_root 仍取 resources 的父目录，只把 resources_root /
    navi_xml_path 指向实际传入的目录——这样目录名不叫 resources 也能用，且映射表的路径基准
    与 --product-doc 模式保持一致。"""
    sys.path.insert(0, str(HERE))
    import product_doc_md_exporter_optimized as exp  # 延迟导入（需 chardet/bs4）

    res = Path(resources_dir).resolve()
    if not res.is_dir():
        sys.exit(f"--resources-dir 不存在或不是目录：{res}")
    navi = res / "navi.xml"
    if not navi.is_file():
        sys.exit(f"--resources-dir 下没有 navi.xml：{navi}\n"
                 f"应指向解压目录里的 resources/，如 output/extracted_{{归档名}}/resources")
    export_dir.mkdir(parents=True, exist_ok=True)
    exporter = exp.ProductDocMarkdownExporter(
        extracted_root=str(res.parent), output_root=str(export_dir))
    exporter.resources_root = res
    exporter.navi_xml_path = navi
    exporter.export_all()
    return export_dir


# ============ 源目录定位 ============
def _iter_dirs(root: Path):
    for dirpath, dirnames, _ in os.walk(root):
        for d in dirnames:
            if d.endswith(".assets"):  # 导出器的图片目录，不是内容目录
                continue
            yield Path(dirpath) / d


def _count_md(d: Path) -> int:
    return sum(1 for _ in d.rglob("*.md"))


def _pick(cands: list[Path], nf: str, root: Path, label: str) -> Optional[Path]:
    """候选打分：命中 nf > 含 md > 路径更深（子目录比父目录精确）> md 更多。"""
    if not cands:
        return None
    nf_low = nf.lower()
    scored = sorted(
        cands,
        key=lambda d: (nf_low in d.name.lower(), _count_md(d) > 0, len(d.parts), _count_md(d)),
        reverse=True,
    )
    if len(scored) > 1:
        print(f"  [{label}] 候选 {len(scored)} 个：")
        for d in scored[:5]:
            print(f"      {'✓' if d is scored[0] else ' '} {d.relative_to(root).as_posix()}（{_count_md(d)} md）")
    return scored[0]


def list_dirs(root: Path, top: int, pattern: str = "", depth: int = 0) -> None:
    """列出导出树里含 md 的目录（直属 md 数 / 递归 md 数），供人工挑源目录。
    自动定位挑错时用这个看清全貌，再用 --mml-dir / --feature-dir / --license-dir 指定。

    pattern：相对路径子串过滤（不分大小写）。depth：只列该层数以内的目录（0=不限）。
    限深时按路径排序（读起来像目录树），否则按直属 md 数降序（找源目录用）。"""
    pat = pattern.lower()
    rows = []
    total = 0
    for d in _iter_dirs(root):
        rec = _count_md(d)
        if not rec:
            continue
        total += 1
        rel = d.relative_to(root).as_posix()
        if pat and pat not in rel.lower():
            continue
        if depth and len(Path(rel).parts) > depth:
            continue
        rows.append((sum(1 for _ in d.glob("*.md")), rec, rel))

    cond = []
    if pat:
        cond.append(f"路径含「{pattern}」")
    if depth:
        cond.append(f"深度≤{depth}")
    scope = f"（{' 且 '.join(cond)}）" if cond else ""
    if depth:
        rows.sort(key=lambda r: r[2])
        order = "按路径"
    else:
        rows.sort(key=lambda r: (-r[0], -r[1], r[2]))
        order = "按【直属 md 数】降序"
    print(f"  含 md 的目录共 {total} 个，命中 {len(rows)} 个{scope}，{order}：\n")
    print(f"  {'直属':>5} {'递归':>6}  目录（相对导出根）")
    for direct, rec, rel in rows[:top]:
        print(f"  {direct:>5} {rec:>6}  {rel}")
    if len(rows) > top:
        print(f"\n  …… 另有 {len(rows) - top} 个未列出，用 --list-dirs-top 调大")


def find_mml_dir(root: Path, nf: str) -> Optional[Path]:
    cands = [d for d in _iter_dirs(root) if "MML命令" in d.name]
    if not cands:
        cands = [d for d in _iter_dirs(root) if d.name.endswith("命令")]
    return _pick(cands, nf, root, "MML命令目录")


def find_feature_dir(root: Path, nf: str) -> Optional[Path]:
    cands = [d for d in _iter_dirs(root)
             if "特性指南" in d.name and "license" not in d.name.lower()]
    if not cands:
        cands = [d for d in _iter_dirs(root)
                 if "特性" in d.name and "license" not in d.name.lower()]
    return _pick(cands, nf, root, "特性目录")


def find_license_dir(root: Path, nf: str) -> Optional[Path]:
    cands = [d for d in _iter_dirs(root) if "license" in d.name.lower()]
    return _pick(cands, nf, root, "License目录")


# ============ 打包 ============
def make_zip(storage: Path, nf: str, version: str, zip_path: Path, meta: dict) -> tuple[int, int]:
    """把 {storage}/{Command,ConfigObject,Feature,License}/{nf}/{version}/ 打进一个 zip。
    zip 内路径保持 {Type}/{nf}/{version}/…，可直接解压覆盖到另一个资产根。"""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    n_files = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for top in ASSET_DIRS:
            d = storage / top / nf / version
            if not d.is_dir():
                print(f"  跳过（不存在）：{top}/{nf}/{version}/")
                continue
            cnt = 0
            for f in sorted(d.rglob("*")):
                if f.is_file():
                    arc = (Path(top) / nf / version / f.relative_to(d)).as_posix()
                    z.write(f, arc)
                    cnt += 1
            n_files += cnt
            print(f"  + {top}/{nf}/{version}/  {cnt} 文件")
        z.writestr("_pipeline_manifest.json",
                   json.dumps(meta, ensure_ascii=False, indent=2))
        n_files += 1
    return n_files, zip_path.stat().st_size


def read_counts(storage: Path, nf: str, version: str) -> dict:
    """汇总各层 _build_manifest.json 的计数，供总结与 zip 内 manifest。"""
    out: dict = {}
    for top in ASSET_DIRS:
        mf = storage / top / nf / version / "_build_manifest.json"
        if mf.is_file():
            try:
                d = json.loads(mf.read_text(encoding="utf-8"))
                out[top] = {k: v for k, v in d.items()
                            if k.endswith("_count") or k in ("sop_version", "built_at")}
            except Exception as e:
                out[top] = {"error": str(e)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description="三层图谱全链路编排器：产品文档导出 → 命令层 → 特性层 → 打包 zip",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("用法:")[-1],
    )
    ap.add_argument("--nf", required=True, help="网元名，如 UDG")
    ap.add_argument("--version", required=True, help="版本号，如 20.15.2")
    ap.add_argument("--storage", default="三层图谱资产", help="资产根目录（默认 三层图谱资产）")

    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--product-doc", help="原始归档(.hwics/.hdx) 或已解压产品文档目录（resources 的父目录）")
    src.add_argument("--resources-dir", help="已解压产品文档里的 resources/ 目录（含 navi.xml）")
    src.add_argument("--exported-dir", help="已导出的 md 文件树根目录（跳过阶段0）")
    ap.add_argument("--export-dir", default=None,
                    help="阶段0 输出目录（默认 ./_export/{nf}_{version}）")

    ap.add_argument("--mml-dir", default=None, nargs="+", metavar="目录",
                    help="覆盖自动定位的 MML 命令目录，可给多个（有的网元命令分散在多棵树）")
    ap.add_argument("--feature-dir", default=None, help="覆盖自动定位的特性指南目录")
    ap.add_argument("--license-dir", default=None, help="覆盖自动定位的 License 描述目录")
    ap.add_argument("--intranet-edges", default=None, help="内网命令关联图谱 json（透传给命令层）")

    ap.add_argument("--cmd-second-pass", action="store_true",
                    help="特性层建完后补跑一遍命令层，解析命令→特性的交叉引用（默认关；见 README 跨层依赖说明）")
    ap.add_argument("--zip", dest="zip_path", default=None,
                    help="zip 输出路径（默认 ./{nf}_{version}_三层图谱资产_{时间戳}.zip）")
    ap.add_argument("--no-zip", action="store_true", help="只构建不打包")
    ap.add_argument("--dry-run", action="store_true", help="只做阶段0与源目录定位，不跑构建、不打包")
    ap.add_argument("--list-dirs", nargs="?", const="", default=None, metavar="关键词",
                    help="列出导出树里含 md 的目录及 md 数后退出（自动定位挑错时用它人工挑源目录）；"
                         "可带关键词按相对路径子串过滤，如 --list-dirs 命令")
    ap.add_argument("--list-dirs-top", type=int, default=60, help="--list-dirs 列出条数（默认 60）")
    ap.add_argument("--list-dirs-depth", type=int, default=0, metavar="N",
                    help="--list-dirs 只列深度≤N 的目录（0=不限）；限深时按路径排序，便于看树的形状")
    args = ap.parse_args()

    # 行缓冲：否则输出被重定向到文件时，父进程日志块缓冲、子进程直写，两者顺序会错乱
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass

    py = sys.executable
    storage = Path(args.storage).resolve()
    started = datetime.now()
    timings: dict[str, float] = {}
    t_all = time.time()

    for p in (CMD_BUILD_ALL, FEA_BUILD_ALL):
        if not p.is_file():
            sys.exit(f"找不到构建脚本：{p}")

    # ---------- 阶段 0 ----------
    if args.exported_dir:
        export_root = Path(args.exported_dir).resolve()
        if not export_root.is_dir():
            sys.exit(f"--exported-dir 不存在：{export_root}")
        hr(f"阶段0 跳过（复用已导出 md 树）：{export_root}")
    else:
        export_root = (Path(args.export_dir).resolve() if args.export_dir
                       else Path.cwd() / "_export" / f"{args.nf}_{args.version}")
        hr(f"阶段0 产品文档导出 → {export_root}")
        t0 = time.time()
        if args.resources_dir:
            export_from_resources(args.resources_dir, export_root)
        else:
            export_product_doc(args.product_doc, export_root)
        timings["export"] = time.time() - t0

    if args.list_dirs is not None:
        hr("导出树目录一览")
        list_dirs(export_root, args.list_dirs_top, args.list_dirs, args.list_dirs_depth)
        return 0

    # ---------- 源目录定位 ----------
    hr("源目录定位")
    if args.mml_dir:
        mml_dirs: list[Path] = [Path(x).resolve() for x in args.mml_dir]
    else:
        found = find_mml_dir(export_root, args.nf)
        mml_dirs = [found] if found else []
    feature_dir = Path(args.feature_dir).resolve() if args.feature_dir else find_feature_dir(export_root, args.nf)
    license_dir = Path(args.license_dir).resolve() if args.license_dir else find_license_dir(export_root, args.nf)

    missing = [n for n, d in (("--mml-dir", mml_dirs or None), ("--feature-dir", feature_dir),
                              ("--license-dir", license_dir)) if d is None]
    for i, d in enumerate(mml_dirs):
        label = "MML命令" if i == 0 else ""
        print(f"  {label:10s} = {d.as_posix()}  [{_count_md(d)} md]")
    if not mml_dirs:
        print(f"  {'MML命令':10s} = （未找到）")
    for label, d in (("特性指南", feature_dir), ("License描述", license_dir)):
        print(f"  {label:10s} = {d.as_posix() if d else '（未找到）'}"
              + (f"  [{_count_md(d)} md]" if d else ""))
    if missing:
        sys.exit(f"\n以下源目录未能自动定位，请显式指定：{', '.join(missing)}")

    if args.dry_run:
        print("\n--dry-run：到此为止，未跑构建、未打包。")
        return 0

    # ---------- 阶段 1 命令层 ----------
    hr("阶段1 命令层构建（Command + ConfigObject）")
    cmd = [py, str(CMD_BUILD_ALL), "--nf", args.nf, "--version", args.version,
           "--storage", str(storage), "--mml-dir", *[str(d) for d in mml_dirs]]
    if args.intranet_edges:
        cmd += ["--intranet-edges", str(Path(args.intranet_edges).resolve())]
    timings["command"] = run(cmd, "命令层")

    # ---------- 阶段 1' 特性层 ----------
    hr("阶段1' 特性层构建（Feature + License）")
    timings["feature"] = run(
        [py, str(FEA_BUILD_ALL), "--nf", args.nf, "--version", args.version,
         "--storage", str(storage), "--feature-dir", str(feature_dir),
         "--license-dir", str(license_dir)], "特性层")

    # ---------- 可选：命令层补跑，闭合交叉引用 ----------
    if args.cmd_second_pass:
        hr("阶段1 命令层补跑（解析命令→特性引用）")
        timings["command_pass2"] = run(cmd, "命令层·第二遍")

    # ---------- 打包 ----------
    counts = read_counts(storage, args.nf, args.version)
    meta = {
        "pipeline_version": PIPELINE_VERSION,
        "nf": args.nf, "version": args.version,
        "built_at": started.isoformat(timespec="seconds"),
        "source": {
            "product_doc": args.product_doc, "resources_dir": args.resources_dir,
            "exported_dir": str(export_root),
            "mml_dirs": [str(d) for d in mml_dirs],
            "feature_dir": str(feature_dir), "license_dir": str(license_dir),
        },
        "cmd_second_pass": args.cmd_second_pass,
        "layer_manifests": counts,
        "timings_sec": {k: round(v, 1) for k, v in timings.items()},
    }

    zip_path = None
    if not args.no_zip:
        hr("打包")
        zip_path = (Path(args.zip_path).resolve() if args.zip_path
                    else Path.cwd() / f"{args.nf}_{args.version}_三层图谱资产_{started:%Y%m%d_%H%M%S}.zip")
        n_files, size = make_zip(storage, args.nf, args.version, zip_path, meta)
        print(f"\nzip 完成：{zip_path}\n  {n_files} 文件，{size / 1024 / 1024:.1f} MB")

    # ---------- 总结 ----------
    hr("完成")
    for top in ASSET_DIRS:
        c = counts.get(top, {})
        nums = ", ".join(f"{k}={v}" for k, v in c.items() if k.endswith("_count"))
        print(f"  {top:13s} {nums or '（无 manifest）'}")
    print(f"\n  资产目录：{storage}")
    if zip_path:
        print(f"  交付 zip：{zip_path}")
    print(f"  总用时：{time.time() - t_all:.1f}s（" +
          ", ".join(f"{k} {v:.1f}s" for k, v in timings.items()) + "）")
    if not args.cmd_second_pass:
        print("\n  提示：命令层先于特性层构建，其正文里的『特性引用』本轮无法解析（被剥成纯文字）。"
              "\n        需要完整交叉引用请加 --cmd-second-pass。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
