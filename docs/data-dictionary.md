# 数据字典

## 文件目录

`sea.catalog` 每行对应一份内容唯一的文件，UTF-8 CSV 的列顺序如下。

```text
sha256,local_path,size_bytes,format,category,region,topic,year_label,source_path,source_title,source_urls,source_review,object_key
```

| 列 | 含义 |
| --- | --- |
| sha256 | 64 位小写十六进制内容摘要。内容变化产生新记录。 |
| local_path | 相对分类库根目录的位置。移动整个库时只改本地根目录。 |
| size_bytes、format | 文件原始字节数和扩展名。 |
| category、region、topic | 一级类别、国家或区域、资料主题。区域资料单独保留。 |
| year_label | 原始年份标签，可含区间、多年或不适用，不能直接当作观测年份。 |
| source_path | 原记录中的来源路径，一般相对 Documents。仅作为文本留存。 |
| source_title、source_urls | 有记录的官方标题、来源网址，多个网址以空格分隔。网址仅作溯源线索，缺失留空。 |
| source_review | 文件级原始复核说明。个别指标仍需单独复核。 |
| object_key | 计划的私有对象键。只在 `sea.verified_object` 中记录已核对的存储桶与时间。 |

## 国别处理量

输入文件采用以下固定表头，每行对应一项经审核的全国年度观测。

```text
sha256,source_record,country,year,material,technology,basis,amount,amount_unit,total,total_unit,evidence,scope,reviewed
```

- `sha256` 要对应目录中的原件。`source_record` 明确工作表与行号、报告页码或表号。两者共同定位原始证据。
- `country` 为 BRN、KHM、IDN、LAO、MYS、MMR、PHL、SGP、THA、VNM 之一。`year` 为四位统计年份。`material` 用稳定代码区分市政垃圾、塑料、具体树脂等范围，如 `msw` 和 `plastic_all`。
- `technology` 支持 landfill、sanitary_landfill、incineration、open_burning、recycling、composting、anaerobic_digestion、other。广义填埋与其中的卫生填埋不可重复相加。露天焚烧单独列出。
- `basis` 用 generated、collected、treated 标明分母。分子 `amount` 是进入该技术的量，分母 `total` 是同范围总量。单位分别填写 kg/year、t/year、kt/year 或 Mt/year，使用小数点。统一为吨/年，分母必须为正。
- `evidence` 仅接受 reported 或 measured，`scope` 须为 national，`reviewed` 须为 yes。审核者需核实来源、材料、时间、地域和分母。代码只检查声明与数值一致性。
- `sea.treatment_shares.share` 按分子除以分母计算，取值 0 至 1。比较时须限定同一材料、分母、年份及方法。不同来源的同一观测须核验选版后使用。

只有现成百分比、缺少分子或分母时，先保留在证据表。城市数据、住户比例、设施能力、模型估计与情景参数另存，不代入全国质量占比。空值表示缺失，观测为零时才填 0。

## 贸易与设施

- `sea.trade` 按来源、原记录、年份、报告方、伙伴方、贸易方向和 HS 编码识别。国家代码用 ISO 三位字母，净重统一为千克。HS4 总目和 HS6 子目分开统计，进口申报与出口镜像不可简单合计。
- `sea.facility` 按来源、原记录、设施 ID、年份及处理工艺区分。设计能力为吨/日，实际处理量为吨/年。缺失的实绩保留为空，不能用设计能力乘 365 替代。
- 初次入库优先目录与审核后的处理量。贸易先选一个统计版本，设施先做实体去重。按样本导入前后数据库与索引增量估计全量空间。达到容量预警线时停批复核。

## 首批来源的解释

| 来源 | 目标 | 筛选、单位和限制 |
| --- | --- | --- |
| Comtrade 年度进口明细 | sea.trade 与 sea.trade_import_hs6 | 2014–2024，报告国为进口方，伙伴按原 partnerISO 保留。仅选第二伙伴为世界、海关和运输为总计、HS6 为 391510、391520、391530、391590 的候选记录。排除世界合计、非 ISO 伙伴、同国记录和净重缺失。 |
| 泰国 UNSD/UNEP 废物问卷 R3 | sea.treatment 与 sea.treatment_shares | 同一年的第 8、9、10、12、14 行指标分别除以第 1 行产生量，行号指问卷指标号。源值千吨转吨。热能回收是焚烧子集。其他去向不拆分，缺项不补零。 |
| 论文 10.1038/s41893-025-01607-8 | sea.treatment_estimate | Country MSW Data 2 工作表 M 至 S 列，分母为市政垃圾产生量。模型基准年 2020。原表百分数除以 100，七项合计为 1。三种填埋去向分别为 open_dump、controlled_landfill、sanitary_landfill，另有露天焚烧、焚烧、堆肥和回收。 |
| 印尼 TPA 名录 | sea.facility_report | 每行保留来源行号、年、期次、行政区、名称、原状态码、处理方式和坐标。Open Dumping 对应 open_dump，Control Landfill 对应 controlled_landfill。共享坐标或同名均保留待核。 |

### 贸易字段

- 同一来源按 year、reporter、partner、flow、hs 去重，冲突中止。保留 classification 记录 HS 版本。net_kg 源自 netWgt，视图 net_t 除以 1000。qty 与 grossWgt 不替代净重。
- net_estimated 对应 isNetWgtEstimated，is_reported 对应 isReported，is_aggregate 对应 isAggregate。三个标记独立保留。分析时可选仅使用未估重的记录。报告方与伙伴方向来自行内字段，文件名只作定位。
- 仅保留有记录的组合。没有记录的组合不自动生成零。多版本分析时先限定 sha256，禁止重复加总来源。
- issues.csv 的排除原因按 second_partner_detail、world_total、special_partner、self_partner、missing_net_weight 顺序互斥归类。原表一个缺重行也可能因第二伙伴或世界合计被更早排除。

### 设施与来源

- facility_report 是填报记录。period_code 和 status_code 原样保存。latitude、longitude 为源经纬度，空值不地理编码。review_flags 可包含多个标记，分别记录缺技术、缺坐标、重名、共用坐标、原报管理量为负。标记数不能相加当作站点数。
- 接收量、管理量、设计能力分开处理。当前填报表缺足够单位和核算范围证据，未把这几列转入吨位字段。核实站点和覆盖边界后才向 sea.facility 建立统一实体。
- source_record 用 CSV!行号、Data!行号、工作表!单元格或 R3!分子格/分母格标记来源。sha256 指向独立原件。clean 目录中 issues.csv 保留排除或需复核的定位，数据库不存原始二进制文件。
