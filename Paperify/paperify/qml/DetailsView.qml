import QtQuick
import QtQuick.Controls

Flickable {
    id: root
    contentWidth: width
    contentHeight: col.implicitHeight + Theme.s6 * 2
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    property var meta: backend.paperMeta

    Column {
        id: col
        x: Theme.s4
        y: Theme.s3
        width: root.width - Theme.s4 * 2
        spacing: Theme.s3

        Text {
            text: "Details"
            font.pixelSize: Theme.fTitle
            font.weight: Font.Bold
            color: Theme.text
        }

        // Fixed school header card
        Rectangle {
            width: parent.width
            height: 62
            radius: Theme.rLg
            color: Theme.primary
            Rectangle {
                width: 48; height: 3; x: 14; y: 0; color: Theme.gold
            }
            Row {
                anchors.fill: parent
                anchors.leftMargin: Theme.s3
                anchors.rightMargin: Theme.s3
                spacing: Theme.s3
                Rectangle {
                    width: 40; height: 40; radius: 8
                    color: "#FFFFFF"
                    anchors.verticalCenter: parent.verticalCenter
                    Image {
                        anchors.fill: parent
                        anchors.margins: 4
                        source: "image://paperify/logo/main"
                        fillMode: Image.PreserveAspectFit
                        smooth: true
                    }
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - 52
                    spacing: 1
                    Text {
                        width: parent.width
                        text: backend.fixedSchoolName
                        font.pixelSize: Theme.fBody
                        font.weight: Font.Bold
                        color: "#FFFFFF"
                        elide: Text.ElideRight
                    }
                    Text {
                        text: "Header locked"
                        font.pixelSize: Theme.fMicro
                        color: "#CBD5E1"
                    }
                }
            }
        }

        SurfaceCard {
            width: parent.width
            spacing: Theme.s3

            Column {
                width: parent.width
                spacing: 4
                Text { text: "Paper title"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                AppInput {
                    width: parent.width
                    text: root.meta.test
                    placeholderText: "Term Assessment"
                    onTextEdited: backend.setPaperField("test", text)
                }
            }

            Row {
                width: parent.width
                spacing: Theme.s2
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Subject"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.subject
                        placeholderText: "Mathematics"
                        onTextEdited: backend.setPaperField("subject", text)
                    }
                }
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Class"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.class
                        placeholderText: "Grade 5"
                        onTextEdited: backend.setPaperField("class", text)
                    }
                }
            }

            Row {
                width: parent.width
                spacing: Theme.s2
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Time"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.time
                        placeholderText: "2 hours"
                        onTextEdited: backend.setPaperField("time", text)
                    }
                }
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Total marks"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.marks
                        placeholderText: "50"
                        onTextEdited: backend.setPaperField("marks", text)
                    }
                }
            }
        }

        SurfaceCard {
            width: parent.width
            spacing: Theme.s3

            Row {
                width: parent.width
                spacing: Theme.s2
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Date"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.paper_date
                        placeholderText: "DD/MM/YYYY"
                        onTextEdited: backend.setPaperField("paper_date", text)
                    }
                }
                Column {
                    width: (parent.width - Theme.s2) / 2
                    spacing: 4
                    Text { text: "Paper code"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                    AppInput {
                        width: parent.width
                        text: root.meta.code
                        placeholderText: "A1"
                        onTextEdited: backend.setPaperField("code", text)
                    }
                }
            }

            Column {
                width: parent.width
                spacing: 4
                Text { text: "Session"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                AppInput {
                    width: parent.width
                    text: root.meta.session
                    placeholderText: "2026-2027"
                    onTextEdited: backend.setPaperField("session", text)
                }
            }

            Column {
                width: parent.width
                spacing: 4
                Text { text: "Syllabus"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                AppInput {
                    width: parent.width
                    text: root.meta.syllabus
                    placeholderText: "Units 1 to 4"
                    onTextEdited: backend.setPaperField("syllabus", text)
                }
            }

            Column {
                width: parent.width
                spacing: 4
                Text { text: "Instructions"; font.pixelSize: Theme.fSmall; font.weight: Font.Medium; color: Theme.textSecondary }
                AppTextArea {
                    width: parent.width
                    minH: 82
                    text: root.meta.instructions
                    placeholderText: "All questions are compulsory."
                    onTextChanged: if (inputFocused) backend.setPaperField("instructions", text)
                }
            }
        }
    }
}
