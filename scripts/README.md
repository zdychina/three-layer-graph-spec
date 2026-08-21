# scripts/ — 构建管线

> 原始产品文档 → 三层图谱资产的脚本链。本规范包的执行工具。

---

## 核心认知

本规范的**输入起点是原始产品文档**（华为 HDX/HWICS 归档），不是已导出的 md。
因此脚本链从"产品文档导出"开始，**不是**从中间态（output/ 或 jsonl）开始。

---

## 脚本分布

构建脚本**按层就近放置**，不在顶层集中：

| 位置 | 内容 |
|---|---|
| `scripts/`（顶层，本目录） | **阶段 0**：原始产品文档导出器（所有层共用入口）+ **全链路编排器** `build_pipeline.py` |
| `command/scripts/` | 命令层构建（命令 + 配置对象，Spec 体裁） |
| `feature/scripts/` | 特性层构建（Feature + License，Spec 体裁） |
| `task/scripts/` | task 层辅助脚本（如 `collect_command_examples.py`；Procedure 体裁，主体靠 Agent 写 md） |
| `business/` | 业务层无 `scripts/`（Procedure 体裁，靠 Agent 读文档写 md） |

> 每层构建脚本随该层能力包独立维护，详见各层 `SKILL.md`。

---

## 阶段 0：产品文档导出（已纳入）

| 项 | 值 |
|---|---|
| 脚本 | `product_doc_md_exporter_optimized.py`（1328 行） |
| 输入 | 华为 HDX/HWICS 归档（`.hwics` / `.hdx`，HTML 文档打包格式） |
| 输出 | Markdown 文件树 + `html_to_md_mapping.json`（HTML→MD 路径映射） |
| 依赖 | `chardet`、`beautifulsoup4` |
| 入口函数 | `main(hdx_file, output_dir=None)` 归档→md；`main_from_extracted(extracted_dir, output_dir)` 已解压→md；`main2(input_dir, output_dir)` 纯 HTML 批量→md |
| 命令行 | `python product_doc_md_exporter_optimized.py <归档.hwics> [-o 输出目录]`；另有 `--extracted-dir <目录> -o <输出>`（已解压）、`--html-dir <目录> [-o 输出]`（纯 HTML 批量）。`-o` 缺省时输出到 `{归档所在目录}/output/{归档名}/` |
| 纳入方式 | 复制（根目录原文件保留，过渡期双存，待规范包验证为唯一源后删根目录副本） |

> 脚本的完整 CLI 契约、与阶段 1（命令图构建）的衔接细节，**随命令层共创时补完**。

---

## 全链路编排：`build_pipeline.py`

一条命令跑完 阶段0 → 命令层 → 特性层 → 打包。

```bash
# A. 从原始归档跑全程
python scripts/build_pipeline.py --nf UDG --version 20.15.2 \
    --product-doc "UDG_Product_Documentation_CH_20.15.2.hwics" --storage "三层图谱资产"

# B. 归档已解压过，直接给里面的 resources/ 目录（含 navi.xml）
python scripts/build_pipeline.py --nf UDG --version 20.15.2 \
    --resources-dir "output/extracted_UDG_Product_Documentation_CH_20.15.2/resources" \
    --storage "三层图谱资产"

# C. 已导出过 md 树，跳过阶段0（反复调构建时用这个）
python scripts/build_pipeline.py --nf UDG --version 20.15.2 \
    --exported-dir "_export/UDG_20.15.2" --storage "三层图谱资产"

# D. 只看自动定位到哪三个源目录，不跑构建
python scripts/build_pipeline.py --nf UDG --version 20.15.2 \
    --exported-dir "_export/UDG_20.15.2" --dry-run
```

自动定位挑错时（不同网元的产品文档目录树差异很大），先用 `--list-dirs` 看清全貌，再用 `--mml-dir` / `--feature-dir` / `--license-dir` 手工指定：

```bash
python scripts/build_pipeline.py --nf UDM --version 20.11.2 \
    --exported-dir "_export/UDM_20.11.2" --list-dirs
```

列出导出树里所有含 md 的目录及其【直属 md 数 / 递归 md 数】。直属数为 0、递归数很大的，是上层分类目录，不是源目录。可带关键词过滤（`--list-dirs 命令`）、限深看骨架（`--list-dirs-depth 2`）。

### 网元差异：UDM 的三个源目录

UDM 的目录命名与 UDG 不同（顶层是 `业务部署` 而非 `特性部署`，命令目录名里没有「MML命令」字样，且**命令分散在两棵树**），自动定位对 UDM 不成立，须显式指定：

```bash
python scripts/build_pipeline.py --nf UDM --version 20.11.2 \
    --exported-dir "_export/UDM_20.11.2" \
    --mml-dir "_export/UDM_20.11.2/OM参考/CSP OM Portal/UDM OM Portal命令" \
              "_export/UDM_20.11.2/OM参考/PGW Web LMT/UDM PGW Web LMT命令" \
    --feature-dir "_export/UDM_20.11.2/业务部署/特性部署" \
    --license-dir "_export/UDM_20.11.2/业务部署/License控制" \
    --storage "三层图谱资产"
```

多棵命令树混建时：`category_path` 前置树名（单目录时不变，保持与旧资产一致）；同名命令会撞逻辑ID，按 `--mml-dir` 给定顺序保留先出现的那份，被丢弃的记进 `_build_manifest.json` 的 `duplicate_names` 并在日志告警。

三种文档源互斥，必须给一个：`--product-doc`（归档，或解压后的 **resources 的父目录**）、`--resources-dir`（解压后的 `resources/` 本身）、`--exported-dir`（已导出的 md 树，跳过阶段0）。

| 步骤 | 说明 |
|---|---|
| 0 导出 | 调 `product_doc_md_exporter_optimized`（`--exported-dir` 可跳过）；源可给归档、解压目录或 `--resources-dir` 直指 `resources/`；缺省导出到 `./_export/{nf}_{version}/`，可用 `--export-dir` 改 |
| 1 定位 | 从 md 树自动找 MML命令 / 特性指南 / License描述 三个源目录；打分优先「名字含 nf」，故能避开会连 License 一起吞掉的父级 `特性指南`。定位不准用 `--mml-dir` / `--feature-dir` / `--license-dir` 覆盖，其中 **`--mml-dir` 可给多个目录** |
| 2 命令层 | 调 `command/scripts/build_all.py`（`--intranet-edges` 透传） |
| 3 特性层 | 调 `feature/scripts/build_all.py` |
| 4 打包 | `Command/ConfigObject/Feature/License` 四个目录 → 一个 zip，内含 `_pipeline_manifest.json`（源目录、各层计数、耗时）。`--zip` 指定路径，`--no-zip` 只构建 |

任一子脚本非零退出即中止管线，不给下游喂半成品。

**zip 内路径保持 `{Type}/{nf}/{version}/…`**，可直接解压覆盖到另一个资产根。

### 跨层依赖：`--cmd-second-pass`

命令层构建时要扫已存在的 `Feature/` 才能把正文里的特性引用解析成 `[[ID]]`，而特性层构建时要扫已存在的 `Command/`——两层互为前置。串行跑一遍，先跑的命令层解析不到特性引用（按约定被剥成纯文字，不留死链）。

加 `--cmd-second-pass` 会在特性层建完后**补跑一遍命令层**，两个方向的引用就都闭合了（代价是命令层构建时间翻倍）。
