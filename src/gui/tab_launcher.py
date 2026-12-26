import sys
import os
import subprocess

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QLineEdit, QListWidget, QListWidgetItem, QDialog,
    QSizePolicy, QFileDialog, QMessageBox,
)
from PyQt6.QtCore import Qt, QSize

from src import game_mode, wine_debugging
from src.game_install import find_game_install, configure_game_install, configure_pirate_game
from piratepacer.install import find_pirate_install, configure_pirate_install
from src.gui.commands import GUICommand, GUICommandType
from src.gui.helpers import (
    centered_label, launcher_icon_btn, launcher_small_icon_btn,
    spinning_loader_widget,
)


def build_launcher_tab(ctx):
    tab = QWidget()
    launcher_layout = QVBoxLayout(tab)
    launcher_layout.setContentsMargins(4, 4, 4, 4)
    launcher_layout.setSpacing(4)

    tl = ctx.tl
    send_queue = ctx.send_queue
    svgs = ctx.svgs

    # Amber-tinted warning icon for accounts that fail validation.
    _warning_svg = svgs['triangle-alert'].replace(ctx.stroke_color, '#E0A100')

    _hover_rgba = "rgba(255,255,255,15)" if ctx.theme in ('black', 'dark') else "rgba(0,0,0,15)"
    _launcher_list_style = (
        "QListWidget::item {"
        "  background: transparent;"
        "  border-radius: 4px;"
        "  padding: 2px;"
        "  margin: 1px 2px;"
        "}"
        "QListWidget::item:hover {"
        f"  background-color: {_hover_rgba};"
        "}"
        "QListWidget::item:disabled {"
        "  background: transparent;"
        "}"
        "QScrollBar:vertical { width: 6px; background: transparent; }"
        "QScrollBar::handle:vertical { background: rgba(255,255,255,40); border-radius: 3px; min-height: 20px; }"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
        "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
    )

    # --- Two-column layout ---
    columns_layout = QHBoxLayout()

    # ===== Left column: Saved Accounts =====
    left_col = QVBoxLayout()
    left_col.setSpacing(2)

    acct_header = QHBoxLayout()
    acct_header.addWidget(centered_label(tl('saved_accounts')), 1)
    left_col.addLayout(acct_header)

    account_list = QListWidget()
    account_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
    account_list.setDefaultDropAction(Qt.DropAction.MoveAction)
    account_list.setStyleSheet(_launcher_list_style)
    ctx.widget_tags['AccountList'] = account_list

    def _on_account_rows_moved(*_args):
        nicknames = [account_list.item(i).data(Qt.ItemDataRole.UserRole)
                     for i in range(account_list.count())]
        if nicknames:
            send_queue.put(GUICommand(GUICommandType.ReorderAccounts, nicknames))

    account_list.model().rowsMoved.connect(_on_account_rows_moved)
    left_col.addWidget(account_list, 1)

    columns_layout.addLayout(left_col, 1)

    # ===== Right column: Hooked Clients =====
    right_col = QVBoxLayout()
    right_col.setSpacing(2)

    hooked_header = QHBoxLayout()
    hooked_header.addWidget(centered_label(tl('hooked_clients')), 1)
    right_col.addLayout(hooked_header)

    hooked_clients_list = QListWidget()
    hooked_clients_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
    hooked_clients_list.setDefaultDropAction(Qt.DropAction.MoveAction)
    hooked_clients_list.setStyleSheet(_launcher_list_style)
    ctx.widget_tags['HookedClientsList'] = hooked_clients_list
    right_col.addWidget(hooked_clients_list, 1)

    _hooking_handles = set()
    _last_hooked_data = {}

    columns_layout.addLayout(right_col, 1)
    launcher_layout.addLayout(columns_layout, 1)

    # --- Account dialog and helpers ---
    def _show_account_dialog(nickname: str = None, steam: bool = False):
        """Create a new account or edit an existing one's settings.

        In edit mode the nickname (and stored credentials) are left untouched —
        only the per-account options are collected.
        """
        editing = nickname is not None
        dlg = QDialog(ctx.window)
        dlg.setWindowTitle(tl('update_account') if editing else tl('add_account'))
        dlg.setModal(True)
        dlg_layout = QVBoxLayout(dlg)

        dlg_layout.addWidget(QLabel(tl('nickname')))
        nick_input = None
        if editing:
            dlg_layout.addWidget(QLabel(nickname))
        else:
            nick_input = QLineEdit()
            nick_input.setPlaceholderText(tl('nickname'))
            dlg_layout.addWidget(nick_input)

        # Off Windows there is no CredUI dialog to collect credentials, so the
        # fields are gathered here and handed to wizlaunch.save_account, which
        # stores them in the OS keyring.
        user_input = pass_input = None
        if not editing and sys.platform != "win32":
            dlg_layout.addWidget(QLabel(tl('username')))
            user_input = QLineEdit()
            dlg_layout.addWidget(user_input)
            dlg_layout.addWidget(QLabel(tl('password')))
            pass_input = QLineEdit()
            pass_input.setEchoMode(QLineEdit.EchoMode.Password)
            dlg_layout.addWidget(pass_input)

        steam_cb = QCheckBox(tl('steam_mode'))
        steam_cb.setChecked(bool(steam))
        dlg_layout.addWidget(steam_cb)

        save_btn = QPushButton(tl('save_account'))
        save_btn.setStyleSheet(ctx.btn_style)
        def _on_save():
            steam_val = steam_cb.isChecked()
            if editing:
                send_queue.put(GUICommand(GUICommandType.UpdateAccount, (nickname, steam_val)))
                dlg.accept()
            else:
                nick = nick_input.text().strip()
                creds = None
                if user_input is not None:
                    creds = (user_input.text(), pass_input.text())
                    if not all(creds):
                        return
                if nick:
                    send_queue.put(
                        GUICommand(GUICommandType.SaveAccount, (nick, steam_val, creds))
                    )
                    dlg.accept()
        save_btn.clicked.connect(_on_save)
        dlg_layout.addWidget(save_btn)

        dlg.adjustSize()
        dlg.exec()

    _dim_text = ("color: rgba(255,255,255,80);" if ctx.theme in ('black', 'dark')
                 else "color: rgba(0,0,0,80);")

    def _show_account_state(nickname, cb, lbl):
        """Accounts in use can't be launched again. One in the other game says so, since
        it isn't in this game's client list."""
        active = _last_hooked_data.get('active_accounts', {}).get(nickname)
        elsewhere = active is not None and active['game'] != ctx.game
        text = nickname
        if elsewhere:
            where = game_mode.GAMES[active['game']]
            text += f" ({where} - {active['title']})" if active['title'] else f" ({where})"
        lbl.setText(text)
        managed = nickname in ctx.widget_tags.get('managed_accounts', set())
        remember = ctx.settings and ctx.settings.get_setting('remember_chosen_clients')
        blocked = elsewhere or (managed and not remember)
        cb.setEnabled(not blocked)
        if blocked:
            cb.setChecked(False)
        lbl.setStyleSheet(_dim_text if blocked else "")
        lbl.setToolTip(tl('already_active') if blocked else "")

    def _build_account_item_widget(nickname: str, error: str = None, steam: bool = None):
        row = QWidget(account_list)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(2, 0, 2, 0)
        row_layout.setSpacing(4)

        cb = QCheckBox()
        row_layout.addWidget(cb)

        lbl = QLabel(nickname)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row_layout.addWidget(lbl, 1)

        _show_account_state(nickname, cb, lbl)

        # Validation warning: hovering shows the wizlaunch error; clicking opens
        # the update dialog (pre-filled, never re-prompting for credentials).
        if error:
            def _edit_this():
                _show_account_dialog(nickname=nickname, steam=bool(steam))
            warn_btn = launcher_small_icon_btn(ctx, _warning_svg, error, _edit_this)
            row_layout.addWidget(warn_btn)

        def _window_config():
            from src.gui.window_config_dialog import show_window_config_dialog
            show_window_config_dialog(ctx, nickname)
        proportions_btn = launcher_small_icon_btn(
            ctx, svgs['proportions'], tl('window_config_tooltip'), _window_config)
        row_layout.addWidget(proportions_btn)

        def _delete_this():
            send_queue.put(GUICommand(GUICommandType.DeleteAccount, nickname))
        trash_btn = launcher_small_icon_btn(ctx, svgs['trash'], tl('remove_account'), _delete_this)
        row_layout.addWidget(trash_btn)

        return row

    def _populate_account_list(accounts: list):
        account_list.setUpdatesEnabled(False)
        account_list.clear()
        for entry in accounts:
            # Accept either a bare nickname string or an enriched dict carrying
            # validation info (so older senders keep working).
            if isinstance(entry, dict):
                nick = entry.get('nick')
                error = entry.get('error')
                steam = entry.get('steam')
            else:
                nick, error, steam = entry, None, None
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 28))
            item.setData(Qt.ItemDataRole.UserRole, nick)
            row_widget = _build_account_item_widget(nick, error=error, steam=steam)
            account_list.addItem(item)
            account_list.setItemWidget(item, row_widget)
        account_list.setUpdatesEnabled(True)

    def _refresh_account_eligibility():
        for i in range(account_list.count()):
            item = account_list.item(i)
            w = account_list.itemWidget(item)
            if w:
                _show_account_state(item.data(Qt.ItemDataRole.UserRole),
                                    w.findChild(QCheckBox), w.findChild(QLabel))

    def _build_hooked_client_widget(info: dict):
        row = QWidget(hooked_clients_list)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(2, 0, 2, 0)
        row_layout.setSpacing(4)

        title = info['title']
        nick = info.get('account_nick')
        display = f"{title} ({nick})" if nick else title
        lbl = QLabel(display)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row_layout.addWidget(lbl, 1)

        handle = info['handle']
        def _kill_this():
            send_queue.put(GUICommand(GUICommandType.KillClient, handle))
        kill_btn = launcher_small_icon_btn(ctx, svgs['kill_client'], tl('kill_client'), _kill_this)
        row_layout.addWidget(kill_btn)

        if nick:
            def _relaunch_this():
                send_queue.put(GUICommand(GUICommandType.RelaunchClient, (handle, nick)))
            relaunch_btn = launcher_small_icon_btn(ctx, svgs['relaunch'], tl('relaunch_client'), _relaunch_this)
            row_layout.addWidget(relaunch_btn)

        def _eject_this():
            send_queue.put(GUICommand(GUICommandType.UnhookClient, handle))
        eject_btn = launcher_small_icon_btn(ctx, svgs['eject'], tl('unhook_client'), _eject_this)
        row_layout.addWidget(eject_btn)

        return row

    def _build_unmanaged_client_widget(handle: int):
        row = QWidget(hooked_clients_list)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(2, 0, 2, 0)
        row_layout.setSpacing(4)

        lbl = QLabel(f"{game_mode.GAMES[ctx.game]} ({handle})")
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lbl.setStyleSheet("color: rgba(255,255,255,120);" if ctx.theme in ('black', 'dark') else "color: rgba(0,0,0,120);")
        row_layout.addWidget(lbl, 1)

        def _kill_this():
            send_queue.put(GUICommand(GUICommandType.KillClient, handle))
        kill_btn = launcher_small_icon_btn(ctx, svgs['kill_client'], tl('kill_client'), _kill_this)
        row_layout.addWidget(kill_btn)

        def _hook_this():
            _hooking_handles.add(handle)
            _rebuild_hooked_clients_list()
            send_queue.put(GUICommand(GUICommandType.HookClient, handle))
        hook_btn = launcher_small_icon_btn(ctx, svgs['hook'], tl('hook_client'), _hook_this)
        row_layout.addWidget(hook_btn)

        return row

    def _build_hooking_client_widget(handle: int, nick: str = None, status_text: str = None):
        row = QWidget(hooked_clients_list)
        row.setStyleSheet("background: transparent;")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(2, 0, 2, 0)
        row_layout.setSpacing(4)

        _dim = "color: rgba(255,255,255,120);" if ctx.theme in ('black', 'dark') else "color: rgba(0,0,0,120);"
        display = nick if nick else f"{game_mode.GAMES[ctx.game]} ({handle})"
        lbl = QLabel(display)
        lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lbl.setStyleSheet(_dim)
        row_layout.addWidget(lbl, 1)

        # Stage text (Verifying / Patching / Launching / Hooking) next to the spinner.
        # A little right padding gives the spinner some breathing room from the text.
        if status_text:
            status_lbl = QLabel(status_text)
            status_lbl.setStyleSheet(_dim + " padding-right: 4px;")
            row_layout.addWidget(status_lbl)

        row_layout.addWidget(spinning_loader_widget(ctx))

        return row

    def _rebuild_hooked_clients_list():
        hooked_clients_list.setUpdatesEnabled(False)
        hooked_clients_list.clear()
        hooked = [info for info in _last_hooked_data.get('hooked', []) if info['game'] == ctx.game]
        unmanaged = _last_hooked_data.get(
            'unmanaged_pirate' if ctx.game == game_mode.PIRATE else 'unmanaged', [])
        hooking_backend = set(_last_hooked_data.get('hooking', []))
        hooked_handle_set = {info['handle'] for info in hooked}

        for info in hooked:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 28))
            h = info['handle']
            if h in hooking_backend:
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                row_widget = _build_hooking_client_widget(h, info.get('account_nick'), tl('status_hooking'))
            else:
                item.setData(Qt.ItemDataRole.UserRole, h)
                row_widget = _build_hooked_client_widget(info)
            hooked_clients_list.addItem(item)
            hooked_clients_list.setItemWidget(item, row_widget)

        for h in list(_hooking_handles):
            if h in unmanaged and h not in hooked_handle_set:
                item = QListWidgetItem()
                item.setSizeHint(QSize(0, 28))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                row_widget = _build_hooking_client_widget(h, None, tl('status_hooking'))
                hooked_clients_list.addItem(item)
                hooked_clients_list.setItemWidget(item, row_widget)

        # Pre-spawn placeholders: accounts mid launch (verifying/patching/launching),
        # keyed by nickname since no window handle exists yet. They hand off to the
        # handle-keyed "hooking" spinner above once the client's window appears.
        for entry in _last_hooked_data.get('launching', []):
            if entry['game'] != ctx.game:
                continue
            nick = entry.get('nick')
            status = entry.get('status', 'launching')
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 28))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            row_widget = _build_hooking_client_widget(None, nick, tl(f'status_{status}'))
            hooked_clients_list.addItem(item)
            hooked_clients_list.setItemWidget(item, row_widget)

        remaining = [h for h in unmanaged if h not in _hooking_handles]

        if remaining:
            sep_item = QListWidgetItem()
            sep_item.setSizeHint(QSize(0, 20))
            sep_item.setFlags(Qt.ItemFlag.NoItemFlags)
            sep_widget = QWidget(hooked_clients_list)
            sep_widget.setStyleSheet("background: transparent;")
            sep_layout = QHBoxLayout(sep_widget)
            sep_layout.setContentsMargins(4, 2, 4, 2)
            sep_lbl = QLabel(tl('unmanaged_clients'))
            sep_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sep_lbl.setStyleSheet("color: rgba(255,255,255,80); font-size: 10px;" if ctx.theme in ('black', 'dark') else "color: rgba(0,0,0,80); font-size: 10px;")
            sep_layout.addWidget(sep_lbl, 1)
            hooked_clients_list.addItem(sep_item)
            hooked_clients_list.setItemWidget(sep_item, sep_widget)
            for handle in remaining:
                u_item = QListWidgetItem()
                u_item.setSizeHint(QSize(0, 28))
                u_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                u_widget = _build_unmanaged_client_widget(handle)
                hooked_clients_list.addItem(u_item)
                hooked_clients_list.setItemWidget(u_item, u_widget)
        hooked_clients_list.setUpdatesEnabled(True)

    def _on_hooked_rows_moved(*_args):
        handles = []
        for i in range(hooked_clients_list.count()):
            item = hooked_clients_list.item(i)
            handle = item.data(Qt.ItemDataRole.UserRole)
            if handle is not None:
                handles.append(handle)
        if handles:
            send_queue.put(GUICommand(GUICommandType.ReorderClients, handles))
            old_hooked = _last_hooked_data.get('hooked', [])
            handle_to_info = {info['handle']: info for info in old_hooked}
            _last_hooked_data['hooked'] = [handle_to_info[h] for h in handles if h in handle_to_info] + [
                info for info in old_hooked if info['handle'] not in handles]
            _rebuild_hooked_clients_list()

    hooked_clients_list.model().rowsMoved.connect(_on_hooked_rows_moved)

    # Launch & Login button
    def _launch_and_login():
        selected = []
        for i in range(account_list.count()):
            item = account_list.item(i)
            w = account_list.itemWidget(item)
            if w and w.findChild(QCheckBox).isChecked():
                selected.append(item.data(Qt.ItemDataRole.UserRole))
        if not selected:
            return
        if ctx.game == game_mode.PIRATE:
            command, path = GUICommandType.LaunchPirateInstance, pirate_path_input
        else:
            command, path = GUICommandType.LaunchInstance, game_path_input
        if not _confirm_game_access():
            return
        send_queue.put(GUICommand(command, (selected, path.text().strip())))

    def _game_runtime():
        """Folder of the Wine this game runs in, where macOS can lock Deimos out of it."""
        if sys.platform != 'darwin':
            return None
        pirate = ctx.game == game_mode.PIRATE
        path = (pirate_path_input if pirate else game_path_input).text().strip()
        if not path:
            return None
        try:
            (configure_pirate_game if pirate else configure_game_install)(path)
        except ValueError:
            return None
        return wine_debugging.configured_runtime()

    def _change_game_access(change, runtime):
        try:
            change(runtime)
            return True
        except PermissionError:
            QMessageBox.warning(ctx.window, tl('game_access'), tl('game_access_denied'))
            subprocess.run(['/usr/bin/open', 'x-apple.systempreferences:com.apple.preference.security?Privacy_AppBundles'])
        except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
            QMessageBox.warning(ctx.window, tl('game_access'), tl('game_access_failed').format(exc))
        return False

    def _confirm_game_access():
        """Whether the game can be launched so that Deimos can log in to it and hook it."""
        runtime = _game_runtime()
        try:
            if runtime is None or not wine_debugging.is_blocked(runtime):
                return True
        except (OSError, ValueError, subprocess.CalledProcessError):
            return True
        name = 'Pirate101' if ctx.game == game_mode.PIRATE else 'Wizard101'
        box = QMessageBox(QMessageBox.Icon.Question, tl('game_access'), tl('game_access_prompt').format(name),
                          parent=ctx.window)
        allow = box.addButton(tl('game_access_allow'), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is allow and _change_game_access(wine_debugging.enable, runtime)

    # Resolve game path: saved setting > auto-detect
    _saved_path = ctx.settings.get_setting('game_path') if ctx.settings else None
    _install = find_game_install(_saved_path)
    _resolved_path = str(configure_game_install(_install)) if _install else ""

    game_path_input = QLineEdit(_resolved_path)
    game_path_input.setReadOnly(True)
    game_path_input.setVisible(False)
    ctx.widget_tags['GamePath'] = game_path_input

    _saved_pirate_path = ctx.settings.get_setting('pirate_game_path') if ctx.settings else None
    _pirate_install = find_pirate_install(_saved_pirate_path)
    _resolved_pirate_path = str(configure_pirate_game(_pirate_install)) if _pirate_install else ""
    pirate_path_input = QLineEdit(_resolved_pirate_path)
    pirate_path_input.setReadOnly(True)
    pirate_path_input.setVisible(False)
    ctx.widget_tags['PirateGamePath'] = pirate_path_input

    def _show_settings_dialog():
        dlg = QDialog(ctx.window)
        dlg.setWindowTitle(tl('settings'))
        dlg.setModal(True)
        dlg_layout = QVBoxLayout(dlg)
        if ctx.game == game_mode.PIRATE:
            label, setting, stored = tl('pirate_game_path'), 'pirate_game_path', pirate_path_input
            configure = configure_pirate_game
        else:
            label, setting, stored = tl('game_path'), 'game_path', game_path_input
            configure = configure_game_install
        dlg_layout.addWidget(QLabel(label))
        path_row = QHBoxLayout()
        path_input = QLineEdit(stored.text())
        path_input.setReadOnly(True)
        path_row.addWidget(path_input)
        def _pick():
            path = QFileDialog.getExistingDirectory(ctx.window, label)
            if path:
                # Qt returns forward slashes even on Windows; normalize to the
                # platform's native separators before storing/handing to wizlaunch.
                try:
                    path = str(configure(path))
                except ValueError as exc:
                    QMessageBox.warning(ctx.window, label, str(exc))
                    return
                path_input.setText(path)
                stored.setText(path)
                if ctx.settings:
                    ctx.settings.set_setting(setting, path)
        path_row.addWidget(launcher_icon_btn(ctx, svgs['folder'], label, _pick))
        dlg_layout.addLayout(path_row)
        runtime = _game_runtime()
        if runtime is not None and wine_debugging.is_enabled(runtime):
            undo = QPushButton(tl('game_access_undo'))
            def _undo():
                if _change_game_access(wine_debugging.disable, runtime):
                    undo.setEnabled(False)
            undo.clicked.connect(_undo)
            dlg_layout.addWidget(undo)
        dlg.adjustSize()
        dlg.exec()

    launcher_action_row = QHBoxLayout()
    launcher_action_row.addStretch()
    launcher_action_row.addWidget(ctx.registry.action_icon_btn(svgs['add'], tl('add_account'), lambda: _show_account_dialog()))
    launcher_action_row.addWidget(ctx.registry.action_icon_btn(svgs['play'], tl('launch_login'), _launch_and_login))
    launcher_action_row.addWidget(ctx.registry.action_icon_btn(svgs['gear'], tl('settings'), _show_settings_dialog))
    launcher_action_row.addStretch()
    launcher_layout.addLayout(launcher_action_row)

    ctx.on_game_change += [_rebuild_hooked_clients_list, _refresh_account_eligibility]

    # Request account list from backend on startup
    send_queue.put(GUICommand(GUICommandType.LoadAccounts))

    # Export state for the event loop
    ctx.exports['launcher'] = {
        'populate_account_list': _populate_account_list,
        'rebuild_hooked_clients_list': _rebuild_hooked_clients_list,
        'refresh_account_eligibility': _refresh_account_eligibility,
        'hooking_handles': _hooking_handles,
        'last_hooked_data': _last_hooked_data,
        'account_list': account_list,
    }

    return tab
