from __future__ import annotations

import config
from server import create_server


def main() -> None:
    server = create_server(config.HOST, config.PORT)
    base = f"http://{config.HOST}:{config.PORT}"
    print(f"=== {config.APP_NAME} — Wix Music Distribution App ===")
    print(f"  Dev Preview Shell : {base}/")
    print(f"  Wix Dashboard URL : {base}/dashboard")
    print(f"  Wix Site Widget   : {base}/widget")
    print(f"  Widget Settings   : {base}/widget-settings")
    print(f"  DSP Adapter       : {config.DEFAULT_DSP_ADAPTER}")
    print(f"  Sandbox Mode      : {config.WIX_SANDBOX_MODE}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
