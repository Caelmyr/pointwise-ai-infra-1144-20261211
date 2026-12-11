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
```

`demo` 在临时台账安装一张人工卡并发出一次读位。指定同一个 `--ledger` 时，命令行和接收端可访问同一份工作记录。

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
