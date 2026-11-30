import argparse
import threading
import webbrowser

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="careertracker", description="Uruchamia Career Mode Tracker."
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="adres nasłuchiwania (domyślnie 127.0.0.1)"
    )
    parser.add_argument("--port", type=int, default=8000, help="port (domyślnie 8000)")
    parser.add_argument(
        "--reload",
        action="store_true",
        help="przeładowanie po zmianie kodu (do pracy nad aplikacją)",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="otwiera aplikację w przeglądarce po uruchomieniu",
    )
    args = parser.parse_args()

    if args.open:
        host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
        url = f"http://{host}:{args.port}"
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()

    uvicorn.run(
        "careertracker.web.app:app", host=args.host, port=args.port, reload=args.reload
    )
