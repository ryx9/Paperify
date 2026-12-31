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
ANDROID_PYTHON_VERSION="${ANDROID_PYTHON_VERSION:-3.11.15}"
ANDROID_PYTHON_MM="${ANDROID_PYTHON_VERSION%.*}"

if [[ "${WHEEL_PY_TAG}" != "cp${ANDROID_PYTHON_MM//./}" ]]; then
    echo "ERROR: WHEEL_PY_TAG=${WHEEL_PY_TAG} does not match ANDROID_PYTHON_VERSION=${ANDROID_PYTHON_VERSION}" >&2
    exit 1
fi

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
echo "==> Building Paperify Android APK v${APP_VERSION} (${ANDROID_ABI} / ${WHEEL_ARCH}, Python ${ANDROID_PYTHON_VERSION}, PySide6 ${PYSIDE_VERSION})"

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

echo "==> Patching buildozer.spec for Paperify (${ANDROID_ABI}: Python ${ANDROID_PYTHON_VERSION}, Qt load order, fonts, sqlite3, icon, version, orientation)"
python3 - "${STAGE_DIR}/buildozer.spec" "${APP_VERSION}" "${ANDROID_ABI}" "${ANDROID_PYTHON_VERSION}" <<'PY'
import configparser, re, sys
from pathlib import Path

spec_path = Path(sys.argv[1])
app_version = sys.argv[2]
android_abi = sys.argv[3]
py_version = sys.argv[4]

cfg = configparser.ConfigParser(interpolation=None)
cfg.optionxform = str
cfg.read(spec_path, encoding='utf-8')

app = cfg['app']
app['title'] = 'Paperify'
app['package.name'] = 'paperify'
app['package.domain'] = 'org.paperify'
app['version'] = app_version
app['orientation'] = 'portrait, landscape'
app['fullscreen'] = '0'
app['icon.filename'] = 'paperify/assets/icons/paperify.png'
app['android.archs'] = android_abi

# Ensure bundled Urdu Nastaleeq & Revue brand fonts + SVG icon are packaged
exts = [e.strip() for e in app.get('source.include_exts', 'py,png,jpg,kv,atlas,qml,js').split(',') if e.strip()]
for extra in ('ttf', 'svg'):
    if extra not in exts:
        exts.append(extra)
app['source.include_exts'] = ','.join(exts)

# Pin both hostpython3 and python3 to match the cp311 PySide6/shiboken6 Android wheels
# (p4a's develop branch otherwise defaults to Python 3.14, producing libpython3.14.so
# while libshiboken6.abi3.so links against libpython3.11.so -> UnsatisfiedLinkError).
raw_reqs = [r.strip() for r in app.get('requirements', 'python3,shiboken6,PySide6').split(',') if r.strip()]
filtered_reqs = [
    r for r in raw_reqs
    if r.split('==', 1)[0].strip() not in ('hostpython3', 'python3', 'sqlite3')
]
app['requirements'] = ','.join([
    f'hostpython3=={py_version}',
    f'python3=={py_version}',
    'sqlite3',
    *filtered_reqs,
])

# Enforce deterministic topological Qt module load order (works around PYSIDE-3488
# where pyside6-android-deploy emits --qt-libs in randomized Python set order).
QT_MODULE_ORDER = (
    'Core', 'Gui', 'Network', 'OpenGL', 'Widgets', 'Svg', 'PrintSupport',
    'Qml', 'QmlModels', 'QmlMeta', 'QmlWorkerScript',
    'Quick', 'QuickTemplates2', 'QuickControls2',
    'QuickControls2Impl', 'QuickControls2Basic', 'QuickControls2Material',
    'QuickLayouts', 'QuickDialogs2Utils', 'QuickDialogs2QuickImpl', 'QuickDialogs2',
)
REQUIRED_QT_LIBS = ('Core', 'Gui', 'Network', 'OpenGL', 'Widgets', 'Qml', 'Quick', 'QuickControls2')
def sort_qt_libs(csv_value: str) -> str:
    items = []
    for item in csv_value.split(','):
        item = item.strip()
        if item and item not in items:
            items.append(item)
    for req in REQUIRED_QT_LIBS:
        if req not in items:
            items.append(req)
    order_map = {name: idx for idx, name in enumerate(QT_MODULE_ORDER)}
    items.sort(key=lambda name: (order_map.get(name, len(QT_MODULE_ORDER)), name))
    return ','.join(items)

extra_args = app.get('p4a.extra_args', '')
if extra_args:
    extra_args = re.sub(
        r'(--qt-libs=)([^\s]+)',
        lambda m: m.group(1) + sort_qt_libs(m.group(2)),
        extra_args,
    )
    extra_args = re.sub(
        r'(--qt-libs\s+)([^\s]+)',
        lambda m: m.group(1) + sort_qt_libs(m.group(2)),
        extra_args,
    )
    app['p4a.extra_args'] = extra_args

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
BUILDOZER_LOG="$(mktemp -t paperify-buildozer-XXXXXX.log)"
trap 'rm -f "${BUILDOZER_LOG}"' EXIT
attempt=1
while true; do
    set +e
    python3 -m buildozer -v android debug 2>&1 | tee "${BUILDOZER_LOG}"
    rc=${PIPESTATUS[0]}
    set -e
    if [[ "${rc}" -eq 0 ]]; then
        break
    fi
    if [[ "${attempt}" -lt 3 ]] && grep -qE "status code 429|Too Many Requests|Connection reset|Read timed out" "${BUILDOZER_LOG}"; then
        wait_s=$((attempt * 25))
        echo "==> Transient Gradle/Maven error detected; retrying buildozer (${attempt}/3) in ${wait_s}s..."
        sleep "${wait_s}"
        attempt=$((attempt + 1))
        continue
    fi
    exit "${rc}"
done

BUILT_APK="$(find "${STAGE_DIR}/bin" -maxdepth 1 -type f -name '*.apk' | sort | tail -n 1)"
if [[ -z "${BUILT_APK}" || ! -f "${BUILT_APK}" ]]; then
    echo "ERROR: No APK found in ${STAGE_DIR}/bin" >&2
    exit 1
fi

OUT_APK="${DIST_DIR}/Paperify-android-${ANDROID_ABI}.apk"
cp -f "${BUILT_APK}" "${OUT_APK}"

LLVM_READOBJ=""
if [[ -n "${ANDROID_NDK_ROOT:-}" && -x "${ANDROID_NDK_ROOT}/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readobj" ]]; then
    LLVM_READOBJ="${ANDROID_NDK_ROOT}/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readobj"
elif command -v readelf >/dev/null 2>&1; then
    LLVM_READOBJ="$(command -v readelf)"
fi

echo "==> Verifying APK contents, libs.xml load order, and ELF DT_NEEDED dependencies: ${OUT_APK}"
python3 - "${OUT_APK}" "${ANDROID_ABI}" "${ANDROID_PYTHON_MM}" "${STAGE_DIR}" "${LLVM_READOBJ}" <<'PY'
import io, re, subprocess, sys, tarfile, tempfile, zipfile
from pathlib import Path

apk_path = Path(sys.argv[1])
android_abi = sys.argv[2]
py_mm = sys.argv[3]
stage_dir = Path(sys.argv[4])
elf_tool = sys.argv[5]

assert apk_path.is_file() and apk_path.stat().st_size > 10_000_000, f'Unexpected APK size: {apk_path.stat().st_size}'

# 1. Verify generated libs.xml has Qt modules in topological Core -> Gui -> Widgets order
libs_xml_candidates = list(stage_dir.glob('.buildozer/android/platform/build-*/dists/*/src/main/res/values/libs.xml'))
assert libs_xml_candidates, 'Could not locate generated libs.xml in buildozer dist directory'
libs_xml_text = libs_xml_candidates[0].read_text(encoding='utf-8')
print('Generated res/values/libs.xml:\n' + libs_xml_text.strip())
for ordered_group in (
    (f'Qt6Core_{android_abi}', f'Qt6Gui_{android_abi}', f'Qt6Widgets_{android_abi}'),
    ('libshiboken6.abi3.so', 'libpyside6.abi3.so', 'QtCore.abi3.so', 'QtGui.abi3.so', 'QtWidgets.abi3.so'),
):
    positions = [libs_xml_text.find(token) for token in ordered_group]
    assert all(p >= 0 for p in positions), f'Missing expected entries in libs.xml: {ordered_group}'
    assert positions == sorted(positions), f'Out-of-order entries in libs.xml: {list(zip(ordered_group, positions))}'

# Android NDK/system libraries present on all API 28+ devices
ANDROID_SYSTEM_LIBS = {
    'libc.so', 'libm.so', 'libdl.so', 'liblog.so', 'libz.so',
    'libandroid.so', 'libEGL.so', 'libGLESv1_CM.so', 'libGLESv2.so', 'libGLESv3.so',
    'libjnigraphics.so', 'libOpenSLES.so', 'libOpenMAXAL.so', 'libvulkan.so',
    'libmediandk.so', 'libcamera2ndk.so', 'libnativewindow.so', 'libaaudio.so',
    'libstdc++.so', 'libneuralnetworks.so', 'libbinder_ndk.so',
}

def read_needed_libs(so_path: Path) -> list[str]:
    if not elf_tool:
        raise RuntimeError('Neither llvm-readobj nor readelf is available for ELF DT_NEEDED audit')
    if Path(elf_tool).name == 'llvm-readobj':
        out = subprocess.check_output([elf_tool, '--needed-libs', str(so_path)], text=True)
        return re.findall(r'^\s+([^\s\[\]]+\.so(?:\.[0-9]+)*)\s*$', out, flags=re.MULTILINE)
    out = subprocess.check_output([elf_tool, '-d', str(so_path)], text=True)
    return re.findall(r'\(NEEDED\)\s+Shared library:\s+\[([^\]]+)\]', out)

with zipfile.ZipFile(apk_path) as zf:
    names = set(zf.namelist())
    assert 'AndroidManifest.xml' in names, 'Missing AndroidManifest.xml'

    lib_prefix = f'lib/{android_abi}/'
    abi_libs = {n[len(lib_prefix):] for n in names if n.startswith(lib_prefix) and n.endswith('.so')}
    print(f'Packaged native libraries in {lib_prefix} ({len(abi_libs)}): {sorted(abi_libs)}')

    expected_py_so = f'libpython{py_mm}.so'
    assert expected_py_so in abi_libs, f'Missing {expected_py_so} in {lib_prefix} (found: {sorted(abi_libs)})'
    wrong_py_libs = [lib for lib in abi_libs if re.fullmatch(r'libpython3\.\d+\.so', lib) and lib != expected_py_so]
    assert not wrong_py_libs, f'Unexpected mismatched Python shared libraries in APK: {wrong_py_libs}'

    for required_so in (
        expected_py_so,
        'libc++_shared.so',
        'libsqlite3.so',
        'libpybundle.so',
        f'libmain_{android_abi}.so',
        f'libQt6Core_{android_abi}.so',
        f'libQt6Gui_{android_abi}.so',
        f'libQt6Widgets_{android_abi}.so',
        f'libQt6Qml_{android_abi}.so',
        f'libQt6Quick_{android_abi}.so',
        f'libQt6QuickControls2_{android_abi}.so',
        f'libplugins_platforms_qtforandroid_{android_abi}.so',
        'libshiboken6.abi3.so',
        'libpyside6.abi3.so',
        'QtCore.abi3.so',
        'QtGui.abi3.so',
        'QtWidgets.abi3.so',
    ):
        assert required_so in abi_libs, f'Missing required native library {lib_prefix}{required_so}'

    # 2. Audit the full transitive ELF DT_NEEDED closure of every runtime library
    # Paperify loads (plus Python stdlib extensions and shiboken6/PySide6 Core/Gui/Widgets
    # inside libpybundle.so) so Android's dynamic linker cannot fail with UnsatisfiedLinkError.
    missing_deps = []
    checked_elfs = 0
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        root_libs = [
            expected_py_so,
            'libc++_shared.so',
            'libsqlite3.so',
            f'libmain_{android_abi}.so',
            f'libQt6Core_{android_abi}.so',
            f'libQt6Gui_{android_abi}.so',
            f'libQt6Widgets_{android_abi}.so',
            f'libQt6Qml_{android_abi}.so',
            f'libQt6Quick_{android_abi}.so',
            f'libQt6QuickControls2_{android_abi}.so',
            'libshiboken6.abi3.so',
            'libpyside6.abi3.so',
            'QtCore.abi3.so',
            'QtGui.abi3.so',
            'QtWidgets.abi3.so',
            *sorted(lib for lib in abi_libs if lib.startswith('libplugins_')),
        ]
        queue = list(root_libs)
        visited = set()
        while queue:
            lib_name = queue.pop(0)
            if lib_name in visited:
                continue
            visited.add(lib_name)
            raw = zf.read(lib_prefix + lib_name)
            if raw[:4] != b'\x7fELF':
                continue
            so_file = tmp / lib_name
            so_file.write_bytes(raw)
            needed = read_needed_libs(so_file)
            checked_elfs += 1
            for dep in needed:
                if dep in abi_libs:
                    if dep not in visited:
                        queue.append(dep)
                elif dep not in ANDROID_SYSTEM_LIBS:
                    missing_deps.append((lib_name, dep))

        pybundle_raw = zf.read(lib_prefix + 'libpybundle.so')
        with tarfile.open(fileobj=io.BytesIO(pybundle_raw), mode='r:*') as tf:
            for member in tf.getmembers():
                if not member.isfile() or not member.name.endswith('.so'):
                    continue
                is_core_ext = (
                    '/lib-dynload/' in member.name
                    or member.name.endswith('/shiboken6/libshiboken6.abi3.so')
                    or member.name.endswith('/shiboken6/Shiboken.abi3.so')
                    or member.name.endswith('/PySide6/libpyside6.abi3.so')
                    or member.name.endswith('/PySide6/QtCore.abi3.so')
                    or member.name.endswith('/PySide6/QtGui.abi3.so')
                    or member.name.endswith('/PySide6/QtWidgets.abi3.so')
                )
                if not is_core_ext:
                    continue
                extracted = tf.extractfile(member)
                if extracted is None:
                    continue
                data = extracted.read()
                if data[:4] != b'\x7fELF':
                    continue
                so_file = tmp / ('bundle_' + Path(member.name).name)
                so_file.write_bytes(data)
                needed = read_needed_libs(so_file)
                checked_elfs += 1
                for dep in needed:
                    if dep not in abi_libs and dep not in ANDROID_SYSTEM_LIBS:
                        missing_deps.append((f'libpybundle.so:{member.name}', dep))

    assert not missing_deps, f'Unresolved ELF DT_NEEDED dependencies in APK: {missing_deps}'
    print(f'ELF DT_NEEDED audit OK: checked {checked_elfs} ELF binaries, 0 unresolved dependencies')

    # 3. Inspect embedded python-for-android asset archive for fonts, logo & Paperify package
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
        'paperify/mobile_backend.py',
        'paperify/mobile_qml.py',
        'paperify/qml/Main.qml',
        'paperify/qml/Theme.qml',
        'paperify/qml/TypeEditors.qml',
    ):
        assert any(entry.endswith(required) or entry.endswith(required + 'c') for entry in combined), (
            f'Missing required asset {required} in APK'
        )

print(f'Verified APK OK: {apk_path.name} ({android_abi}, {apk_path.stat().st_size / (1024*1024):.1f} MiB)')
PY

popd >/dev/null
echo "==> Done: ${OUT_APK}"
