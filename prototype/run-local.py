from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'prototype' / 'frontend'
API_URL = 'http://127.0.0.1:5000/api/health'


def ensure_port_is_free(port: int) -> None:
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', port))
        except OSError as error:
            raise RuntimeError(f'端口{port}已被占用，请先确认占用程序。') from error


def main() -> int:
    node = shutil.which('node.exe') or shutil.which('node')
    vite = FRONTEND / 'node_modules' / 'vite' / 'bin' / 'vite.js'
    if not node or not vite.is_file():
        raise RuntimeError('网页依赖未安装。请先在prototype/frontend执行npm install。')
    ensure_port_is_free(5000)
    ensure_port_is_free(5173)
    environment = os.environ.copy()
    environment['HOST'] = '127.0.0.1'
    environment['PORT'] = '5000'
    environment['VITE_API_BASE'] = 'http://127.0.0.1:5000/api'
    api = subprocess.Popen([sys.executable, str(ROOT / 'prototype' / 'backend' / 'app.py')], cwd=ROOT, env=environment)
    web = subprocess.Popen([node, str(vite), '--host=127.0.0.1', '--port=5173'], cwd=FRONTEND, env=environment)
    try:
        for _ in range(30):
            if api.poll() is not None or web.poll() is not None:
                raise RuntimeError('本地服务启动失败，请检查上方进程输出。')
            try:
                with urllib.request.urlopen(API_URL, timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError('API健康检查超时。')
        print('研究系统已启动，按 Ctrl+C 可同时停止前后端。')
        print('网页地址：http://127.0.0.1:5173/')
        while api.poll() is None and web.poll() is None:
            time.sleep(0.5)
        return api.returncode or web.returncode or 0
    except KeyboardInterrupt:
        print('\n正在停止本地服务。')
        return 0
    finally:
        for process in (web, api):
            if process.poll() is None:
                process.terminate()
        for process in (web, api):
            if process.poll() is None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    raise SystemExit(main())
