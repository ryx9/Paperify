import QtQuick
import QtQuick.Controls

Popup {
    id: root
    property string title: ""
    property real maxHeightRatio: 0.86
    default property alias sheetContent: bodyCol.data

    modal: true
    dim: true
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    width: parent ? parent.width : 360
    height: Math.min(
        parent ? parent.height * maxHeightRatio : 620,
        handleBar.height + headerRow.height + bodyCol.implicitHeight + 52
    )
    x: 0
    y: parent ? (parent.height - height) : 0
    padding: 0

    Overlay.modal: Rectangle { color: Theme.scrim }

    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 150 }
        NumberAnimation { property: "y"; from: root.parent ? root.parent.height : 780; to: root.parent ? (root.parent.height - root.height) : 0; duration: 210; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 130 }
        NumberAnimation { property: "y"; from: root.y; to: root.parent ? root.parent.height : 780; duration: 160; easing.type: Easing.InCubic }
    }

    background: Rectangle {
        color: Theme.surface
        radius: Theme.rSheet
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: Theme.rSheet
            color: Theme.surface
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 1
            color: Theme.border
            opacity: 0.5
        }
    }

    Item {
        anchors.fill: parent

        Item {
            id: handleBar
            width: parent.width
            height: 20
            Rectangle {
                anchors.centerIn: parent
                width: 36
                height: 4
                radius: 2
                color: Theme.borderStrong
            }
        }

        Item {
            id: headerRow
            anchors.top: handleBar.bottom
            width: parent.width
            height: root.title !== "" ? 42 : 0
            visible: root.title !== ""

            Text {
                anchors.left: parent.left
                anchors.leftMargin: Theme.s4
                anchors.right: closeBtn.left
                anchors.rightMargin: Theme.s2
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                font.pixelSize: Theme.fTitle - 1
                font.weight: Font.DemiBold
                color: Theme.text
                elide: Text.ElideRight
            }

            Rectangle {
                id: closeBtn
                anchors.right: parent.right
                anchors.rightMargin: Theme.s3
                anchors.verticalCenter: parent.verticalCenter
                width: 34
                height: 34
                radius: 17
                color: closeMa.pressed ? Theme.subtle : "transparent"
                AppIcon { anchors.centerIn: parent; name: "close"; width: 17; height: 17; color: Theme.textSecondary }
                MouseArea { id: closeMa; anchors.fill: parent; onClicked: root.close() }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1
                color: Theme.border
            }
        }

        Flickable {
            anchors.top: headerRow.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            contentWidth: width
            contentHeight: bodyCol.implicitHeight + 24
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            Column {
                id: bodyCol
                x: Theme.s4
                y: Theme.s3
                width: parent.width - Theme.s4 * 2
                spacing: Theme.s3
            }
        }
    }
}
