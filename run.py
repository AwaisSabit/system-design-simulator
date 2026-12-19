"""Run the system design simulator.

Usage:
    python run.py            # http://127.0.0.1:5000
    python run.py --port 8000
"""

import argparse

from sysdesign.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    app = create_app()
    print(f"System design simulator: http://{args.host}:{args.port}/")
    print("Concept guide:           "
          f"http://{args.host}:{args.port}/concepts")
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
