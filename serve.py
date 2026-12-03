#!/usr/bin/env python3
"""Local dev server for the viewer (and for replay folders) that never serves stale files.

    python3 viewer/serve.py [port]                        the viewer (default port 5010)
    python3 viewer/serve.py 5012 --dir REPLAYS            a folder of replays that the
                                                          viewer can open with ?src=
                                                          (--cors is automatic with --dir)

Same as `python3 -m http.server`, plus:
  - `Cache-Control: no-cache`: the browser checks for a newer copy of every file on each
    load (unchanged files come back as a cheap 304), so it never keeps using an old
    character pack or decoder after a rebuild;
  - with --cors, `Access-Control-Allow-Origin: *`: lets the viewer, which runs on another
    address (a different port counts), read these files. Without it the browser blocks
    `?src=http://host:5012/game.rpl`.
"""
import argparse
import functools
import http.server
import os


class Handler(http.server.SimpleHTTPRequestHandler):
    cors = False

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        if self.cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("port", nargs="?", type=int, default=5011)
    viewer_dir = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--dir", default=viewer_dir,
                    help="folder to serve (default: the viewer); another folder (e.g. "
                         "replays) gets --cors automatically")
    ap.add_argument("--bind", default="",
                    help="address to listen on (default: all; 127.0.0.1 = this computer only)")
    ap.add_argument("--cors", action="store_true",
                    help="allow pages on other addresses to read these files")
    ap.add_argument("--no-cors", action="store_true", help="never send the CORS header")
    a = ap.parse_args()
    # a replay folder is only useful to the viewer if the viewer may read it
    if os.path.abspath(a.dir) != viewer_dir and not a.no_cors:
        a.cors = True
    if a.no_cors:
        a.cors = False
    handler = functools.partial(type("H", (Handler,), {"cors": a.cors}), directory=a.dir)
    with http.server.ThreadingHTTPServer((a.bind, a.port), handler) as srv:
        print("serving %s on port %d (no-cache%s)" % (a.dir, a.port, ", CORS" if a.cors else ""))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
