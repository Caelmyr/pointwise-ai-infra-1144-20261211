#!/usr/bin/env bash
# RailBeam 合批校准与实际出束的一键复跑（Python 3.11 标准库）。
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="${PWD}/src${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 repro/reproduce.py "$@"
