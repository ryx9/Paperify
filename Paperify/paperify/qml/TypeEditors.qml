import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

Item {
    id: root
    property var d: backend.draft
    property string qType: d.type || "Short/Long Question"
    property int picTargetIdx: -1
    property int actTargetIdx: -1
    property int tableSelRow: 0
    property int tableSelCol: 0
    property string wbDraft: ""
    property string drawLabelDraft: ""

    implicitHeight: mainCol.implicitHeight
    height: mainCol.implicitHeight

    FileDialog {
        id: picOptDialog
        title: "Choose option image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.bmp)"]
        onAccepted: if (root.picTargetIdx >= 0) backend.attachPictureOptionImage(root.picTargetIdx, selectedFile)
    }

    FileDialog {
        id: actImgDialog
        title: "Choose tile image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.bmp)"]
        onAccepted: if (root.actTargetIdx >= 0) backend.attachActivityTileImage(root.actTargetIdx, selectedFile)
    }

    Column {
        id: mainCol
        width: root.width
        spacing: Theme.s3

        // 1. Multiple choice
        SurfaceCard {
            visible: root.qType === "Multiple choice"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Text options", "Picture options"]
                currentIndex: root.d.mcq_mode === "picture" ? 1 : 0
                onActivated: function(idx) { backend.setDraftField("mcq_mode", idx === 1 ? "picture" : "text") }
            }

            Item {
                width: parent.width
                height: 36
                Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Columns"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                AppButton {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Shuffle"
                    iconName: "shuffle"
                    compact: true
                    buttonHeight: 34
                    fontSize: Theme.fSmall
                    onClicked: backend.shuffleDraftList(root.d.mcq_mode === "picture" ? "picture_options" : "options")
                }
            }

            SegmentedBar {
                width: parent.width
                labels: ["Auto", "1 col", "2 cols", "4 cols"]
                currentIndex: {
                    var c = root.d.mcq_columns || 0
                    if (c === 1) return 1
                    if (c === 2) return 2
                    if (c === 4) return 3
                    return 0
                }
                onActivated: function(idx) {
                    var vals = [0, 1, 2, 4]
                    backend.setDraftField("mcq_columns", vals[idx])
                }
            }

            // Text MCQ options
            Column {
                visible: root.d.mcq_mode !== "picture"
                width: parent.width
                spacing: Theme.s2

                Repeater {
                    model: root.d.options || []
                    Row {
                        required property int index
                        required property string modelData
                        readonly property string letter: String.fromCharCode(65 + index)
                        readonly property bool isKey: {
                            var k = String(root.d.answer_key || "").trim().toUpperCase()
                            return k.length > 0 && k[0] === letter && (k.length === 1 || " ().:-,".indexOf(k[1]) >= 0)
                        }
                        width: parent.width
                        spacing: 6

                        Rectangle {
                            width: 34; height: 34; radius: 17
                            anchors.verticalCenter: parent.verticalCenter
                            color: parent.isKey ? Theme.accent : Theme.primarySoft
                            border.width: 1
                            border.color: parent.isKey ? Theme.accent : "#C7D2E0"
                            Text {
                                anchors.centerIn: parent
                                text: parent.parent.letter
                                font.pixelSize: Theme.fSmall
                                font.weight: Font.Bold
                                color: parent.parent.isKey ? "#FFFFFF" : Theme.primary
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: backend.setDraftField("answer_key", parent.parent.isKey ? "" : parent.parent.letter)
                            }
                        }

                        AppInput {
                            width: parent.width - 78
                            height: 42
                            text: modelData
                            placeholderText: "Option " + parent.letter
                            onTextEdited: backend.setDraftListItem("options", index, text)
                        }

                        Rectangle {
                            width: 32; height: 34; radius: 8
                            anchors.verticalCenter: parent.verticalCenter
                            opacity: (root.d.options || []).length > 2 ? 1 : 0.3
                            color: rmOptMa.pressed ? Theme.dangerSoft : "transparent"
                            AppIcon { anchors.centerIn: parent; name: "close"; width: 15; height: 15; color: Theme.textSecondary }
                            MouseArea {
                                id: rmOptMa
                                anchors.fill: parent
                                enabled: (root.d.options || []).length > 2
                                onClicked: backend.removeDraftListItem("options", index)
                            }
                        }
                    }
                }

                AppButton {
                    width: parent.width
                    text: "Add option"
                    iconName: "plus"
                    variant: "soft"
                    buttonHeight: 40
                    onClicked: backend.appendDraftListItem("options", "")
                }
            }

            // Picture MCQ options
            Column {
                visible: root.d.mcq_mode === "picture"
                width: parent.width
                spacing: Theme.s2

                Repeater {
                    model: root.d.picture_options || []
                    Rectangle {
                        required property int index
                        required property var modelData
                        readonly property string letter: String.fromCharCode(65 + index)
                        readonly property bool isKey: String(root.d.answer_key || "").trim().toUpperCase().indexOf(letter) === 0
                        width: parent.width
                        height: 64
                        radius: Theme.rMd
                        color: Theme.subtle
                        border.width: 1
                        border.color: Theme.border

                        Row {
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: 8

                            Rectangle {
                                width: 30; height: 30; radius: 15
                                anchors.verticalCenter: parent.verticalCenter
                                color: parent.parent.isKey ? Theme.accent : Theme.surface
                                border.width: 1
                                border.color: parent.parent.isKey ? Theme.accent : Theme.borderStrong
                                Text {
                                    anchors.centerIn: parent
                                    text: parent.parent.parent.letter
                                    font.pixelSize: Theme.fSmall
                                    font.weight: Font.Bold
                                    color: parent.parent.parent.isKey ? "#FFFFFF" : Theme.primary
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: backend.setDraftField("answer_key", parent.parent.parent.isKey ? "" : parent.parent.parent.letter)
                                }
                            }

                            Rectangle {
                                width: 46; height: 46; radius: 8
                                color: Theme.surface
                                border.width: 1
                                border.color: Theme.borderStrong
                                Image {
                                    anchors.fill: parent
                                    anchors.margins: 2
                                    visible: !!modelData.image
                                    source: backend.base64ImageUri(modelData.image)
                                    fillMode: Image.PreserveAspectFit
                                }
                                AppIcon {
                                    anchors.centerIn: parent
                                    visible: !modelData.image
                                    name: "image"
                                    width: 18; height: 18; color: Theme.textMuted
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        root.picTargetIdx = index
                                        picOptDialog.open()
                                    }
                                }
                            }

                            AppInput {
                                width: parent.width - 134
                                height: 42
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.label || ""
                                placeholderText: "Label"
                                onTextEdited: {
                                    var updated = { image: modelData.image || "", label: text }
                                    backend.setDraftListItem("picture_options", index, updated)
                                }
                            }

                            Rectangle {
                                width: 28; height: 32; radius: 6
                                anchors.verticalCenter: parent.verticalCenter
                                AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                                MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("picture_options", index) }
                            }
                        }
                    }
                }

                AppButton {
                    width: parent.width
                    text: "Add picture option"
                    iconName: "plus"
                    variant: "soft"
                    buttonHeight: 40
                    onClicked: backend.appendDraftListItem("picture_options", { image: "", label: "" })
                }
            }
        }

        // 2. Match Columns
        SurfaceCard {
            visible: root.qType === "Match Columns"
            width: parent.width

            Row {
                width: parent.width
                spacing: Theme.s2
                AppInput {
                    width: (parent.width - Theme.s2) / 2
                    text: root.d.col_a_title || ""
                    placeholderText: "Column A title"
                    onTextEdited: backend.setDraftField("col_a_title", text)
                }
                AppInput {
                    width: (parent.width - Theme.s2) / 2
                    text: root.d.col_b_title || ""
                    placeholderText: "Column B title"
                    onTextEdited: backend.setDraftField("col_b_title", text)
                }
            }

            Item {
                width: parent.width
                height: 36
                Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Pairs"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                AppButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: "Shuffle B"; iconName: "shuffle"; compact: true; buttonHeight: 34; fontSize: Theme.fSmall; onClicked: backend.shuffleMatchColumnB() }
            }

            Repeater {
                model: Math.max((root.d.col_a || []).length, (root.d.col_b || []).length)
                Rectangle {
                    required property int index
                    width: parent.width
                    height: 102
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.border

                    Column {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 6

                        Row {
                            width: parent.width
                            spacing: 6
                            Text {
                                width: 20
                                text: (index + 1) + "."
                                font.pixelSize: Theme.fSmall
                                font.weight: Font.DemiBold
                                color: Theme.primary
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            AppInput {
                                width: parent.width - 58
                                height: 40
                                text: (root.d.col_a || [])[index] || ""
                                placeholderText: "Column A"
                                onTextEdited: backend.setMatchPair(index, "a", text)
                            }
                            Rectangle {
                                width: 26; height: 32; radius: 6
                                anchors.verticalCenter: parent.verticalCenter
                                AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                                MouseArea { anchors.fill: parent; onClicked: backend.removeMatchPair(index) }
                            }
                        }

                        Row {
                            width: parent.width
                            spacing: 6
                            Text {
                                width: 20
                                text: "(" + String.fromCharCode(97 + index) + ")"
                                font.pixelSize: Theme.fSmall
                                font.weight: Font.DemiBold
                                color: Theme.textMuted
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            AppInput {
                                width: parent.width - 26
                                height: 40
                                text: (root.d.col_b || [])[index] || ""
                                placeholderText: "Column B"
                                onTextEdited: backend.setMatchPair(index, "b", text)
                            }
                        }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add pair"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.addMatchPair() }
        }

        // 3. Fill in the blanks
        SurfaceCard {
            visible: root.qType === "Fill in the blanks"
            width: parent.width

            Text { text: "Word bank"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
            Row {
                width: parent.width
                spacing: Theme.s2
                AppInput {
                    id: wbInput
                    width: parent.width - wbAdd.width - Theme.s2
                    text: root.wbDraft
                    placeholderText: "sun, moon, stars"
                    onTextEdited: root.wbDraft = text
                    onAccepted: {
                        backend.addWordBankEntry(root.wbDraft)
                        root.wbDraft = ""
                    }
                }
                AppButton {
                    id: wbAdd
                    text: "Add"
                    variant: "soft"
                    compact: true
                    buttonHeight: 44
                    onClicked: {
                        backend.addWordBankEntry(root.wbDraft)
                        root.wbDraft = ""
                    }
                }
            }

            Flow {
                visible: (root.d.word_bank || []).length > 0
                width: parent.width
                spacing: 6
                Repeater {
                    model: root.d.word_bank || []
                    Rectangle {
                        required property int index
                        required property string modelData
                        height: 28
                        width: chipTxt.implicitWidth + 32
                        radius: 14
                        color: Theme.accentSoft
                        border.width: 1
                        border.color: "#99E2D4"
                        Text {
                            id: chipTxt
                            x: 10
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData
                            font.pixelSize: Theme.fSmall
                            font.family: backend.isRtlText(modelData) ? backend.urduFontFamily : Theme.uiFont
                            color: Theme.accent
                        }
                        AppIcon {
                            anchors.right: parent.right
                            anchors.rightMargin: 7
                            anchors.verticalCenter: parent.verticalCenter
                            name: "close"
                            width: 11; height: 11; color: Theme.accent
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: backend.removeDraftListItem("word_bank", index)
                        }
                    }
                }
            }

            Rectangle { width: parent.width; height: 1; color: Theme.border }
            Text { text: "Statements"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }

            Repeater {
                model: root.d.blank_items || []
                Row {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 6
                    Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    AppInput {
                        width: parent.width - 96
                        height: 42
                        text: modelData
                        placeholderText: "The ___ rises in the east."
                        onTextEdited: backend.setDraftListItem("blank_items", index, text)
                    }
                    AppButton {
                        text: "___"
                        compact: true
                        buttonHeight: 40
                        fontSize: Theme.fSmall
                        onClicked: backend.setDraftListItem("blank_items", index, modelData + " ___")
                    }
                    Rectangle {
                        width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("blank_items", index) }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add statement"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("blank_items", "") }
        }

        // 4. True / False
        SurfaceCard {
            visible: root.qType === "True / False"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["T / F boxes", "Circles", "Blank line"]
                currentIndex: root.d.tf_style === "circles" ? 1 : (root.d.tf_style === "blank" ? 2 : 0)
                onActivated: function(idx) { backend.setDraftField("tf_style", ["boxes", "circles", "blank"][idx]) }
            }

            Repeater {
                model: root.d.tf_items || []
                Column {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 6

                    Row {
                        width: parent.width
                        spacing: 6
                        Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                        AppInput {
                            width: parent.width - 114
                            height: 42
                            text: modelData
                            placeholderText: "Statement"
                            onTextEdited: backend.setDraftListItem("tf_items", index, text)
                        }
                        AppButton { text: "T"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; variant: "soft"; onClicked: backend.setTrueFalseKey(index, "T") }
                        AppButton { text: "F"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; variant: "secondary"; onClicked: backend.setTrueFalseKey(index, "F") }
                        Rectangle {
                            width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                            AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                            MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("tf_items", index) }
                        }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add statement"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("tf_items", "") }
        }

        // 5. Circle / tick
        SurfaceCard {
            visible: root.qType === "Circle / tick"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Circle", "Tick checkbox"]
                currentIndex: root.d.ct_mode === "tick" ? 1 : 0
                onActivated: function(idx) { backend.setDraftField("ct_mode", idx === 1 ? "tick" : "circle") }
            }

            Repeater {
                model: root.d.ct_items || []
                Row {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 6
                    Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    AppInput {
                        width: parent.width - 52
                        height: 42
                        text: modelData
                        placeholderText: "a / b / e / k"
                        onTextEdited: backend.setDraftListItem("ct_items", index, text)
                    }
                    Rectangle {
                        width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("ct_items", index) }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add row"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("ct_items", "") }
        }

        // 6. Ordering / sorting
        SurfaceCard {
            visible: root.qType === "Ordering / sorting"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Boxes", "Lines", "2-col sort"]
                currentIndex: root.d.order_mode === "lines" ? 1 : (root.d.order_mode === "sort_two" ? 2 : 0)
                onActivated: function(idx) { backend.setDraftField("order_mode", ["boxes", "lines", "sort_two"][idx]) }
            }

            Row {
                visible: root.d.order_mode === "sort_two"
                width: parent.width
                spacing: Theme.s2
                AppInput { width: (parent.width - Theme.s2) / 2; text: root.d.sort_col_a || ""; placeholderText: "Column A"; onTextEdited: backend.setDraftField("sort_col_a", text) }
                AppInput { width: (parent.width - Theme.s2) / 2; text: root.d.sort_col_b || ""; placeholderText: "Column B"; onTextEdited: backend.setDraftField("sort_col_b", text) }
            }

            Row {
                width: parent.width
                spacing: Theme.s2
                Text { text: "Items"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary; anchors.verticalCenter: parent.verticalCenter }
                Item { width: Math.max(0, parent.width - 140); height: 1 }
                AppButton { text: "Shuffle"; iconName: "shuffle"; compact: true; buttonHeight: 34; fontSize: Theme.fSmall; onClicked: backend.shuffleDraftList("order_items") }
            }

            Repeater {
                model: root.d.order_items || []
                Row {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 4
                    Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    AppInput {
                        width: parent.width - 98
                        height: 42
                        text: modelData
                        placeholderText: "Item"
                        onTextEdited: backend.setDraftListItem("order_items", index, text)
                    }
                    Rectangle {
                        width: 24; height: 32; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        opacity: index > 0 ? 1 : 0.3
                        AppIcon { anchors.centerIn: parent; name: "up"; width: 13; height: 13; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; enabled: index > 0; onClicked: backend.moveDraftListItem("order_items", index, -1) }
                    }
                    Rectangle {
                        width: 24; height: 32; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        opacity: index < (root.d.order_items || []).length - 1 ? 1 : 0.3
                        AppIcon { anchors.centerIn: parent; name: "down"; width: 13; height: 13; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; enabled: index < (root.d.order_items || []).length - 1; onClicked: backend.moveDraftListItem("order_items", index, 1) }
                    }
                    Rectangle {
                        width: 24; height: 32; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        AppIcon { anchors.centerIn: parent; name: "close"; width: 13; height: 13; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("order_items", index) }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add item"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("order_items", "") }
        }

        // 7. Tracing / handwriting
        SurfaceCard {
            visible: root.qType === "Tracing / handwriting"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Four-line English", "Lines"]
                currentIndex: root.d.trace_style === "Lines" ? 1 : 0
                onActivated: function(idx) { backend.setDraftField("trace_style", idx === 1 ? "Lines" : "Four-line English") }
            }

            Item {
                width: parent.width
                height: 40
                Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Repeats"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                Stepper { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: root.d.trace_repeats || 4; from: 1; to: 8; onModified: function(v) { backend.setDraftField("trace_repeats", v) } }
            }

            Row {
                width: parent.width
                spacing: 6
                AppButton { width: (parent.width - 12) / 3; text: "Aa Bb"; compact: true; buttonHeight: 34; fontSize: Theme.fSmall; onClicked: backend.applyTracingPreset("english") }
                AppButton { width: (parent.width - 12) / 3; text: "1 2 3"; compact: true; buttonHeight: 34; fontSize: Theme.fSmall; onClicked: backend.applyTracingPreset("numbers") }
                AppButton { width: (parent.width - 12) / 3; text: "ا ب پ"; compact: true; buttonHeight: 34; fontSize: Theme.fSmall; onClicked: backend.applyTracingPreset("urdu") }
            }

            Repeater {
                model: root.d.trace_items || []
                Row {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 6
                    Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    AppInput {
                        width: parent.width - 52
                        height: 42
                        text: modelData
                        placeholderText: "A  a"
                        onTextEdited: backend.setDraftListItem("trace_items", index, text)
                    }
                    Rectangle {
                        width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("trace_items", index) }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add row"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("trace_items", "") }
        }

        // 8. Draw / colour
        SurfaceCard {
            visible: root.qType === "Draw / colour"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Small", "Medium", "Large", "Full"]
                currentIndex: ["small", "medium", "large", "full"].indexOf(root.d.draw_size || "medium")
                onActivated: function(idx) { backend.setDraftField("draw_size", ["small", "medium", "large", "full"][idx]) }
            }

            Item {
                width: parent.width
                height: 40
                Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Boxes"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                Stepper { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: root.d.draw_boxes || 1; from: 1; to: 4; onModified: function(v) { backend.setDrawBoxCount(v) } }
            }

            Repeater {
                model: Math.max(1, root.d.draw_boxes || 1)
                Rectangle {
                    required property int index
                    width: parent.width
                    height: {
                        var s = root.d.draw_size || "medium"
                        if (s === "small") return 74
                        if (s === "large") return 114
                        if (s === "full") return 134
                        return 94
                    }
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.borderStrong

                    AppInput {
                        anchors.top: parent.top
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.margins: 8
                        height: 38
                        text: (root.d.draw_labels || [])[index] || ""
                        placeholderText: "Box " + (index + 1) + " label"
                        onTextEdited: {
                            var lbls = (root.d.draw_labels || []).slice()
                            while (lbls.length <= index) lbls.push("")
                            lbls[index] = text
                            backend.setDraftField("draw_labels", lbls)
                        }
                    }
                }
            }
        }

        // 9. Counting
        SurfaceCard {
            visible: root.qType === "Counting"
            width: parent.width

            Row {
                width: parent.width
                spacing: 6
                AppButton { width: (parent.width - 12) / 3; text: "Stars"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addCountingRow("star", 5, "") }
                AppButton { width: (parent.width - 12) / 3; text: "Apples"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addCountingRow("apple", 4, "") }
                AppButton { width: (parent.width - 12) / 3; text: "Circles"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addCountingRow("circle", 6, "") }
            }

            Repeater {
                model: root.d.count_items || []
                Rectangle {
                    required property int index
                    required property var modelData
                    width: parent.width
                    height: 102
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.border

                    Column {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 6

                        Row {
                            width: parent.width
                            spacing: 6

                            Image {
                                width: 28; height: 28
                                anchors.verticalCenter: parent.verticalCenter
                                source: "image://paperify/count/" + (modelData.symbol || "star")
                                fillMode: Image.PreserveAspectFit
                            }

                            // Cycle shape pill
                            Rectangle {
                                height: 34
                                width: Math.max(76, parent.width - 196)
                                radius: Theme.rSm
                                color: Theme.surface
                                border.width: 1
                                border.color: Theme.borderStrong
                                anchors.verticalCenter: parent.verticalCenter
                                Text {
                                    anchors.centerIn: parent
                                    text: (modelData.symbol || "star")
                                    font.pixelSize: Theme.fSmall
                                    font.weight: Font.Medium
                                    font.capitalization: Font.Capitalize
                                    color: Theme.text
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        var syms = backend.countingSymbols
                                        var cur = syms.indexOf(modelData.symbol || "star")
                                        var next = syms[(cur + 1) % syms.length]
                                        backend.updateCountingRow(index, "symbol", next)
                                    }
                                }
                            }

                            Stepper {
                                width: 108
                                height: 36
                                value: modelData.count || 4
                                from: 1; to: 20
                                onModified: function(v) { backend.updateCountingRow(index, "count", v) }
                            }

                            Rectangle {
                                width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                                AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                                MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("count_items", index) }
                            }
                        }

                        AppInput {
                            width: parent.width
                            height: 40
                            text: modelData.label || ""
                            placeholderText: "Label (optional)"
                            onTextEdited: backend.updateCountingRow(index, "label", text)
                        }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add row"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.addCountingRow("star", 4, "") }
        }

        // 10. Words / Sentences
        SurfaceCard {
            visible: root.qType === "Words / Sentences"
            width: parent.width

            SegmentedBar {
                width: parent.width
                labels: ["Word + lines", "Multi-column"]
                currentIndex: root.d.words_layout === "columns" ? 1 : 0
                onActivated: function(idx) { backend.setDraftField("words_layout", idx === 1 ? "columns" : "word_lines") }
            }

            SwitchRow {
                label: "Number words"
                checked: root.d.words_numbered !== false
                onToggled: function(v) { backend.setDraftField("words_numbered", v) }
            }

            SegmentedBar {
                visible: root.d.words_layout !== "columns"
                width: parent.width
                labels: ["Lines", "Four-line"]
                currentIndex: root.d.words_line_style === "Four-line English" ? 1 : 0
                onActivated: function(idx) { backend.setDraftField("words_line_style", idx === 1 ? "Four-line English" : "Lines") }
            }

            Item {
                width: parent.width
                height: 40
                Text {
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.d.words_layout === "columns" ? "Columns" : "Lines / word"
                    font.pixelSize: Theme.fSmall
                    color: Theme.textSecondary
                }
                Stepper {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    value: root.d.words_layout === "columns" ? (root.d.words_columns || 4) : (root.d.words_lines_per_word || 2)
                    from: root.d.words_layout === "columns" ? 2 : 1
                    to: 6
                    onModified: function(v) {
                        backend.setDraftField(root.d.words_layout === "columns" ? "words_columns" : "words_lines_per_word", v)
                    }
                }
            }

            Repeater {
                model: root.d.words || []
                Row {
                    required property int index
                    required property string modelData
                    width: parent.width
                    spacing: 6
                    Text { width: 18; text: (index + 1) + "."; font.pixelSize: Theme.fSmall; font.weight: Font.DemiBold; color: Theme.primary; anchors.verticalCenter: parent.verticalCenter }
                    AppInput {
                        width: parent.width - 52
                        height: 42
                        text: modelData
                        placeholderText: "Word"
                        onTextEdited: backend.setDraftListItem("words", index, text)
                    }
                    Rectangle {
                        width: 24; height: 34; radius: 6; anchors.verticalCenter: parent.verticalCenter
                        AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                        MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("words", index) }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add word"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.appendDraftListItem("words", "") }
        }

        // 11. Comprehension / Sub-questions
        SurfaceCard {
            visible: root.qType === "Comprehension / Sub-questions"
            width: parent.width

            SwitchRow {
                label: "Reading passage"
                checked: root.d.has_passage !== false
                onToggled: function(v) { backend.setDraftField("has_passage", v) }
            }

            AppTextArea {
                visible: root.d.has_passage !== false
                width: parent.width
                minH: 96
                text: root.d.passage || ""
                placeholderText: "Passage text"
                onTextChanged: if (inputFocused) backend.setDraftField("passage", text)
            }

            Rectangle { width: parent.width; height: 1; color: Theme.border }
            Text { text: "Parts"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }

            Repeater {
                model: root.d.subquestions || []
                Rectangle {
                    required property int index
                    required property var modelData
                    width: parent.width
                    height: partCol.implicitHeight + 16
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.border

                    Column {
                        id: partCol
                        x: 8; y: 8; width: parent.width - 16
                        spacing: 6

                        Row {
                            width: parent.width
                            spacing: 6
                            Text {
                                text: "(" + String.fromCharCode(97 + index) + ")"
                                font.pixelSize: Theme.fSmall
                                font.weight: Font.Bold
                                color: Theme.primary
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Item { width: Math.max(0, parent.width - 140); height: 1 }
                            Stepper {
                                width: 92; height: 32
                                value: modelData.marks || 0
                                from: 0; to: 100; zeroText: "-"
                                onModified: function(v) { backend.updateSubquestion(index, "marks", v) }
                            }
                            Rectangle {
                                width: 24; height: 30; radius: 6; anchors.verticalCenter: parent.verticalCenter
                                AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                                MouseArea { anchors.fill: parent; onClicked: backend.removeDraftListItem("subquestions", index) }
                            }
                        }

                        SegmentedBar {
                            width: parent.width
                            labels: ["Open", "MCQ"]
                            currentIndex: modelData.mode === "mcq" ? 1 : 0
                            onActivated: function(idx) { backend.updateSubquestion(index, "mode", idx === 1 ? "mcq" : "open") }
                        }

                        AppInput {
                            width: parent.width
                            text: modelData.text || ""
                            placeholderText: "Sub-question"
                            onTextEdited: backend.updateSubquestion(index, "text", text)
                        }

                        Column {
                            visible: modelData.mode === "mcq"
                            width: parent.width
                            spacing: 4
                            Repeater {
                                model: modelData.options || ["", "", "", ""]
                                AppInput {
                                    required property int index
                                    required property string modelData
                                    width: parent.width
                                    height: 38
                                    text: modelData
                                    placeholderText: "Option " + String.fromCharCode(65 + index)
                                    onTextEdited: backend.updateSubquestionOption(parent.parent.parent.index, index, text)
                                }
                            }
                        }

                        AppInput {
                            width: parent.width
                            height: 38
                            text: modelData.answer_key || ""
                            placeholderText: "Answer key (optional)"
                            onTextEdited: backend.updateSubquestion(index, "answer_key", text)
                        }
                    }
                }
            }

            AppButton { width: parent.width; text: "Add part"; iconName: "plus"; variant: "soft"; buttonHeight: 40; onClicked: backend.addSubquestion() }
        }

        // 12. Table builder
        SurfaceCard {
            id: tableCard
            visible: root.qType === "Table"
            width: parent.width
            readonly property var td: root.d.table_data || { rows: 3, cols: 3, cells: [], align: [], header_row: true, header_col: false, zebra: false, rtl: false, borders: "grid", caption: "" }

            Row {
                width: parent.width
                spacing: 6
                AppButton { width: (parent.width - 18) / 4; text: "+R"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.tableAddRow() }
                AppButton { width: (parent.width - 18) / 4; text: "-R"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.tableRemoveRow() }
                AppButton { width: (parent.width - 18) / 4; text: "+C"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.tableAddCol() }
                AppButton { width: (parent.width - 18) / 4; text: "-C"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.tableRemoveCol() }
            }

            // Active cell editor bar
            Row {
                width: parent.width
                spacing: 6
                Rectangle {
                    width: 48; height: 42; radius: Theme.rSm
                    color: Theme.primarySoft
                    Text {
                        anchors.centerIn: parent
                        text: "R" + (root.tableSelRow + 1) + "C" + (root.tableSelCol + 1)
                        font.pixelSize: Theme.fMicro
                        font.weight: Font.Bold
                        color: Theme.primary
                    }
                }
                AppInput {
                    width: parent.width - 54
                    height: 42
                    text: {
                        var rows = tableCard.td.cells || []
                        var r = Math.min(root.tableSelRow, Math.max(0, rows.length - 1))
                        var rowArr = rows[r] || []
                        var c = Math.min(root.tableSelCol, Math.max(0, rowArr.length - 1))
                        var cell = rowArr[c]
                        return cell ? (cell.text || "") : ""
                    }
                    placeholderText: "Cell text"
                    onTextEdited: backend.tableSetCell(root.tableSelRow, root.tableSelCol, text)
                }
            }

            // Horizontally scrollable grid
            Flickable {
                id: tblFlick
                width: parent.width
                height: Math.min(260, (tableCard.td.rows || 3) * 42 + 8)
                contentWidth: Math.max(width, (tableCard.td.cols || 3) * 92)
                contentHeight: (tableCard.td.rows || 3) * 42
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    Repeater {
                        model: tableCard.td.rows || 0
                        Row {
                            required property int index
                            readonly property int rIdx: index
                            Repeater {
                                model: tableCard.td.cols || 0
                                Rectangle {
                                    required property int index
                                    readonly property bool selected: root.tableSelRow === rIdx && root.tableSelCol === index
                                    readonly property bool isHdr: (rIdx === 0 && !!tableCard.td.header_row) || (index === 0 && !!tableCard.td.header_col)
                                    width: Math.max(92, tblFlick.width / Math.max(1, tableCard.td.cols || 3))
                                    height: 42
                                    color: selected ? Theme.accentSoft : (isHdr ? Theme.primarySoft : Theme.surface)
                                    border.width: selected ? 2 : 1
                                    border.color: selected ? Theme.accent : Theme.border

                                    Text {
                                        anchors.fill: parent
                                        anchors.margins: 6
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                        text: {
                                            var rows = tableCard.td.cells || []
                                            var cell = (rows[rIdx] || [])[index]
                                            return cell ? (cell.text || "") : ""
                                        }
                                        font.pixelSize: Theme.fSmall
                                        font.weight: parent.isHdr ? Font.DemiBold : Font.Normal
                                        font.family: backend.isRtlText(text) ? backend.urduFontFamily : Theme.uiFont
                                        color: Theme.text
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        onClicked: {
                                            root.tableSelRow = rIdx
                                            root.tableSelCol = index
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 6
                Text { text: "Align"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary; anchors.verticalCenter: parent.verticalCenter }
                SegmentedBar {
                    width: parent.width - 134
                    labels: ["L", "C", "R"]
                    currentIndex: {
                        var al = ((tableCard.td.align || [])[root.tableSelCol]) || "left"
                        if (al === "center") return 1
                        if (al === "right") return 2
                        return 0
                    }
                    onActivated: function(idx) { backend.tableSetColAlign(root.tableSelCol, ["left", "center", "right"][idx]) }
                }
                AppButton { text: "Equal"; compact: true; buttonHeight: 38; fontSize: Theme.fSmall; onClicked: backend.tableEqualize() }
            }

            SegmentedBar {
                width: parent.width
                labels: ["Grid", "Lines", "Outer", "None"]
                currentIndex: ["grid", "horizontal", "outer", "none"].indexOf(tableCard.td.borders || "grid")
                onActivated: function(idx) { backend.tableSetOption("borders", ["grid", "horizontal", "outer", "none"][idx]) }
            }

            SwitchRow { label: "Header row"; checked: !!tableCard.td.header_row; onToggled: function(v) { backend.tableSetOption("header_row", v) } }
            SwitchRow { label: "Header column"; checked: !!tableCard.td.header_col; onToggled: function(v) { backend.tableSetOption("header_col", v) } }
            SwitchRow { label: "Striped rows"; checked: !!tableCard.td.zebra; onToggled: function(v) { backend.tableSetOption("zebra", v) } }
            SwitchRow { label: "RTL order"; checked: !!tableCard.td.rtl; onToggled: function(v) { backend.tableSetOption("rtl", v) } }

            AppInput {
                width: parent.width
                text: tableCard.td.caption || ""
                placeholderText: "Caption (optional)"
                onTextEdited: backend.tableSetOption("caption", text)
            }
        }

        // 13. Activity / Clocks
        SurfaceCard {
            id: actCard
            visible: root.qType === "Activity / Clocks"
            width: parent.width
            readonly property var ag: root.d.activity_grid || { columns: 3, items: [] }

            Item {
                width: parent.width
                height: 40
                Text { anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: "Columns"; font.pixelSize: Theme.fSmall; color: Theme.textSecondary }
                Stepper { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: actCard.ag.columns || 3; from: 1; to: 4; onModified: function(v) { backend.setActivityColumns(v) } }
            }

            Row {
                width: parent.width
                spacing: 6
                AppButton { width: (parent.width - 18) / 4; text: "1 clk"; compact: true; buttonHeight: 34; fontSize: Theme.fMicro; onClicked: backend.applyActivityPreset("1clock") }
                AppButton { width: (parent.width - 18) / 4; text: "3 clk"; compact: true; buttonHeight: 34; fontSize: Theme.fMicro; onClicked: backend.applyActivityPreset("3clocks") }
                AppButton { width: (parent.width - 18) / 4; text: "4 box"; compact: true; buttonHeight: 34; fontSize: Theme.fMicro; onClicked: backend.applyActivityPreset("4boxes") }
                AppButton { width: (parent.width - 18) / 4; text: "2x2"; compact: true; buttonHeight: 34; fontSize: Theme.fMicro; onClicked: backend.applyActivityPreset("prompts") }
            }

            Row {
                width: parent.width
                spacing: 6
                AppButton { width: (parent.width - 12) / 3; text: "+ Clock"; variant: "soft"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addActivityTile("clock") }
                AppButton { width: (parent.width - 12) / 3; text: "+ Image"; variant: "soft"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addActivityTile("image") }
                AppButton { width: (parent.width - 12) / 3; text: "+ Text"; variant: "soft"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.addActivityTile("prompt") }
            }

            Repeater {
                model: actCard.ag.items || []
                Rectangle {
                    required property int index
                    required property var modelData
                    width: parent.width
                    height: tileCol.implicitHeight + 16
                    radius: Theme.rMd
                    color: Theme.subtle
                    border.width: 1
                    border.color: Theme.border

                    Column {
                        id: tileCol
                        x: 8; y: 8; width: parent.width - 16
                        spacing: 6

                        Row {
                            width: parent.width
                            spacing: 8

                            // Live clock / image preview
                            Rectangle {
                                width: 52; height: 52; radius: 8
                                color: Theme.surface
                                border.width: 1
                                border.color: Theme.border
                                Image {
                                    anchors.fill: parent
                                    anchors.margins: 3
                                    visible: modelData.kind === "clock"
                                    source: "image://paperify/clock/" + ((modelData.clock || "").trim() === "" ? "blank" : (modelData.clock || "").trim().replace(":", "_"))
                                    fillMode: Image.PreserveAspectFit
                                    cache: false
                                }
                                Image {
                                    anchors.fill: parent
                                    anchors.margins: 3
                                    visible: modelData.kind === "image" && !!modelData.image
                                    source: backend.base64ImageUri(modelData.image || "")
                                    fillMode: Image.PreserveAspectFit
                                }
                                AppIcon {
                                    anchors.centerIn: parent
                                    visible: modelData.kind === "prompt" || (modelData.kind === "image" && !modelData.image)
                                    name: modelData.kind === "image" ? "image" : "doc"
                                    width: 20; height: 20; color: Theme.textMuted
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    enabled: modelData.kind === "image"
                                    onClicked: {
                                        root.actTargetIdx = index
                                        actImgDialog.open()
                                    }
                                }
                            }

                            Column {
                                width: parent.width - 94
                                spacing: 4
                                Text {
                                    text: "Tile " + (index + 1) + " · " + (modelData.kind || "clock")
                                    font.pixelSize: Theme.fMicro
                                    font.weight: Font.DemiBold
                                    color: Theme.textMuted
                                }
                                AppInput {
                                    width: parent.width
                                    height: 38
                                    text: modelData.caption || ""
                                    placeholderText: "Caption"
                                    onTextEdited: backend.updateActivityTile(index, "caption", text)
                                }
                            }

                            Rectangle {
                                width: 26; height: 32; radius: 6
                                anchors.verticalCenter: parent.verticalCenter
                                AppIcon { anchors.centerIn: parent; name: "close"; width: 14; height: 14; color: Theme.textSecondary }
                                MouseArea { anchors.fill: parent; onClicked: backend.removeActivityTile(index) }
                            }
                        }

                        Row {
                            visible: modelData.kind === "clock"
                            width: parent.width
                            spacing: 6
                            AppInput {
                                width: parent.width - 150
                                height: 38
                                urduAuto: false
                                text: modelData.clock || ""
                                placeholderText: "3:00"
                                onTextEdited: backend.updateActivityTile(index, "clock", text)
                            }
                            AppButton { text: "3:00"; compact: true; buttonHeight: 36; fontSize: Theme.fMicro; onClicked: backend.updateActivityTile(index, "clock", "3:00") }
                            AppButton { text: "6:30"; compact: true; buttonHeight: 36; fontSize: Theme.fMicro; onClicked: backend.updateActivityTile(index, "clock", "6:30") }
                            AppButton { text: "∅"; compact: true; buttonHeight: 36; fontSize: Theme.fSmall; onClicked: backend.updateActivityTile(index, "clock", "") }
                        }

                        SegmentedBar {
                            width: parent.width
                            labels: ["Box", "Lines", "Blank", "None"]
                            currentIndex: ["Box", "Lines", "Blank space", "None"].indexOf(modelData.answer || "Box")
                            onActivated: function(idx) { backend.updateActivityTile(index, "answer", ["Box", "Lines", "Blank space", "None"][idx]) }
                        }
                    }
                }
            }
        }
    }
}
