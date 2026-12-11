# 操作规格

操作接收 JSON。刻度用整数或整数字符串、整数比字符串（例如 `"13/4"`）表示。输出统一为约分后的字符串。名字最多 64 个字符，支持字母、数字、点、下划线和连字符。

## 纸路与采集

`register` 接收 `rail`、`bench`、`input`、`output`、`pockets`。两轴以首末端表示，首端小于末端，首末均在轴上。`pockets` 为逐点卡容量。每条纸路另有一个原生卡槽。`rail` 查询轴和容量，`grid` 接收 `first`、`last`、`divisions` 生成等距刻度。`axes` 可查 `x`、`y` 是否在对应轴上。`bench-status` 和 `bench-rails` 查实物卡槽分布。

`open-capture` 接收 `rail`、`run`、`meter`。`capture` 以 `rail`、`run`、`fragment`、`rows` 附加观测。每行有唯一 `reading`、输入 `x` 和 `tag`。`sight` 行还有输出 `y`，`blank` 行没有输出值。上传重试允许同一组读数换序。`seal` 使用 `rail` 与 `run` 冻结读数，`readings`、`fragment` 和 `fragments` 可查封样和分片。

## 合批投影标尺校准

`calibrate`（同义名 `batch-calibrate`）接收 `rail`、`run`，可选 `profile` 与 `ticks`。它以**同一次封样的全部有效 `sight`** 为证据（`blank` 只计数、不参与拟合），在精确有理数上求解 `y=(a*x+b)/(c*x+d)` 的唯一投影类：四个系数的齐次方程秩为 3 时唯一；规范为互质整数并固定首个非零系数符号，同乘任意非零数或任意整数比缩放都得到同一 `coefficients` 与 `proof`。结果与行顺序、分片边界、等价上传重试无关。

返回 `status`：`ready` 给出 `coefficients`、`ruler`（`{"format":"projective","coefficients":[a,b,c,d]}`）、`proof`、排序后的 `evidence`、`sight_count`/`blank_count`、`rank` 和 `positions`（`ticks` 上的约分精确输出，未要求时为空）。`insufficient`（秩不足 3，证据不能唯一确定）、`conflict`（秩 4，证据与任何投影标尺矛盾）、`undefined`（标尺在某证据输入处分母为零）、`degenerate`（行列式 `a*d-b*c=0`，不可逆）均返回 `ruler:null` 与 `reason`，不发布 profile；附带 `profile` 时响应带 `profile_created:false` 与 `publish_refused`，随后对该 profile 的 `scale` 查询为 404，不能据此装卡。重复调用同一封样结果幂等，`record_created` 标记是否首次落账。

`calibration` 视图接收 `rail`、`run`（可选 `ticks`），稳定回查已记录的证据、状态、系数、标尺证明和目标刻度精确输出；未校准过的封样返回 404。校准成功且带 `profile` 时，标尺以 `projective` 材料写入刻度表，可被 `scale`、`positions`、`diagnose` 和 `prepare` 使用。

## 人工刻度和卡槽

`set-scale` 接收 `rail`、`profile`、`knots`。各结点含 `x` 和 `y`，输入严格递增、输出非递减，结点之间按直线读取。`positions` 读取刻度曲线，`diagnose` 接收 `rail` 与 `run`，可附 `profile` 对照人工刻度。默认诊断报告按有效观测的头尾作参考弦。`compare-profiles` 可对照两张人工刻度表的共同坐标。

`prepare` 接收 `rail`、`job`、`profile`、`layout`、`window` 和 `ticks`。人工折线刻度必须覆盖指定窗口；合批校准发布的 `projective` 标尺在 `native` 布局下认证整个窗口：窗口内分母不得有零点，且两端输出必须在物理输出轴内（行列式非零时映射单调），任一规定标记无定义也拒绝装卡。`native` 把刻度装进原生槽并允许在窗口内定位；`indexed` 只安装选定的 `ticks`，使用逐点容量，点表只认证列出的标记，未列出的位置由 `emit`/`preview` 回 `uncertified`，不猜测输出。卡片响应含 `gate_policy`：人工折线卡为 `pinned`（回放制卡时挡光版 `shadow_at_prepare`），投影校准卡为 `live`（新请求读取当前挡光修订）。`fit` 持 `rail`、`job`、`proof` 装入工单。`eject` 释放已装工单。`bay` 查询当前装载；`mount-monitor` 使用 `rail`、`monitor`、`reference_x`、`reference_y` 安装独立监测卡，`monitor` 和 `release-monitor` 按名称查读与释放。原生槽全机唯一，原生工单与监测卡互斥；点表工单不占原生槽，可与监测卡并发。

## 挡光和输出

`set-shade` 接收 `rail`、`change`、`expect_revision`、`bands`，以完整列表发布输出刻度上的闭区间。`shade` 与 `shade-history` 可读旧版，`passable` 或 `clearance` 可查一个输出值或区间。已装人工折线卡以制卡时的挡光版做回放，收据记录核对的版号；`live` 投影卡的新出束请求始终核对当前挡光版，命中闭区间时 `outcome="blanked"`、`energized=false`，响应与收据携带具体 `band`（如 `["4","21/4"]`），且不增加实际出束数。

`emit` 接收 `rail`、`job`、`pulse`、`x`。返回该次读位是否出束、输出刻度与挡光版（含命中的 `band`）。相同 `pulse` 与工单和刻度重试取原收据（`replayed=true`），即使接收进程重启或挡光版已前进也返回写入时的真实收据，不再次出束。`preview` 可核对当前位置而无需送出脉冲。`head-status` 给出尝试数与实际出束数。`output-meter` 分挡光版核对活动计数，`audit-job` 和 `audit-pulse` 溯源实际收据。
