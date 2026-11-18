/* Altushka-kali: экран загрузки KDE (ksplash) после входа в систему вместо экрана с драконом Kali.
   ksplashqml меняет свойство stage по мере запуска сеанса (1…6). */
import QtQuick

Rectangle {
    id: root
    color: "#0b0414"

    property int stage

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b0414" }
            GradientStop { position: 1.0; color: "#2a0b3d" }
        }
    }

    Image {
        id: logo
        source: "images/logo.png"
        width: 220
        height: 220
        smooth: true
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -40
    }

    Text {
        id: title
        text: "ALTUSHKA-KALI"
        color: "#ff4fa3"
        font.pixelSize: 38
        font.bold: true
        font.letterSpacing: 3
        anchors.top: logo.bottom
        anchors.topMargin: 28
        anchors.horizontalCenter: parent.horizontalCenter
    }

    Rectangle {
        id: track
        width: 300
        height: 6
        radius: 3
        color: "#2c1d3d"
        anchors.top: title.bottom
        anchors.topMargin: 28
        anchors.horizontalCenter: parent.horizontalCenter

        Rectangle {
            height: parent.height
            radius: parent.radius
            width: parent.width * Math.min(root.stage, 6) / 6
            color: "#ff4fa3"
            Behavior on width { NumberAnimation { duration: 400 } }
        }
    }
}
