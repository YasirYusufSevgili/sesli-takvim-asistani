"""Türkçe Akıllı Takvim ve Sesli Asistan ana giriş noktası."""

from __future__ import annotations

import argparse
from typing import Optional

from app.cli import run_cli_repl, run_daemon, run_once
from app.config import AppConfig
from app.web import run_web_server
from nlu.train import main as train_main


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sesli-takvim",
        description="Türkçe sesli/yazılı komutlu akıllı takvim ve hatırlatma asistanı.",
    )
    parser.add_argument("--env-file", default=".env", help=".env yapılandırma dosyası yolu")
    sub = parser.add_subparsers(dest="mode")

    sub.add_parser("cli", help="Etkileşimli CLI asistanını başlat (varsayılan)")

    web_p = sub.add_parser("web", help="Web arayüzünü ve zamanlayıcıyı başlat")
    web_p.add_argument("--host", default=None, help="Dinlenecek IP adresi")
    web_p.add_argument("--port", type=int, default=None, help="Dinlenecek port")

    sub.add_parser("daemon", help="Sadece arka plan hatırlatma ve brifing servisini çalıştır")

    once_p = sub.add_parser("once", help="Tek bir komut çalıştır ve çık")
    once_p.add_argument("command", nargs="?", default=None, help="Türkçe komut metni")
    once_p.add_argument("--voice", action="store_true", help="Komutu mikrofondan al")

    sub.add_parser("briefing", help="Bugünkü sabah brifingini hemen seslendir")

    train_p = sub.add_parser("train", help="Türkçe NLU modelini yeniden eğit")
    train_p.add_argument("--dataset", default=None, help="Veri seti yolu")
    train_p.add_argument("--output", default=None, help="Model çıktı yolu")
    train_p.add_argument("--strict-min-accuracy", type=float, default=0.0, help="Asgari doğruluk eşiği")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = AppConfig.from_env(args.env_file)

    mode = args.mode or "cli"
    if mode == "cli":
        return run_cli_repl(config)
    if mode == "web":
        return run_web_server(config, host=args.host, port=args.port)
    if mode == "daemon":
        return run_daemon(config)
    if mode == "once":
        return run_once(config, command=args.command, voice=args.voice)
    if mode == "briefing":
        return run_once(config, command="Bugünkü programımı söyle", voice=False)
    if mode == "train":
        train_args: list[str] = []
        if args.dataset:
            train_args.extend(["--dataset", args.dataset])
        if args.output:
            train_args.extend(["--output", args.output])
        if args.strict_min_accuracy:
            train_args.extend(["--strict-min-accuracy", str(args.strict_min_accuracy)])
        return train_main(train_args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
