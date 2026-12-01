# 桥湾讲词试读工作台

桥湾社区的编辑固定导览讲词，协调员签出两张离线试读纸单，复核员收件，下一班领讲员按号领取定稿。浏览器工作台使用 Python 3.11 标准库、SQLite 和服务端 HTML/CSS。

## 运行

在项目根目录执行：

```sh
python3 -B -m desk.app seed --db bridge.sqlite3
python3 -B -m desk.app serve --db bridge.sqlite3
```

打开 `http://127.0.0.1:8000/`。首次建样输出校样入口。重复建样返回原样例号，保留用户后来保存的修订和全部办理记录。工作台默认监听回环地址，`serve` 可指定 `--host` 与 `--port`。打印使用浏览器的打印功能。

## 当班操作

1. 录入当天路线稿的来源、两段原词和核对位置。样例先录 `Z桥段` 再录 `A入口段`。在 `到𠮷桥，停。` 上，字词 `[1,3)` 指 `𠮷桥`，停顿 `4` 在逗号后。坐标按零起始 Unicode 码点计。字词区间右端不包含，停顿可在段首或段尾。改稿另存会取得新号。
2. 打开校样，为甲乙分别勾选。整句、仅字词和仅断句各有独立 ID，即使文字一样。若甲勾整句和仅断句，乙勾仅字词和仅断句，工作台会保留勾选并指出两人都选仅断句的冲突。
3. 撤去甲的仅断句并重新提交，从确认页打开两张打印件。纸单固定自己的修订和获准选项，志愿者各做纸单上的一项。
4. 复核员凭原单进入回件页。首件只显示待齐。甲实做整句、乙实做仅字词时，无论交回顺序，定稿均写甲核断句、乙核字词。两单均实做整句时，第一原单核字词。核注原样保存，可留空。
5. 按定稿号查看或打印原文、核注和两份实读出处。另存新校样后，可继续按原号领取旧定稿。

## 公开接口

网页表单使用 `application/x-www-form-urlencoded`。路径和表单中的编号使用十进制数字。屏幕上的 `R`、`S`、`E` 分别标示校样、原单和定稿。

| 请求 | 用途及表单字段 |
| --- | --- |
| `GET /`、`GET /proof/new` | 工作台入口、新校样表单 |
| `POST /proof` | 保存校样。`source`、`reference`、`name1`、`text1`、`name2`、`text2`、`word_segment`、`word_start`、`word_end`、`pause_segment`、`pause_at`。段选择用 `1`、`2`。 |
| `GET /proof/{revision}` | 读校样原文、段序与标记 |
| `GET /proof/{revision}/issue` | 显示两侧选项 |
| `POST /proof/{revision}/issue` | 重复字段 `first`、`second` 分别提交两侧选择。成功响应列出原单及打印链接。 |
| `GET /slips/{number}/print` | 按原单打印获准选项和核对位置 |
| `GET`、`POST /slips/{number}/return` | 显示获准项和进度。提交字段为 `revision`、`choice`、`note`，原单号取自路径。 |
| `GET /editions/{number}`、`GET /editions/{number}/print` | 按号查看、打印同一份定稿快照 |

保存与签出成功返回 201，回件成功及同件重投返回 200。未知校样、原单或定稿返回 404。无效校样、无效勾选、不可合办组合、错修订和越权项返回 422。改报已收实读返回 409，保留原选择和核注。数据库写入失败返回 500，整对签出回滚，或保留已独立提交的第一份实读供续办。

Python 调用可用 `desk.app.initialize_store(path)` 建表，然后用标准 `sqlite3.connect(path)` 连接并执行 `PRAGMA foreign_keys = ON`。`scripts.proof.save_proof(db, source, segments, word_mark, pause_mark, reference='')` 接收 `(段名, 原词)` 组成的顺序列表、`(段名, 左端, 右端)` 和 `(段名, 间隙)`，返回 `ProofRevision`。`issue.pair.issue_pair(db, revision, first_ids, second_ids)` 返回 `IssuedPair`。`reading.intake.return_reading(db, slip_number, revision, choice, note='')` 返回 `ReturnProgress`。`edition.lookup.read_edition(db, number)` 返回 `EditionSnapshot`。签出和回件入口在空闲连接上管理各自事务。各模块的业务异常含可读拒绝原因。网页查询和打印入口可复用同一连接上的业务记录。

## 核验与演示

完整回归使用物化时提供的标准入口：

```sh
python3 -B check_project.py
```

可单独演示从冲突重办到跨班查领的实际 HTTP 请求链。演示使用测试临时数据库和本地临时端口：

```sh
python3 -B -m unittest -v tests.test_day.DayTests.test_day_handover
```
