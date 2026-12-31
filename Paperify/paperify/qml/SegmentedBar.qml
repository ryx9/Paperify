import QtQuick

Rectangle {
    id: root
    property var labels: []
    property int currentIndex: 0
    signal activated(int index)

    implicitHeight: 38
    height: 38
    radius: Theme.rMd
    color: Theme.subtle
    border.width: 1
    border.color: Theme.border

    Row {
        id: row
        anchors.fill: parent
        anchors.margins: 3
        spacing: 2

        Repeater {
            model: root.labels
            Rectangle {
                required property int index
                required property string modelData
                readonly property bool active: root.currentIndex === index
                width: (row.width - row.spacing * Math.max(0, root.labels.length - 1)) / Math.max(1, root.labels.length)
                height: row.height
                radius: Theme.rSm - 1
                color: active ? Theme.surface : "transparent"
                border.width: active ? 1 : 0
                border.color: active ? Theme.border : "transparent"

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 8
                    horizontalAlignment: Text.AlignHCenter
                    text: parent.modelData
                    font.pixelSize: Theme.fSmall
                    font.weight: parent.active ? Font.DemiBold : Font.Medium
                    color: parent.active ? Theme.primary : Theme.textSecondary
                    elide: Text.ElideRight
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        root.currentIndex = index
                        root.activated(index)
                    }
                }
            }
        }
    }
}
