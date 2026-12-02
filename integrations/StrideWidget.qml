import QtQuick
import Quickshell
import Quickshell.Io
import qs.Common
import qs.Services
import qs.DCommon.Widgets
import qs.Modules.Plugins

PluginComponent {
    id: root

    property int dueCount: 0

    // Launch (or toggle) the Stride window. execDetached is used instead of a
    // Process so the click handler never depends on a long-lived child process.
    function launchStride() {
        Quickshell.execDetached(["stride"]);
    }

    Process {
        id: counter
        command: ["stride", "--count"]
        stdout: StdioCollector {
            onStreamFinished: {
                const n = parseInt(text.trim(), 10);
                root.dueCount = isNaN(n) ? 0 : n;
            }
        }
    }

    Timer {
        interval: 60000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            if (!counter.running)
                counter.running = true;
        }
    }

    horizontalBarPill: Component {
        Row {
            spacing: Theme.spacingXS

            DIcon {
                name: "checklist"
                size: root.iconSize
                color: root.dueCount > 0 ? "#b4d4cf" : Theme.surfaceText
                anchors.verticalCenter: parent.verticalCenter
            }

            StyledText {
                visible: root.dueCount > 0
                text: root.dueCount
                font.pixelSize: root.textSize
                color: Theme.surfaceVariantText
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    verticalBarPill: Component {
        Column {
            spacing: Theme.spacingXS

            DIcon {
                name: "checklist"
                size: root.iconSize
                color: root.dueCount > 0 ? "#b4d4cf" : Theme.surfaceText
                anchors.horizontalCenter: parent.horizontalCenter
            }

            StyledText {
                visible: root.dueCount > 0
                text: root.dueCount
                font.pixelSize: root.textSize
                color: Theme.surfaceVariantText
                anchors.horizontalCenter: parent.horizontalCenter
            }
        }
    }

    // Zero-argument handlers: DMS calls these directly instead of trying to
    // anchor a popout, which keeps the click reliable in every bar layout.
    pillClickAction: launchStride
    pillRightClickAction: launchStride
}
