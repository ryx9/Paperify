import QtQuick
import QtQuick.Controls

Item {
    id: root
    property string mode: "body"
    property bool includeAnswers: true
    property int currentPage: 0
    property bool zoomed: false
    signal openExport()

    Column {
        anchors.fill: parent
        anchors.leftMargin: Theme.s4
        anchors.rightMargin: Theme.s4
        anchors.topMargin: Theme.s3
        spacing: Theme.s2

        // Mode switcher (PDF button lives in top bar)
        SegmentedBar {
            width: parent.width
            labels: ["Paper", "Answer key"]
            currentIndex: root.mode === "answer_key" ? 1 : 0
            onActivated: function(idx) {
                root.mode = idx === 1 ? "answer_key" : "body"
                root.currentPage = 0
            }
        }

        // Answer space + zoom row
        Item {
            width: parent.width
            height: 34
            visible: root.mode === "body"

            Rectangle {
                anchors.left: parent.left
                height: 34
                width: ansTxt.implicitWidth + 46
                radius: Theme.rMd
                color: Theme.surface
                border.width: 1
                border.color: root.includeAnswers ? Theme.primary : Theme.border
                Row {
                    anchors.centerIn: parent
                    spacing: 6
                    Rectangle {
                        width: 16; height: 16; radius: 4
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.includeAnswers ? Theme.primary : "transparent"
                        border.width: 1.5
                        border.color: root.includeAnswers ? Theme.primary : Theme.borderStrong
                        AppIcon { visible: root.includeAnswers; anchors.centerIn: parent; name: "check"; width: 11; height: 11; color: "#FFFFFF"; strokeWidth: 2.4 }
                    }
                    Text {
                        id: ansTxt
                        text: "Answer space"
                        font.pixelSize: Theme.fSmall
                        font.weight: Font.Medium
                        color: Theme.text
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        root.includeAnswers = !root.includeAnswers
                        root.currentPage = 0
                    }
                }
            }

            AppButton {
                anchors.right: parent.right
                text: root.zoomed ? "Fit" : "Zoom"
                iconName: "zoom"
                compact: true
                buttonHeight: 34
                fontSize: Theme.fSmall
                onClicked: root.zoomed = !root.zoomed
            }
        }

        // A4 rendered preview viewport
        Rectangle {
            id: viewport
            width: parent.width
            height: parent.height - y - pageBar.height - Theme.s3
            radius: Theme.rLg
            color: "#E7EBF0"
            border.width: 1
            border.color: Theme.border
            clip: true

            Flickable {
                id: flick
                anchors.fill: parent
                anchors.margins: 10
                readonly property real targetW: root.zoomed ? Math.max(width * 1.65, 620) : width
                contentWidth: targetW
                contentHeight: pageImg.height > 0 ? pageImg.height : targetW * (297 / 210)
                boundsBehavior: Flickable.StopAtBounds
                clip: true

                Image {
                    id: pageImg
                    width: flick.targetW
                    height: width * (297 / 210)
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    smooth: true
                    sourceSize.width: Math.round(Math.min(1100, Math.max(540, flick.targetW * 1.6)))
                    source: "image://paperify/page/" + root.mode + "/" + (root.includeAnswers ? "1" : "0") + "/" + root.currentPage + "/" + backend.paperRevision

                    Rectangle {
                        anchors.fill: parent
                        z: -1
                        color: "#FFFFFF"
                        border.width: 1
                        border.color: "#D0D5DD"
                    }
                }
            }
        }

        // Page switcher bar
        Row {
            id: pageBar
            width: parent.width
            height: 40
            spacing: Theme.s2

            AppButton {
                iconName: "left"
                compact: true
                buttonHeight: 36
                enabled: root.currentPage > 0
                onClicked: root.currentPage = Math.max(0, root.currentPage - 1)
            }

            Text {
                width: parent.width - 88
                height: 36
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                text: (root.currentPage + 1) + " / " + Math.max(1, backend.paperPageCount)
                font.pixelSize: Theme.fSmall
                font.weight: Font.DemiBold
                color: Theme.textSecondary
            }

            AppButton {
                iconName: "right"
                compact: true
                buttonHeight: 36
                enabled: root.currentPage < Math.max(1, backend.paperPageCount) - 1
                onClicked: root.currentPage = Math.min(Math.max(1, backend.paperPageCount) - 1, root.currentPage + 1)
            }
        }
    }
}
