"""Android and standalone entrypoint for Paperify."""
import os
import sys
import traceback


def main():
    is_android = (
        sys.platform == 'android'
        or 'ANDROID_ARGUMENT' in os.environ
        or 'ANDROID_PRIVATE' in os.environ
    )
    if is_android:
        os.environ['PAPERIFY_ANDROID'] = '1'
        os.environ['PAPERIFY_LOCK_BRANDING'] = '1'
    use_qml = os.environ.get('PAPERIFY_UI', '').strip().lower() == 'qml' or (
        is_android and os.environ.get('PAPERIFY_UI', '').strip().lower() != 'widgets'
    )
    try:
        if use_qml:
            from paperify.mobile_qml import run_qml
            return run_qml()
        from paperify.app import run
        return run()
    except Exception:
        traceback.print_exc(file=sys.stderr)
        sys.stderr.flush()
        raise


if __name__ == '__main__':
    sys.exit(main())
