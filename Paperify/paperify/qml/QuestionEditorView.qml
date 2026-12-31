import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

Item {
    id: root
    signal openSectionPicker()
    signal openTypePicker()
    signal openEquationSheet()
    signal openPreviewSheet()
    signal questionSaved()

    property var d: backend.draft
    property string curSectionLabel: {
        var list = backend.sectionChoices
        var p = d.section_path || ""
        for (var i = 0; i < list.length; i++) {
            if (list[i].path === p) return list[i].label.trim()
        }
        return list.length > 0 ? list[0].label.trim() : "Add section"
    }

    FileDialog {
        id: draftImageDialog
        title: "Attach image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.bmp)"]
        onAccepted: backend.attachDraftImage(selectedFile)
    }

    Flickable {
        id: scroll
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: actionBar.top
        contentWidth: width
        contentHeight: col.implicitHeight + Theme.s5 * 2
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: col
            x: Theme.s4
            y: Theme.s3
            width: scroll.width - Theme.s4 * 2
            spacing: Theme.s3

            // Header row
            Row {
                width: parent.width
                spacing: Theme.s2

                Text {
                    text: backend.isEditingExisting ? "Edit question" : "New question"
                    font.pixelSize: Theme.fTitle
                    font.weight: Font.Bold
                    color: Theme.text
                    width: parent.width - previewBtn.width - Theme.s2
                    anchors.verticalCenter: parent.verticalCenter
                }

                AppButton {
                    id: previewBtn
                    text: "Preview"
                    iconName: "eye"
                    compact: true
                    buttonHeight: 36
                    fontSize: Theme.fSmall
                    onClicked: root.openPreviewSheet()
                }
            }

            // Setup card: Section, Type, Marks, flags
            SurfaceCard {
                width: parent.width
                spacing: Theme.s2

                // Section selector button
                Rectangle {
                    width: parent.width
                    height: 46
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.border
                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 10
                        spacing: 8
                        Text { text: "Section"; font.pixelSize: Theme.fSmall; color: Theme.textMuted; anchors.verticalCenter: parent.verticalCenter }
                        Text {
                            width: parent.width - 82
                            text: root.curSectionLabel
                            font.pixelSize: Theme.fBody
                            font.weight: Font.Medium
                            color: Theme.text
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignRight
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        AppIcon { name: "down"; width: 15; height: 15; color: Theme.textMuted; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { anchors.fill: parent; onClicked: root.openSectionPicker() }
                }

                // Type selector button
                Rectangle {
                    width: parent.width
                    height: 46
                    radius: Theme.rMd
                    color: Theme.primarySoft
                    border.width: 1
                    border.color: "#CBD7E6"
                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: 12
                        anchors.rightMargin: 10
                        spacing: 8
                        Text { text: "Type"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary; anchors.verticalCenter: parent.verticalCenter }
                        Text {
                            width: parent.width - 66
                            text: root.d.type || "Short/Long Question"
                            font.pixelSize: Theme.fBody
                            font.weight: Font.DemiBold
                            color: Theme.primary
                            elide: Text.ElideRight
                            horizontalAlignment: Text.AlignRight
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        AppIcon { name: "down"; width: 15; height: 15; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { anchors.fill: parent; onClicked: root.openTypePicker() }
                }

                // Marks stepper
                Item {
                    width: parent.width
                    height: 40
                    Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Marks"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    Stepper {
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        value: root.d.marks || 0
                        from: 0; to: 100; zeroText: "-"
                        onModified: function(v) { backend.setDraftField("marks", v) }
                    }
                }

                Row {
                    width: parent.width
                    spacing: Theme.s3
                    Rectangle {
                        width: (parent.width - Theme.s3) / 2
                        height: 36
                        radius: Theme.rSm
                        color: root.d.show_or ? Theme.primarySoft : Theme.subtle
                        border.width: 1
                        border.color: root.d.show_or ? Theme.primary : Theme.border
                        Text { anchors.centerIn: parent; text: "OR separator"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: root.d.show_or ? Theme.primary : Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.setDraftField("show_or", !root.d.show_or) }
                    }
                    Rectangle {
                        width: (parent.width - Theme.s3) / 2
                        height: 36
                        radius: Theme.rSm
                        color: root.d.page_break_before ? Theme.primarySoft : Theme.subtle
                        border.width: 1
                        border.color: root.d.page_break_before ? Theme.primary : Theme.border
                        Text { anchors.centerIn: parent; text: "New page"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: root.d.page_break_before ? Theme.primary : Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.setDraftField("page_break_before", !root.d.page_break_before) }
                    }
                }
            }

            // Stem card
            SurfaceCard {
                width: parent.width
                spacing: Theme.s2

                Row {
                    width: parent.width
                    spacing: 6
                    Text {
                        text: backend.promptLabelFor(root.d.type || "Short/Long Question")
                        font.pixelSize: Theme.fSmall
                        font.weight: Font.DemiBold
                        color: Theme.textSecondary
                        width: parent.width - stemBtns.width - 6
                        anchors.verticalCenter: parent.verticalCenter
                        elide: Text.ElideRight
                    }
                    Row {
                        id: stemBtns
                        spacing: 4
                        AppButton {
                            visible: root.d.type === "Short/Long Question" || root.d.type === "Fill in the blanks" || root.d.type === "Comprehension / Sub-questions"
                            text: "___"
                            compact: true
                            buttonHeight: 32
                            fontSize: Theme.fSmall
                            onClicked: backend.setDraftField("text", (root.d.text || "") + " ___")
                        }
                        AppButton {
                            iconName: "math"
                            text: "Eq"
                            compact: true
                            buttonHeight: 32
                            fontSize: Theme.fSmall
                            onClicked: root.openEquationSheet()
                        }
                    }
                }

                AppTextArea {
                    width: parent.width
                    minH: 88
                    text: root.d.text || ""
                    placeholderText: "English, اردو, or $LaTeX$"
                    onTextChanged: if (inputFocused) backend.setDraftField("text", text)
                }

                // Inline detached equation chip (if present)
                Rectangle {
                    visible: !!(root.d.equation || "")
                    width: parent.width
                    height: 40
                    radius: Theme.rSm
                    color: Theme.primarySoft
                    Row {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 6
                        spacing: 6
                        Text {
                            width: parent.width - 36
                            text: backend.mathPreviewText(root.d.equation || "")
                            font.pixelSize: Theme.fBody
                            color: Theme.primary
                            elide: Text.ElideRight
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Rectangle {
                            width: 26; height: 26; radius: 6; anchors.verticalCenter: parent.verticalCenter
                            AppIcon { anchors.centerIn: parent; name: "close"; width: 13; height: 13; color: Theme.textSecondary }
                            MouseArea { anchors.fill: parent; onClicked: backend.applyEquation("", false) }
                        }
                    }
                }
            }

            // Specialized workspace for the active question type
            TypeEditors {
                width: parent.width
            }

            // Media, Answer area & Answer key card
            SurfaceCard {
                width: parent.width
                spacing: Theme.s3

                // Image attachment
                Row {
                    width: parent.width
                    spacing: Theme.s2

                    Rectangle {
                        width: 44; height: 44; radius: 8
                        color: Theme.subtle
                        border.width: 1
                        border.color: Theme.border
                        visible: !!(root.d.image || "")
                        Image {
                            anchors.fill: parent
                            anchors.margins: 2
                            source: backend.base64ImageUri(root.d.image || "")
                            fillMode: Image.PreserveAspectFit
                        }
                    }

                    Text {
                        text: (root.d.image || "") ? "Image attached" : "Image"
                        font.pixelSize: Theme.fSmall
                        color: (root.d.image || "") ? Theme.text : Theme.textMuted
                        width: parent.width - imgBtns.width - ((root.d.image || "") ? 52 : 0) - Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Row {
                        id: imgBtns
                        spacing: 6
                        AppButton {
                            text: (root.d.image || "") ? "Replace" : "Attach"
                            iconName: "image"
                            compact: true
                            buttonHeight: 36
                            fontSize: Theme.fSmall
                            onClicked: draftImageDialog.open()
                        }
                        AppButton {
                            visible: !!(root.d.image || "")
                            iconName: "trash"
                            variant: "danger"
                            compact: true
                            buttonHeight: 36
                            onClicked: backend.removeDraftImage()
                        }
                    }
                }

                // Image width control (only when attached)
                Column {
                    visible: !!(root.d.image || "")
                    width: parent.width
                    spacing: 4
                    Text {
                        text: "Image width " + Math.round((root.d.image_width || 0.45) * 100) + "%"
                        font.pixelSize: Theme.fMicro
                        color: Theme.textMuted
                    }
                    Slider {
                        width: parent.width
                        from: 0.2
                        to: 0.95
                        value: root.d.image_width || 0.45
                        onMoved: backend.setDraftField("image_width", value)
                    }
                }

                // Answer area (only for open-ended & blanks)
                Column {
                    visible: backend.usesOuterAnswerArea(root.d.type || "Short/Long Question")
                    width: parent.width
                    spacing: Theme.s2

                    Rectangle { width: parent.width; height: 1; color: Theme.border }

                    Text { text: "Answer space"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    SegmentedBar {
                        width: parent.width
                        labels: ["None", "Lines", "4-line", "Blank", "Box"]
                        currentIndex: {
                            var s = root.d.answer_style || "None"
                            return Math.max(0, backend.answerStyles.indexOf(s))
                        }
                        onActivated: function(idx) {
                            backend.setDraftField("answer_style", backend.answerStyles[idx])
                        }
                    }

                    Row {
                        visible: (root.d.answer_style || "None") !== "None"
                        width: parent.width
                        Text { text: "Size"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary; anchors.verticalCenter: parent.verticalCenter }
                        Item { width: Math.max(0, parent.width - 155); height: 1 }
                        Stepper {
                            value: root.d.answer_lines || 3
                            from: 1; to: 20
                            onModified: function(v) { backend.setDraftField("answer_lines", v) }
                        }
                    }
                }

                Rectangle { width: parent.width; height: 1; color: Theme.border }

                Column {
                    width: parent.width
                    spacing: 4
                    Text { text: "Answer key"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.d.answer_key || ""
                        placeholderText: "Optional"
                        onTextEdited: backend.setDraftField("answer_key", text)
                    }
                }
            }
        }
    }

    // Sticky bottom save bar
    Rectangle {
        id: actionBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 64
        color: Theme.surface
        Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: Theme.border }

        Row {
            anchors.fill: parent
            anchors.leftMargin: Theme.s4
            anchors.rightMargin: Theme.s4
            anchors.topMargin: 10
            anchors.bottomMargin: 10
            spacing: Theme.s2

            AppButton {
                width: (parent.width - Theme.s2) * 0.68
                variant: "primary"
                iconName: "check"
                text: backend.isEditingExisting ? "Update question" : "Add question"
                onClicked: {
                    if (backend.saveDraftQuestion()) {
                        root.questionSaved()
                    }
                }
            }

            AppButton {
                width: (parent.width - Theme.s2) * 0.32
                text: "Clear"
                onClicked: backend.clearDraft()
            }
        }
    }
}
