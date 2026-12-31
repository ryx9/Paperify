import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

ApplicationWindow {
    id: win
    visible: true
    width: 390
    height: 820
    title: "Paperify"
    color: Theme.bg

    Material.theme: Material.Light
    Material.primary: Theme.primary
    Material.accent: Theme.accent

    property int currentTab: 0  // 0 Outline, 1 Details, 2 Question, 3 Paper
    property string toastText: ""
    property bool toastError: false

    function showToast(msg, isErr) {
        toastText = msg
        toastError = !!isErr
        toastTimer.restart()
    }

    Connections {
        target: backend
        function onToastRequested(msg, isErr) { win.showToast(msg, isErr) }
        function onErrorOccurred(title, detail) {
            errDialog.errTitle = title
            errDialog.errDetail = detail
            errDialog.open()
        }
    }

    onClosing: function(close) {
        // Close open modal sheets on Android Back before exiting app.
        if (sheets.menuSheet.opened) { sheets.menuSheet.close(); close.accepted = false; return }
        if (sheets.librarySheet.opened) { sheets.librarySheet.close(); close.accepted = false; return }
        if (sheets.sectionSheet.opened) { sheets.sectionSheet.close(); close.accepted = false; return }
        if (sheets.typeSheet.opened) { sheets.typeSheet.close(); close.accepted = false; return }
        if (sheets.sectionPickSheet.opened) { sheets.sectionPickSheet.close(); close.accepted = false; return }
        if (sheets.equationSheet.opened) { sheets.equationSheet.close(); close.accepted = false; return }
        if (sheets.exportSheet.opened) { sheets.exportSheet.close(); close.accepted = false; return }
        if (sheets.draftPreviewSheet.opened) { sheets.draftPreviewSheet.close(); close.accepted = false; return }
        if (win.currentTab !== 0) {
            win.currentTab = 0
            close.accepted = false
        }
    }

    // Minimal clean header bar
    header: Rectangle {
        height: Theme.topBarH
        color: Theme.surface

        Row {
            anchors.fill: parent
            anchors.leftMargin: Theme.s2
            anchors.rightMargin: Theme.s3
            spacing: Theme.s2

            Rectangle {
                width: 40; height: 40; radius: 10
                anchors.verticalCenter: parent.verticalCenter
                color: menuMa.pressed ? Theme.subtle : "transparent"
                AppIcon { anchors.centerIn: parent; name: "menu"; width: 20; height: 20; color: Theme.text }
                MouseArea { id: menuMa; anchors.fill: parent; onClicked: sheets.menuSheet.open() }
            }

            Column {
                width: parent.width - 134
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0
                Text {
                    width: parent.width
                    text: backend.examTitle
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                    color: Theme.text
                    elide: Text.ElideRight
                }
                Row {
                    spacing: 5
                    Rectangle {
                        width: 6; height: 6; radius: 3
                        anchors.verticalCenter: parent.verticalCenter
                        color: backend.saveState === "Saved" ? Theme.accent : "#D97706"
                    }
                    Text {
                        text: backend.saveState
                        font.pixelSize: Theme.fMicro
                        color: Theme.textMuted
                    }
                }
            }

            AppButton {
                anchors.verticalCenter: parent.verticalCenter
                text: "PDF"
                iconName: "pdf"
                variant: "primary"
                compact: true
                buttonHeight: 36
                fontSize: Theme.fSmall
                onClicked: sheets.exportSheet.open()
            }
        }

        Rectangle {
            anchors.bottom: parent.bottom
            width: parent.width
            height: 1
            color: Theme.border
        }
    }

    // Main stack across 4 tabs
    StackLayout {
        anchors.fill: parent
        currentIndex: win.currentTab

        OutlineView {
            onOpenQuestion: function(path, qIdx) {
                backend.loadQuestion(path, qIdx)
                win.currentTab = 2
            }
            onAddQuestion: function(path) {
                if (backend.totalSections === 0) {
                    sheets.sectionSheet.openNew("")
                    return
                }
                backend.newQuestion(path)
                win.currentTab = 2
            }
            onAddSection: function(parentPath) { sheets.sectionSheet.openNew(parentPath) }
            onEditSection: function(secData) { sheets.sectionSheet.openEdit(secData) }
        }

        DetailsView {}

        QuestionEditorView {
            onOpenSectionPicker: {
                sheets.sectionPickSheet.currentPath = backend.draft.section_path || ""
                sheets.sectionPickSheet.open()
            }
            onOpenTypePicker: {
                sheets.typeSheet.currentType = backend.draft.type || "Short/Long Question"
                sheets.typeSheet.open()
            }
            onOpenEquationSheet: {
                sheets.equationSheet.latex = ""
                sheets.equationSheet.open()
            }
            onOpenPreviewSheet: sheets.draftPreviewSheet.open()
            onQuestionSaved: win.currentTab = 0
        }

        PaperView {
            onOpenExport: sheets.exportSheet.open()
        }
    }

    // Sleek bottom navigation bar
    footer: Rectangle {
        height: Theme.navBarH
        color: Theme.surface

        Rectangle {
            anchors.top: parent.top
            width: parent.width
            height: 1
            color: Theme.border
        }

        Row {
            anchors.fill: parent
            Repeater {
                model: [
                    { label: "Outline", icon: "list" },
                    { label: "Details", icon: "doc" },
                    { label: "Question", icon: "plus" },
                    { label: "Paper", icon: "paper" }
                ]
                Item {
                    required property int index
                    required property var modelData
                    readonly property bool active: win.currentTab === index
                    width: parent.width / 4
                    height: parent.height

                    Column {
                        anchors.centerIn: parent
                        spacing: 3

                        Rectangle {
                            width: 44; height: 26; radius: 13
                            anchors.horizontalCenter: parent.horizontalCenter
                            color: parent.parent.active ? Theme.primarySoft : "transparent"
                            AppIcon {
                                anchors.centerIn: parent
                                name: modelData.icon
                                width: 19; height: 19
                                color: parent.parent.parent.active ? Theme.primary : Theme.textMuted
                            }
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.label
                            font.pixelSize: 11
                            font.weight: parent.parent.active ? Font.DemiBold : Font.Medium
                            color: parent.parent.active ? Theme.primary : Theme.textMuted
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: win.currentTab = index
                    }
                }
            }
        }
    }

    // All bottom sheets & native file dialogs
    Sheets {
        id: sheets
        anchors.fill: parent
        onSectionSelected: function(path) { backend.setDraftField("section_path", path) }
        onTypeSelected: function(typeName) { backend.setDraftField("type", typeName) }
        onEquationAccepted: function(latex) { backend.applyEquation(latex, true) }
    }

    // Crisp floating toast notification
    Rectangle {
        id: toast
        visible: win.toastText !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Theme.s4
        width: Math.min(parent.width - 32, toastLabel.implicitWidth + 32)
        height: 40
        radius: 20
        color: win.toastError ? Theme.danger : Theme.text
        z: 100

        Text {
            id: toastLabel
            anchors.centerIn: parent
            text: win.toastText
            font.pixelSize: Theme.fSmall
            font.weight: Font.Medium
            color: "#FFFFFF"
            elide: Text.ElideRight
        }

        Timer {
            id: toastTimer
            interval: 2200
            onTriggered: win.toastText = ""
        }
    }

    // In-app error dialog (replaces silent stderr exit)
    Dialog {
        id: errDialog
        property string errTitle: "Error"
        property string errDetail: ""
        modal: true
        anchors.centerIn: parent
        width: Math.min(parent.width - 36, 360)
        title: errTitle
        standardButtons: Dialog.Ok

        Text {
            width: errDialog.availableWidth
            text: errDialog.errDetail
            wrapMode: Text.Wrap
            font.pixelSize: Theme.fSmall
            color: Theme.textSecondary
        }
    }
}
