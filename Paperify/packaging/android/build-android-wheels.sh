#!/usr/bin/env bash
set -euo pipefail

# Cross-compile PySide6 + shiboken6 Android wheels (Core, Gui, Network, OpenGL, Widgets, Qml, Quick, QuickControls2)
# for Android architectures without prebuilt Qt for Python wheels (armv7a / i686).
#
# Usage:
#   PLAT_NAME=armv7a ./build-android-wheels.sh
#   PLAT_NAME=i686   ./build-android-wheels.sh

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYSIDE_VERSION="${PYSIDE_VERSION:-6.10.1}"
PYTHON_VERSION="${PYTHON_VERSION:-3.11}"
WHEEL_PY_TAG="${WHEEL_PY_TAG:-cp311}"
PLAT_NAME="${PLAT_NAME:-armv7a}"
ANDROID_API_LEVEL="${ANDROID_API_LEVEL:-28}"
WHEELS_DIR="${ANDROID_WHEELS_DIR:-${ROOT_DIR}/build/android-wheels}"
WORK_DIR="${ANDROID_WHEEL_WORK_DIR:-${ROOT_DIR}/build/android-wheel-build-${PLAT_NAME}}"
QT_ROOT="${QT_ROOT:-${WORK_DIR}/Qt}"
WHEEL_VENV="${WORK_DIR}/venv"

case "${PLAT_NAME}" in
    armv7a)
        ANDROID_ABI="armeabi-v7a"
        QT_PLAT_NAME="armv7"
        CMAKE_PROCESSOR="armv7-a"
        TARGET_TRIPLE="armv7a-linux-androideabi${ANDROID_API_LEVEL}"
        ARCH_FLAGS="-march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=softfp"
        ;;
    i686)
        ANDROID_ABI="x86"
        QT_PLAT_NAME="x86"
        CMAKE_PROCESSOR="i686"
        TARGET_TRIPLE="i686-linux-android${ANDROID_API_LEVEL}"
        ARCH_FLAGS="-march=i686 -mssse3 -m32"
        ;;
    aarch64)
        ANDROID_ABI="arm64-v8a"
        QT_PLAT_NAME="arm64_v8a"
        CMAKE_PROCESSOR="aarch64"
        TARGET_TRIPLE="aarch64-linux-android${ANDROID_API_LEVEL}"
        ARCH_FLAGS="-march=armv8-a"
        ;;
    x86_64)
        ANDROID_ABI="x86_64"
        QT_PLAT_NAME="x86_64"
        CMAKE_PROCESSOR="x86_64"
        TARGET_TRIPLE="x86_64-linux-android${ANDROID_API_LEVEL}"
        ARCH_FLAGS="-march=x86-64 -msse4.2 -mpopcnt -m64"
        ;;
    *)
        echo "ERROR: Unsupported PLAT_NAME=${PLAT_NAME} (expected armv7a, i686, aarch64, x86_64)" >&2
        exit 1
        ;;
esac

OUT_PYSIDE="${WHEELS_DIR}/PySide6-${PYSIDE_VERSION}-${PYSIDE_VERSION}-${WHEEL_PY_TAG}-${WHEEL_PY_TAG}-android_${PLAT_NAME}.whl"
OUT_SHIBOKEN="${WHEELS_DIR}/shiboken6-${PYSIDE_VERSION}-${PYSIDE_VERSION}-${WHEEL_PY_TAG}-${WHEEL_PY_TAG}-android_${PLAT_NAME}.whl"

if [[ -f "${OUT_PYSIDE}" && -f "${OUT_SHIBOKEN}" ]]; then
    echo "==> Cached Android wheels already exist for ${PLAT_NAME} (${ANDROID_ABI}):"
    ls -lh "${OUT_SHIBOKEN}" "${OUT_PYSIDE}"
    exit 0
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

if [[ -z "${ANDROID_SDK_ROOT:-}" || -z "${ANDROID_NDK_ROOT:-}" ]]; then
    echo "ERROR: ANDROID_SDK_ROOT and ANDROID_NDK_ROOT must be set" >&2
    exit 1
fi

if [[ -z "${LLVM_INSTALL_DIR:-}" ]]; then
    for candidate in /usr/lib/llvm-18 /usr/lib/llvm-19 /usr/lib/llvm-20; do
        if [[ -d "${candidate}" ]]; then
            export LLVM_INSTALL_DIR="${candidate}"
            break
        fi
    done
fi

echo "==> Cross-compiling PySide6 ${PYSIDE_VERSION} Android wheels for ${PLAT_NAME} (${ANDROID_ABI})"
echo "    ANDROID_SDK_ROOT = ${ANDROID_SDK_ROOT}"
echo "    ANDROID_NDK_ROOT = ${ANDROID_NDK_ROOT}"
echo "    LLVM_INSTALL_DIR = ${LLVM_INSTALL_DIR:-<auto>}"

mkdir -p "${WHEELS_DIR}" "${WORK_DIR}" "${QT_ROOT}"

# Isolated virtualenv for pyside-setup build dependencies (keeps buildozer venv untouched)
if [[ ! -x "${WHEEL_VENV}/bin/python" ]]; then
    python3 -m venv "${WHEEL_VENV}"
fi
"${WHEEL_VENV}/bin/pip" install --upgrade pip
"${WHEEL_VENV}/bin/pip" install \
    "aqtinstall>=3.2" \
    "setuptools==78.1.0" \
    "packaging==24.2" \
    "build==1.2.2.post1" \
    "wheel==0.43.0" \
    "distro==1.9.0" \
    "patchelf==0.17.2" \
    "numpy==2.1.3" \
    "ninja"

# 1. Install Qt host (linux_gcc_64) + target (android_${QT_PLAT_NAME})
QT_HOST_DIR="${QT_ROOT}/${PYSIDE_VERSION}/gcc_64"
QT_TARGET_DIR="${QT_ROOT}/${PYSIDE_VERSION}/android_${QT_PLAT_NAME}"

if [[ ! -d "${QT_HOST_DIR}" ]]; then
    echo "==> Installing Qt ${PYSIDE_VERSION} host kit (linux_gcc_64)"
    "${WHEEL_VENV}/bin/aqt" install-qt linux desktop "${PYSIDE_VERSION}" linux_gcc_64 -O "${QT_ROOT}"
fi
if [[ ! -d "${QT_TARGET_DIR}" ]]; then
    echo "==> Installing Qt ${PYSIDE_VERSION} target kit (android_${QT_PLAT_NAME})"
    "${WHEEL_VENV}/bin/aqt" install-qt all_os android "${PYSIDE_VERSION}" "android_${QT_PLAT_NAME}" -O "${QT_ROOT}"
fi

# 2. Cross-compile CPython 3.11 for target Android ABI
PYTHON_TARGET="${WORK_DIR}/Python-${PLAT_NAME}-android/_install"
if [[ ! -f "${PYTHON_TARGET}/lib/libpython${PYTHON_VERSION}.so" ]]; then
    CPYTHON_DIR="${WORK_DIR}/cpython"
    if [[ ! -d "${CPYTHON_DIR}" ]]; then
        echo "==> Cloning CPython ${PYTHON_VERSION}"
        git clone --depth 1 --branch "${PYTHON_VERSION}" https://github.com/python/cpython.git "${CPYTHON_DIR}"
    fi
    echo "==> Cross-compiling CPython ${PYTHON_VERSION} for ${PLAT_NAME} (API ${ANDROID_API_LEVEL})"
    pushd "${CPYTHON_DIR}" >/dev/null
    make distclean >/dev/null 2>&1 || true
    HOST_SYSTEM_NAME="$(./config.guess)"
    TOOLCHAIN="${ANDROID_NDK_ROOT}/toolchains/llvm/prebuilt/linux-x86_64/bin"
    HOST_ARCH="${PLAT_NAME}-linux-android"
    export CC="${TOOLCHAIN}/${TARGET_TRIPLE}-clang"
    export CXX="${TOOLCHAIN}/${TARGET_TRIPLE}-clang++"
    export CPP="${CXX} -E"
    export AR="${TOOLCHAIN}/llvm-ar"
    export RANLIB="${TOOLCHAIN}/llvm-ranlib"
    export LD="${TOOLCHAIN}/ld"
    export READELF="${TOOLCHAIN}/llvm-readelf"
    export CFLAGS="-fPIC -DANDROID"
    ./configure \
        --host="${HOST_ARCH}" \
        --target="${HOST_ARCH}" \
        --build="${HOST_SYSTEM_NAME}" \
        --with-build-python="${WHEEL_VENV}/bin/python" \
        --enable-shared \
        --enable-ipv6 \
        --without-ensurepip \
        ac_cv_file__dev_ptmx=yes \
        ac_cv_file__dev_ptc=no \
        ac_cv_little_endian_double=yes
    make -j"$(nproc)" \
        BLDSHARED="${CC} -shared" \
        CROSS-COMPILE="${TOOLCHAIN}/${HOST_ARCH}-" \
        CROSS_COMPILE_TARGET=yes \
        INSTSONAME="libpython${PYTHON_VERSION}.so"
    make install prefix="${PYTHON_TARGET}"
    unset CC CXX CPP AR RANLIB LD READELF CFLAGS
    popd >/dev/null
fi

# 3. Generate fixed CMake cross-compilation toolchain file (without x86 flags on ARM)
TOOLCHAIN_CMAKE="${WORK_DIR}/toolchain_${PLAT_NAME}.cmake"
cat > "${TOOLCHAIN_CMAKE}" <<EOF
cmake_minimum_required(VERSION 3.23)
include_guard(GLOBAL)
set(CMAKE_SYSTEM_NAME Android)
set(CMAKE_SYSTEM_PROCESSOR ${CMAKE_PROCESSOR})
set(CMAKE_ANDROID_API ${ANDROID_API_LEVEL})
set(CMAKE_ANDROID_NDK ${ANDROID_NDK_ROOT})
set(CMAKE_ANDROID_ARCH_ABI ${ANDROID_ABI})
set(CMAKE_ANDROID_NDK_TOOLCHAIN_VERSION clang)
set(CMAKE_ANDROID_STL_TYPE c++_shared)
if(NOT DEFINED ANDROID_PLATFORM AND NOT DEFINED ANDROID_NATIVE_API_LEVEL)
    set(ANDROID_PLATFORM "android-${ANDROID_API_LEVEL}" CACHE STRING "")
endif()
set(ANDROID_SDK_ROOT ${ANDROID_SDK_ROOT})
set(QT_HOST_PATH "${QT_HOST_DIR}" CACHE PATH "Host Qt installation path")
set(QT_HOST_PATH_CMAKE_DIR "${QT_HOST_DIR}/lib/cmake" CACHE PATH "Host Qt CMake directory")
set(QT_COMPILER_FLAGS "--target=${TARGET_TRIPLE} -fomit-frame-pointer ${ARCH_FLAGS} -fPIC -I${PYTHON_TARGET}/include/python${PYTHON_VERSION} -Wno-unused-command-line-argument")
set(QT_COMPILER_FLAGS_RELEASE "-O2 -pipe")
set(QT_LINKER_FLAGS "-Wl,-O1 -Wl,--hash-style=gnu -Wl,-rpath='\$ORIGIN' -Wl,-rpath='\$ORIGIN/Qt/lib' -Wl,--as-needed -L${QT_TARGET_DIR}/lib -L${QT_TARGET_DIR}/plugins/platforms -L${PYTHON_TARGET}/lib -lpython${PYTHON_VERSION}")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
add_compile_definitions(ANDROID)

include(CMakeInitializeConfigs)
function(cmake_initialize_per_config_variable _PREFIX _DOCSTRING)
    if (_PREFIX MATCHES "CMAKE_(C|CXX|ASM)_FLAGS")
        set(CMAKE_\${CMAKE_MATCH_1}_FLAGS_INIT "\${QT_COMPILER_FLAGS}")
        foreach (config DEBUG RELEASE MINSIZEREL RELWITHDEBINFO)
            if (DEFINED QT_COMPILER_FLAGS_\${config})
                set(CMAKE_\${CMAKE_MATCH_1}_FLAGS_\${config}_INIT "\${QT_COMPILER_FLAGS_\${config}}")
            endif()
        endforeach()
    endif()
    if (_PREFIX MATCHES "CMAKE_(SHARED|MODULE|EXE)_LINKER_FLAGS")
        foreach (config SHARED MODULE EXE)
            set(CMAKE_\${config}_LINKER_FLAGS_INIT "\${QT_LINKER_FLAGS}")
        endforeach()
    endif()
    _cmake_initialize_per_config_variable(\${ARGV})
endfunction()
EOF

# 4. Clone pyside-setup v6.10.1 and build shiboken6 + PySide6 wheels (including QML/Qt Quick)
PYSIDE_SETUP_DIR="${WORK_DIR}/pyside-setup"
if [[ ! -d "${PYSIDE_SETUP_DIR}" ]]; then
    echo "==> Cloning pyside-setup v${PYSIDE_VERSION}"
    git clone --depth 1 --branch "v${PYSIDE_VERSION}" https://github.com/qtproject/pyside-pyside-setup.git "${PYSIDE_SETUP_DIR}"
fi

echo "==> Building shiboken6 & PySide6 (Core,Gui,Network,OpenGL,Widgets,Qml,Quick,QuickControls2) wheels for android_${PLAT_NAME}"
pushd "${PYSIDE_SETUP_DIR}" >/dev/null
ANDROID_API_VERSION="android-35" "${WHEEL_VENV}/bin/python" setup.py bdist_wheel \
    --ignore-git \
    --parallel="$(nproc)" \
    --standalone \
    --no-qt-tools \
    --disable-pyi \
    --skip-mypy-test \
    --module-subset=Core,Gui,Network,OpenGL,Widgets,Qml,Quick,QuickControls2 \
    --cmake-toolchain-file="${TOOLCHAIN_CMAKE}" \
    --qt-host-path="${QT_HOST_DIR}" \
    --qt-target-path="${QT_TARGET_DIR}" \
    --python-target-path="${PYTHON_TARGET}" \
    --plat-name="android_${PLAT_NAME}"

BUILT_SHIBOKEN="$(find . -maxdepth 3 -type f -iname "shiboken6-*android_${PLAT_NAME}*.whl" | sort | tail -n 1 || true)"
BUILT_PYSIDE="$(find . -maxdepth 3 -type f -iname "PySide6-*android_${PLAT_NAME}*.whl" | sort | tail -n 1 || true)"

if [[ -z "${BUILT_SHIBOKEN}" || ! -f "${BUILT_SHIBOKEN}" ]]; then
    echo "ERROR: Built shiboken6 wheel not found for android_${PLAT_NAME}" >&2
    find . -maxdepth 3 -type f -name "*.whl" || true
    exit 1
fi
if [[ -z "${BUILT_PYSIDE}" || ! -f "${BUILT_PYSIDE}" ]]; then
    echo "ERROR: Built PySide6 wheel not found for android_${PLAT_NAME}" >&2
    find . -maxdepth 3 -type f -name "*.whl" || true
    exit 1
fi

cp -f "${BUILT_SHIBOKEN}" "${OUT_SHIBOKEN}"
cp -f "${BUILT_PYSIDE}" "${OUT_PYSIDE}"
popd >/dev/null

echo "==> Built Android wheels OK for ${PLAT_NAME} (${ANDROID_ABI}):"
ls -lh "${OUT_SHIBOKEN}" "${OUT_PYSIDE}"
