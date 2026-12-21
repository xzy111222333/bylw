"""仅向本机提供练习与第一轮页面，不提供协调映射或目录列表。"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

BASE = Path(__file__).resolve().parent / '人工包_v1_修复版'
ALLOWED = {'/': 'index.html', '/index.html': 'index.html'}
for person in ('甲', '乙'):
    for stage in ('练习', '第一轮试标'):
        ALLOWED[f'/{person}/{stage}.html'] = f'{person}/{stage}.html'


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        relative = ALLOWED.get(path)
        if relative is None:
            self.send_error(404, 'Page not available')
            return
        try:
            data = (BASE / relative).read_bytes()
        except FileNotFoundError:
            self.send_error(503, 'Build the annotation package first')
            return
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'查看人工标注材料 http://127.0.0.1:{args.port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
