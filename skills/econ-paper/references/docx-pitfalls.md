# docx / OOXML 坑位

## 1. 单位

| 单位 | 换算 | 常见错误 |
|---|---|---|
| twip | 1/20 pt；1 inch = 1440 twip | 把 twip 当 1/20 cm |
| cm | twip × 2.54 / 1440 | 用 `/20/2.54` → A4 变 234cm |
| EMU | 1 cm = 360000 EMU；1 pt = 12700 EMU | python-docx 的 `Pt/Cm` 已处理 |
| 半磅 | `w:sz` 是半点，12pt → `w:sz=24` | 把 12 写成 `w:sz=12`（变 6pt） |
| 字符缩进 | `w:firstLineChars="200"` = 2 字符 | 用固定 cm，换字号错位 |

## 2. 中文字体

Word 的字体分：

- `w:ascii`：西文；
- `w:hAnsi`：西文（高 ANSI）；
- `w:eastAsia`：中文；
- `w:cs`：复杂文种。

只设 `run.font.name = "宋体"` 通常只改 `ascii/hAnsi`，中文仍是默认字体。必须：

```python
rpr = run._element.get_or_add_rPr()
rf = rpr.find(qn("w:rFonts")) or OxmlElement("w:rFonts")
rf.set(qn("w:ascii"), "Times New Roman")
rf.set(qn("w:hAnsi"), "Times New Roman")
rf.set(qn("w:eastAsia"), "宋体")
```

## 3. 样式继承

- 中文模板常用自定义样式 `basedOn` 标准 Heading；
- `styleId` 可能是数字（`15`），不是 `Heading1`；
- 直接格式（加粗/放大）不会进目录；
- `docx` 的 `styles["Heading 1"]` 名称可能本地化（“标题 1”）。

`extract_template_spec.py` 递归解析 `basedOn`，并排除 `toc/caption/页眉页脚`。

## 4. 目录（TOC）

- 目录是域：`TOC \o "1-3" \h \z \u`；
- 插入后不会自动计算页码，打开 Word 需“更新域”（或 `w:updateFields`）；
- WPS 也支持“更新目录”；
- 目录条目样式是 `toc 1`/`toc 2`，**不是**正文标题；
- 不能用 `_Toc` 书签判断目录（真实标题也有 `_Toc` 书签）。

## 5. 三线表

- 表格边框在 `w:tblBorders`；单元格边框在 `w:tcBorders`；
- 三线表：top/bottom 单线，header 下边线，left/right/insideV 无；
- `Table Grid` 样式会带全框线，需覆盖；
- 跨页重复表头：`w:tblHeader`；
- 合并单元格用 `w:gridSpan`/`w:vMerge`，python-docx 需手写 XML。

## 6. 分节与页码

- 分节符 `w:sectPr` 在段落 `pPr` 或 body 末尾；
- 页码在页脚，`PAGE` 域；
- “链接到前一节”对应 `w:footerReference` 的继承；
- 正文从 1 开始：分节 + `w:pgNumType w:start="1"`。

`md2docx.py` 只处理单节 + 页脚页码；复杂分节用 `--base-docx` 或手工。

## 7. 图片

- `add_picture(path, width=Cm(14))` 等比缩放；
- 图片实际分辨率决定打印清晰度；300dpi 以上；
- EMF/WMF 矢量图在 Word 更清晰；
- 图片路径含中文/空格时用绝对路径；
- 图片在表格单元格内会撑高行。

## 8. 公式

- python-docx 不支持 OMML；
- `md2docx.py` 把 `$$...$$` 作为文本（Cambria Math），不可编辑；
- 正式提交用 Word 公式编辑器重排，或平台提供的文档处理技能；
- 公式编号用右对齐制表位或表格。

## 9. 文档结构

- docx 是 zip：`word/document.xml`、`styles.xml`、`settings.xml`、`header*.xml`、`footer*.xml`；
- 直接改 XML 需保持关系（`rels`）与内容类型；
- `python-docx` 保存会重写 zip，可能丢失未识别部件（罕见）；
- 修订/批注/域代码不要手改。

## 10. 常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| 中文变宋体/等线 | 只设 ascii 字体，或自定义标题样式靠 `basedOn` 继承字体 | 设 `w:eastAsia`；`extract_template_spec.py` 沿 `basedOn` 递归继承 |
| 目录空 | 标题不是 Heading 样式/未更新域 | 用 Heading，更新目录；`check_manuscript.py` 也能识别中文自定义标题样式 |
| 页码从 1 开始但前置部分也 1 | 未分节 | 分节 + 页码格式 |
| 表格有竖线 | `Table Grid` 样式 | 覆盖 `tblBorders` |
| 表格跨页断行 | 未设“段中不分页”/行高 | 两个转换器已给每行加 `w:cantSplit` |
| 公式变图片/乱码 | 转换器不支持 OMML | Word 重排 |
| 打开提示“内容有问题” | XML 非法/关系缺失 | 用 Word 修复/重新生成 |
| 页边距不对 | twip 换算错，或取到了封面节而非正文节 | 用 `twip*2.54/1440`；核对 `spec.json` 的 `sections` 与 `page` |
| 固定行距被压扁 | 把 `exact`/`atLeast` 的 twip 当成倍数 | `profile` 用 `line_spacing_rule` + `line_spacing_pt`，下游按磅值设置 |
| 图片变 `[缺图: ...]` | 相对路径基准不是 md 所在目录 | 图片放 md 同级 `figures/`；两个转换器均按 md 目录解析 |
| 模板填充正文为空 | Markdown 首行 `# 论文题目` 使章节降级 | 两个转换器已自动剥离文档级 H1 并升级后续标题；核对 `--report mapping.md` |

## 11. 验证

```bash
python scripts/extract_template_spec.py 生成.docx --json check.json
```

看页面/标题/表格是否符合预期；再用 Word 打开目视检查封面/目录/表格/公式/页码。

## 12. 与平台文档处理技能的分工

- `md2docx.py`：从 Markdown 生成结构正确的初稿；
- 平台文档处理技能：精细 OOXML 编辑、模板套版、修订、批注、转换 PDF；
- 不要用 `md2docx.py` 追求 100% 学校模板还原；需要时走 `--base-docx` + 平台文档处理技能。
