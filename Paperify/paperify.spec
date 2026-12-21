# -*- mode: python ; coding: utf-8 -*-
import os
import sys

spec_dir = os.path.dirname(os.path.abspath(SPEC))
is_linux = sys.platform.startswith('linux')
is_windows = sys.platform == 'win32'

excludes = [
    'tkinter',
    '_tkinter',
    'IPython',
    'jupyter',
    'matplotlib.pyplot',
    'matplotlib.tests',
    'matplotlib.backends.backend_gtk3agg',
    'matplotlib.backends.backend_gtk4agg',
    'matplotlib.backends.backend_qt',
    'matplotlib.backends.backend_qt5agg',
    'matplotlib.backends.backend_qtagg',
    'matplotlib.backends.backend_tkagg',
    'matplotlib.backends.backend_webagg',
    'matplotlib.backends.backend_wxagg',
    'numpy.testing',
    'PySide6.Qt3DAnimation',
    'PySide6.Qt3DCore',
    'PySide6.Qt3DExtras',
    'PySide6.Qt3DInput',
    'PySide6.Qt3DLogic',
    'PySide6.Qt3DRender',
    'PySide6.QtBluetooth',
    'PySide6.QtCharts',
    'PySide6.QtDataVisualization',
    'PySide6.QtDesigner',
    'PySide6.QtGraphs',
    'PySide6.QtGraphsWidgets',
    'PySide6.QtHelp',
    'PySide6.QtHttpServer',
    'PySide6.QtLocation',
    'PySide6.QtMultimedia',
    'PySide6.QtMultimediaWidgets',
    'PySide6.QtNfc',
    'PySide6.QtPdf',
    'PySide6.QtPdfWidgets',
    'PySide6.QtQuick3D',
    'PySide6.QtQuick3DAssetImport',
    'PySide6.QtQuick3DAssetUtils',
    'PySide6.QtQuick3DEffects',
    'PySide6.QtQuick3DHelpers',
    'PySide6.QtQuick3DParticleEffects',
    'PySide6.QtQuick3DParticles',
    'PySide6.QtQuick3DRuntimeRender',
    'PySide6.QtQuick3DUtils',
    'PySide6.QtQuick3DXr',
    'PySide6.QtRemoteObjects',
    'PySide6.QtScxml',
    'PySide6.QtSensors',
    'PySide6.QtSerialBus',
    'PySide6.QtSerialPort',
    'PySide6.QtSpatialAudio',
    'PySide6.QtSql',
    'PySide6.QtStateMachine',
    'PySide6.QtSvgWidgets',
    'PySide6.QtTest',
    'PySide6.QtTextToSpeech',
]

a = Analysis(
    [os.path.join(spec_dir, 'paperify', '__main__.py')],
    pathex=[spec_dir],
    binaries=[],
    datas=[(os.path.join(spec_dir, 'paperify', 'assets'), os.path.join('paperify', 'assets'))],
    hiddenimports=[
        'matplotlib.backends.backend_agg',
        'matplotlib.font_manager',
        'matplotlib.mathtext',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

if is_linux:
    # Exclude host-ABI-coupled system libraries so the bundle uses the target
    # distro's Mesa/GPU drivers, Wayland, Fontconfig, GLib, and C++ runtime,
    # while still keeping leaf XCB/NSS helper libraries that distros often omit.
    excluded_so_stems = {
        'libc',
        'libm',
        'libdl',
        'libpthread',
        'librt',
        'libresolv',
        'ld-linux-x86-64',
        'libstdc++',
        'libgcc_s',
        'libGL',
        'libGLX',
        'libGLdispatch',
        'libEGL',
        'libOpenGL',
        'libdrm',
        'libgbm',
        'libglapi',
        'libvulkan',
        'libwayland-client',
        'libwayland-cursor',
        'libwayland-egl',
        'libwayland-server',
        'libX11',
        'libxcb',
        'libfontconfig',
        'libfreetype',
        'libharfbuzz',
        'libglib-2.0',
        'libgobject-2.0',
        'libgio-2.0',
        'libgmodule-2.0',
        'libgthread-2.0',
        'libdbus-1',
        'libexpat',
        'libz',
        'libsystemd',
        'libudev',
        'libasound',
        'libpulse',
        'libpulsecommon',
        'libcups',
        'libgtk-3',
        'libgdk-3',
        'libgdk_pixbuf-2.0',
        'libpangocairo-1.0',
        'libpango-1.0',
        'libpangoft2-1.0',
        'libcairo',
        'libcairo-gobject',
        'libatk-1.0',
        'libatk-bridge-2.0',
        'libatspi',
        'libglycin-2',
    }
    excluded_qt_plugins = (
        'platformthemes/libqgtk3.so',
        'platforminputcontexts/libqtvirtualkeyboardplugin.so',
        'imageformats/libqtiff.so',
        'imageformats/libqpdf.so',
        'position/libqtposition_nmea.so',
        'qmltooling/libqmldbg_quick3dprofiler.so',
        'sqldrivers/',
    )
    unused_qt_qml_prefixes = (
        'PySide6/Qt/qml/Qt3D/',
        'PySide6/Qt/qml/Qt5Compat/',
        'PySide6/Qt/qml/QtCharts/',
        'PySide6/Qt/qml/QtDataVisualization/',
        'PySide6/Qt/qml/QtGraphs/',
        'PySide6/Qt/qml/QtLocation/',
        'PySide6/Qt/qml/QtMultimedia/',
        'PySide6/Qt/qml/QtNfc/',
        'PySide6/Qt/qml/QtQml/StateMachine/',
        'PySide6/Qt/qml/QtQuick/LocalStorage/',
        'PySide6/Qt/qml/QtQuick/Pdf/',
        'PySide6/Qt/qml/QtQuick/Scene2D/',
        'PySide6/Qt/qml/QtQuick/Scene3D/',
        'PySide6/Qt/qml/QtQuick/VirtualKeyboard/',
        'PySide6/Qt/qml/QtQuick3D/',
        'PySide6/Qt/qml/QtRemoteObjects/',
        'PySide6/Qt/qml/QtScxml/',
        'PySide6/Qt/qml/QtSensors/',
        'PySide6/Qt/qml/QtSerialBus/',
        'PySide6/Qt/qml/QtSpatialAudio/',
        'PySide6/Qt/qml/QtStateMachine/',
        'PySide6/Qt/qml/QtTest/',
        'PySide6/Qt/qml/QtTextToSpeech/',
        'PySide6/Qt/qml/QtVirtualKeyboard/',
        'PySide6/Qt/qml/QtWayland/Compositor/',
    )
    unused_qt_prefixes = (
        'libQt63D',
        'libQt6Charts',
        'libQt6DataVisualization',
        'libQt6Graphs',
        'libQt6Multimedia',
        'libQt6Quick3D',
        'libQt6QuickTest',
        'libQt6QmlLocalStorage',
        'libQt6SpatialAudio',
        'libQt6TextToSpeech',
        'libQt6Bluetooth',
        'libQt6Nfc',
        'libQt6Sensors',
        'libQt6Serial',
        'libQt6Location',
        'libQt6RemoteObjects',
        'libQt6Scxml',
        'libQt6StateMachine',
        'libQt6Sql',
        'libQt6Test',
        'libQt6Designer',
        'libQt6Help',
        'libQt6HttpServer',
        'libQt6Pdf',
        'libQt6VirtualKeyboard',
    )

    def keep_binary(entry):
        dest = entry[0].replace('\\', '/')
        base = os.path.basename(dest)
        stem = base.split('.so', 1)[0] if '.so' in base else base
        if any(suffix in dest for suffix in excluded_qt_plugins):
            return False
        if dest.startswith(unused_qt_qml_prefixes):
            return False
        if base.startswith(unused_qt_prefixes):
            return False
        if stem in excluded_so_stems or any(stem.startswith(s + '-') and s in ('libpulsecommon',) for s in excluded_so_stems):
            return False
        return True

    def keep_data(entry):
        dest = entry[0].replace('\\', '/')
        if dest.startswith(unused_qt_qml_prefixes):
            return False
        return True

    a.binaries = [b for b in a.binaries if keep_binary(b)]
    a.datas = [d for d in a.datas if keep_data(d)]

pyz = PYZ(a.pure)

if is_windows:
    win_icon = os.path.join(spec_dir, 'paperify', 'assets', 'icons', 'paperify.ico')
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name='Paperify',
        icon=win_icon if os.path.exists(win_icon) else None,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='Paperify',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name='Paperify',
    )
