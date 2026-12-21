#!/usr/bin/env bash
set -euo pipefail

# Build an installable arm64-v8a Android APK for Paperify using
# pyside6-android-deploy + buildozer + official PySide6 Android wheels.
#
# Requirements:
#   - Python 3.11 with PySide6==6.10.1, buildozer==1.5.0, cython==0.29.33,
#     packaging==24.1, jinja2, pkginfo, tqdm
#   - Android SDK (API 35, build-tools 35.0.0) and Android NDK r27c
#   - JDK 17 and standard python-for-android Linux build tools

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DIST_DIR="${ROOT_DIR}/dist"
WHEELS_DIR="${ANDROID_WHEELS_DIR:-${ROOT_DIR}/build/android-wheels}"

PYSIDE_VERSION="${PYSIDE_VERSION:-6.10.1}"
WHEEL_PY_TAG="${WHEEL_PY_TAG:-cp311}"

# Accept either ANDROID_ABI (arm64-v8a, armeabi-v7a, x86_64, x86) or WHEEL_ARCH
if [[ -n "${ANDROID_ABI:-}" && -z "${WHEEL_ARCH:-}" ]]; then
    case "${ANDROID_ABI}" in
        arm64-v8a)   WHEEL_ARCH="android_aarch64" ;;
        armeabi-v7a) WHEEL_ARCH="android_armv7a" ;;
        x86_64)      WHEEL_ARCH="android_x86_64" ;;
        x86)         WHEEL_ARCH="android_i686" ;;
        *)
            echo "ERROR: Unsupported ANDROID_ABI=${ANDROID_ABI}" >&2
            exit 1
            ;;
    esac
fi

WHEEL_ARCH="${WHEEL_ARCH:-android_aarch64}"
case "${WHEEL_ARCH}" in
    android_aarch64) ANDROID_ABI="arm64-v8a";   PLAT_NAME="aarch64"; HAS_PREBUILT_WHEELS=1 ;;
    android_armv7a)  ANDROID_ABI="armeabi-v7a"; PLAT_NAME="armv7a";  HAS_PREBUILT_WHEELS=0 ;;
    android_x86_64)  ANDROID_ABI="x86_64";      PLAT_NAME="x86_64";  HAS_PREBUILT_WHEELS=1 ;;
    android_i686)    ANDROID_ABI="x86";         PLAT_NAME="i686";    HAS_PREBUILT_WHEELS=0 ;;
    *)
        echo "ERROR: Unsupported WHEEL_ARCH=${WHEEL_ARCH}" >&2
        exit 1
        ;;
esac

STAGE_DIR="${ROOT_DIR}/build/android-stage-${ANDROID_ABI}"
PYSIDE_WHEEL="${PYSIDE_WHEEL:-${WHEELS_DIR}/PySide6-${PYSIDE_VERSION}-${PYSIDE_VERSION}-${WHEEL_PY_TAG}-${WHEEL_PY_TAG}-${WHEEL_ARCH}.whl}"
SHIBOKEN_WHEEL="${SHIBOKEN_WHEEL:-${WHEELS_DIR}/shiboken6-${PYSIDE_VERSION}-${PYSIDE_VERSION}-${WHEEL_PY_TAG}-${WHEEL_PY_TAG}-${WHEEL_ARCH}.whl}"

QT_PY_BASE_URL="https://download.qt.io/official_releases/QtForPython"

APP_VERSION="$(python3 -c "import re, pathlib; m = re.search(r\"__version__\s*=\s*'([^']+)'\", pathlib.Path('${ROOT_DIR}/paperify/__init__.py').read_text()); print(m.group(1))")"
echo "==> Building Paperify Android APK v${APP_VERSION} (${ANDROID_ABI} / ${WHEEL_ARCH}, PySide6 ${PYSIDE_VERSION})"

mkdir -p "${DIST_DIR}" "${WHEELS_DIR}"

download_if_missing() {
    local url="$1"
    local dest="$2"
    if [[ ! -f "${dest}" ]]; then
        echo "==> Downloading $(basename "${dest}")"
        curl -fL --retry 3 --retry-delay 5 -o "${dest}.tmp" "${url}"
        mv "${dest}.tmp" "${dest}"
    fi
}

if [[ "${HAS_PREBUILT_WHEELS}" == "1" ]]; then
    download_if_missing "${QT_PY_BASE_URL}/pyside6/$(basename "${PYSIDE_WHEEL}")" "${PYSIDE_WHEEL}"
    download_if_missing "${QT_PY_BASE_URL}/shiboken6/$(basename "${SHIBOKEN_WHEEL}")" "${SHIBOKEN_WHEEL}"
elif [[ ! -f "${PYSIDE_WHEEL}" || ! -f "${SHIBOKEN_WHEEL}" ]]; then
    echo "==> No prebuilt Qt for Python wheels for ${WHEEL_ARCH}; cross-compiling via build-android-wheels.sh"
    PLAT_NAME="${PLAT_NAME}" \
    PYSIDE_VERSION="${PYSIDE_VERSION}" \
    WHEEL_PY_TAG="${WHEEL_PY_TAG}" \
    ANDROID_WHEELS_DIR="${WHEELS_DIR}" \
        "${SCRIPT_DIR}/build-android-wheels.sh"
fi

if [[ -z "${ANDROID_SDK_ROOT:-}" && -n "${ANDROID_HOME:-}" ]]; then
    ANDROID_SDK_ROOT="${ANDROID_HOME}"
fi
if [[ -z "${ANDROID_NDK_ROOT:-}" && -n "${ANDROID_NDK_HOME:-}" ]]; then
    ANDROID_NDK_ROOT="${ANDROID_NDK_HOME}"
fi
if [[ -z "${ANDROID_NDK_ROOT:-}" && -n "${ANDROID_SDK_ROOT:-}" && -d "${ANDROID_SDK_ROOT}/ndk" ]]; then
    ANDROID_NDK_ROOT="$(find "${ANDROID_SDK_ROOT}/ndk" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -n 1)"
fi

echo "==> Using ANDROID_SDK_ROOT=${ANDROID_SDK_ROOT:-<default>}"
echo "==> Using ANDROID_NDK_ROOT=${ANDROID_NDK_ROOT:-<default>}"

# Stage clean Android source tree (excludes desktop-only MathLive WebEngine assets & caches)
rm -rf "${STAGE_DIR}"
mkdir -p "${STAGE_DIR}"
cp "${ROOT_DIR}/main.py" "${STAGE_DIR}/main.py"
python3 - "${ROOT_DIR}/paperify" "${STAGE_DIR}/paperify" <<'PY'
import shutil, sys
from pathlib import Path

src, dst = Path(sys.argv[1]), Path(sys.argv[2])

def ignore(directory, entries):
    rel = Path(directory).resolve().relative_to(src.resolve())
    ignored = {e for e in entries if e == '__pycache__' or e.endswith(('.pyc', '.pyo'))}
    if rel == Path('assets'):
        if 'mathlive' in entries:
            ignored.add('mathlive')
    return ignored

shutil.copytree(src, dst, ignore=ignore)
PY

pushd "${STAGE_DIR}" >/dev/null

DEPLOY_ARGS=(
    --init
    --keep-deployment-files
    --force
    --verbose
    --name Paperify
    --wheel-pyside "${PYSIDE_WHEEL}"
    --wheel-shiboken "${SHIBOKEN_WHEEL}"
)
if [[ -n "${ANDROID_NDK_ROOT:-}" ]]; then
    DEPLOY_ARGS+=(--ndk-path "${ANDROID_NDK_ROOT}")
fi
if [[ -n "${ANDROID_SDK_ROOT:-}" ]]; then
    DEPLOY_ARGS+=(--sdk-path "${ANDROID_SDK_ROOT}")
fi

echo "==> Initializing pyside6-android-deploy and buildozer.spec"
pyside6-android-deploy "${DEPLOY_ARGS[@]}"

if [[ ! -f "${STAGE_DIR}/buildozer.spec" ]]; then
    echo "ERROR: buildozer.spec was not generated by pyside6-android-deploy" >&2
    exit 1
fi

echo "==> Patching buildozer.spec for Paperify (${ANDROID_ABI}: fonts, sqlite3, icon, version, orientation)"
python3 - "${STAGE_DIR}/buildozer.spec" "${APP_VERSION}" "${ANDROID_ABI}" <<'PY'
import configparser, sys
from pathlib import Path

spec_path = Path(sys.argv[1])
app_version = sys.argv[2]
android_abi = sys.argv[3]

cfg = configparser.ConfigParser(interpolation=None)
cfg.optionxform = str
cfg.read(spec_path, encoding='utf-8')

app = cfg['app']
app['title'] = 'Paperify'
app['package.name'] = 'paperify'
app['package.domain'] = 'org.paperify'
app['version'] = app_version
app['orientation'] = 'portrait, landscape'
app['icon.filename'] = 'paperify/assets/icons/paperify.png'
app['android.archs'] = android_abi

# Ensure bundled Urdu Nastaleeq & Revue brand fonts + SVG icon are packaged
exts = [e.strip() for e in app.get('source.include_exts', 'py,png,jpg,kv,atlas,qml,js').split(',') if e.strip()]
for extra in ('ttf', 'svg'):
    if extra not in exts:
        exts.append(extra)
app['source.include_exts'] = ','.join(exts)

# Guarantee SQLite3 is compiled alongside Python3, shiboken6, PySide6
reqs = [r.strip() for r in app.get('requirements', 'python3,shiboken6,PySide6').split(',') if r.strip()]
if 'sqlite3' not in reqs:
    insert_at = reqs.index('python3') + 1 if 'python3' in reqs else 0
    reqs.insert(insert_at, 'sqlite3')
app['requirements'] = ','.join(reqs)

app['android.api'] = '35'
app.setdefault('android.minapi', '28')
app.setdefault('android.ndk_api', app['android.minapi'])
app['android.accept_sdk_license'] = 'True'
if (Path(app.get('android.sdk_path', '')) / 'platforms' / 'android-35').is_dir():
    app['android.skip_update'] = 'True'

# Keep debug APK cleanly installable via sideload on Android devices
cfg.setdefault('buildozer', {})
cfg['buildozer']['log_level'] = '2'
cfg['buildozer']['bin_dir'] = str(spec_path.parent / 'bin')

with spec_path.open('w', encoding='utf-8') as f:
    cfg.write(f)

print('Patched buildozer.spec summary:')
for key in ('title', 'package.name', 'package.domain', 'version', 'source.include_exts', 'requirements', 'orientation', 'icon.filename', 'android.api', 'android.minapi', 'android.ndk_api', 'android.skip_update', 'android.archs', 'p4a.bootstrap', 'p4a.branch', 'p4a.extra_args'):
    print(f'  {key} = {app.get(key, "")}')
PY

echo "==> Running buildozer android debug (${ANDROID_ABI})"
python3 -m buildozer -v android debug

BUILT_APK="$(find "${STAGE_DIR}/bin" -maxdepth 1 -type f -name '*.apk' | sort | tail -n 1)"
if [[ -z "${BUILT_APK}" || ! -f "${BUILT_APK}" ]]; then
    echo "ERROR: No APK found in ${STAGE_DIR}/bin" >&2
    exit 1
fi

OUT_APK="${DIST_DIR}/Paperify-android-${ANDROID_ABI}.apk"
cp -f "${BUILT_APK}" "${OUT_APK}"

echo "==> Verifying APK contents: ${OUT_APK}"
python3 - "${OUT_APK}" "${ANDROID_ABI}" <<'PY'
import io, sys, tarfile, zipfile
from pathlib import Path

apk_path = Path(sys.argv[1])
android_abi = sys.argv[2]
assert apk_path.is_file() and apk_path.stat().st_size > 10_000_000, f'Unexpected APK size: {apk_path.stat().st_size}'

with zipfile.ZipFile(apk_path) as zf:
    names = set(zf.namelist())
    assert 'AndroidManifest.xml' in names, 'Missing AndroidManifest.xml'
    qt_libs = [n for n in names if n.startswith(f'lib/{android_abi}/') and 'libQt6Widgets' in n and n.endswith('.so')]
    assert qt_libs, f'Missing lib/{android_abi}/libQt6Widgets*.so in APK'

    # Inspect embedded python-for-android asset archive for fonts & Paperify package
    bundle_entries = set()
    for name in names:
        if name.startswith('assets/private') and (name.endswith('.tar') or name.endswith('.mp3')):
            raw = zf.read(name)
            with tarfile.open(fileobj=io.BytesIO(raw), mode='r:*') as tf:
                bundle_entries.update(tf.getnames())

    combined = names | bundle_entries
    for required in (
        'JameelNooriNastaleeq.ttf',
        'Revue.ttf',
        'paperify/assets/branding/school_logo.png',
        'paperify/app.py',
        'paperify/document.py',
    ):
        assert any(entry.endswith(required) or entry.endswith(required + 'c') for entry in combined), (
            f'Missing required asset {required} in APK'
        )

print(f'Verified APK OK: {apk_path.name} ({android_abi}, {apk_path.stat().st_size / (1024*1024):.1f} MiB)')
PY

popd >/dev/null
echo "==> Done: ${OUT_APK}"
