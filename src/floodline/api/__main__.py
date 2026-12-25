"""Run the API on this computer only: python -m floodline.api [--port 8000]"""

import argparse

import uvicorn

from floodline.api.app import create_app

# The API has no sign-in, so it is never served on another address
_HOST = "127.0.0.1"


def _port(text: str) -> int:
    port = int(text)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be from 1 to 65535")
    return port


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m floodline.api")
    parser.add_argument("--port", type=_port, default=8000)
    port = parser.parse_args().port
    # No access log: a request line holds whatever the caller put in the URL
    uvicorn.run(create_app(), host=_HOST, port=port, access_log=False)


if __name__ == "__main__":
    main()
