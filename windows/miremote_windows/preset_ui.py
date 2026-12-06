"""PresetLibrarySheet port: categories, preview, fill/replace and undo."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QScrollArea,QWidget,QFrame,QComboBox,QMenu,QTabBar,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QMessageBox
from .config import LABELS,describe
from .presets import catalog,CATEGORIES,changes,target_name


class PresetLibraryDialog(QDialog):
    def __init__(self,main):
        super().__init__(main)
        self.main=main
        self.setWindowTitle("预设库")
        self.resize(800,720)
        self.previews=[]
        self.category_ids=["all",*CATEGORIES]
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,20,20,20)
        header=QHBoxLayout()
        title=QLabel("预设库")
        title.setObjectName("pageTitle")
        header.addWidget(title,1)
        header.addWidget(QLabel(f"Mac 原项目 · {len(catalog())} 项"))
        layout.addLayout(header)
        self.tabs=QTabBar()
        self.tabs.setExpanding(True)
        for name in ("全部",*CATEGORIES.values()):
            self.tabs.addTab(name)
        layout.addWidget(self.tabs)
        self.message=QLabel("仅填空位会保留已有绑定；Mac 专用应用模板需先选择 Windows 目标。")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll,1)
        bottom=QHBoxLayout()
        self.undo=QPushButton("撤销本次套用")
        self.undo.setEnabled(main.preset_undo is not None)
        self.undo.clicked.connect(self.undo_apply)
        bottom.addWidget(self.undo)
        bottom.addStretch()
        close=QPushButton("完成")
        close.clicked.connect(self.accept)
        bottom.addWidget(close)
        layout.addLayout(bottom)
        self.tabs.currentChanged.connect(self.render)
        self.render()

    def render(self,*_):
        self.previews=[]
        container=QWidget()
        layout=QVBoxLayout(container)
        layout.setContentsMargins(0,10,4,10)
        layout.setSpacing(12)
        category=self.category_ids[self.tabs.currentIndex()]
        for name,label in CATEGORIES.items():
            presets=[p for p in catalog() if p["category"]==name]
            if category not in {"all",name}:
                continue
            heading=QLabel(f"{label}  ·  {len(presets)} 项")
            heading.setObjectName("groupTitle")
            layout.addWidget(heading)
            for p in presets:
                layout.addWidget(self.card(p))
        layout.addStretch()
        previous=self.scroll.takeWidget()
        if previous:
            previous.deleteLater()
        self.scroll.setWidget(container)

    def card(self,preset):
        card=QFrame()
        card.setObjectName("settingsCard")
        layout=QVBoxLayout(card)
        layout.setContentsMargins(14,12,14,12)
        header=QHBoxLayout()
        title=QLabel(preset["displayName"])
        title.setStyleSheet("font-weight:600")
        header.addWidget(title,1)
        preview=QPushButton("预览")
        preview.setCheckable(True)
        header.addWidget(preview)
        apply_button=QPushButton("应用")
        header.addWidget(apply_button)
        layout.addLayout(header)
        target=QComboBox()
        target.setEditable(True)
        if preset["bundleID"] is None:
            target.addItem("全局默认","global")
            target.setEnabled(False)
        else:
            targets=list(dict.fromkeys([*preset["targets"],*[p for p in self.main.config["profiles"] if p!="global"]]))
            for name in targets:
                target.addItem(name,name)
            if preset["macOnly"]:
                target.setCurrentIndex(-1)
                target.lineEdit().setPlaceholderText("请选择 Windows 目标应用 .exe")
        hint=QLabel("Mac 专用来源模板 · 选择 Windows 应用后套用适配规则" if preset["macOnly"] else "功能模式 · 适用于所有 App" if preset["bundleID"] is None else "建议应用到："+" / ".join(preset["targets"]))
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        if preset["bundleID"] is not None:
            target_row=QHBoxLayout()
            target_row.addWidget(QLabel("应用到"))
            target_row.addWidget(target,1)
            layout.addLayout(target_row)
        note=QLabel(preset["windowsNote"])
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        original=QPushButton("Mac 原预设说明")
        original.setObjectName("link")
        original.setCheckable(True)
        original_note=QLabel(preset["note"])
        original_note.setObjectName("muted")
        original_note.setWordWrap(True)
        original_note.hide()
        original.toggled.connect(original_note.setVisible)
        layout.addWidget(original)
        layout.addWidget(original_note)
        table=QTableWidget(0,4)
        table.setHorizontalHeaderLabels(["按键","动作位","当前","预设"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.hide()
        layout.addWidget(table)
        def selected_target():
            return "global" if preset["bundleID"] is None else target.currentText().strip()
        def refresh_preview():
            if not preview.isChecked():
                table.hide()
                return
            try:
                rows=changes(self.main.config,preset["id"],selected_target())
            except ValueError:
                self.message.setText("请先选择或输入 Windows 目标应用，再预览或套用。")
                return
            table.setRowCount(len(rows))
            slots={"tap":"短按","hold":"长按","double":"双击","layers.1":"快捷控制模式","layers.2":"App 控制模式","layers.3":"App 导航模式"}
            for i,(key,slot,current,value,conflict) in enumerate(rows):
                for j,text in enumerate((LABELS[key],slots.get(slot,slot),describe(current) if current else "—",describe(value))):
                    item=QTableWidgetItem(text)
                    if conflict:
                        item.setBackground(QColor("#fff3d6"))
                    item.setToolTip(text)
                    table.setItem(i,j,item)
                table.setRowHeight(i,32)
            table.setFixedHeight(min(360,36+len(rows)*32))
            table.show()
        def toggled(checked):
            preview.setText("收起" if checked else "预览")
            refresh_preview()
        preview.toggled.connect(toggled)
        target.currentTextChanged.connect(refresh_preview)
        self.previews.append(refresh_preview)
        menu=QMenu(apply_button)
        for label,force in (("仅填空位（推荐，保护已有绑定）",False),("全部覆盖（预设优先）",True)):
            command=menu.addAction(label)
            def apply_preset(checked=False,force=force):
                try:
                    self.main.apply_preset(preset["id"],selected_target(),force)
                    self.message.setText("已套用："+preset["displayName"]+" · "+("预设优先" if force else "保留已有绑定"))
                    self.undo.setEnabled(True)
                    for refresh in self.previews:
                        refresh()
                except ValueError as e:
                    QMessageBox.warning(self,"尚未套用",str(e))
            command.triggered.connect(apply_preset)
        apply_button.setMenu(menu)
        return card

    def undo_apply(self):
        self.main.undo_preset()
        self.undo.setEnabled(False)
        self.message.setText("已撤销本次套用")
        for refresh in self.previews:
            refresh()
