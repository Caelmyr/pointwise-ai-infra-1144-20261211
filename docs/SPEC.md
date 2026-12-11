# 操作规格

操作接收 JSON。刻度用整数或整数字符串、整数比字符串（例如 `"13/4"`）表示。输出统一为约分后的字符串。名字最多 64 个字符，支持字母、数字、点、下划线和连字符。

## 纸路与采集

`register` 接收 `rail`、`bench`、`input`、`output`、`pockets`。两轴以首末端表示，首端小于末端，首末均在轴上。`pockets` 为逐点卡容量。每条纸路另有一个原生卡槽。`rail` 查询轴和容量，`grid` 接收 `first`、`last`、`divisions` 生成等距刻度。`axes` 可查 `x`、`y` 是否在对应轴上。`bench-status` 和 `bench-rails` 查实物卡槽分布。

`open-capture` 接收 `rail`、`run`、`meter`。`capture` 以 `rail`、`run`、`fragment`、`rows` 附加观测。每行有唯一 `reading`、输入 `x` 和 `tag`。`sight` 行还有输出 `y`，`blank` 行没有输出值。上传重试允许同一组读数换序。`seal` 使用 `rail` 与 `run` 冻结读数，`readings`、`fragment` 和 `fragments` 可查封样和分片。

## 人工刻度和卡槽

`set-scale` 接收 `rail`、`profile`、`knots`。各结点含 `x` 和 `y`，输入严格递增、输出非递减，结点之间按直线读取。`positions` 读取刻度曲线，`diagnose` 接收 `rail` 与 `run`，可附 `profile` 对照人工刻度。默认诊断报告按有效观测的头尾作参考弦。`compare-profiles` 可对照两张人工刻度表的共同坐标。

`prepare` 接收 `rail`、`job`、`profile`、`layout`、`window` 和 `ticks`。人工刻度必须覆盖指定窗口。`native` 把刻度装进原生槽并允许在窗口内定位。`indexed` 只安装选定的 `ticks`，使用逐点容量。`fit` 持 `rail`、`job`、`proof` 装入工单。`eject` 释放已装工单。`bay` 查询当前装载；`mount-monitor` 使用 `rail`、`monitor`、`reference_x`、`reference_y` 安装独立监测卡，`monitor` 和 `release-monitor` 按名称查读与释放。

## 挡光和输出

`set-shade` 接收 `rail`、`change`、`expect_revision`、`bands`，以完整列表发布输出刻度上的闭区间。`shade` 与 `shade-history` 可读旧版，`passable` 或 `clearance` 可查一个输出值或区间。已装人工卡以制卡时的挡光版做回放，收据记录核对的版号。

`emit` 接收 `rail`、`job`、`pulse`、`x`。返回该次读位是否出束、输出刻度与挡光版。相同 `pulse` 与工单和刻度重试取原收据。`preview` 可核对当前位置而无需送出脉冲。`head-status` 给出尝试数与实际出束数。`output-meter` 分挡光版核对活动计数，`audit-job` 和 `audit-pulse` 溯源实际收据。
