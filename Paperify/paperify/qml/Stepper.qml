import QtQuick

Rectangle {
    id: root
    property int value: 0
    property int from: 0
    property int to: 100
    property string zeroText: ""
    signal modified(int newValue)

    implicitHeight: 40
    height: 40
    implicitWidth: 118
    width: 118
    radius: Theme.rMd
    color: Theme.subtle
    border.width: 1
    border.color: Theme.border

    Row {
        anchors.fill: parent
        anchors.margins: 3
        spacing: 0

        Rectangle {
            width: 34
            height: parent.height
            radius: Theme.rSm
            color: decMa.pressed ? Theme.border : Theme.surface
            border.width: 1
            border.color: Theme.border
            opacity: root.value > root.from ? 1 : 0.4
            AppIcon { anchors.centerIn: parent; name: "minus"; width: 15; height: 15; color: Theme.text }
            MouseArea {
                id: decMa
                anchors.fill: parent
                enabled: root.value > root.from
                onClicked: {
                    var v = Math.max(root.from, root.value - 1)
                    root.value = v
                    root.modified(v)
                }
            }
        }

        Text {
            width: root.width - 6 - 68
            height: parent.height
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: (root.value === 0 && root.zeroText !== "") ? root.zeroText : String(root.value)
            font.pixelSize: Theme.fBody
            font.weight: Font.DemiBold
            color: Theme.text
        }

        Rectangle {
            width: 34
            height: parent.height
            radius: Theme.rSm
            color: incMa.pressed ? Theme.border : Theme.surface
            border.width: 1
            border.color: Theme.border
            opacity: root.value < root.to ? 1 : 0.4
            AppIcon { anchors.centerIn: parent; name: "plus"; width: 15; height: 15; color: Theme.text }
            MouseArea {
                id: incMa
                anchors.fill: parent
                enabled: root.value < root.to
                onClicked: {
                    var v = Math.min(root.to, root.value + 1)
                    root.value = v
                    root.modified(v)
                }
            }
        }
    }
}
