"""Android and standalone entrypoint for Paperify."""
import os
import sys


def main():
    if (
        sys.platform == 'android'
        or 'ANDROID_ARGUMENT' in os.environ
        or 'ANDROID_PRIVATE' in os.environ
    ):
        os.environ['PAPERIFY_ANDROID'] = '1'
        os.environ['PAPERIFY_LOCK_BRANDING'] = '1'
    from paperify.app import run
    return run()


if __name__ == '__main__':
    sys.exit(main())
