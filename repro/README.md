# RailBeam 合批校准复跑材料

本目录提供任务书场景的一键复跑，全部使用 Python 3.11 标准库，并通过**真实入口**
驱动：

- CLI 子进程：`python -m railbeam --ledger <台账> <操作> --json ...`
- HTTP 接收端子进程：`python -m railbeam --ledger <台账> serve --port <端口>`，
  阶段 2 会在挡光发布后**杀掉并重启接收端进程**，再重放/新发脉冲。

## 运行

```sh
# 方式一：脚本包装（自动设置 PYTHONPATH=src）
./repro/run.sh

# 方式二：等价命令
PYTHONPATH=src python3 repro/reproduce.py
```

约 10–20 秒。脚本每次先清空 `repro/run/`，随后重建台账、服务日志与产物；
任何断言失败都会以非零退出码结束。

- 台账：`repro/run/ledgers/ledger-{a,b,fail,native,indexed}.sqlite3`
- 服务日志：`repro/run/logs/server-native-*.log`
- 分步 JSON 产物：`repro/run/artifacts/NN-*.json`
- 逐项断言汇总：`repro/run/artifacts/summary.json`（`passed/failed/checks`）

`repro/run/` 已在 `.gitignore` 中；脚本本身（`reproduce.py`、`run.sh`、本说明）
是可提交的复跑材料。测试 `tests/test_repro_material.py` 也会运行本脚本并校验
`summary.json`。

## 场景与关键数字

纸路 `paper`：输入轴、输出轴均为 `[0,8]`，逐点表容量 `pockets=4`。
四份有效 `sight`：

| reading | x | y |
|---|---|---|
| r1 | 0 | 1 |
| r2 | 2 | 10/3 |
| r3 | 6 | 26/5 |
| r4 | 8 | 17/3 |

合批校准对封样的全部 sight 做精确有理数线性求解
（`x*a + b - x*y*c - y*d = 0` 的四维齐次方程组），得到唯一可逆投影标尺：

```
y = (8x + 4) / (x + 4)          # 规范整数系数 [a,b,c,d] = [8,4,1,4]
```

- 台账 A：分片 `batch-13 = {r1,r3}`、`batch-24 = {r2,r4}`（另含一个
  `blank-5@x=5` 空读），并对 `batch-13` 做换序 + 等价整数比的上传重试。
- 独立台账 B：改为 `shard-low={r1,r2}`、`shard-high={r3,r4}`、
  `shard-blank={blank-5}`，行顺序打乱。两份台账的封样摘要、标尺系数与
  标尺证明完全相同（产物 `01/02/07/08`）。
- 目标刻度精确输出：`x=0→1`、`x=2→10/3`、`x=3→4`、`x=4→9/2`、
  `x=6→26/5`、`x=8→17/3`（产物 `02/03/04`）。
- 端点弦（无 profile 的 `diagnose`）最大残差为 `7/6`，无法满足中间观测；
  新标尺 `diagnose` 残差全 0（产物 `05/06`）。
- 证据不足（仅 2 份）→ `insufficient`；矛盾（y=x² 四点）→ `conflict`
  （rank 4），两种结果都不会发布可装卡的 profile，查询该 profile 返回 404
  （产物 `09/10`）。

## 阶段 2：原生卡主链（含重开与挡光）

选用 **native 原生连续卡** 承载新标尺（工单 `strip-native`，窗口 `[0,8]`，
四个标记 `[0,2,6,8]`）：

1. 无遮挡（挡光版 revision 0）安装并 `check-marks`：四标记输出精确、
   `can_energize=4`（产物 `16`）。
2. 先真实请求 `pulse-x6-initial @ x=6`：收据 seq=1，`y=26/5`，
   `outcome=emitted`，`shadow_revision=0`，实际出束计数 1（产物 `17`）。
3. 独立发布挡光带 revision 1：闭区间输出 `[4, 21/4]`（产物 `18/19`）。
   判定：`4` 与 `21/4` 两个端点、`9/2`、`26/5`（=5.2 ≤ 5.25）均在带内；
   `17/3` 在带外。
4. 杀掉接收端进程并以同一台账重开（产物 `20/21`）。
5. 用**同一脉冲标识同参重放**：返回 seq=1 的当时真实收据
   （rev0、emitted、`replayed=true`），不新增收据、不增加计数。
6. 新脉冲 `pulse-x6-blocked-live @ x=6`：`blanked`、`energized=false`、
   `shadow_revision=1`、回传具体阻断带 `band=["4","21/4"]`。
7. 新脉冲 `pulse-x8-safe-live @ x=8`：`emitted`，`y=17/3`，原工单继续交付。
8. 原生连续窗口复查：`preview x=3 → y=4`（恰为闭区间左边缘，阻断）、
   `x=4 → y=9/2`（带内，阻断）；并把二者落成真实阻断收据。
9. 终态（产物 `26`）：`attempts=5, energized=2, blanked=3`；
   分版计数 rev0 `emitted=1`，rev1 `emitted=1 + blanked=3`；
   五张收据均可 `audit-pulse` 链接到台账事件与对应挡光版。

## 阶段 3：四格点表策略与监测卡共存

独立台账 `ledger-indexed.sqlite3`，工单 `strip-points` 使用 `layout=indexed`、
`ticks=[0,2,6,8]`，恰好占满 `pockets=4`（产物 `27–30`）：

- 监测卡 `monitor-idx` 先装入唯一原生槽并全程保留；点表工单不占原生槽，
  `bay` 同时显示原生槽归监测卡、`used_pockets=4`，监测读数始终可读。
- 四个规定标记各有一张真实 `emitted` 收据，输出与上表一致。
- 挡光后 `x=6` 被同一闭区间阻断并回传带；未列出的 `x=4` 返回
  `uncertified`、`y=null`，接收端不猜测空白位置；表内 `x=2 → 10/3` 继续出束。
- 终态 `attempts=7, energized=5, blanked=1, uncertified=1`。

## 调度策略选择与代价

任务书给了两种可用调度策略，本复跑**主链选择原生卡（native）**，并用阶段 3
验证点表（indexed）同样成立：

- **原生卡**：新标尺以 `format=projective` 装入设备唯一的原生换算槽，可认证
  **整个连续窗口** `[0,8]`——准备时即精确核验窗口内分母无零点（无极点）且
  两端输出都在物理输出轴 `[0,8]` 内（Möbius 映射在行列式非零时单调，端点
  足以覆盖全区间），因此 `x=3`、`x=4` 这类非标记中间位置也有定义、可换算、
  可受挡光带保护。
  - **承担的代价**：原生槽全机只有一个，独立监测卡也必须使用它。原生工单
    `fit` 期间监测卡无法同槽安装（`mount-monitor` 返回 409 `native slot is
    occupied`）。复跑中先在工单安装前完成监测卡的安装/读位/释放，再装原生
    工单；若需要监测与原生工单**同时在线**，应改用点表策略，或在工单
    `eject` 后挂载监测卡、需要出束时以同一 proof 重新 `fit`（ staged 卡片
    与收据均保留）。
- **点表卡**：使用另一组有限点表（本题恰为 4 格），不占原生槽，因而可与
  监测卡并发；代价是**只认证列出的标记**，窗口内其他输入（如 `x=4`）得到
  `uncertified`，不会给接收端一个猜测值，也不能提供连续中间刻度。

挡光版策略也按卡种区分：新的合批投影标尺是实时换算卡，新请求读取**当前**
挡光修订；既有人工折线卡保持制卡时捕获的挡光页（`shadow_at_prepare`）回放
语义，人工标尺与监测卡的原有测试与用法不变。旧脉冲标识的重放始终直接返回
写入时的真实收据，与当前挡光版无关。
