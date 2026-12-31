import QtQuick

Rectangle {
    id: root
    property bool urduAuto: true
    property alias text: input.text
    property string placeholderText: ""
    property color placeholderTextColor: Theme.textMuted
    readonly property bool inputFocused: input.activeFocus
    readonly property bool isRtl: urduAuto && typeof backend !== "undefined" && backend.isRtlText(input.text)
    signal textEdited(string text)
    signal accepted()

    implicitHeight: 44
    height: 44
    radius: Theme.rMd
    color: input.activeFocus ? Theme.surface : Theme.subtle
    border.width: input.activeFocus ? 1.5 : 1
    border.color: input.activeFocus ? Theme.primary : Theme.border
    clip: true

    TextInput {
        id: input
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        font.pixelSize: root.isRtl ? 17 : Theme.fBody
        font.family: root.isRtl ? backend.urduFontFamily : Theme.uiFont
        color: Theme.text
        selectedTextColor: "#FFFFFF"
        selectionColor: Theme.primary
        horizontalAlignment: root.isRtl ? TextInput.AlignRight : TextInput.AlignLeft
        verticalAlignment: TextInput.AlignVCenter
        selectByMouse: true
        onTextEdited: root.textEdited(text)
        onAccepted: root.accepted()
    }

    Text {
        anchors.left: parent.left
        anchors.leftMargin: 12
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        text: root.placeholderText
        visible: input.text.length === 0 && !input.inputMethodComposing
        font.pixelSize: Theme.fBody
        font.family: Theme.uiFont
        color: root.placeholderTextColor
        elide: Text.ElideRight
        horizontalAlignment: input.horizontalAlignment
    }

    MouseArea {
        anchors.fill: parent
        z: -1
        onClicked: input.forceActiveFocus()
    }
}
