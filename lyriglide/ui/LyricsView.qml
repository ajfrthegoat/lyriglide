pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Window
import QtQuick.Effects

Window {
    id: window
    width: 1000
    height: 760
    minimumWidth: 560
    minimumHeight: 480
    visible: true
    color: backgroundColor
    title: lyricView.windowTitle

    readonly property color backgroundColor: "#0a0c11"
    // Vertical scroll position of the lyric column, in pixels.  The active
    // line is centred when contentY equals its centre inside the column.
    property real contentY: 0
    // True while the user is dragging/wheeling.  Blur is disabled and
    // auto-follow pauses until idleTimer fires 3 seconds after the last input.
    property bool manualScrolling: false
    property real dragStartY: 0

    // Synced lyrics sit around a centred active line; plain lyrics have no
    // active line and start near the top of the viewport instead.
    readonly property real columnTop: window.activeIndex < 0 ? 44 : viewport.height / 2
    readonly property real maxContentY: window.activeIndex < 0
        ? Math.max(0, lyricColumn.height + window.columnTop - viewport.height + 44)
        : Math.max(0, lyricColumn.height)
    readonly property int activeIndex: lyricView.activeIndex

    function clampContentY(value) {
        return Math.max(0, Math.min(maxContentY, value))
    }

    function setContentY(value) {
        contentY = clampContentY(value)
    }

    function centerOnActive(animated) {
        if (manualScrolling || activeIndex < 0 || activeIndex >= repeater.count)
            return
        var item = repeater.itemAt(activeIndex)
        if (!item)
            return

        var target = clampContentY(item.y + item.height / 2)
        followAnimation.stop()
        if (!animated || Math.abs(target - contentY) < 0.5) {
            contentY = target
            return
        }
        followAnimation.from = contentY
        followAnimation.to = target
        followAnimation.restart()
    }

    function handleActiveChange() {
        if (!manualScrolling)
            centerOnActive(true)
    }

    function handleLinesChange() {
        followAnimation.stop()
        manualScrolling = false
        idleTimer.stop()
        contentY = 0
        Qt.callLater(function() { window.centerOnActive(false) })
    }

    function beginManualDrag() {
        followAnimation.stop()
        manualScrolling = true
        idleTimer.stop()
    }

    function noteManualInteraction() {
        followAnimation.stop()
        manualScrolling = true
        idleTimer.restart()
    }

    function endManualInteraction() {
        idleTimer.restart()
    }

    function handleWheel(wheel) {
        var delta = wheel.pixelDelta.y
        if (delta === 0)
            delta = wheel.angleDelta.y / 2
        if (delta === 0)
            return
        setContentY(contentY - delta)
        noteManualInteraction()
        wheel.accepted = true
    }

    Connections {
        target: lyricView
        function onActiveIndexChanged() { window.handleActiveChange() }
        function onLinesChanged() { window.handleLinesChange() }
        function onPlainModeChanged() { window.handleLinesChange() }
    }

    Component.onCompleted: {
        Qt.callLater(function() { window.centerOnActive(false) })
    }

    // Header: current track and the demo badge.
    Item {
        id: header
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 78

        Column {
            anchors.centerIn: parent
            width: Math.min(parent.width - 200, 700)
            spacing: 4

            Text {
                width: parent.width
                text: lyricView.trackTitle
                color: "#f4f6fb"
                font.pixelSize: 16
                font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                text: lyricView.trackArtist
                color: "#7f8a9f"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
            }
        }

        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 26
            anchors.verticalCenter: parent.verticalCenter
            width: badgeLabel.implicitWidth + 22
            height: 24
            radius: 12
            color: "#131a26"
            border.color: "#273349"
            border.width: 1

            Text {
                id: badgeLabel
                anchors.centerIn: parent
                text: lyricView.badgeText
                color: "#95acd4"
                font.pixelSize: 10
                font.weight: Font.DemiBold
                font.letterSpacing: 1.5
            }
        }
    }

    // Scrolling lyric viewport.  The column is moved by contentY rather than
    // being inside a Flickable, so drag, wheel, and the 400 ms auto-follow
    // animation all share one controllable position.
    Item {
        id: viewport
        anchors.top: header.bottom
        anchors.bottom: footer.top
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true

        Column {
            id: lyricColumn
            width: Math.max(240, Math.min(viewport.width - 96, 820))
            x: (viewport.width - width) / 2
            y: window.columnTop - window.contentY
            spacing: 4

            onHeightChanged: {
                if (height > 0 && !window.manualScrolling)
                    window.centerOnActive(false)
            }

            Repeater {
                id: repeater
                model: lyricView.lines

                delegate: Item {
                    id: lineItem
                    required property int index
                    required property string modelData

                    width: lyricColumn.width
                    // Vertical padding leaves room for the enlarged active
                    // line and its neighbours' blur without overlapping.
                    height: lineText.implicitHeight + 40

                    readonly property bool plainStyle: lyricView.plainMode
                    readonly property int distance: Math.abs(index - window.activeIndex)
                    readonly property real targetScale: plainStyle
                        ? 1.0
                        : (distance === 0
                            ? 1.13
                            : Math.max(0.93, 1.0 - Math.min(distance, 4) * 0.018))
                    readonly property real targetOpacity: plainStyle
                        ? 1.0
                        : (distance === 0
                            ? 1.0
                            : Math.max(0.16, 0.58 - (distance - 1) * 0.14))
                    readonly property real targetBlur: plainStyle
                        ? 0.0
                        : (distance === 0
                            ? 0.0
                            : Math.min(0.92, 0.30 + (distance - 1) * 0.16))
                    readonly property real lineTop: window.columnTop - window.contentY + lineItem.y
                    readonly property bool inViewport: lineTop < viewport.height && lineTop + height > 0

                    Text {
                        id: lineText
                        visible: false
                        width: lineItem.width
                        text: lineItem.modelData
                        color: "#f2f5fb"
                        font.pixelSize: 26
                        font.weight: Font.Normal
                        wrapMode: Text.WordWrap
                        horizontalAlignment: Text.AlignHCenter
                        lineHeight: 1.18
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    MultiEffect {
                        id: lineEffect
                        source: lineText
                        anchors.fill: lineText
                        autoPaddingEnabled: true
                        // Blur only runs for delegates that intersect the
                        // viewport, and never while the user is scrolling.
                        blurEnabled: lineItem.inViewport && !window.manualScrolling && !lineItem.plainStyle
                        blur: lineItem.targetBlur
                        blurMax: 18
                        opacity: lineItem.targetOpacity
                        scale: lineItem.targetScale
                        transformOrigin: Item.Center

                        Behavior on opacity {
                            NumberAnimation { duration: 400; easing.type: Easing.InOutQuad }
                        }
                        Behavior on scale {
                            NumberAnimation { duration: 400; easing.type: Easing.InOutQuad }
                        }
                        Behavior on blur {
                            NumberAnimation { duration: 400; easing.type: Easing.InOutQuad }
                        }
                    }
                }
            }
        }

        // Loading / not-found / error / instrumental message shown when there
        // are no lyric lines to display.
        Text {
            id: stateMessage
            anchors.centerIn: parent
            width: Math.min(parent.width - 120, 560)
            visible: lyricView.lines.length === 0 && lyricView.message.length > 0
            text: lyricView.message
            color: "#9aa8c2"
            font.pixelSize: 16
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            lineHeight: 1.3
            z: 1
            enabled: false
        }

        // Soft fades at the viewport edges keep distant lines from popping
        // out at the header and footer.  enabled: false keeps them from
        // intercepting drag/wheel input.
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 84
            z: 2
            enabled: false
            gradient: Gradient {
                GradientStop { position: 0.0; color: window.backgroundColor }
                GradientStop { position: 1.0; color: "#000a0c11" }
            }
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 84
            z: 2
            enabled: false
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#000a0c11" }
                GradientStop { position: 1.0; color: window.backgroundColor }
            }
        }

        DragHandler {
            id: dragHandler
            target: null
            xAxis.enabled: false
            yAxis.enabled: true

            onActiveChanged: {
                if (active) {
                    window.dragStartY = window.contentY
                    window.beginManualDrag()
                } else {
                    window.endManualInteraction()
                }
            }
            onTranslationChanged: {
                if (active)
                    window.setContentY(window.dragStartY - translation.y)
            }
        }

        WheelHandler {
            id: wheelHandler
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: function(wheel) { window.handleWheel(wheel) }
        }
    }

    // Footer: timing controls, plain-lyrics toggle and scrolling hint.
    Item {
        id: footer
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 78

        Column {
            anchors.centerIn: parent
            width: parent.width - 48
            spacing: 6

            Item {
                width: parent.width
                height: controlsRow.height

                Row {
                    id: controlsRow
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 10

                    Rectangle {
                        id: slowerButton
                    width: slowerLabel.implicitWidth + 26
                    height: 28
                    radius: 14
                    enabled: lyricView.timingAvailable
                    opacity: enabled ? 1.0 : 0.4
                    color: slowerMouse.pressed ? "#1d2a3d" : "#141c2a"
                    border.width: 1
                    border.color: "#2a3a55"

                    Text {
                        id: slowerLabel
                        anchors.centerIn: parent
                        text: "−0.5 s"
                        color: "#c6d4ee"
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                    }
                    MouseArea {
                        id: slowerMouse
                        anchors.fill: parent
                        onClicked: lyricView.stepOffset(-0.5)
                    }
                }

                Text {
                    width: 62
                    height: 28
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    text: lyricView.offsetLabel
                    color: lyricView.timingAvailable ? "#9fb2d2" : "#556277"
                    font.pixelSize: 12
                }

                Rectangle {
                    id: fasterButton
                    width: fasterLabel.implicitWidth + 26
                    height: 28
                    radius: 14
                    enabled: lyricView.timingAvailable
                    opacity: enabled ? 1.0 : 0.4
                    color: fasterMouse.pressed ? "#1d2a3d" : "#141c2a"
                    border.width: 1
                    border.color: "#2a3a55"

                    Text {
                        id: fasterLabel
                        anchors.centerIn: parent
                        text: "+0.5 s"
                        color: "#c6d4ee"
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                    }
                    MouseArea {
                        id: fasterMouse
                        anchors.fill: parent
                        onClicked: lyricView.stepOffset(0.5)
                    }
                }

                Rectangle {
                    id: plainButton
                    visible: lyricView.canTogglePlain
                    width: plainLabel.implicitWidth + 26
                    height: 28
                    radius: 14
                    enabled: lyricView.canTogglePlain
                    opacity: enabled ? 1.0 : 0.4
                    color: plainMouse.pressed ? "#1d2a3d" : "#141c2a"
                    border.width: 1
                    border.color: "#2a3a55"

                    Text {
                        id: plainLabel
                        anchors.centerIn: parent
                        text: lyricView.plainMode ? "Synced lyrics" : "Plain lyrics"
                        color: "#c6d4ee"
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                    }
                    MouseArea {
                        id: plainMouse
                        anchors.fill: parent
                        onClicked: lyricView.togglePlainMode()
                    }
                }
                }
            }

            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                text: window.manualScrolling
                      ? "Manual scroll — auto-follow resumes after 3 s"
                      : (lyricView.plainMode
                            ? "Drag or scroll to browse · plain lyrics"
                            : "Drag or scroll to browse · auto-follows the current line")
                color: window.manualScrolling ? "#9aa8c2" : "#647086"
                font.pixelSize: 11

                Behavior on color {
                    ColorAnimation { duration: 180 }
                }
            }
        }
    }

    NumberAnimation {
        id: followAnimation
        target: window
        property: "contentY"
        duration: 400
        easing.type: Easing.InOutQuad
    }

    Timer {
        id: idleTimer
        interval: 3000
        repeat: false
        onTriggered: {
            window.manualScrolling = false
            window.centerOnActive(true)
        }
    }
}
