#!/usr/bin/env python3
"""RailBeam 合批校准 + 原生/点表出束的完整复跑材料（仅用 Python 3.11 标准库）。

通过两个真实入口驱动同一份代码：
  1. CLI 子进程：``python -m railbeam --ledger <file> <operation> --json ...``
  2. HTTP 接收端子进程：``python -m railbeam --ledger <file> serve --port ...``

复现任务书场景：
  * 纸路 input/output 均为 [0,8]，逐点表容量 4；
  * 四份有效 sight：(0,1)、(2,10/3)、(6,26/5)、(8,17/3)；
  * 台账 A 按 {r1,r3}/{r2,r4} 两个分片上传并重试等价分片；
  * 独立台账 B 用另一种分片分界（低 x 对 / 高 x 对 / blank 分片）封样；
  * 校准得到唯一可逆标尺 y=(8x+4)/(x+4)，规范系数 [8,4,1,4]；
  * 主链选原生卡（连续窗口认证）：先无遮挡真实出束 x=6，再发布挡光带
    [4,21/4]，重开接收端，重放旧脉冲，再用新脉冲请求 x=6、x=8，
    并复查中间刻度 x=4 与闭区间边缘 x=3；
  * 另在独立台账演示四格点表策略与监测卡共用原生槽的调度代价。

产物写入 ``repro/run/artifacts/*.json``，汇总与逐项断言写入
``repro/run/artifacts/summary.json``；任何断言失败以非零码退出。
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path
from urllib.error import HTTPError as UrlHTTPError
from urllib.request import Request, urlopen

REPRO_DIR = Path(__file__).resolve().parent
ROOT = REPRO_DIR.parent
RUN_DIR = REPRO_DIR / 'run'
LEDGER_DIR = RUN_DIR / 'ledgers'
ART_DIR = RUN_DIR / 'artifacts'
LOG_DIR = RUN_DIR / 'logs'

ENV = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'}

RAIL = {'rail': 'paper', 'bench': 'sheet-bench', 'input': [0, 8], 'output': [0, 8], 'pockets': 4}
WIDE_RAIL = {'rail': 'wide', 'bench': 'sheet-bench', 'input': [0, 8], 'output': [0, 100], 'pockets': 4}
RUN_NAME = 'paper-seal'
METER = 'camera-replaced'
# (reading, x, y) —— 顺序即任务书列出的第一..第四份观测。
OBS = [('r1', 0, '1'), ('r2', 2, '10/3'), ('r3', 6, '26/5'), ('r4', 8, '17/3')]
CANONICAL = [8, 4, 1, 4]
EXACT = {'0': '1', '2': '10/3', '3': '4', '4': '9/2', '6': '26/5', '8': '17/3'}
BAND = [4, Fraction(21, 4)]

CHECKS: list[dict] = []
FAILURES: list[str] = []


def check(name, ok, detail=''):
    CHECKS.append({'check': name, 'ok': bool(ok), 'detail': str(detail)})
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f' — {detail}' if detail else ''))
    if not ok:
        FAILURES.append(name)


def artifact(name, data):
    path = ART_DIR / f'{name}.json'
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')
    return data


def cli(ledger: Path, action: str, packet: dict):
    proc = subprocess.run(
        [sys.executable, '-m', 'railbeam', '--ledger', str(ledger), action, '--json',
         json.dumps(packet, ensure_ascii=False)],
        cwd=ROOT, env=ENV, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise RuntimeError(f'CLI {action} failed ({proc.returncode}) on {ledger.name}: '
                           f'{proc.stderr.strip() or proc.stdout.strip()}')
    return json.loads(proc.stdout)


def cli_expect_error(ledger: Path, action: str, packet: dict, code: int):
    proc = subprocess.run(
        [sys.executable, '-m', 'railbeam', '--ledger', str(ledger), action, '--json',
         json.dumps(packet, ensure_ascii=False)],
        cwd=ROOT, env=ENV, capture_output=True, text=True, timeout=30)
    assert proc.returncode != 0, f'expected {action} to fail'
    try:
        error = json.loads(proc.stderr)
    except json.JSONDecodeError:
        error = {'error': proc.stderr.strip(), 'code': None}
    check(f'拒绝装卡/查询返回 {code}', error.get('code') == code, error)
    return error


def sight_row(reading, x, y):
    return {'reading': reading, 'tag': 'sight', 'x': x, 'y': y}


def blank_row(reading, x):
    return {'reading': reading, 'tag': 'blank', 'x': x}


def seed_four(ledger: Path, fragments):
    cli(ledger, 'register', RAIL)
    cli(ledger, 'open-capture', {'rail': 'paper', 'run': RUN_NAME, 'meter': METER})
    for fragment, rows in fragments:
        cli(ledger, 'capture', {'rail': 'paper', 'run': RUN_NAME, 'fragment': fragment, 'rows': rows})
    return cli(ledger, 'seal', {'rail': 'paper', 'run': RUN_NAME})


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class Receiver:
    def __init__(self, ledger: Path, port: int, label: str):
        self.ledger = ledger
        self.port = port
        self.label = label
        self.log_handle = open(LOG_DIR / f'server-{label}.log', 'wb')
        self.proc = subprocess.Popen(
            [sys.executable, '-m', 'railbeam', '--ledger', str(ledger), 'serve',
             '--host', '127.0.0.1', '--port', str(port)],
            cwd=ROOT, env=ENV, stdout=self.log_handle, stderr=subprocess.STDOUT)
        self.base = f'http://127.0.0.1:{port}'

    def wait_ready(self, timeout=20):
        deadline = time.time() + timeout
        last = ''
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f'receiver {self.label} exited early; see log')
            try:
                with urlopen(self.base + '/healthz', timeout=1) as answer:
                    if json.load(answer).get('status') == 'ready':
                        return
            except OSError as exc:
                last = str(exc)
                time.sleep(0.15)
        raise RuntimeError(f'receiver {self.label} did not become ready: {last}')

    def post(self, action: str, packet: dict):
        request = Request(self.base + '/v1/' + action,
                          data=json.dumps(packet, ensure_ascii=False).encode('utf-8'),
                          headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urlopen(request, timeout=15) as answer:
                return json.load(answer)
        except UrlHTTPError as exc:
            body = exc.read().decode('utf-8', 'replace')
            raise RuntimeError(f'HTTP {exc.code} /v1/{action}: {body}') from None

    def get(self, path: str):
        with urlopen(self.base + path, timeout=15) as answer:
            return json.load(answer)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        self.log_handle.close()


def phase_batch_calibration():
    print('\n=== 阶段 1：合批校准（两种分批 + 独立台账 + 上传重试）===')
    ledger_a = LEDGER_DIR / 'ledger-a.sqlite3'
    seal_a = seed_four(ledger_a, [
        ('batch-13', [sight_row('r1', 0, '1'), sight_row('r3', 6, '26/5')]),
        ('batch-24', [sight_row('r2', 2, '10/3'), sight_row('r4', 8, '17/3'),
                      blank_row('blank-5', 5)]),
    ])
    artifact('01-seal-a', seal_a)
    # 等价上传重试：换序 + 等价整数比写法，分片证明与结果必须不变。
    retry = cli(ledger_a, 'capture', {'rail': 'paper', 'run': RUN_NAME, 'fragment': 'batch-13', 'rows': [
        sight_row('r3', '6', '52/10'), sight_row('r1', '0/1', '1/1')]})
    fragment_a = cli(ledger_a, 'fragment', {'rail': 'paper', 'run': RUN_NAME, 'fragment': 'batch-13'})
    check('等价分片重试不产生新上传且证明不变', retry['created'] is False
          and retry['proof'] == fragment_a['proof'], retry['proof'])

    cal_a = cli(ledger_a, 'calibrate', {'rail': 'paper', 'run': RUN_NAME, 'profile': 'proj-paper',
                                       'ticks': [0, 2, 3, 4, 6, 8]})
    artifact('02-calibration-a', cal_a)
    check('台账A 校准状态 ready', cal_a['status'] == 'ready', cal_a['status'])
    check('台账A 规范系数为 [8,4,1,4]', cal_a['coefficients'] == CANONICAL, cal_a['coefficients'])
    check('台账A 证据为 4 份 sight、1 份 blank',
          (cal_a['sight_count'], cal_a['blank_count']) == (4, 1),
          f"sight={cal_a['sight_count']} blank={cal_a['blank_count']}")
    check('台账A 标尺可逆转（行列式 28）', cal_a['ruler']['coefficients'] == CANONICAL)
    positions = {item['x']: item['y'] for item in cal_a['positions']}
    check('台账A 目标刻度精确输出', positions == EXACT, positions)
    query_a = cli(ledger_a, 'calibration', {'rail': 'paper', 'run': RUN_NAME, 'ticks': [3, 4]})
    artifact('03-calibration-a-query', query_a)
    check('calibration 回查证明与系数稳定',
          query_a['proof'] == cal_a['proof'] and query_a['coefficients'] == CANONICAL
          and query_a['positions'] == [{'x': '3', 'y': '4'}, {'x': '4', 'y': '9/2'}])
    profile_pos = cli(ledger_a, 'positions',
                      {'rail': 'paper', 'profile': 'proj-paper', 'ticks': [0, 3, 4, 6, 8]})
    artifact('04-positions-published-profile', profile_pos)
    check('已发布标尺可经 positions 精确读位',
          {p['x']: p['y'] for p in profile_pos['positions']}
          == {'0': '1', '3': '4', '4': '9/2', '6': '26/5', '8': '17/3'})
    diag_proj = cli(ledger_a, 'diagnose',
                     {'rail': 'paper', 'run': RUN_NAME, 'profile': 'proj-paper'})
    artifact('05-diagnose-projective', diag_proj)
    check('新标尺对四份证据残差全为 0', diag_proj['largest_error'] == '0'
          and all(row['error'] == '0' for row in diag_proj['rows']), diag_proj['largest_error'])
    chord = cli(ledger_a, 'diagnose', {'rail': 'paper', 'run': RUN_NAME})
    artifact('06-diagnose-endpoint-chord', chord)
    check('端点弦不能满足中间观测（最大残差 7/6）',
          chord['state'] == 'ready' and chord['largest_error'] == '7/6'
          and chord['knots'] == [{'x': '0', 'y': '1'}, {'x': '8', 'y': '17/3'}],
          chord['largest_error'])
    verify = cli(ledger_a, 'verify-run', {'rail': 'paper', 'run': RUN_NAME})
    check('封样证据稽核通过', verify['verified'] is True and verify['counts']['sight'] == 4)

    # 独立台账 B：不同分片分界（按 x 相邻分组）、行顺序打乱、同样读数。
    ledger_b = LEDGER_DIR / 'ledger-b.sqlite3'
    seal_b = seed_four(ledger_b, [
        ('shard-low', [sight_row('r2', 2, '10/3'), sight_row('r1', 0, 1)]),
        ('shard-high', [sight_row('r4', 8, '17/3'), sight_row('r3', 6, '26/5')]),
        ('shard-blank', [blank_row('blank-5', 5)]),
    ])
    artifact('07-seal-b', seal_b)
    check('不同分片/顺序得到同一封样摘要', seal_b['seal'] == seal_a['seal'], seal_b['seal'])
    cal_b = cli(ledger_b, 'calibrate', {'rail': 'paper', 'run': RUN_NAME, 'profile': 'proj-paper',
                                        'ticks': [0, 2, 3, 4, 6, 8]})
    artifact('08-calibration-b-repartitioned', cal_b)
    check('独立台账换分批后系数相同', cal_b['coefficients'] == CANONICAL, cal_b['coefficients'])
    check('独立台账换分批后标尺证明相同', cal_b['proof'] == cal_a['proof'], cal_b['proof'])
    check('独立台账换分批后输出值相同',
          {p['x']: p['y'] for p in cal_b['positions']} == EXACT)
    query_b = cli(ledger_b, 'calibration', {'rail': 'paper', 'run': RUN_NAME})
    check('台账B 可稳定回查证据条数', len(query_b['evidence']) == 4 and query_b['status'] == 'ready')

    # 失败证据必须给出明确状态且不能装卡。
    ledger_f = LEDGER_DIR / 'ledger-fail.sqlite3'
    cli(ledger_f, 'register', RAIL)
    cli(ledger_f, 'register', WIDE_RAIL)
    cli(ledger_f, 'open-capture', {'rail': 'paper', 'run': 'too-few', 'meter': METER})
    cli(ledger_f, 'capture', {'rail': 'paper', 'run': 'too-few', 'fragment': 'f', 'rows': [
        sight_row('r1', 0, 1), sight_row('r2', 2, '10/3')]})
    cli(ledger_f, 'seal', {'rail': 'paper', 'run': 'too-few'})
    insufficient = cli(ledger_f, 'calibrate', {'rail': 'paper', 'run': 'too-few'})
    artifact('09-calibration-insufficient', insufficient)
    check('两份证据判定 insufficient', insufficient['status'] == 'insufficient'
          and insufficient['ruler'] is None, insufficient['status'])
    cli_expect_error(ledger_f, 'scale', {'rail': 'paper', 'profile': 'proj-paper'}, 404)

    cli(ledger_f, 'open-capture', {'rail': 'wide', 'run': 'mess', 'meter': METER})
    cli(ledger_f, 'capture', {'rail': 'wide', 'run': 'mess', 'fragment': 'f', 'rows': [
        sight_row('a', 0, 0), sight_row('b', 1, 1), sight_row('c', 2, 4), sight_row('d', 3, 9)]})
    cli(ledger_f, 'seal', {'rail': 'wide', 'run': 'mess'})
    conflict = cli(ledger_f, 'calibrate',
                  {'rail': 'wide', 'run': 'mess', 'profile': 'must-not-install'})
    artifact('10-calibration-conflict', conflict)
    check('矛盾证据判定 conflict（rank 4）', conflict['status'] == 'conflict'
          and conflict['rank'] == 4 and conflict['profile_created'] is False, conflict['status'])
    cli_expect_error(ledger_f, 'scale', {'rail': 'wide', 'profile': 'must-not-install'}, 404)
    return cal_a


def phase_native_http_restart():
    print('\n=== 阶段 2：原生卡真实 prepare/fit/emit + 挡光 + 重开接收端 ===')
    ledger = LEDGER_DIR / 'ledger-native.sqlite3'
    seed_four(ledger, [
        ('batch-13', [sight_row('r1', 0, '1'), sight_row('r3', 6, '26/5')]),
        ('batch-24', [sight_row('r2', 2, '10/3'), sight_row('r4', 8, '17/3')]),
    ])
    port = free_port()
    server = Receiver(ledger, port, 'native-1')
    server.wait_ready()
    artifact('11-health-routes', server.get('/routes'))
    try:
        cal = server.post('calibrate', {'rail': 'paper', 'run': RUN_NAME, 'profile': 'proj-paper',
                                       'ticks': [0, 2, 3, 4, 6, 8]})
        artifact('12-http-calibrate-native', cal)
        check('HTTP 合批校准系数正确', cal['coefficients'] == CANONICAL and cal['ready'])

        mid = server.post('positions', {'rail': 'paper', 'profile': 'proj-paper', 'ticks': [3, 4]})
        check('HTTP 读中间刻度 x=3→4, x=4→9/2',
              [p['y'] for p in mid['positions']] == ['4', '9/2'])

        monitor = server.post('mount-monitor',
                              {'rail': 'paper', 'monitor': 'cam-ref', 'reference_x': 0, 'reference_y': 1})
        monitor_read = server.post('monitor', {'rail': 'paper', 'monitor': 'cam-ref'})
        bay_with_monitor = server.post('bay', {'rail': 'paper'})
        artifact('13-monitor-before-job', {'mount': monitor, 'read': monitor_read, 'bay': bay_with_monitor})
        check('空闲原生槽可安装并读取独立监测卡',
              monitor_read['reference_y'] == '1' and bay_with_monitor['native']['kind'] == 'monitor')
        server.post('release-monitor', {'rail': 'paper', 'monitor': 'cam-ref'})
        bay_free = server.post('bay', {'rail': 'paper'})
        check('释放监测卡后原生槽空闲', bay_free['native'] is None)

        plan = server.post('prepare', {'rail': 'paper', 'job': 'strip-native',
                                       'profile': 'proj-paper', 'layout': 'native',
                                       'window': [0, 8], 'ticks': [0, 2, 6, 8]})
        artifact('14-native-prepare', plan)
        check('原生工单携带 projective 连续材料与 live 挡光策略',
              plan['material'] == {'format': 'projective', 'coefficients': CANONICAL}
              and plan['gate_policy'] == 'live' and plan['shadow_at_prepare'] == 0
              and plan['native_slots'] == 1)
        fitted = server.post('fit', {'rail': 'paper', 'job': 'strip-native', 'proof': plan['proof']})
        artifact('15-native-fit', fitted)
        check('工单 fit 成功', fitted['created'] is True and fitted['layout'] == 'native')

        marks = server.post('check-marks', {'rail': 'paper', 'job': 'strip-native'})
        artifact('16-check-marks-initial', marks)
        check('无遮挡时四个规定标记全部可出束且输出精确',
              [m['x'] for m in marks['marks']] == ['0', '2', '6', '8']
              and [m['y'] for m in marks['marks']] == ['1', '10/3', '26/5', '17/3']
              and marks['can_energize'] == 4 and marks['shadow_revision'] == 0)

        first = server.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                     'pulse': 'pulse-x6-initial', 'x': 6})
        artifact('17-emit-x6-before-shade', first)
        check('首次真实请求 x=6 无遮挡出束',
              first['sequence'] == 1 and first['y'] == '26/5' and first['outcome'] == 'emitted'
              and first['energized'] is True and first['shadow_revision'] == 0 and first['band'] is None,
              f"seq={first['sequence']} y={first['y']}")
        status1 = server.post('head-status', {'rail': 'paper', 'job': 'strip-native'})
        check('首次出束后实际出束计数=1', status1['energized'] == 1 and status1['attempts'] == 1, status1)

        shade = server.post('set-shade', {'rail': 'paper', 'change': 'band-4-to-21-4',
                                          'expect_revision': 0, 'bands': [[4, '21/4']]})
        artifact('18-set-shade-band', shade)
        check('挡光带发布为 revision 1 的闭区间 [4,21/4]',
              shade['revision'] == 1 and shade['bands'] == [['4', '21/4']])
        passable = []
        for value in ['4', '21/4', '9/2', '26/5', '17/3']:
            view = server.post('passable', {'rail': 'paper', 'output': value})
            passable.append({'output': value, 'shadowed': view['shadowed'], 'band': view['band']})
        artifact('19-passable-probes', passable)
        expected_shadow = {str(v): (BAND[0] <= Fraction(v) <= BAND[1])
                           for v in ['4', '21/4', '9/2', '26/5', '17/3']}
        check('挡光带闭区间端点与内部判定精确',
              all(row['shadowed'] == expected_shadow[row['output']] for row in passable),
              {row['output']: row['shadowed'] for row in passable})
    finally:
        server.stop()
        artifact('20-server-native-1-stopped', {'stopped': True, 'port': port})

    # 重开接收进程：同一台账、同一端口、全新进程。
    server2 = Receiver(ledger, port, 'native-2-restart')
    server2.wait_ready()
    try:
        health = server2.get('/healthz')
        check('接收端进程重开后健康', health == {'status': 'ready'}, health)
        replay = server2.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                       'pulse': 'pulse-x6-initial', 'x': 6})
        artifact('21-replay-after-restart', replay)
        check('旧脉冲标识同参重放返回当时真实收据且不再出束',
              replay['replayed'] is True and replay['sequence'] == 1
              and replay['outcome'] == 'emitted' and replay['shadow_revision'] == 0
              and replay['y'] == '26/5' and replay['band'] is None,
              f"seq={replay['sequence']} replayed={replay['replayed']}")
        status_after_replay = server2.post('head-status', {'rail': 'paper'})
        check('重放不增加尝试/出束计数',
              status_after_replay['attempts'] == 1 and status_after_replay['energized'] == 1,
              status_after_replay)

        blocked6 = server2.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                         'pulse': 'pulse-x6-blocked-live', 'x': 6})
        artifact('22-new-x6-blocked', blocked6)
        check('重启后新请求 x=6 在当前闭区间挡光带被阻断并回传具体带',
              blocked6['outcome'] == 'blanked' and blocked6['energized'] is False
              and blocked6['shadow_revision'] == 1 and blocked6['band'] == ['4', '21/4']
              and blocked6['y'] == '26/5', blocked6['band'])

        safe8 = server2.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                       'pulse': 'pulse-x8-safe-live', 'x': 8})
        artifact('23-new-x8-emitted', safe8)
        check('已安全标记 x=8 仍由原工单真实交付',
              safe8['outcome'] == 'emitted' and safe8['energized'] is True
              and safe8['shadow_revision'] == 1 and safe8['y'] == '17/3' and safe8['band'] is None)

        edge3 = server2.post('preview', {'rail': 'paper', 'job': 'strip-native', 'x': 3})
        middle4 = server2.post('preview', {'rail': 'paper', 'job': 'strip-native', 'x': 4})
        artifact('24-native-edge-and-middle-preview', {'x3': edge3, 'x4': middle4})
        check('原生复查 x=3 落在闭区间左边缘 y=4 被挡',
              edge3['y'] == '4' and edge3['outcome'] == 'blanked' and edge3['band'] == ['4', '21/4'])
        check('原生复查中间刻度 x=4 → y=9/2 在带内被挡',
              middle4['y'] == '9/2' and middle4['outcome'] == 'blanked'
              and middle4['band'] == ['4', '21/4'])

        # 把两处原生复查也落成真实收据，证明阻断不增加实际出束数。
        blocked4 = server2.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                         'pulse': 'pulse-x4-middle-blocked', 'x': 4})
        blocked3 = server2.post('emit', {'rail': 'paper', 'job': 'strip-native',
                                         'pulse': 'pulse-x3-edge-blocked', 'x': 3})
        artifact('25-native-x3-x4-block-receipts', {'x4': blocked4, 'x3': blocked3})
        check('x=4/x=3 阻断收据均为 blanked 且带信息具体',
              blocked4['outcome'] == 'blanked' and blocked4['band'] == ['4', '21/4']
              and blocked3['outcome'] == 'blanked' and blocked3['band'] == ['4', '21/4'])

        final_status = server2.post('head-status', {'rail': 'paper', 'job': 'strip-native'})
        meter = server2.post('output-meter', {'rail': 'paper', 'job': 'strip-native'})
        audits = {pulse: server2.post('audit-pulse', {'rail': 'paper', 'pulse': pulse})
                  for pulse in ['pulse-x6-initial', 'pulse-x6-blocked-live', 'pulse-x8-safe-live',
                                'pulse-x4-middle-blocked', 'pulse-x3-edge-blocked']}
        job_audit = server2.post('audit-job', {'rail': 'paper', 'job': 'strip-native'})
        receipts = server2.post('pulses', {'rail': 'paper', 'limit': 20})
        artifact('26-native-final-counts',
                 {'status': final_status, 'meter': meter, 'audits': audits,
                  'job_audit': job_audit, 'receipts': receipts['receipts']})
        check('原生链最终尝试 5、实际出束 2、阻断 3',
              final_status['attempts'] == 5 and final_status['energized'] == 2
              and final_status['outcomes'] == {'emitted': 2, 'blanked': 3,
                                               'uncertified': 0, 'outside-output': 0},
              final_status)
        check('分挡光版计数：rev0 出束1；rev1 出束1/阻断3',
              meter['by_revision'] == [
                  {'revision': 0, 'attempts': 1,
                   'outcomes': {'emitted': 1, 'blanked': 0, 'uncertified': 0, 'outside-output': 0}},
                  {'revision': 1, 'attempts': 4,
                   'outcomes': {'emitted': 1, 'blanked': 3, 'uncertified': 0, 'outside-output': 0}}],
              meter['by_revision'])
        check('五张收据均与台账事件和挡光版稽核链接',
              all(item['linked'] for item in audits.values())
              and audits['pulse-x6-initial']['shadow_revision'] == 0
              and audits['pulse-x6-blocked-live']['is_in_recorded_band'] is True
              and job_audit['fitted'] is True and job_audit['mounted_consistent'] is True)
        check('收据列表恰好 5 张且重放未新增行', len(receipts['receipts']) == 5,
              [r['pulse'] for r in receipts['receipts']])
    finally:
        server2.stop()


def phase_indexed_strategy():
    print('\n=== 阶段 3：四格点表策略 + 监测卡共用原生槽（CLI 真实入口）===')
    ledger = LEDGER_DIR / 'ledger-indexed.sqlite3'
    seed_four(ledger, [('all-four', [sight_row(r, x, y) for r, x, y in OBS])])
    cal = cli(ledger, 'calibrate', {'rail': 'paper', 'run': RUN_NAME, 'profile': 'proj-points',
                                    'ticks': [0, 2, 6, 8]})
    check('点表策略校准同样得到 [8,4,1,4]', cal['coefficients'] == CANONICAL)
    monitor = cli(ledger, 'mount-monitor',
                  {'rail': 'paper', 'monitor': 'monitor-idx', 'reference_x': 0, 'reference_y': 1})
    plan = cli(ledger, 'prepare', {'rail': 'paper', 'job': 'strip-points',
                                   'profile': 'proj-points', 'layout': 'indexed',
                                   'window': [0, 8], 'ticks': [0, 2, 6, 8]})
    artifact('27-indexed-prepare', {'monitor_mount': monitor, 'plan': plan})
    check('点表工单占用 4 个逐点口袋、不占原生槽',
          plan['layout'] == 'indexed' and plan['indexed_pockets'] == 4 and plan['native_slots'] == 0
          and plan['material'] == {'format': 'points'} and plan['gate_policy'] == 'live')
    fitted = cli(ledger, 'fit', {'rail': 'paper', 'job': 'strip-points', 'proof': plan['proof']})
    bay = cli(ledger, 'bay', {'rail': 'paper'})
    monitor_read = cli(ledger, 'monitor', {'rail': 'paper', 'monitor': 'monitor-idx'})
    artifact('28-indexed-bay-monitor', {'fit': fitted, 'bay': bay, 'monitor': monitor_read})
    check('点表工单与监测卡同时在用：原生槽归监测卡、4 口袋归工单',
          fitted['created'] is True and bay['native']['owner'] == 'monitor-idx'
          and bay['native']['kind'] == 'monitor' and bay['used_pockets'] == 4
          and monitor_read['reference_y'] == '1')
    marks = []
    for name, x, expected in [('mark-x0', 0, '1'), ('mark-x2', 2, '10/3'),
                              ('mark-x6', 6, '26/5'), ('mark-x8', 8, '17/3')]:
        receipt = cli(ledger, 'emit', {'rail': 'paper', 'job': 'strip-points', 'pulse': name, 'x': x})
        marks.append(receipt)
    artifact('29-indexed-four-mark-receipts', marks)
    check('点表策略兑现四个规定标记的真实出束收据',
          all(r['outcome'] == 'emitted' and r['energized'] for r in marks)
          and [r['y'] for r in marks] == ['1', '10/3', '26/5', '17/3'],
          [(r['pulse'], r['y'], r['outcome']) for r in marks])
    cli(ledger, 'set-shade', {'rail': 'paper', 'change': 'indexed-band', 'expect_revision': 0,
                              'bands': [[4, '21/4']]})
    blocked6 = cli(ledger, 'emit', {'rail': 'paper', 'job': 'strip-points',
                                    'pulse': 'idx-x6-blocked', 'x': 6})
    missing4 = cli(ledger, 'emit', {'rail': 'paper', 'job': 'strip-points',
                                   'pulse': 'idx-x4-not-listed', 'x': 4})
    safe2 = cli(ledger, 'emit', {'rail': 'paper', 'job': 'strip-points',
                                 'pulse': 'idx-x2-safe', 'x': 2})
    status = cli(ledger, 'head-status', {'rail': 'paper', 'job': 'strip-points'})
    meter = cli(ledger, 'output-meter', {'rail': 'paper', 'job': 'strip-points'})
    bay_after = cli(ledger, 'bay', {'rail': 'paper'})
    artifact('30-indexed-shade-counts', {'x6': blocked6, 'x4': missing4, 'x2': safe2,
                                         'status': status, 'meter': meter, 'bay': bay_after})
    check('点表 x=6 按当前带阻断并回传区间',
          blocked6['outcome'] == 'blanked' and blocked6['band'] == ['4', '21/4'])
    check('未列出的 x=4 判 uncertified，不猜输出、不出束',
          missing4['outcome'] == 'uncertified' and missing4['y'] is None
          and missing4['band'] is None and missing4['energized'] is False)
    check('点表内安全标记 x=2 继续交付', safe2['outcome'] == 'emitted' and safe2['y'] == '10/3')
    check('点表链计数 attempts=7 energized=5（四标记+x2）',
          status['attempts'] == 7 and status['energized'] == 5
          and status['outcomes']['blanked'] == 1 and status['outcomes']['uncertified'] == 1, status)
    check('挡光全过程监测卡仍可读、原生槽仍归监测卡',
          bay_after['native']['owner'] == 'monitor-idx'
          and cli(ledger, 'monitor', {'rail': 'paper', 'monitor': 'monitor-idx'})['reference_y'] == '1')


def main():
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    LEDGER_DIR.mkdir(parents=True)
    ART_DIR.mkdir(parents=True)
    LOG_DIR.mkdir(parents=True)
    print('RailBeam 批量标尺校准与实际出束复跑')
    print(f'项目根目录: {ROOT}')
    print(f'产物目录: {ART_DIR}')
    phase_batch_calibration()
    phase_native_http_restart()
    phase_indexed_strategy()
    summary = {
        'canonical_coefficients': CANONICAL,
        'exact_outputs': EXACT,
        'checks': CHECKS,
        'passed': len(CHECKS) - len(FAILURES),
        'failed': len(FAILURES),
        'failures': FAILURES,
    }
    artifact('summary', summary)
    print('\n=== 汇总 ===')
    print(f"断言 {summary['passed']} 通过 / {summary['failed']} 失败；明细见 {ART_DIR / 'summary.json'}")
    if FAILURES:
        print('失败项: ' + ', '.join(FAILURES), file=sys.stderr)
        return 1
    print('全部复跑断言通过。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
