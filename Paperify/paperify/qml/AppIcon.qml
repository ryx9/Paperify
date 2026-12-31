import QtQuick

Canvas {
    id: root
    property string name: "list"
    property color color: Theme.text
    property real strokeWidth: 1.75
    implicitWidth: 20
    implicitHeight: 20
    width: implicitWidth
    height: implicitHeight
    antialiasing: true

    onNameChanged: requestPaint()
    onColorChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var s = Math.min(width, height) / 24.0
        ctx.scale(s, s)
        ctx.strokeStyle = root.color.toString()
        ctx.fillStyle = root.color.toString()
        ctx.lineWidth = root.strokeWidth / s * (Math.min(width, height) / 20.0)
        ctx.lineCap = "round"
        ctx.lineJoin = "round"

        ctx.beginPath()
        if (name === "list") {
            ctx.moveTo(8, 6); ctx.lineTo(20, 6)
            ctx.moveTo(8, 12); ctx.lineTo(20, 12)
            ctx.moveTo(8, 18); ctx.lineTo(20, 18)
            ctx.stroke()
            ctx.beginPath()
            ctx.arc(4.5, 6, 1.1, 0, Math.PI * 2)
            ctx.arc(4.5, 12, 1.1, 0, Math.PI * 2)
            ctx.arc(4.5, 18, 1.1, 0, Math.PI * 2)
            ctx.fill()
            return
        } else if (name === "doc") {
            ctx.moveTo(7, 3); ctx.lineTo(14, 3); ctx.lineTo(19, 8); ctx.lineTo(19, 21); ctx.lineTo(7, 21); ctx.closePath()
            ctx.moveTo(14, 3); ctx.lineTo(14, 8); ctx.lineTo(19, 8)
            ctx.moveTo(10, 13); ctx.lineTo(16, 13)
            ctx.moveTo(10, 17); ctx.lineTo(15, 17)
        } else if (name === "edit") {
            ctx.moveTo(4, 20); ctx.lineTo(8, 19); ctx.lineTo(19, 8); ctx.lineTo(16, 5); ctx.lineTo(5, 16); ctx.closePath()
            ctx.moveTo(13.5, 7.5); ctx.lineTo(16.5, 10.5)
        } else if (name === "plus") {
            ctx.moveTo(12, 5); ctx.lineTo(12, 19)
            ctx.moveTo(5, 12); ctx.lineTo(19, 12)
        } else if (name === "minus") {
            ctx.moveTo(6, 12); ctx.lineTo(18, 12)
        } else if (name === "close") {
            ctx.moveTo(6, 6); ctx.lineTo(18, 18)
            ctx.moveTo(18, 6); ctx.lineTo(6, 18)
        } else if (name === "check") {
            ctx.moveTo(5, 12.5); ctx.lineTo(10, 17.5); ctx.lineTo(19, 7)
        } else if (name === "menu") {
            ctx.moveTo(4, 7); ctx.lineTo(20, 7)
            ctx.moveTo(4, 12); ctx.lineTo(20, 12)
            ctx.moveTo(4, 17); ctx.lineTo(14, 17)
        } else if (name === "paper") {
            ctx.rect(5, 3, 14, 18)
            ctx.moveTo(8.5, 8); ctx.lineTo(15.5, 8)
            ctx.moveTo(8.5, 12); ctx.lineTo(15.5, 12)
            ctx.moveTo(8.5, 16); ctx.lineTo(12.5, 16)
        } else if (name === "pdf") {
            ctx.moveTo(12, 4); ctx.lineTo(12, 15)
            ctx.moveTo(7.5, 10.5); ctx.lineTo(12, 15); ctx.lineTo(16.5, 10.5)
            ctx.moveTo(5, 19); ctx.lineTo(19, 19)
        } else if (name === "up") {
            ctx.moveTo(6, 15); ctx.lineTo(12, 9); ctx.lineTo(18, 15)
        } else if (name === "down") {
            ctx.moveTo(6, 9); ctx.lineTo(12, 15); ctx.lineTo(18, 9)
        } else if (name === "left") {
            ctx.moveTo(15, 6); ctx.lineTo(9, 12); ctx.lineTo(15, 18)
        } else if (name === "right") {
            ctx.moveTo(9, 6); ctx.lineTo(15, 12); ctx.lineTo(9, 18)
        } else if (name === "trash") {
            ctx.moveTo(5, 7); ctx.lineTo(19, 7)
            ctx.moveTo(9, 7); ctx.lineTo(9, 4.5); ctx.lineTo(15, 4.5); ctx.lineTo(15, 7)
            ctx.moveTo(7, 7); ctx.lineTo(8, 20); ctx.lineTo(16, 20); ctx.lineTo(17, 7)
        } else if (name === "copy") {
            ctx.rect(9, 9, 11, 11)
            ctx.moveTo(5, 15); ctx.lineTo(4, 15); ctx.lineTo(4, 4); ctx.lineTo(15, 4); ctx.lineTo(15, 5)
        } else if (name === "shuffle") {
            ctx.moveTo(4, 17); ctx.lineTo(9, 17); ctx.lineTo(15, 7); ctx.lineTo(20, 7)
            ctx.moveTo(17.5, 4.5); ctx.lineTo(20, 7); ctx.lineTo(17.5, 9.5)
            ctx.moveTo(4, 7); ctx.lineTo(9, 7); ctx.lineTo(10.8, 10)
            ctx.moveTo(13.2, 14); ctx.lineTo(15, 17); ctx.lineTo(20, 17)
            ctx.moveTo(17.5, 14.5); ctx.lineTo(20, 17); ctx.lineTo(17.5, 19.5)
        } else if (name === "image") {
            ctx.rect(4, 5, 16, 14)
            ctx.moveTo(4, 16); ctx.lineTo(9, 11); ctx.lineTo(13, 15); ctx.lineTo(16, 12); ctx.lineTo(20, 16)
            ctx.stroke()
            ctx.beginPath()
            ctx.arc(9, 9, 1.3, 0, Math.PI * 2)
            ctx.fill()
            return
        } else if (name === "math") {
            ctx.moveTo(18, 5); ctx.lineTo(6, 5); ctx.lineTo(13, 12); ctx.lineTo(6, 19); ctx.lineTo(18, 19)
        } else if (name === "search") {
            ctx.arc(10.5, 10.5, 6, 0, Math.PI * 2)
            ctx.moveTo(15, 15); ctx.lineTo(20, 20)
        } else if (name === "folder") {
            ctx.moveTo(3.5, 6.5); ctx.lineTo(9.5, 6.5); ctx.lineTo(11.5, 9); ctx.lineTo(20.5, 9); ctx.lineTo(20.5, 19); ctx.lineTo(3.5, 19); ctx.closePath()
        } else if (name === "upload") {
            ctx.moveTo(12, 16); ctx.lineTo(12, 5)
            ctx.moveTo(7.5, 9.5); ctx.lineTo(12, 5); ctx.lineTo(16.5, 9.5)
            ctx.moveTo(5, 19); ctx.lineTo(19, 19)
        } else if (name === "eye") {
            ctx.moveTo(2.5, 12); ctx.quadraticCurveTo(12, 4, 21.5, 12)
            ctx.quadraticCurveTo(12, 20, 2.5, 12)
            ctx.stroke()
            ctx.beginPath()
            ctx.arc(12, 12, 2.6, 0, Math.PI * 2)
            ctx.stroke()
            return
        } else if (name === "more") {
            ctx.arc(6, 12, 1.4, 0, Math.PI * 2)
            ctx.arc(12, 12, 1.4, 0, Math.PI * 2)
            ctx.arc(18, 12, 1.4, 0, Math.PI * 2)
            ctx.fill()
            return
        } else if (name === "clock") {
            ctx.arc(12, 12, 8.5, 0, Math.PI * 2)
            ctx.moveTo(12, 7.5); ctx.lineTo(12, 12); ctx.lineTo(15.5, 14)
        } else if (name === "table") {
            ctx.rect(4, 5, 16, 14)
            ctx.moveTo(4, 10); ctx.lineTo(20, 10)
            ctx.moveTo(4, 14.5); ctx.lineTo(20, 14.5)
            ctx.moveTo(10, 5); ctx.lineTo(10, 19)
            ctx.moveTo(15, 5); ctx.lineTo(15, 19)
        } else if (name === "zoom") {
            ctx.arc(10.5, 10.5, 6, 0, Math.PI * 2)
            ctx.moveTo(15, 15); ctx.lineTo(20, 20)
            ctx.moveTo(10.5, 8); ctx.lineTo(10.5, 13)
            ctx.moveTo(8, 10.5); ctx.lineTo(13, 10.5)
        }
        ctx.stroke()
    }
}
