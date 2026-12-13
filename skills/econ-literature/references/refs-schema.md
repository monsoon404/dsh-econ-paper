# refs.json 数据契约

`econ-literature` 的所有工具都以 `refs.json` 为交换格式；`econ-paper` 也会读取它生成参考文献表。

## 1. 顶层

```json
{
  "schema": "econ-refs/1",
  "query": "检索式或来源说明",
  "generated_at": "2026-12-05T22:00:00",
  "items": []
}
```

- `schema` 固定；工具兼容“只有 items 的旧文件”；
- `query` 记录检索式/来源，便于复现；
- `generated_at` 生成时间。

## 2. item 字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 编号，通常从 1 开始；引用列表按此排序 |
| `type` | string | 是 | `J` 期刊、`M` 专著、`D` 学位论文、`C` 会议、`R` 报告、`EB` 电子、`N` 报纸 |
| `title` | string | 是 | 题名，保留原语言 |
| `authors` | string[] | 是 | 作者列表；中文原样，英文 `Family, Given` 或 `Given Family` |
| `year` | int | 是 | 出版年 |
| `journal` | string | J/C 必填 | 期刊/论文集名 |
| `volume` | string | 否 | 卷 |
| `issue` | string | 否 | 期 |
| `first_page` | string | 否 | 起页 |
| `last_page` | string | 否 | 止页 |
| `doi` | string | 否 | 不带 `https://doi.org/` 前缀 |
| `publisher` | string | M/R 建议 | 出版者 |
| `place` | string | M/D 建议 | 出版地/保存地 |
| `url` | string | 否 | 电子文献/补充链接 |
| `abstract` | string | 否 | 摘要 |
| `language` | string | 否 | `zh`/`en` |
| `source_db` | string | 是 | CNKI/OpenAlex/Crossref/EndNote/RIS/BibTeX/CSV |
| `verified` | bool | 是 | 是否已核对原文/原库 |
| `needs_review` | bool | 是 | 是否需人工复核 |
| `missing_fields` | string[] | 否 | 缺失字段（工具生成） |
| `pdf_path` | string | 否 | 本地 PDF 路径 |
| `oa_url` | string | 否 | OA 链接 |
| `oa_status` | string | 否 | gold/green/hybrid/bronze |
| `license` | string | 否 | CC BY 等 |
| `cited_by` | int | 否 | 被引次数（来源相关） |
| `notes` | string | 否 | 备注/待核实说明 |

## 3. 状态机

```
检索/导入 (verified=false, needs_review=true)
   │  核对题录（原库/原文）
   ▼
题录已核对 (verified=true, missing_fields=[])
   │  获取全文
   ▼
全文已获取 (pdf_path 非空)
   │  正文引用
   ▼
已引用 (cited=true，由论文检查脚本推断)
```

规则：
- `verified=true` 只能由人工核对后设置，工具默认 false；
- `missing_fields` 非空 → 不得进最终参考文献表；
- `needs_review=true` → 引用前必须处理；
- 已引用但 `verified=false` → 学术风险。

## 4. 校验规则

`cite_format.check_record()` 检查：

| 类型 | 必需 |
|---|---|
| 全部 | title、authors、year |
| J | journal |
| M | publisher（建议 place） |
| D | publisher（学校）、place（城市） |
| C | journal（论文集名） |
| EB | url |

缺项输出 `[缺题名]`、`[缺年份]`、`[缺刊名/出版者]` 等占位，**不会编造**。

## 5. 去重

优先级：
1. DOI 完全相同（忽略大小写/URL 前缀）；
2. 归一化标题 + 年份（去标点/空格/大小写）；
3. 标题高度相似（仅提示，不自动合并）。

合并策略：保留先出现记录，空字段由后出现记录补全；作者取更完整的一版；`source_db` 合并为 `OpenAlex+Crossref`。

## 6. 导出

`lit_search.py` / `refs_import.py` 可同时输出：

- `refs.json`：完整记录；
- `refs.bib`：BibTeX；
- `refs.ris`：RIS；
- `refs.csv`：扁平表（作者、年份、题名、期刊、卷期页、DOI、状态）。

BibTeX 的 key：`Family + Year + id`；中文作者无法转拼音时用 `anon`/`ref`，不强行编造。

## 7. 示例

```json
{
  "schema": "econ-refs/1",
  "items": [
    {
      "id": "1",
      "type": "J",
      "title": "Servitization of business: Adding value by adding services",
      "authors": ["VANDERMERWE S", "RADA J"],
      "year": 1988,
      "journal": "European Management Journal",
      "volume": "6",
      "issue": "4",
      "first_page": "314",
      "last_page": "324",
      "doi": "10.1016/0263-2373(88)90005-1",
      "language": "en",
      "source_db": "Crossref",
      "verified": true,
      "needs_review": false,
      "missing_fields": [],
      "pdf_path": "01_literature/pdf/1_VANDERMERWE_1988.pdf"
    }
  ]
}
```

## 8. 与其他技能的接口

| 下游 | 用法 |
|---|---|
| `econ-paper` | 读 `refs.json`，生成参考文献表；检查正文编号与条目对应 |
| 文献综述 | 按 `id` 引用；阅读矩阵用同一 id |
| 复现包 | 附 `refs.json` + BibTeX，不附版权受限 PDF |

## 9. 常见问题

| 问题 | 处理 |
|---|---|
| id 重复 | 重新编号，保持正文引用同步 |
| 同一文献中英文两条 | 保留两条并注明版本，或合并到一条（不推荐） |
| DOI 大小写 | 统一小写比较 |
| 页码 `314-324` vs `314–324` | 存储用 `-`，格式化时按样式转换 |
| 作者 `等` 被当作者 | 导入时去掉 `等`/`et al`，只存真实作者 |
| 中文题名被转拼音 | 不要转；保留原文 |
