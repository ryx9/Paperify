import QtQuick
import QtQuick.Controls

Item {
    id: root
    signal openQuestion(string path, int qIndex)
    signal addQuestion(string path)
    signal addSection(string parentPath)
    signal editSection(var secData)

    Column {
        anchors.fill: parent
        anchors.leftMargin: Theme.s4
        anchors.rightMargin: Theme.s4
        anchors.topMargin: Theme.s3
        spacing: Theme.s3

        // Summary + primary actions row
        Row {
            width: parent.width
            spacing: Theme.s2

            Column {
                width: parent.width - secBtn.width - qBtn.width - Theme.s2 * 2
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                Text {
                    text: "Outline"
                    font.pixelSize: Theme.fTitle
                    font.weight: Font.Bold
                    color: Theme.text
                }
                Text {
                    text: backend.totalSections + " sec · " + backend.totalQuestions + " q"
                    font.pixelSize: Theme.fSmall
                    color: Theme.textMuted
                }
            }

            AppButton {
                id: secBtn
                text: "Section"
                iconName: "plus"
                compact: true
                buttonHeight: 38
                fontSize: Theme.fSmall
                onClicked: root.addSection("")
            }

            AppButton {
                id: qBtn
                text: "Question"
                iconName: "plus"
                variant: "primary"
                compact: true
                buttonHeight: 38
                fontSize: Theme.fSmall
                onClicked: root.addQuestion("")
            }
        }

        // Empty state
        Rectangle {
            visible: backend.outlineItems.length === 0
            width: parent.width
            height: 180
            radius: Theme.rLg
            color: Theme.surface
            border.width: 1
            border.color: Theme.border

            Column {
                anchors.centerIn: parent
                spacing: Theme.s3
                AppIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    name: "list"
                    width: 28
                    height: 28
                    color: Theme.textMuted
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "No sections"
                    font.pixelSize: Theme.fBody
                    font.weight: Font.Medium
                    color: Theme.textSecondary
                }
                AppButton {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Add section"
                    iconName: "plus"
                    variant: "primary"
                    buttonHeight: 40
                    onClicked: root.addSection("")
                }
            }
        }

        // Outline list
        ListView {
            id: list
            visible: backend.outlineItems.length > 0
            width: parent.width
            height: parent.height - y - Theme.s2
            spacing: Theme.s2
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: backend.outlineItems

            delegate: Item {
                required property var modelData
                readonly property bool isSec: modelData.kind === "section"
                readonly property int indent: Math.min(36, modelData.depth * 14)

                width: list.width
                height: isSec ? secCard.height : qCard.height

                // Section card
                Rectangle {
                    id: secCard
                    visible: isSec
                    x: indent
                    width: parent.width - indent
                    height: 54
                    radius: Theme.rMd
                    color: modelData.is_subject ? Theme.primary : Theme.primarySoft
                    border.width: modelData.is_subject ? 0 : 1
                    border.color: "#D5DFEB"

                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.editSection(modelData)
                    }

                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3
                        anchors.rightMargin: Theme.s2
                        spacing: Theme.s2

                        Column {
                            width: parent.width - secActions.width - Theme.s2
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 1
                            Text {
                                width: parent.width
                                text: modelData.title
                                font.pixelSize: Theme.fBody
                                font.weight: Font.DemiBold
                                color: modelData.is_subject ? "#FFFFFF" : Theme.primary
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: modelData.subtitle !== ""
                                width: parent.width
                                text: modelData.subtitle
                                font.pixelSize: Theme.fMicro
                                color: modelData.is_subject ? "#CBD5E1" : Theme.textSecondary
                                elide: Text.ElideRight
                            }
                        }

                        Row {
                            id: secActions
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2

                            Rectangle {
                                width: 32; height: 32; radius: 8
                                color: addQMa.pressed ? (modelData.is_subject ? "#26466F" : "#DCE5F0") : "transparent"
                                AppIcon { anchors.centerIn: parent; name: "plus"; width: 16; height: 16; color: modelData.is_subject ? "#FFFFFF" : Theme.primary }
                                MouseArea { id: addQMa; anchors.fill: parent; onClicked: root.addQuestion(modelData.path) }
                            }
                            Rectangle {
                                width: 32; height: 32; radius: 8
                                color: sMenuMa.pressed ? (modelData.is_subject ? "#26466F" : "#DCE5F0") : "transparent"
                                AppIcon { anchors.centerIn: parent; name: "more"; width: 16; height: 16; color: modelData.is_subject ? "#FFFFFF" : Theme.primary }
                                MouseArea {
                                    id: sMenuMa
                                    anchors.fill: parent
                                    onClicked: {
                                        actionSheet.target = modelData
                                        actionSheet.open()
                                    }
                                }
                            }
                        }
                    }
                }

                // Question card
                Rectangle {
                    id: qCard
                    visible: !isSec
                    x: indent
                    width: parent.width - indent
                    height: 58
                    radius: Theme.rMd
                    color: Theme.surface
                    border.width: 1
                    border.color: Theme.border

                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.openQuestion(modelData.path, modelData.qIndex)
                    }

                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3
                        anchors.rightMargin: Theme.s2
                        spacing: Theme.s2

                        Column {
                            width: parent.width - qActions.width - Theme.s2
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 2
                            Text {
                                width: parent.width
                                text: modelData.title
                                font.pixelSize: Theme.fBody
                                font.family: backend.isRtlText(modelData.title) ? backend.urduFontFamily : Theme.uiFont
                                color: Theme.text
                                elide: Text.ElideRight
                                horizontalAlignment: backend.isRtlText(modelData.title) ? Text.AlignRight : Text.AlignLeft
                            }
                            Row {
                                spacing: 6
                                Text {
                                    text: modelData.subtitle
                                    font.pixelSize: Theme.fMicro
                                    color: Theme.textMuted
                                }
                                Rectangle {
                                    visible: modelData.marks > 0
                                    width: mTxt.implicitWidth + 10
                                    height: 16
                                    radius: 4
                                    color: Theme.subtle
                                    Text {
                                        id: mTxt
                                        anchors.centerIn: parent
                                        text: modelData.marks + "m"
                                        font.pixelSize: 10
                                        font.weight: Font.DemiBold
                                        color: Theme.textSecondary
                                    }
                                }
                            }
                        }

                        Row {
                            id: qActions
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 0

                            Rectangle {
                                width: 30; height: 34; radius: 8
                                opacity: modelData.canMoveUp ? 1 : 0.28
                                color: qupMa.pressed ? Theme.subtle : "transparent"
                                AppIcon { anchors.centerIn: parent; name: "up"; width: 15; height: 15; color: Theme.textSecondary }
                                MouseArea {
                                    id: qupMa
                                    anchors.fill: parent
                                    enabled: modelData.canMoveUp
                                    onClicked: backend.moveQuestion(modelData.path, modelData.qIndex, -1)
                                }
                            }
                            Rectangle {
                                width: 30; height: 34; radius: 8
                                opacity: modelData.canMoveDown ? 1 : 0.28
                                color: qdnMa.pressed ? Theme.subtle : "transparent"
                                AppIcon { anchors.centerIn: parent; name: "down"; width: 15; height: 15; color: Theme.textSecondary }
                                MouseArea {
                                    id: qdnMa
                                    anchors.fill: parent
                                    enabled: modelData.canMoveDown
                                    onClicked: backend.moveQuestion(modelData.path, modelData.qIndex, 1)
                                }
                            }
                            Rectangle {
                                width: 30; height: 34; radius: 8
                                color: qMoreMa.pressed ? Theme.subtle : "transparent"
                                AppIcon { anchors.centerIn: parent; name: "more"; width: 16; height: 16; color: Theme.textSecondary }
                                MouseArea {
                                    id: qMoreMa
                                    anchors.fill: parent
                                    onClicked: {
                                        actionSheet.target = modelData
                                        actionSheet.open()
                                    }
                                }
                            }
                        }
                    }
                }
            }

            footer: Item { width: list.width; height: 24 }
        }
    }

    // Context action sheet for sections and questions
    BottomSheet {
        id: actionSheet
        property var target: null
        title: target ? target.title : ""

        AppButton {
            visible: actionSheet.target && actionSheet.target.kind === "section"
            width: parent.width
            text: "Add question"
            iconName: "plus"
            variant: "primary"
            onClicked: {
                var p = actionSheet.target.path
                actionSheet.close()
                root.addQuestion(p)
            }
        }
        AppButton {
            visible: actionSheet.target && actionSheet.target.kind === "section"
            width: parent.width
            text: "Add subsection"
            iconName: "plus"
            variant: "soft"
            onClicked: {
                var p = actionSheet.target.path
                actionSheet.close()
                root.addSection(p)
            }
        }
        AppButton {
            width: parent.width
            text: "Edit"
            iconName: "edit"
            onClicked: {
                var t = actionSheet.target
                actionSheet.close()
                if (t.kind === "section") root.editSection(t)
                else root.openQuestion(t.path, t.qIndex)
            }
        }
        AppButton {
            visible: actionSheet.target && actionSheet.target.kind === "question"
            width: parent.width
            text: "Duplicate"
            iconName: "copy"
            onClicked: {
                var t = actionSheet.target
                actionSheet.close()
                backend.duplicateQuestion(t.path, t.qIndex)
            }
        }
        Row {
            visible: actionSheet.target && actionSheet.target.kind === "section"
            width: parent.width
            spacing: Theme.s2
            AppButton {
                width: (parent.width - Theme.s2) / 2
                text: "Move up"
                iconName: "up"
                enabled: actionSheet.target ? actionSheet.target.canMoveUp : false
                onClicked: {
                    var p = actionSheet.target.path
                    actionSheet.close()
                    backend.moveSection(p, -1)
                }
            }
            AppButton {
                width: (parent.width - Theme.s2) / 2
                text: "Move down"
                iconName: "down"
                enabled: actionSheet.target ? actionSheet.target.canMoveDown : false
                onClicked: {
                    var p = actionSheet.target.path
                    actionSheet.close()
                    backend.moveSection(p, 1)
                }
            }
        }
        AppButton {
            width: parent.width
            text: "Delete"
            iconName: "trash"
            variant: "danger"
            onClicked: {
                var t = actionSheet.target
                actionSheet.close()
                if (t.kind === "section") backend.deleteSection(t.path)
                else backend.deleteQuestion(t.path, t.qIndex)
            }
        }
    }
}
