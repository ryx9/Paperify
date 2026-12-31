pragma Singleton
import QtQuick

QtObject {
    // Palette: calm neutral paper canvas, ink navy primary, muted teal accent.
    readonly property color bg: "#F4F5F7"
    readonly property color surface: "#FFFFFF"
    readonly property color subtle: "#F2F4F7"
    readonly property color subtleHover: "#E9ECEF"
    readonly property color border: "#E4E7EC"
    readonly property color borderStrong: "#D0D5DD"

    readonly property color primary: "#142D4C"
    readonly property color primaryPressed: "#0E2138"
    readonly property color primarySoft: "#EEF2F7"

    readonly property color accent: "#0F766E"
    readonly property color accentSoft: "#ECFDF9"
    readonly property color gold: "#D9AD26"

    readonly property color text: "#101828"
    readonly property color textSecondary: "#475467"
    readonly property color textMuted: "#667085"

    readonly property color danger: "#B42318"
    readonly property color dangerSoft: "#FEF3F2"
    readonly property color scrim: "#66101828"

    // Radii
    readonly property int rSm: 8
    readonly property int rMd: 10
    readonly property int rLg: 14
    readonly property int rSheet: 20

    // Spacing
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 20
    readonly property int s6: 24

    // Typography
    readonly property string uiFont: Qt.application.font.family
    readonly property int fTitle: 17
    readonly property int fSection: 14
    readonly property int fBody: 14
    readonly property int fSmall: 12
    readonly property int fMicro: 11

    // Control metrics
    readonly property int touchMin: 44
    readonly property int topBarH: 56
    readonly property int navBarH: 62
}
