import http.server, urllib.parse as u, json
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a): pass
    def do_GET(s):
        q=u.parse_qs(u.urlparse(s.path).query)
        s.send_response(302); s.send_header("Location", q["redirect_uri"][0]+"?"+u.urlencode({"code":"abc","state":q["state"][0]})); s.end_headers()
    def do_POST(s):
        s.rfile.read(int(s.headers.get("Content-Length",0)))
        b=json.dumps({"access_token":"faux","token_type":"bearer","refresh_token":"r","expires_in":14400}).encode()
        s.send_response(200); s.send_header("Content-Type","application/json"); s.end_headers(); s.wfile.write(b)
http.server.HTTPServer(("127.0.0.1",9988),H).serve_forever()
