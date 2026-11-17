/* Altushka-kali: слайды во время установки. */
import QtQuick 2.0;
import calamares.slideshow 1.0;

Presentation {
    id: presentation

    Timer {
        interval: 8000
        running: presentation.activatedInCalamares
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    Repeater {
        model: [
            "Altushka-kali — Kali Linux для инженеров по кибербезопасности.",
            "Наборы инструментов ставятся профилями: altushka profile list",
            "Каждому заказчику — свой зашифрованный проект: altushka engage new ИМЯ",
            "Трафик только к согласованным целям: altushka scope enforce",
            "Черновик отчёта из журнала проекта: altushka report",
            "Упал VPN — трафик не уходит в обход: altushka vpn lock",
            "Входящие соединения закрыты. Порт под листенер: sudo altushka port open 4444",
            "Проверить защиту системы: altushka doctor"
        ]
        Slide {
            Rectangle {
                anchors.fill: parent
                color: "#140a1f"
            }
            Image {
                id: logo
                source: "logo.png"
                width: 192
                height: 192
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: 40
            }
            Text {
                text: modelData
                color: "#ecdff5"
                font.pixelSize: 22
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                width: parent.width - 80
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: logo.bottom
                anchors.topMargin: 30
            }
        }
    }

    function onActivate() { presentation.currentSlide = 0; }
    function onLeave() { }
}
