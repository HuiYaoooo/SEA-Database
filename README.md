# SEA-Database

东南亚固废、塑料与国际贸易研究的整理代码、入库规则和数据字典。

## 数据存放

| 位置 | 内容 |
| --- | --- |
| 私有文件夹或对象存储 | 原始表格、PDF、GIS 文件及审阅材料。按原样保留，另做独立备份。 |
| PostgreSQL 的 `sea` 模式 | 文件目录、已校验的对象位置、通过审核的结构化记录。 |
| GitHub | 处理脚本、建表 SQL、字段说明和合成测试。当前版本不发布研究数据。 |

按文件 SHA-256 连接资料和观测。先查 [数据字典](docs/data-dictionary.md)，再按下面顺序操作。原始工作簿、压缩包、数据库备份和连接凭据留在仓库外。历史提交可能含早期研究资料。

## 1. 建目录

使用 Python 3.11 或更高版本。已有标准目录时可以跳过生成步骤。下面的路径均指向本机私有目录。建目录时可省略上传台账，缺失的网址留空。加上 `--verify-root` 可以逐个读取本地文件，核对大小及 SHA-256。

```bash
python3 scripts/catalog.py ../private/文件清单_按数据与政策分类.csv ../private/catalog.csv \
  --ledger ../private/已上传文件清单.csv --verify-root ../private/files
python3 scripts/ingest.py catalog ../private/catalog.csv
```

生成器拒绝覆盖同名目录文件。实际上传到私有存储后，另行核对对象字节数和 SHA-256，再登记到 `sea.verified_object`。仅生成目录时不会上传文件。

## 2. 提取和审核

按来源编写字段映射，保留原始表、页码、统计对象、年份和单位。人工核对两项吨数是否属于同一国家、同一年、同一废物范围，再标记为已审核。先对结构化的国别处理量做本地校验。

```bash
python3 scripts/ingest.py treatment ../private/treatment.csv
python3 -m unittest discover -s tests -v
```

表头和单位见[国别处理量](docs/data-dictionary.md#国别处理量)。逐国复核同一资料的多个版本，优先保留可追溯的统计发布版本。首批四类来源的批量导入见第 4 节。

## 3. 试导与正式入库

本地检查仅依赖标准库。数据库操作需要 Psycopg 3，在私有环境变量 `DATABASE_URL` 中配置直连 PostgreSQL 地址，使用 TLS。先在独立测试库上跑通。目录先于研究记录写入，以保持来源外键有效。

```bash
python3 -m pip install 'psycopg[binary]>=3.2,<4'
python3 scripts/ingest.py catalog ../private/catalog.csv --trial
python3 scripts/ingest.py catalog ../private/catalog.csv --apply
python3 scripts/ingest.py treatment ../private/treatment.csv --trial
python3 scripts/ingest.py treatment ../private/treatment.csv --apply
```

默认只做离线检查。`--trial` 执行建表和导入并回滚事务，`--apply` 才会提交。相同主键、相同内容重复运行会跳过。同键异值、约束失败或来源缺失会让整个批次回滚。修改已入库记录需另行审阅，脚本不会静默覆盖。

通过 [检查 SQL](sql/checks.sql) 查看占用、可能重复的来源和口径分组。按小批次验收，通过后再扩量。容量监控以项目控制台为准，SQL 仅统计当前数据库。

## 发布与维护

原件权限按学校、企业和公共来源分别核查。只发布授权清晰、已脱敏、复现说明完整的衍生数据。发布前检查暂存区和历史中是否有敏感路径、链接和密钥。忽略规则只是辅助措施。

`legacy/` 保留早期目录迁移工作流的源代码，供查阅。旧脚本依赖原目录，会修改分支，不参与当前导入。

## 4. 复现已审核的首批映射

代码目录与私有目录分开放置。从代码目录运行以下命令，按实际路径指定私有包中的 manifest.json。Python 3.11+，数据库建议 PostgreSQL 16 或更高版本。单元测试使用合成记录。验证原件、生成 CSV 与导入数据库可以分开完成。

```bash
python3 -m pip install 'openpyxl==3.1.5' 'xlrd==2.0.2' 'pycountry==26.2.16' 'psycopg[binary]==3.3.10'
python3 -m unittest discover -s tests -v
python3 scripts/first_batch.py ../private/manifest.json
python3 scripts/first_batch.py ../private/manifest.json --out ../private/recheck
```

私有清单中的 catalogs 以相对路径为键，值为各目录 CSV 的 SHA-256。sources 可包含 trade、thai、idn、wm，每个来源有 path 和 sha256。路径相对清单位置。清单固定通过核查的版本，处理器核对哈希、大小、关键字段与数据范围。新版本必须重新核查口径。--out 只接受尚不存在的目录。每次直接从原件重建，编辑导出 CSV 不会改变下次导入。

```bash
python3 scripts/first_batch.py ../private/manifest.json --trial
python3 scripts/first_batch.py ../private/manifest.json --apply
```

仅在已设置私有 DATABASE_URL 后使用这两条命令。先在独立空库或开发分支试导。批次作为一个事务处理。未指定 --apply 时不会提交。试导期间可能临时占用空间。可用 sql/checks.sql 核对单位、覆盖和空间。表和视图释义见 [字段与口径](docs/data-dictionary.md)。

## 5. 核对分类库原件

在有完整分类库的机器上，从代码目录运行下面的命令。第二个参数指向能直接看到数据、国际贸易和政策文件三个子目录的根目录，第三个参数为尚不存在的私有 CSV。脚本只从原件读取内容。

```bash
python3 scripts/verify_files.py ../private/data/catalog.csv ../classified ../private/file_status.csv
```

逐份标记 verified、missing、size_mismatch、digest_mismatch、invalid_path 或 unreadable。缺失或不一致时退出状态为 1，结果清单保留。确认根目录、缺件与备份后再迁移。本地原件核验结果与云端对象状态分开保留。
