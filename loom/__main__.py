import sys


if __name__ == "__main__":
    print("Unsupported invocation: use the 'loom' command-line entrypoint.", file=sys.stderr)
    raise SystemExit(1)
