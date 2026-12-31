import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

Item {
    id: root
    property alias menuSheet: menuSheet
    property alias librarySheet: librarySheet
    property alias sectionSheet: sectionSheet
    property alias typeSheet: typeSheet
    property alias sectionPickSheet: sectionPickSheet
    property alias equationSheet: equationSheet
    property alias exportSheet: exportSheet
    property alias draftPreviewSheet: draftPreviewSheet

    signal sectionSelected(string path)
    signal typeSelected(string typeName)
    signal equationAccepted(string latex)

    // Native Android SAF-compatible file dialogs
    FileDialog {
        id: importJsonDialog
        title: "Import JSON paper"
        nameFilters: ["Paperify JSON (*.json)"]
        onAccepted: backend.importJsonFile(selectedFile)
    }
    FileDialog {
        id: exportJsonDialog
        title: "Export JSON paper"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        nameFilters: ["Paperify JSON (*.paperify.json *.json)"]
        onAccepted: backend.exportJsonFile(selectedFile)
    }
    FileDialog {
        id: importCsvDialog
        title: "Import CSV paper"
        nameFilters: ["CSV files (*.csv)"]
        onAccepted: backend.importCsvFile(selectedFile)
    }
    FileDialog {
        id: savePdfCopyDialog
        title: "Save PDF copy"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "pdf"
        nameFilters: ["PDF files (*.pdf)"]
        onAccepted: backend.savePdfCopy(selectedFile)
    }

    // Menu sheet
    BottomSheet {
        id: menuSheet
        title: "Paper"

        AppButton { width: parent.width; text: "New paper"; iconName: "plus"; variant: "primary"; onClicked: { menuSheet.close(); backend.newExam() } }
        AppButton { width: parent.width; text: "Library"; iconName: "folder"; onClicked: { menuSheet.close(); librarySheet.open() } }
        AppButton { width: parent.width; text: "Save"; iconName: "check"; onClicked: { menuSheet.close(); backend.savePaper() } }
        Rectangle { width: parent.width; height: 1; color: Theme.border }
        AppButton { width: parent.width; text: "Import JSON"; iconName: "upload"; onClicked: { menuSheet.close(); importJsonDialog.open() } }
        AppButton { width: parent.width; text: "Export JSON"; iconName: "pdf"; onClicked: { menuSheet.close(); exportJsonDialog.open() } }
        AppButton { width: parent.width; text: "Import CSV"; iconName: "table"; onClicked: { menuSheet.close(); importCsvDialog.open() } }
    }

    // Library sheet
    BottomSheet {
        id: librarySheet
        title: "Library"
        property string query: ""

        AppInput {
            width: parent.width
            placeholderText: "Search papers"
            onTextChanged: librarySheet.query = text.trim().toLowerCase()
        }

        Repeater {
            model: backend.libraryItems
            Rectangle {
                required property var modelData
                readonly property bool matches: librarySheet.query === "" || modelData.title.toLowerCase().indexOf(librarySheet.query) >= 0
                visible: matches
                width: parent.width
                height: matches ? 58 : 0
                radius: Theme.rMd
                color: modelData.isCurrent ? Theme.primarySoft : Theme.subtle
                border.width: 1
                border.color: modelData.isCurrent ? Theme.primary : Theme.border

                Row {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s3
                    anchors.rightMargin: Theme.s2
                    spacing: Theme.s2

                    Column {
                        width: parent.width - delBtn.width - Theme.s2
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 1
                        Text {
                            width: parent.width
                            text: modelData.title
                            font.pixelSize: Theme.fBody
                            font.weight: Font.DemiBold
                            color: Theme.text
                            elide: Text.ElideRight
                        }
                        Text {
                            text: modelData.updated + (modelData.isCurrent ? " · Open" : "")
                            font.pixelSize: Theme.fMicro
                            color: modelData.isCurrent ? Theme.primary : Theme.textMuted
                        }
                    }
                    Rectangle {
                        id: delBtn
                        width: 34; height: 34; radius: 8
                        anchors.verticalCenter: parent.verticalCenter
                        color: dMa.pressed ? Theme.dangerSoft : "transparent"
                        AppIcon { anchors.centerIn: parent; name: "trash"; width: 16; height: 16; color: Theme.danger }
                        MouseArea { id: dMa; anchors.fill: parent; onClicked: backend.deleteExam(modelData.id) }
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    anchors.rightMargin: 44
                    onClicked: {
                        backend.openExam(modelData.id)
                        librarySheet.close()
                    }
                }
            }
        }
    }

    // Section editor sheet
    BottomSheet {
        id: sectionSheet
        property bool editing: false
        property string targetPath: ""
        property string parentPath: ""
        property string secName: ""
        property string secDesc: ""
        property int marksPerQ: 0
        property int attemptCount: 0
        property bool isSubject: false
        property bool pageBreak: false
        property bool contNum: false

        title: editing ? "Edit section" : (parentPath !== "" ? "New subsection" : "New section")

        function openNew(parentP) {
            editing = false
            targetPath = ""
            parentPath = parentP || ""
            secName = ""
            secDesc = ""
            marksPerQ = 0
            attemptCount = 0
            isSubject = false
            pageBreak = false
            contNum = false
            open()
        }

        function openEdit(d) {
            editing = true
            targetPath = d.path
            parentPath = ""
            secName = d.title || ""
            secDesc = d.desc || ""
            marksPerQ = d.marks_per_q || 0
            attemptCount = d.attempt_count || 0
            isSubject = !!d.is_subject
            pageBreak = !!d.page_break
            contNum = !!d.continue_numbering
            open()
        }

        Column {
            width: parent.width; spacing: 4
            Text { text: "Name"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
            AppInput {
                width: parent.width
                text: sectionSheet.secName
                placeholderText: "Section A"
                onTextEdited: sectionSheet.secName = text
            }
        }

        Column {
            width: parent.width; spacing: 4
            Text { text: "Subtitle (optional)"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
            AppInput {
                width: parent.width
                text: sectionSheet.secDesc
                placeholderText: "Attempt any five"
                onTextEdited: sectionSheet.secDesc = text
            }
        }

        Row {
            width: parent.width
            spacing: Theme.s3
            Column {
                width: (parent.width - Theme.s3) / 2; spacing: 4
                Text { text: "Marks / q"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                Stepper { width: parent.width; value: sectionSheet.marksPerQ; from: 0; to: 100; zeroText: "-"; onModified: function(v) { sectionSheet.marksPerQ = v } }
            }
            Column {
                width: (parent.width - Theme.s3) / 2; spacing: 4
                Text { text: "Attempt"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                Stepper { width: parent.width; value: sectionSheet.attemptCount; from: 0; to: 100; zeroText: "All"; onModified: function(v) { sectionSheet.attemptCount = v } }
            }
        }

        SwitchRow { label: "Subject banner"; checked: sectionSheet.isSubject; onToggled: function(v) { sectionSheet.isSubject = v } }
        SwitchRow { label: "Start on new page"; checked: sectionSheet.pageBreak; onToggled: function(v) { sectionSheet.pageBreak = v } }
        SwitchRow { label: "Continue numbering"; checked: sectionSheet.contNum; onToggled: function(v) { sectionSheet.contNum = v } }

        AppButton {
            width: parent.width
            variant: "primary"
            text: sectionSheet.editing ? "Save section" : "Add section"
            onClicked: {
                var payload = {
                    parentPath: sectionSheet.parentPath,
                    name: sectionSheet.secName,
                    desc: sectionSheet.secDesc,
                    marks_per_q: sectionSheet.marksPerQ,
                    attempt_count: sectionSheet.attemptCount,
                    is_subject: sectionSheet.isSubject,
                    page_break: sectionSheet.pageBreak,
                    continue_numbering: sectionSheet.contNum
                }
                if (sectionSheet.editing) backend.updateSection(sectionSheet.targetPath, payload)
                else backend.addSection(payload)
                sectionSheet.close()
            }
        }
    }

    // Section picker sheet
    BottomSheet {
        id: sectionPickSheet
        title: "Section"
        property string currentPath: ""

        Repeater {
            model: backend.sectionChoices
            Rectangle {
                required property var modelData
                width: parent.width
                height: 46
                radius: Theme.rMd
                color: sectionPickSheet.currentPath === modelData.path ? Theme.primarySoft : Theme.subtle
                border.width: sectionPickSheet.currentPath === modelData.path ? 1 : 0
                border.color: Theme.primary

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: Theme.s3
                    anchors.right: checkIc.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    font.pixelSize: Theme.fBody
                    font.weight: sectionPickSheet.currentPath === modelData.path ? Font.DemiBold : Font.Normal
                    color: Theme.text
                    elide: Text.ElideRight
                }
                AppIcon {
                    id: checkIc
                    visible: sectionPickSheet.currentPath === modelData.path
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.s3
                    anchors.verticalCenter: parent.verticalCenter
                    name: "check"
                    width: 17
                    height: 17
                    color: Theme.primary
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        root.sectionSelected(modelData.path)
                        sectionPickSheet.close()
                    }
                }
            }
        }
    }

    // Grouped Question Type picker sheet
    BottomSheet {
        id: typeSheet
        title: "Question type"
        property string currentType: ""

        Repeater {
            model: backend.typeGroups
            Column {
                required property var modelData
                width: parent.width
                spacing: 6

                Text {
                    text: modelData.group
                    font.pixelSize: Theme.fSmall
                    font.weight: Font.DemiBold
                    color: Theme.textMuted
                    topPadding: 4
                }

                Repeater {
                    model: modelData.types
                    Rectangle {
                        required property string modelData
                        readonly property bool active: typeSheet.currentType === modelData
                        width: parent.width
                        height: 44
                        radius: Theme.rMd
                        color: active ? Theme.primarySoft : Theme.surface
                        border.width: 1
                        border.color: active ? Theme.primary : Theme.border

                        Text {
                            anchors.left: parent.left
                            anchors.leftMargin: Theme.s3
                            anchors.right: tcIc.left
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData
                            font.pixelSize: Theme.fBody
                            font.weight: active ? Font.DemiBold : Font.Normal
                            color: active ? Theme.primary : Theme.text
                            elide: Text.ElideRight
                        }
                        AppIcon {
                            id: tcIc
                            visible: parent.active
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.s3
                            anchors.verticalCenter: parent.verticalCenter
                            name: "check"
                            width: 16
                            height: 16
                            color: Theme.primary
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: {
                                root.typeSelected(modelData)
                                typeSheet.close()
                            }
                        }
                    }
                }
            }
        }
    }

    // Equation input sheet
    BottomSheet {
        id: equationSheet
        title: "Equation"
        property string latex: ""

        AppInput {
            id: eqInput
            width: parent.width
            urduAuto: false
            text: equationSheet.latex
            placeholderText: "\\frac{a}{b} + \\sqrt{x}"
            onTextEdited: equationSheet.latex = text
        }

        // Live preview box
        Rectangle {
            width: parent.width
            height: 58
            radius: Theme.rMd
            color: Theme.subtle
            border.width: 1
            border.color: Theme.border
            Text {
                anchors.centerIn: parent
                text: equationSheet.latex.trim() !== "" ? backend.mathPreviewText(equationSheet.latex) : "Preview"
                font.pixelSize: 20
                color: equationSheet.latex.trim() !== "" ? Theme.primary : Theme.textMuted
            }
        }

        // Quick symbol grid
        Grid {
            width: parent.width
            columns: 4
            spacing: 6
            Repeater {
                model: [
                    { l: "a/b", v: "\\frac{a}{b}" },
                    { l: "√x", v: "\\sqrt{x}" },
                    { l: "x²", v: "x^{2}" },
                    { l: "xₙ", v: "x_{n}" },
                    { l: "×", v: "\\times " },
                    { l: "÷", v: "\\div " },
                    { l: "±", v: "\\pm " },
                    { l: "π", v: "\\pi" },
                    { l: "≤", v: "\\leq " },
                    { l: "≥", v: "\\geq " },
                    { l: "≠", v: "\\neq " },
                    { l: "°", v: "^{\\circ}" }
                ]
                Rectangle {
                    required property var modelData
                    width: (parent.width - 18) / 4
                    height: 38
                    radius: Theme.rSm
                    color: eqMa.pressed ? Theme.primarySoft : Theme.surface
                    border.width: 1
                    border.color: Theme.borderStrong
                    Text {
                        anchors.centerIn: parent
                        text: modelData.l
                        font.pixelSize: Theme.fBody
                        font.weight: Font.Medium
                        color: Theme.text
                    }
                    MouseArea {
                        id: eqMa
                        anchors.fill: parent
                        onClicked: equationSheet.latex = equationSheet.latex + modelData.v
                    }
                }
            }
        }

        AppButton {
            width: parent.width
            variant: "primary"
            text: "Insert"
            onClicked: {
                root.equationAccepted(equationSheet.latex)
                equationSheet.latex = ""
                equationSheet.close()
            }
        }
    }

    // Export PDF sheet (async off-thread!)
    BottomSheet {
        id: exportSheet
        title: "Export PDF"
        property string fileName: backend.defaultPdfFilename
        property bool includeAns: true
        property bool isKey: false

        onOpened: fileName = backend.defaultPdfFilename

        Column {
            width: parent.width; spacing: 4
            Text { text: "File name"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
            AppInput {
                width: parent.width
                urduAuto: false
                text: exportSheet.fileName
                onTextEdited: exportSheet.fileName = text
            }
        }

        SwitchRow {
            label: "Include answer space"
            enabled: !exportSheet.isKey
            opacity: enabled ? 1 : 0.45
            checked: exportSheet.includeAns
            onToggled: function(v) { exportSheet.includeAns = v }
        }
        SwitchRow {
            label: "Teacher answer key"
            checked: exportSheet.isKey
            onToggled: function(v) { exportSheet.isKey = v }
        }

        Rectangle {
            visible: backend.exportStatus !== ""
            width: parent.width
            height: stCol.implicitHeight + 20
            radius: Theme.rMd
            color: Theme.subtle
            border.width: 1
            border.color: Theme.border
            Column {
                id: stCol
                x: 12; y: 10; width: parent.width - 24; spacing: 4
                Text {
                    text: backend.exportStatus
                    font.pixelSize: Theme.fSmall
                    font.weight: Font.DemiBold
                    color: backend.exportStatus.indexOf("Failed") === 0 ? Theme.danger : Theme.accent
                }
                Text {
                    visible: backend.lastExportPath !== ""
                    width: parent.width
                    text: backend.lastExportPath
                    font.pixelSize: Theme.fMicro
                    color: Theme.textMuted
                    wrapMode: Text.WrapAnywhere
                }
            }
        }

        Row {
            visible: backend.lastExportPath !== "" && !backend.exporting
            width: parent.width
            spacing: Theme.s2
            AppButton { width: (parent.width - Theme.s2 * 2) / 3; text: "Open"; compact: true; onClicked: backend.openExportedPdf() }
            AppButton { width: (parent.width - Theme.s2 * 2) / 3; text: "Copy"; compact: true; onClicked: backend.copyExportedPath() }
            AppButton { width: (parent.width - Theme.s2 * 2) / 3; text: "Save copy"; compact: true; onClicked: savePdfCopyDialog.open() }
        }

        AppButton {
            width: parent.width
            variant: "primary"
            iconName: "pdf"
            enabled: !backend.exporting
            text: backend.exporting ? "Generating..." : "Save PDF"
            onClicked: backend.exportPdf(exportSheet.fileName, exportSheet.includeAns, exportSheet.isKey)
        }
    }

    // Live single-question preview sheet
    BottomSheet {
        id: draftPreviewSheet
        title: "Preview"
        property bool showAns: true

        SwitchRow {
            label: "Answer space"
            checked: draftPreviewSheet.showAns
            onToggled: function(v) { draftPreviewSheet.showAns = v }
        }

        Rectangle {
            width: parent.width
            height: Math.min(420, Math.max(120, prevImg.paintedHeight + 16))
            radius: Theme.rMd
            color: "#FFFFFF"
            border.width: 1
            border.color: Theme.border
            clip: true

            Flickable {
                anchors.fill: parent
                anchors.margins: 8
                contentWidth: width
                contentHeight: prevImg.paintedHeight
                clip: true
                Image {
                    id: prevImg
                    width: parent.width
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    smooth: true
                    sourceSize.width: 680
                    source: draftPreviewSheet.opened ? ("image://paperify/draft/" + (draftPreviewSheet.showAns ? "1" : "0") + "/" + backend.draftRevision) : ""
                }
            }
        }
    }
}
