import sys


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--service":
        from pomona.service import run_as_service
        run_as_service()
        return 0
    from pomona.cli import main as cli_main
    return cli_main()


if __name__ == "__main__":
    sys.exit(main())
