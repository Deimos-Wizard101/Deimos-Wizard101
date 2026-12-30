import json
import tomllib

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QTextEdit,
)
from PyQt6.QtGui import QGuiApplication
from src.gui.commands import GUICommand, GUICommandType

MAX_ACTIVITY = 20


def _config(endpoint, token):
    return {
        "codex": f'[mcp_servers.deimos]\nurl = "{endpoint}"\nhttp_headers = {{ Authorization = "Bearer {token}" }}',
        "claude": f'{{"mcpServers": {{"deimos": {{"type": "http", "url": "{endpoint}", "headers": {{"Authorization": "Bearer {token}"}}}}}}}}',
    }


def _validate_config(kind, text):
    if kind == "codex":
        tomllib.loads(text)
    elif kind == "claude":
        json.loads(text)
    else:
        raise ValueError(f"unknown config kind: {kind}")
    return text


def build_mcp_tab(ctx):
    tab = QWidget()
    layout = QVBoxLayout(tab)
    status = QLabel("Stopped")
    endpoint_label = QLabel("")
    port_input = QSpinBox()
    port_input.setRange(0, 65535)
    port_input.setValue(8765)
    port_input.setMaximumWidth(100)
    start_btn = QPushButton("Start")
    stop_btn = QPushButton("Stop")
    stop_btn.setEnabled(False)
    copy_codex = QPushButton("Copy Codex TOML")
    copy_claude = QPushButton("Copy Claude Code HTTP config")
    copy_codex.setEnabled(False)
    copy_claude.setEnabled(False)
    tools_label = QLabel("No tools registered")
    tools_label.setWordWrap(True)
    activity = QTextEdit()
    activity.setReadOnly(True)
    activity.setMaximumHeight(120)
    state = {"running": False, "endpoint": None, "token": None, "activity": []}

    def log(msg):
        state["activity"] = (state["activity"] + [msg])[-MAX_ACTIVITY:]
        activity.setPlainText("\n".join(state["activity"]))

    def on_update(data):
        if not isinstance(data, dict):
            return
        if data.get("status") == "running":
            state["running"] = True
            state["endpoint"], state["token"] = data.get("endpoint"), data.get("token")
            status.setText(f"Running on port {data.get('port')}")
            endpoint_label.setText(state["endpoint"] or "")
            tools_label.setText("Tools: " + ", ".join(data.get("tools") or []))
            start_btn.setEnabled(False); stop_btn.setEnabled(True)
            copy_codex.setEnabled(True); copy_claude.setEnabled(True)
            log(f"Started on {state['endpoint']}")
        elif data.get("status") == "stopped":
            state["running"] = False
            state["endpoint"] = state["token"] = None
            status.setText("Stopped"); endpoint_label.setText("")
            start_btn.setEnabled(True); stop_btn.setEnabled(False)
            copy_codex.setEnabled(False); copy_claude.setEnabled(False)
            log("Stopped")
        elif data.get("status") == "error":
            status.setText("Error"); log(f"Error: {data.get('error', 'unknown')}")
        elif "activity" in data:
            log(f"{data.get('activity')}: {data.get('tool')} ok={data.get('ok')}")

    ctx.mcp_update_callback = on_update
    ctx.mcp_tab_state = state
    start_btn.clicked.connect(lambda: ctx.send_queue.put(GUICommand(GUICommandType.MCPControl, port_input.value())))
    stop_btn.clicked.connect(lambda: ctx.send_queue.put(GUICommand(GUICommandType.MCPControl, None)))

    def copy(kind):
        if not state["running"] or not state["endpoint"] or not state["token"]:
            return
        text = _validate_config(kind, _config(state["endpoint"], state["token"])[kind])
        QGuiApplication.clipboard().setText(text)

    copy_codex.clicked.connect(lambda: copy("codex"))
    copy_claude.clicked.connect(lambda: copy("claude"))
    row = QHBoxLayout(); row.addWidget(QLabel("Port")); row.addWidget(port_input); row.addWidget(start_btn); row.addWidget(stop_btn)
    layout.addWidget(status); layout.addWidget(endpoint_label); layout.addLayout(row)
    layout.addWidget(copy_codex); layout.addWidget(copy_claude); layout.addWidget(tools_label); layout.addWidget(activity)
    return tab
