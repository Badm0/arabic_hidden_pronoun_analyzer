from __future__ import annotations

import bootstrap  # first run: installs everything automatically

bootstrap.ensure()

import csv
import sys
from typing import List

from nlp_ensemble import HiddenPronounAnalyzer, Row

TABLE_HEADERS = ["الكلمة", "نوع الفعل", "المرفوع", "حالته", "الفاعل / نائبه / اسم الناسخ", "الثقة"]


def is_analyzed(r: Row) -> bool:
    return r.subject_status not in ("", "لا فعل")


def subject_text(r: Row) -> str:
    if not is_analyzed(r):
        return ""
    if r.subject_status == "ظاهر":
        return f"اسم ظاهر: {r.explicit_subject}"
    if r.subject_status == "متصل":
        return f"ضمير متصل: {r.attached_subject}"
    return f"مستتر {r.hidden_type} تقديره ({r.pronoun})"


def row_cells(r: Row) -> List[str]:
    if not is_analyzed(r):
        return [r.word, "—", "", "", "", ""]
    return [r.word, f"{r.verb_type}", r.subject_role, r.subject_status, subject_text(r), f"{r.confidence:.2f}"]


def explain(r: Row) -> str:
    if not is_analyzed(r):
        return f"{r.word}: ليست فعلاً." + ("\n" + "\n".join(r.reasons) if r.reasons else "")
    lines = [r.irab]
    if r.subject_irab:
        lines.append(r.subject_irab)
    if r.antecedent:
        lines.append(f"مرجع الضمير المستتر: {r.antecedent}")
    if r.suffix_note:
        lines.append(f"ملاحظة: {r.suffix_note}")
    if r.reasons:
        lines.append("لماذا؟ " + " — ".join(r.reasons))
    if r.alternatives:
        lines.append("احتمالات أخرى بلا تشكيل: " + " | ".join(r.alternatives))
    return "\n".join(lines)


def run_cli() -> None:
    print("أدخل نصاً عربياً في سطر واحد:")
    try:
        text = input().strip()
    except EOFError:
        text = ""
    analyzer = HiddenPronounAnalyzer()
    if not analyzer.available():
        print("خطأ: لم يتم العثور على camel-tools.")
        return
    for r in analyzer.analyze(text):
        if is_analyzed(r):
            print(explain(r))
            print("-" * 60)


def run_gui() -> None:
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets
    except Exception:
        run_cli()
        return

    class Window(QtWidgets.QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("محلل الفاعل والضمائر المستترة")
            self.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
            self.resize(1000, 650)
            self.analyzer = HiddenPronounAnalyzer()
            self.rows: List[Row] = []

            central = QtWidgets.QWidget()
            self.setCentralWidget(central)
            self.text = QtWidgets.QTextEdit()
            self.text.setPlaceholderText("أدخل نصاً عربياً: آية / بيت شعر / جملة ... (التشكيل يرفع الدقة)")
            self.text.setMaximumHeight(110)
            self.btn = QtWidgets.QPushButton("تحليل")
            self.btn_save = QtWidgets.QPushButton("حفظ CSV")
            self.table = QtWidgets.QTableWidget(0, len(TABLE_HEADERS))
            self.table.setHorizontalHeaderLabels(TABLE_HEADERS)
            self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
            self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            self.details = QtWidgets.QTextEdit()
            self.details.setReadOnly(True)
            self.details.setPlaceholderText("اضغط على أي صف لعرض الإعراب وسبب التحليل")

            buttons = QtWidgets.QHBoxLayout()
            buttons.addWidget(self.btn)
            buttons.addWidget(self.btn_save)
            layout = QtWidgets.QVBoxLayout(central)
            layout.addWidget(self.text)
            layout.addLayout(buttons)
            layout.addWidget(self.table, 3)
            layout.addWidget(self.details, 2)

            self.btn.clicked.connect(self.on_analyze)
            self.btn_save.clicked.connect(self.on_save_csv)
            self.table.currentCellChanged.connect(lambda row, *_: self.show_details(row))

        def on_analyze(self) -> None:
            t = self.text.toPlainText().strip()
            if not t:
                QtWidgets.QMessageBox.information(self, "تنبيه", "الرجاء إدخال نص")
                return
            if not self.analyzer.available():
                QtWidgets.QMessageBox.critical(self, "خطأ", "الرجاء تثبيت camel-tools (شغّل setup_windows.bat)")
                return
            self.rows = self.analyzer.analyze(t)
            self.populate()

        def populate(self) -> None:
            colors = {"مستتر": "#0f7a33", "متصل": "#6d28d9", "ظاهر": "#9a5a00"}
            self.table.setRowCount(0)
            for r in self.rows:
                i = self.table.rowCount()
                self.table.insertRow(i)
                for c, val in enumerate(row_cells(r)):
                    item = QtWidgets.QTableWidgetItem(val)
                    if c == 4 and r.subject_status in colors:
                        item.setForeground(QtGui.QBrush(QtGui.QColor(colors[r.subject_status])))
                    self.table.setItem(i, c, item)
            self.details.clear()

        def show_details(self, row: int) -> None:
            if 0 <= row < len(self.rows):
                self.details.setPlainText(explain(self.rows[row]))

        def on_save_csv(self) -> None:
            if not self.rows:
                return
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "حفظ CSV", "results.csv", "CSV Files (*.csv)")
            if not path:
                return
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(TABLE_HEADERS + ["الإعراب"])
                for r in self.rows:
                    w.writerow(row_cells(r) + [" ".join(x for x in (r.irab, r.subject_irab) if x)])
            QtWidgets.QMessageBox.information(self, "تم", "تم حفظ الملف")

    app = QtWidgets.QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    if "--cli" in sys.argv:
        run_cli()
    else:
        run_gui()
