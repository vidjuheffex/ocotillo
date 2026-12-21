"""Serve GET /timecode/1500 on the loopback interface."""

from wsgiref.simple_server import make_server

from ocotillo_frameclock import timecode


def application(environ, start_response):
    path = environ["PATH_INFO"]
    headers = [("Content-Type", "text/plain; charset=utf-8")]
    if not path.startswith("/timecode/"):
        status, text = "404 Not Found", "Use /timecode/<frame>"
    elif environ["REQUEST_METHOD"] != "GET":
        headers.append(("Allow", "GET"))
        status, text = "405 Method Not Allowed", "Use GET"
    else:
        frame = path.removeprefix("/timecode/")
        if frame.isascii() and frame.isdecimal() and len(frame) <= 10:
            status, text = "200 OK", timecode(int(frame))
        else:
            status, text = "400 Bad Request", "Expected 1 to 10 decimal digits"

    body = (text + "\n").encode()
    start_response(status, [*headers, ("Content-Length", str(len(body)))])
    return [body]


if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, application) as server:
        server.serve_forever()
