import http.server
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass
    def do_GET(self):
        body = bytes(i % 251 for i in range(1000000 if self.path == '/huge' else 150001))
        self.send_response(503 if self.path == '/busy' else 200)
        if self.path == '/short':                       # says more than it sends
            self.send_header('Content-Length', str(len(body) + 10)); self.end_headers(); self.wfile.write(body); self.close_connection = True
            return
        if self.path == '/headers':
            for i in range(24): self.send_header(f'X-{i}', 'v' * (1500 if i == 9 else 90))
        if self.path in ('/plain', '/headers', '/busy'):
            self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
            return
        self.send_header('Transfer-Encoding', 'chunked'); self.end_headers()
        at, sizes = 0, [1, 1023, 1024, 1025, 50000, 7]
        try:
            for n in range(10**6):
                part = body[at:at + sizes[n % 6]]; at += len(part)
                if not part: break
                self.wfile.write(b'%x\r\n' % len(part) + part + b'\r\n')
                if self.path == '/cut' and at > 90000:
                    self.wfile.write(b'ffff\r\nabc'); self.close_connection = True
                    return
            self.wfile.write(b'0\r\n\r\n')
        except OSError: pass
server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
print(server.server_port, flush=True)
server.serve_forever()
