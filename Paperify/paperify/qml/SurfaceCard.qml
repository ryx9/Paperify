import QtQuick

Rectangle {
    id: root
    default property alias content: inner.data
    property int padding: Theme.s3
    property int spacing: Theme.s3

    width: parent ? parent.width : 320
    implicitHeight: inner.implicitHeight + padding * 2
    radius: Theme.rLg
    color: Theme.surface
    border.width: 1
    border.color: Theme.border

    Column {
        id: inner
        x: root.padding
        y: root.padding
        width: root.width - root.padding * 2
        spacing: root.spacing
    }
}
