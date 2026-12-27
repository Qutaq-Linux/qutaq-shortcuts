#!/usr/bin/env python3

import os
import re
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

from pathlib import Path

from PyQt6.QtCore import Qt, QLocale, QTranslator, QLibraryInfo
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)


APP_NAME = "Qutaq Shortcuts"

CONFIG_HOME = Path(
    os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
)

CONFIG_DIR = CONFIG_HOME / "qutaq" / "labwc"
RC_FILE = CONFIG_DIR / "rc.xml"

PROTECTED_PANEL_COMMAND = "qutaq-panel"
PROTECTED_PANEL_ARGUMENT = "--next-layout"
PROTECTED_DASH_COMMAND = "qutaq-dash"


ACTIONS = {
    "Execute": "Run a command",
    "Close": "Close the focused window",
    "ToggleMaximize": "Toggle window maximization",
    "ToggleFullscreen": "Toggle fullscreen",
    "ToggleDecorations": "Toggle window decorations",
    "Iconify": "Minimize the focused window",
    "Raise": "Raise the focused window",
    "Lower": "Lower the focused window",
    "NextWindow": "Focus the next window",
    "PreviousWindow": "Focus the previous window",
    "GoToDesktop": "Switch to a workspace",
    "SendToDesktop": "Move window to a workspace",
    "ToggleShowDesktop": "Show or hide the desktop",
    "ShowMenu": "Show a LabWC menu",
}


# ----------------------------------------------------------------------
# Translation
# ----------------------------------------------------------------------

def install_translations(app):
    locale = QLocale.system()

    qt_translator = QTranslator(app)

    qt_translator.load(
        locale,
        "qtbase",
        "_",
        QLibraryInfo.path(
            QLibraryInfo.LibraryPath.TranslationsPath
        ),
    )

    app.installTranslator(qt_translator)

    translator = QTranslator(app)

    language = locale.name().split("_")[0]

    directories = [
        Path(__file__).resolve().parent / "translations",
        Path(sys.prefix) / "share/qutaq-shortcuts/translations",
        Path("/usr/local/share/qutaq-shortcuts/translations"),
        Path("/usr/share/qutaq-shortcuts/translations"),
    ]

    for directory in directories:
        translation_file = directory / f"shortcuts_{language}.qm"

        if translation_file.exists() and translator.load(
            str(translation_file)
        ):
            app.installTranslator(translator)
            break

    return qt_translator, translator


# ----------------------------------------------------------------------
# Protected keybindings
# ----------------------------------------------------------------------

def get_command_args(command):
    try:
        return shlex.split(command or "")
    except ValueError:
        return []


def is_protected_command(action):
    if action.get("name", "").lower() != "execute":
        return False

    command = action.get("command", "")
    args = get_command_args(command)

    if not args:
        return False

    executable = Path(args[0]).name

    # Never modify Qutaq Dash launch shortcuts.
    if executable == PROTECTED_DASH_COMMAND:
        return True

    # Never modify Qutaq Panel keyboard-layout shortcuts.
    if (
        executable == PROTECTED_PANEL_COMMAND
        and PROTECTED_PANEL_ARGUMENT in args[1:]
    ):
        return True

    return False


def is_protected_keybind(keybind):
    return any(
        is_protected_command(action)
        for action in keybind.findall("action")
    )


def is_editable_keybind(keybind):
    actions = keybind.findall("action")

    # Preserve compound and unknown keybindings.
    if len(actions) != 1:
        return False

    action = actions[0]

    if action.tag != "action":
        return False

    return True


# ----------------------------------------------------------------------
# XML configuration
# ----------------------------------------------------------------------

def read_config():
    if not RC_FILE.exists():
        return ET.ElementTree(ET.Element("labwc_config"))

    parser = ET.XMLParser(
        target=ET.TreeBuilder(insert_comments=True)
    )

    return ET.parse(RC_FILE, parser=parser)


def get_keyboard(root):
    keyboard = root.find("keyboard")

    if keyboard is None:
        keyboard = ET.SubElement(root, "keyboard")

    return keyboard


def get_keybinds(keyboard):
    return keyboard.findall("keybind")


def keybind_description(keybind):
    actions = keybind.findall("action")

    if not actions:
        return "Unknown action"

    action = actions[0]
    name = action.get("name", "Unknown")

    if name == "Execute":
        return action.get("command", "")

    if name in ("GoToDesktop", "SendToDesktop"):
        return f"{name}: {action.get('to', '')}"

    return ACTIONS.get(name, name)


def check_key_conflict(keyboard, key, exclude=None):
    normalized = key.casefold()

    for bind in get_keybinds(keyboard):
        if bind is exclude:
            continue

        if bind.get("key", "").casefold() == normalized:
            return bind

    return None


# ----------------------------------------------------------------------
# Shortcut key capture
# ----------------------------------------------------------------------

class ShortcutInput(QLineEdit):

    KEY_NAMES = {
        Qt.Key.Key_Return: "Return",
        Qt.Key.Key_Enter: "KP_Enter",
        Qt.Key.Key_Space: "space",
        Qt.Key.Key_Tab: "Tab",
        Qt.Key.Key_Backspace: "BackSpace",
        Qt.Key.Key_Delete: "Delete",
        Qt.Key.Key_Insert: "Insert",
        Qt.Key.Key_Home: "Home",
        Qt.Key.Key_End: "End",
        Qt.Key.Key_PageUp: "Page_Up",
        Qt.Key.Key_PageDown: "Page_Down",
        Qt.Key.Key_Left: "Left",
        Qt.Key.Key_Right: "Right",
        Qt.Key.Key_Up: "Up",
        Qt.Key.Key_Down: "Down",
        Qt.Key.Key_Escape: "Escape",
        Qt.Key.Key_Print: "Print",
        Qt.Key.Key_Pause: "Pause",
        Qt.Key.Key_Menu: "Menu",
    }

    MODIFIERS = {
        Qt.KeyboardModifier.ControlModifier: "C",
        Qt.KeyboardModifier.AltModifier: "A",
        Qt.KeyboardModifier.ShiftModifier: "S",
        Qt.KeyboardModifier.MetaModifier: "W",
    }

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setReadOnly(True)
        self.setPlaceholderText("Press a key combination")

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = event.modifiers()

        modifier_keys = (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
        )

        if key in modifier_keys:
            return

        parts = []

        for modifier, name in self.MODIFIERS.items():
            if modifiers & modifier:
                parts.append(name)

        if key in self.KEY_NAMES:
            key_name = self.KEY_NAMES[key]

        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F35:
            key_name = f"F{key - Qt.Key.Key_F1 + 1}"

        elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
            key_name = chr(key).lower()

        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            key_name = chr(key)

        else:
            sequence = event.text()

            if not sequence or not sequence.isprintable():
                return

            key_name = sequence

        parts.append(key_name)

        self.setText("-".join(parts))


# ----------------------------------------------------------------------
# Add / edit dialog
# ----------------------------------------------------------------------

class ShortcutDialog(QDialog):

    def __init__(self, parent=None, keybind=None):
        super().__init__(parent)

        self.keybind = keybind

        self.setWindowTitle(
            self.tr("Edit Shortcut")
            if keybind is not None
            else self.tr("Add Shortcut")
        )

        self.setMinimumWidth(430)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.shortcut = ShortcutInput()
        self.action = QComboBox()

        for name, description in ACTIONS.items():
            self.action.addItem(
                f"{name} — {self.tr(description)}",
                name,
            )

        self.command = QLineEdit()
        self.command.setPlaceholderText("e.g. qterminal")

        self.argument = QLineEdit()
        self.argument.setPlaceholderText("e.g. 1")

        self.argument_label = QLabel(
            self.tr("Workspace number")
        )

        form.addRow(
            self.tr("Keyboard shortcut"),
            self.shortcut,
        )

        form.addRow(
            self.tr("Action"),
            self.action,
        )

        form.addRow(
            self.tr("Command"),
            self.command,
        )

        form.addRow(
            self.argument_label,
            self.argument,
        )

        layout.addLayout(form)

        self.action.currentIndexChanged.connect(
            self.update_fields
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)

        layout.addWidget(buttons)

        if keybind is not None:
            self.load_keybind(keybind)

        self.update_fields()

    def load_keybind(self, keybind):
        self.shortcut.setText(keybind.get("key", ""))

        actions = keybind.findall("action")

        if not actions:
            return

        action = actions[0]
        name = action.get("name", "")

        index = self.action.findData(name)

        if index >= 0:
            self.action.setCurrentIndex(index)

        self.command.setText(action.get("command", ""))
        self.argument.setText(
            action.get("to", "")
        )

    def update_fields(self):
        name = self.action.currentData()

        self.command.setVisible(name == "Execute")
        self.argument.setVisible(
            name in ("GoToDesktop", "SendToDesktop")
        )

        self.argument_label.setVisible(
            name in ("GoToDesktop", "SendToDesktop")
        )

    def validate(self):
        key = self.shortcut.text().strip()
        action = self.action.currentData()

        if not key:
            QMessageBox.warning(
                self,
                self.tr("Invalid Shortcut"),
                self.tr("Please enter a keyboard shortcut."),
            )
            return

        if not re.fullmatch(
            r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*",
            key,
        ):
            QMessageBox.warning(
                self,
                self.tr("Invalid Shortcut"),
                self.tr("The keyboard shortcut has an invalid format."),
            )
            return

        if action == "Execute" and not self.command.text().strip():
            QMessageBox.warning(
                self,
                self.tr("Invalid Command"),
                self.tr("Please enter a command."),
            )
            return

        if action in ("GoToDesktop", "SendToDesktop"):
            if not self.argument.text().strip():
                QMessageBox.warning(
                    self,
                    self.tr("Invalid Workspace"),
                    self.tr("Please enter a workspace number."),
                )
                return

        self.accept()

    def values(self):
        return {
            "key": self.shortcut.text().strip(),
            "action": self.action.currentData(),
            "command": self.command.text().strip(),
            "argument": self.argument.text().strip(),
        }


# ----------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------

class QutaqShortcuts(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle(self.tr("Qutaq Shortcuts"))
        self.setWindowIcon(
            QIcon.fromTheme("preferences-desktop-keyboard")
        )

        self.resize(760, 520)

        self.tree = ET.ElementTree()
        self.keyboard = None

        self.setup_ui()
        self.load_config()

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        root = QVBoxLayout(central)

        description = QLabel(
            self.tr(
                "Configure keyboard shortcuts for Qutaq Desktop."
            )
        )

        root.addWidget(description)

        self.table = QTableWidget(0, 3)

        self.table.setHorizontalHeaderLabels([
            self.tr("Shortcut"),
            self.tr("Action"),
            self.tr("Status"),
        ])

        self.table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )

        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )
        header.setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )

        root.addWidget(self.table)

        buttons = QHBoxLayout()

        self.add_button = QPushButton(
            self.tr("Add")
        )

        self.edit_button = QPushButton(
            self.tr("Edit")
        )

        self.remove_button = QPushButton(
            self.tr("Remove")
        )

        self.refresh_button = QPushButton(
            self.tr("Refresh")
        )

        self.add_button.clicked.connect(self.add_shortcut)
        self.edit_button.clicked.connect(self.edit_shortcut)
        self.remove_button.clicked.connect(self.remove_shortcut)
        self.refresh_button.clicked.connect(self.load_config)

        buttons.addWidget(self.add_button)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        buttons.addWidget(self.refresh_button)

        root.addLayout(buttons)

        self.table.itemSelectionChanged.connect(
            self.update_buttons
        )

        self.table.itemDoubleClicked.connect(
            lambda _: self.edit_shortcut()
        )

        footer = QHBoxLayout()

        self.info = QLabel(
            self.tr(
                "Qutaq Dash and keyboard layout shortcuts are protected."
            )
        )

        self.save_button = QPushButton(
            self.tr("Save")
        )

        self.save_button.clicked.connect(self.save_config)

        footer.addWidget(self.info)
        footer.addStretch()
        footer.addWidget(self.save_button)

        root.addLayout(footer)

        self.update_buttons()

    def load_config(self):
        try:
            self.tree = read_config()
            self.keyboard = get_keyboard(self.tree.getroot())

            self.populate_table()

        except (OSError, ET.ParseError) as exc:
            QMessageBox.critical(
                self,
                self.tr("Configuration Error"),
                str(exc),
            )

    def populate_table(self):
        self.table.setRowCount(0)

        for keybind in get_keybinds(self.keyboard):
            row = self.table.rowCount()
            self.table.insertRow(row)

            key = keybind.get("key", "")
            description = keybind_description(keybind)

            protected = is_protected_keybind(keybind)
            editable = is_editable_keybind(keybind)

            status = (
                self.tr("Protected")
                if protected
                else self.tr("Editable")
                if editable
                else self.tr("Not editable")
            )

            key_item = QTableWidgetItem(key)
            action_item = QTableWidgetItem(description)
            status_item = QTableWidgetItem(status)

            key_item.setData(
                Qt.ItemDataRole.UserRole,
                keybind,
            )

            if protected:
                key_item.setToolTip(
                    self.tr("This shortcut is managed by Qutaq.")
                )

            elif not editable:
                key_item.setToolTip(
                    self.tr(
                        "This shortcut contains multiple actions and "
                        "is preserved unchanged."
                    )
                )

            self.table.setItem(row, 0, key_item)
            self.table.setItem(row, 1, action_item)
            self.table.setItem(row, 2, status_item)

        self.update_buttons()

    def selected_keybind(self):
        row = self.table.currentRow()

        if row < 0:
            return None

        item = self.table.item(row, 0)

        if item is None:
            return None

        return item.data(Qt.ItemDataRole.UserRole)

    def update_buttons(self):
        keybind = self.selected_keybind()

        editable = (
            keybind is not None
            and not is_protected_keybind(keybind)
            and is_editable_keybind(keybind)
        )

        self.edit_button.setEnabled(editable)
        self.remove_button.setEnabled(editable)

    def add_shortcut(self):
        dialog = ShortcutDialog(self)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        values = dialog.values()
        key = values["key"]

        conflict = check_key_conflict(
            self.keyboard,
            key,
        )

        if conflict is not None:
            QMessageBox.warning(
                self,
                self.tr("Shortcut Conflict"),
                self.tr("This shortcut is already in use: %1").replace(
                    "%1",
                    key,
                ),
            )
            return

        self.create_keybind(values)
        self.populate_table()

    def edit_shortcut(self):
        keybind = self.selected_keybind()

        if keybind is None:
            return

        if (
            is_protected_keybind(keybind)
            or not is_editable_keybind(keybind)
        ):
            return

        dialog = ShortcutDialog(self, keybind)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        values = dialog.values()

        conflict = check_key_conflict(
            self.keyboard,
            values["key"],
            exclude=keybind,
        )

        if conflict is not None:
            QMessageBox.warning(
                self,
                self.tr("Shortcut Conflict"),
                self.tr("This shortcut is already in use: %1").replace(
                    "%1",
                    values["key"],
                ),
            )
            return

        self.update_keybind(keybind, values)
        self.populate_table()

    def remove_shortcut(self):
        keybind = self.selected_keybind()

        if keybind is None:
            return

        if (
            is_protected_keybind(keybind)
            or not is_editable_keybind(keybind)
        ):
            return

        answer = QMessageBox.question(
            self,
            self.tr("Remove Shortcut"),
            self.tr("Are you sure you want to remove this shortcut?"),
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        self.keyboard.remove(keybind)
        self.populate_table()

    def create_keybind(self, values):
        keybind = ET.SubElement(
            self.keyboard,
            "keybind",
            {"key": values["key"]},
        )

        self.add_action(keybind, values)

    def update_keybind(self, keybind, values):
        keybind.set("key", values["key"])

        for action in list(keybind.findall("action")):
            keybind.remove(action)

        self.add_action(keybind, values)

    def add_action(self, keybind, values):
        name = values["action"]

        attrs = {"name": name}

        if name == "Execute":
            attrs["command"] = values["command"]

        elif name in ("GoToDesktop", "SendToDesktop"):
            attrs["to"] = values["argument"]

        ET.SubElement(
            keybind,
            "action",
            attrs,
        )

    def save_config(self):
        try:
            CONFIG_DIR.mkdir(
                parents=True,
                exist_ok=True,
            )

            if RC_FILE.exists():
                backup = RC_FILE.with_name("rc.xml.bak")
                shutil.copy2(RC_FILE, backup)

            ET.indent(
                self.tree,
                space="    ",
            )

            self.tree.write(
                RC_FILE,
                encoding="utf-8",
                xml_declaration=True,
            )

            try:
                subprocess.run(
                    ["labwc", "--reconfigure"],
                    check=True,
                    timeout=10,
                    capture_output=True,
                    text=True,
                )

            except (
                OSError,
                subprocess.SubprocessError,
            ) as exc:
                QMessageBox.warning(
                    self,
                    self.tr("Saved"),
                    self.tr(
                        "Shortcuts were saved, but LabWC could not "
                        "be reconfigured: %1"
                    ).replace("%1", str(exc)),
                )
                return

            QMessageBox.information(
                self,
                self.tr("Saved"),
                self.tr(
                    "Shortcuts were saved and LabWC was reconfigured."
                ),
            )

            self.load_config()

        except (OSError, ET.ParseError, ValueError) as exc:
            QMessageBox.critical(
                self,
                self.tr("Error"),
                str(exc),
            )


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main():
    app = QApplication(sys.argv)

    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("qutaq-shortcuts")

    app.setWindowIcon(
        QIcon.fromTheme("preferences-desktop-keyboard")
    )

    translators = install_translations(app)

    try:
        window = QutaqShortcuts()

    except (OSError, ET.ParseError, ValueError) as exc:
        QMessageBox.critical(
            None,
            app.translate("QutaqShortcuts", "Configuration Error"),
            str(exc),
        )
        return 1

    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
