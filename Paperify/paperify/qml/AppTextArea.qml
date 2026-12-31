import QtQuick
import QtQuick.Controls

Rectangle {
    id: root
    property bool urduAuto: true
    property int minH: 88
    property alias text: edit.text
    property string placeholderText: ""
    property color placeholderTextColor: Theme.textMuted
    readonly property bool inputFocused: edit.activeFocus
    readonly property bool isRtl: urduAuto && typeof backend !== "undefined" && backend.isRtlText(edit.text)

    implicitHeight: Math.max(minH, edit.contentHeight + 20)
    height: implicitHeight
    radius: Theme.rMd
    color: edit.activeFocus ? Theme.surface : Theme.subtle
    border.width: edit.activeFocus ? 1.5 : 1
    border.color: edit.activeFocus ? Theme.primary : Theme.border

    TextEdit {
        id: edit
        anchors.fill: parent
        anchors.margins: 11
        wrapMode: TextEdit.Wrap
        font.pixelSize: root.isRtl ? 17 : Theme.fBody
        font.family: root.isRtl ? backend.urduFontFamily : Theme.uiFont
        color: Theme.text
        selectedTextColor: "#FFFFFF"
        selectionColor: Theme.primary
        horizontalAlignment: root.isRtl ? TextEdit.AlignRight : TextEdit.AlignLeft
        selectByMouse: true
    }

    Text {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 11
        text: root.placeholderText
        visible: edit.text.length === 0 && !edit.inputMethodComposing
        font.pixelSize: Theme.fBody
        font.family: Theme.uiFont
        color: root.placeholderTextColor
        wrapMode: Text.Wrap
        horizontalAlignment: edit.horizontalAlignment
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        onClicked: edit.forceActiveFocus()
    }
}
