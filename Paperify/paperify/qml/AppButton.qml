import QtQuick
import QtQuick.Controls

AbstractButton {
    id: root
    property string variant: "secondary"  // primary, secondary, ghost, danger, soft
    property string iconName: ""
    property int buttonHeight: Theme.touchMin
    property int radius: Theme.rMd
    property int fontSize: Theme.fBody
    property bool compact: false

    implicitHeight: buttonHeight
    implicitWidth: Math.max(compact ? 36 : 44, contentRow.implicitWidth + (compact ? 18 : 28))
    opacity: enabled ? 1.0 : 0.45

    background: Rectangle {
        radius: root.radius
        color: {
            if (root.variant === "primary") return root.down ? Theme.primaryPressed : Theme.primary
            if (root.variant === "soft") return root.down ? "#DCE5F0" : Theme.primarySoft
            if (root.variant === "danger") return root.down ? "#FEE4E2" : Theme.dangerSoft
            if (root.variant === "ghost") return root.down ? Theme.subtle : "transparent"
            return root.down ? Theme.subtle : Theme.surface
        }
        border.width: (root.variant === "secondary" || root.variant === "danger") ? 1 : 0
        border.color: root.variant === "danger" ? "#FECDCA" : Theme.borderStrong
    }

    contentItem: Item {
        Row {
            id: contentRow
            anchors.centerIn: parent
            spacing: 6
            AppIcon {
                visible: root.iconName !== ""
                name: root.iconName
                width: root.compact ? 15 : 17
                height: root.compact ? 15 : 17
                anchors.verticalCenter: parent.verticalCenter
                color: {
                    if (root.variant === "primary") return "#FFFFFF"
                    if (root.variant === "danger") return Theme.danger
                    if (root.variant === "soft") return Theme.primary
                    return Theme.text
                }
            }
            Text {
                visible: root.text !== ""
                text: root.text
                anchors.verticalCenter: parent.verticalCenter
                font.pixelSize: root.fontSize
                font.weight: (root.variant === "primary" || root.variant === "soft") ? Font.DemiBold : Font.Medium
                color: {
                    if (root.variant === "primary") return "#FFFFFF"
                    if (root.variant === "danger") return Theme.danger
                    if (root.variant === "soft") return Theme.primary
                    return Theme.text
                }
                elide: Text.ElideRight
            }
        }
    }
}
