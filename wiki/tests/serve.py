"""Static test server with room for concurrent graph-library module requests."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ThreadingHTTPServer.request_queue_size = 128
with ThreadingHTTPServer(('127.0.0.1', 3201), partial(SimpleHTTPRequestHandler, directory='dist')) as server:
    server.serve_forever()
