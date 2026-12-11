# RailBeam 纸路定位台

RailBeam 记录纸路两轴、拍摄读数、人工刻度卡和输出端的挡光修订。定位端按已装工单执行读位，保存真实输出和可重试的收据。

## 本机运行

运行需要 Python 3.11 标准库。从项目目录执行。

```sh
export PYTHONPATH=src
python -m unittest discover -s tests -v
python -m railbeam demo
python -m railbeam bench --steps 1000
python -m railbeam fault-replay
python3 repro/reproduce.py   # 合批校准 + 原生/点表出束 + 挡光重开全链路复跑
```

`demo` 在临时台账安装一张人工卡并发出一次读位。指定同一个 `--ledger` 时，命令行和接收端可访问同一份工作记录。

## 合批标尺校准

换相机后，用同一次封样的全部有效 `sight` 证据拟合唯一可逆投影标尺
`y=(a*x+b)/(c*x+d)`，系数规范为互质整数并固定符号（同比例表示同一张标尺）。
校准全程使用 `Fraction`，行顺序、分片分界和等价上传重试都不改变结果；证据不足、
矛盾、在读数处无定义或不可逆时返回明确 `status`（`insufficient`/`conflict`/
`undefined`/`degenerate`），且不会发布可装卡的标尺。

```sh
python -m railbeam --ledger bench.sqlite3 calibrate --json '{
  "rail":"paper","run":"seal-1","profile":"proj-paper",
  "ticks":[0,2,3,4,6,8]}'
python -m railbeam --ledger bench.sqlite3 calibration --json '{"rail":"paper","run":"seal-1","ticks":[4]}'
```

`calibrate`（别名 `batch-calibrate`）可从 CLI 与 `POST /v1/calibrate` 查询；
带 `profile` 且状态为 `ready` 时把规范标尺发布为刻度 profile，随后即可用既有
`prepare`（`layout":"native"` 携带 `projective` 连续材料，或 `"indexed"` 只认证
所列标记）、`fit`、`emit` 链交付。完整数值复现与 52 项断言见
[`repro/README.md`](repro/README.md)。

```sh
python -m railbeam --ledger bench.sqlite3 register --file examples/rail.json
python -m railbeam --ledger bench.sqlite3 set-scale --file examples/scale.json
python -m railbeam --ledger bench.sqlite3 prepare --file examples/job.json
python -m railbeam --ledger bench.sqlite3 serve --port 23341
```

服务端提供 `GET /healthz`、`GET /routes` 和 `POST /v1/<操作名>`。请求对象与本地命令一致。

```sh
curl -sS http://127.0.0.1:23341/healthz
curl -sS http://127.0.0.1:23341/v1/card -H 'Content-Type: application/json' -d '{"rail":"sample-rail","job":"strip-job"}'
```

各操作和接收契约见 [操作规格](docs/SPEC.md)，状态与持久化见 [结构说明](docs/DESIGN.md)。

## 容器

```sh
docker compose up --build
```

工作台在 `127.0.0.1:23341` 接收请求，台账写入具名卷 `rail-state`。
