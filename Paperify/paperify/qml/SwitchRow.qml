import QtQuick

Item {
    id: root
    property string label: ""
    property bool checked: false
    signal toggled(bool value)

    width: parent ? parent.width : 280
    implicitHeight: 40
    height: 40

    Text {
        anchors.left: parent.left
        anchors.right: track.left
        anchors.rightMargin: Theme.s3
        anchors.verticalCenter: parent.verticalCenter
        text: root.label
        font.pixelSize: Theme.fBody
        font.weight: Font.Medium
        color: Theme.text
        elide: Text.ElideRight
    }

    Rectangle {
        id: track
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: 44
        height: 26
        radius: 13
        color: root.checked ? Theme.primary : Theme.borderStrong
        Behavior on color { ColorAnimation { duration: 140 } }

        Rectangle {
            width: 20
            height: 20
            radius: 10
            y: 3
            x: root.checked ? 21 : 3
            color: "#FFFFFF"
            Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        }
    }

    MouseArea {
        anchors.fill: parent
        onClicked: {
            root.checked = !root.checked
            root.toggled(root.checked)
        }
    }
}
