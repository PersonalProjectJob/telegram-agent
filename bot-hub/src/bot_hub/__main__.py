from __future__ import annotations

import argparse
import getpass
import logging
import sys

from . import auth, config as config_module
from .server import HubServer

log = logging.getLogger("bot_hub")


def set_password(config: config_module.Config) -> int:
    if config.password_file is None:
        print("Thêm khóa password_file vào config trước.", file=sys.stderr)
        return 2
    first = getpass.getpass("Mật khẩu mới: ")
    if len(first) < auth.MIN_LENGTH:
        print(f"Mật khẩu cần ít nhất {auth.MIN_LENGTH} ký tự.", file=sys.stderr)
        return 2
    if first != getpass.getpass("Nhập lại: "):
        print("Hai lần nhập không khớp.", file=sys.stderr)
        return 2
    try:
        auth.write_password(config.password_file, first)
    except OSError:
        print("Không ghi được file mật khẩu.", file=sys.stderr)
        return 1
    print("Đã lưu. Khởi động lại Bot Hub để áp dụng.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bot_hub", description="Read-only web admin for bots.")
    parser.add_argument("command", nargs="?", choices=("serve", "set-password"), default="serve")
    parser.add_argument("--config", required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = config_module.load(args.config)
        if args.command == "set-password":
            return set_password(config)
        server = HubServer(config)
    except config_module.ConfigError as error:
        log.error("refusing to start: %s", error)
        return 2
    except OSError:
        log.error("cannot listen on the configured address")
        return 1
    log.info("listening on %s:%s", config.host, server.server_address[1])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
