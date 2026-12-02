"""gui.py - PyQt window of the Library Transaction System.

Classes in this file (each one inherits from a PyQt class):
    BaseTab(QWidget)      shared code: tables, error dialogs, confirm box
    BooksTab(BaseTab)     add / search / update / delete books
    MembersTab(BaseTab)   add / delete members
    LoansTab(BaseTab)     borrow and return books
    MainWindow(QMainWindow)  holds the three tabs

Flow of every button:  click -> slot method -> LibraryService -> SQLite
-> refresh the tables and show a message.
"""

from datetime import date

# Works with PyQt6 and, if that is not installed, with PyQt5.
try:
    from PyQt6.QtCore import QDate, pyqtSignal
    from PyQt6.QtWidgets import (
        QAbstractItemView, QApplication, QCheckBox, QComboBox, QDateEdit,
        QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
        QMainWindow, QMessageBox, QPushButton, QSpinBox, QTabWidget,
        QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
    PYQT_VERSION = 6
except ImportError:
    from PyQt5.QtCore import QDate, pyqtSignal
    from PyQt5.QtWidgets import (
        QAbstractItemView, QApplication, QCheckBox, QComboBox, QDateEdit,
        QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
        QMainWindow, QMessageBox, QPushButton, QSpinBox, QTabWidget,
        QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)
    PYQT_VERSION = 5

from models import LibraryError


class BaseTab(QWidget):
    """Parent class of all tabs. Subclasses override refresh()."""

    changed = pyqtSignal()        # emitted after data changes, so other tabs update

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service

    def refresh(self):
        raise NotImplementedError("Each tab must define refresh().")

    # ----- shared helpers -----
    def make_table(self, headers):
        """Create a read-only table where a click selects the whole row."""
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)
        return table

    def fill_table(self, table, rows):
        """Show a list of rows (each a list of values) in the table."""
        table.blockSignals(True)               # no selection events while filling
        table.setRowCount(len(rows))
        for row_number, values in enumerate(rows):
            for column, value in enumerate(values):
                table.setItem(row_number, column, QTableWidgetItem(str(value)))
        table.clearSelection()
        table.blockSignals(False)

    def selected_id(self, table):
        """Return the id (first column) of the selected row, or raise."""
        items = table.selectedItems()
        if len(items) == 0:
            raise LibraryError("Please select a row in the table first.")
        return int(table.item(items[0].row(), 0).text())

    def report_error(self, error):
        """Expected rule/validation errors -> warning; anything else -> critical."""
        if isinstance(error, LibraryError):
            QMessageBox.warning(self, "Cannot complete the action", str(error))
        else:
            QMessageBox.critical(self, "Unexpected error",
                                 f"{type(error).__name__}: {error}")

    def confirm(self, question):
        answer = QMessageBox.question(
            self, "Please confirm", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes


class BooksTab(BaseTab):
    def __init__(self, service, parent=None):
        super().__init__(service, parent)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search by title or author...")
        self.table = self.make_table(
            ["ID", "Title", "Author", "Total copies", "Available"])

        self.title_edit = QLineEdit()
        self.author_edit = QLineEdit()
        self.copies_spin = QSpinBox()
        self.copies_spin.setRange(0, 999)
        self.copies_spin.setValue(1)

        self.add_button = QPushButton("Add Book")
        self.update_button = QPushButton("Update Selected")
        self.delete_button = QPushButton("Delete Selected")
        self.clear_button = QPushButton("Clear Form")

        form_box = QGroupBox("Book details")
        form_layout = QFormLayout(form_box)
        form_layout.addRow("Title:", self.title_edit)
        form_layout.addRow("Author:", self.author_edit)
        form_layout.addRow("Total copies:", self.copies_spin)
        button_row = QHBoxLayout()
        for button in (self.add_button, self.update_button,
                       self.delete_button, self.clear_button):
            button_row.addWidget(button)
        form_layout.addRow(button_row)

        layout = QVBoxLayout(self)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.table)
        layout.addWidget(form_box)

        # signals -> slots
        self.search_edit.textChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(self.fill_form_from_selection)
        self.add_button.clicked.connect(self.add_book)
        self.update_button.clicked.connect(self.update_book)
        self.delete_button.clicked.connect(self.delete_book)
        self.clear_button.clicked.connect(self.clear_form)

    def refresh(self):
        try:
            books = self.service.list_books(self.search_edit.text())
        except Exception as error:
            self.report_error(error)
            return
        self.fill_table(self.table, [
            [b.book_id, b.title, b.author, b.copies_total, b.copies_available]
            for b in books])

    def fill_form_from_selection(self):
        items = self.table.selectedItems()
        if len(items) == 0:
            return
        row = items[0].row()
        self.title_edit.setText(self.table.item(row, 1).text())
        self.author_edit.setText(self.table.item(row, 2).text())
        self.copies_spin.setValue(int(self.table.item(row, 3).text()))

    def clear_form(self):
        self.title_edit.clear()
        self.author_edit.clear()
        self.copies_spin.setValue(1)
        self.table.clearSelection()

    def add_book(self):
        try:
            book = self.service.add_book(
                self.title_edit.text(), self.author_edit.text(),
                self.copies_spin.value())
        except Exception as error:
            self.report_error(error)
            return
        self.clear_form()
        self.changed.emit()
        QMessageBox.information(self, "Book added", f"Added: {book}")

    def update_book(self):
        try:
            book_id = self.selected_id(self.table)
            book = self.service.update_book(
                book_id, self.title_edit.text(), self.author_edit.text(),
                self.copies_spin.value())
        except Exception as error:
            self.report_error(error)
            return
        self.changed.emit()
        QMessageBox.information(self, "Book updated", f"Updated: {book}")

    def delete_book(self):
        try:
            book_id = self.selected_id(self.table)
            if not self.confirm("Delete the selected book?"):
                return
            self.service.delete_book(book_id)
        except Exception as error:
            self.report_error(error)
            return
        self.clear_form()
        self.changed.emit()


class MembersTab(BaseTab):
    def __init__(self, service, parent=None):
        super().__init__(service, parent)

        self.table = self.make_table(
            ["ID", "Name", "Type", "Loan period (days)",
             "Fine per day (PHP)", "Max active loans"])

        self.name_edit = QLineEdit()
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Student", "Faculty"])
        self.add_button = QPushButton("Add Member")
        self.delete_button = QPushButton("Delete Selected")

        form_box = QGroupBox("Member details")
        form_layout = QFormLayout(form_box)
        form_layout.addRow("Name:", self.name_edit)
        form_layout.addRow("Type:", self.type_combo)
        button_row = QHBoxLayout()
        button_row.addWidget(self.add_button)
        button_row.addWidget(self.delete_button)
        form_layout.addRow(button_row)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(form_box)

        self.add_button.clicked.connect(self.add_member)
        self.delete_button.clicked.connect(self.delete_member)

    def refresh(self):
        try:
            members = self.service.list_members()
        except Exception as error:
            self.report_error(error)
            return
        # Polymorphism: the same three method calls give different answers
        # depending on whether the object is a StudentMember or FacultyMember.
        self.fill_table(self.table, [
            [m.member_id, m.name, m.MEMBER_TYPE, m.loan_days(),
             f"{m.fine_per_day():.2f}", m.max_active_loans()]
            for m in members])

    def add_member(self):
        try:
            member = self.service.add_member(
                self.name_edit.text(), self.type_combo.currentText())
        except Exception as error:
            self.report_error(error)
            return
        self.name_edit.clear()
        self.changed.emit()
        QMessageBox.information(self, "Member added", f"Added: {member}")

    def delete_member(self):
        try:
            member_id = self.selected_id(self.table)
            if not self.confirm("Delete the selected member?"):
                return
            self.service.delete_member(member_id)
        except Exception as error:
            self.report_error(error)
            return
        self.changed.emit()


class LoansTab(BaseTab):
    def __init__(self, service, parent=None):
        super().__init__(service, parent)

        # ----- borrow section -----
        self.book_combo = QComboBox()
        self.member_combo = QComboBox()
        self.borrow_button = QPushButton("Borrow")
        borrow_box = QGroupBox("Borrow a book")
        borrow_layout = QHBoxLayout(borrow_box)
        borrow_layout.addWidget(QLabel("Book:"))
        borrow_layout.addWidget(self.book_combo, 2)
        borrow_layout.addWidget(QLabel("Member:"))
        borrow_layout.addWidget(self.member_combo, 1)
        borrow_layout.addWidget(self.borrow_button)

        # ----- loans table -----
        self.active_only_check = QCheckBox("Show active loans only")
        self.table = self.make_table(
            ["Loan ID", "Book", "Member", "Borrowed", "Due",
             "Returned", "Fine (PHP)", "Status"])

        # ----- return section -----
        self.return_date_edit = QDateEdit(QDate.currentDate())
        self.return_date_edit.setCalendarPopup(True)
        self.return_date_edit.setDisplayFormat("yyyy-MM-dd")
        self.return_button = QPushButton("Return Selected Loan")
        return_box = QGroupBox("Return a book (select a loan in the table first)")
        return_layout = QHBoxLayout(return_box)
        return_layout.addWidget(QLabel("Return date:"))
        return_layout.addWidget(self.return_date_edit)
        return_layout.addWidget(self.return_button)

        layout = QVBoxLayout(self)
        layout.addWidget(borrow_box)
        layout.addWidget(self.active_only_check)
        layout.addWidget(self.table)
        layout.addWidget(return_box)

        self.borrow_button.clicked.connect(self.borrow_clicked)
        self.return_button.clicked.connect(self.return_clicked)
        self.active_only_check.toggled.connect(self.refresh)

    def refresh(self):
        try:
            books = self.service.list_available_books()
            members = self.service.list_members()
            loans = self.service.list_loans(self.active_only_check.isChecked())
        except Exception as error:
            self.report_error(error)
            return

        self.book_combo.clear()
        for book in books:
            self.book_combo.addItem(
                f"{book.title} ({book.copies_available} available)", book.book_id)
        self.member_combo.clear()
        for member in members:
            self.member_combo.addItem(str(member), member.member_id)

        today = date.today().isoformat()
        rows = []
        for loan in loans:
            returned = loan["date_returned"]
            if returned:
                status = "Returned"
            elif loan["due_date"] < today:
                status = "Overdue"
            else:
                status = "Active"
            rows.append([loan["loan_id"], loan["title"], loan["name"],
                         loan["date_borrowed"], loan["due_date"],
                         returned or "-", f"{loan['fine']:.2f}", status])
        self.fill_table(self.table, rows)

    def borrow_clicked(self):
        try:
            book_id = self.book_combo.currentData()
            member_id = self.member_combo.currentData()
            if book_id is None:
                raise LibraryError("There is no available book to borrow.")
            if member_id is None:
                raise LibraryError("Please add a member first.")
            loan = self.service.borrow_book(book_id, member_id)
        except Exception as error:
            self.report_error(error)
            return
        self.changed.emit()
        QMessageBox.information(
            self, "Book borrowed", f"Borrowed. Due date: {loan.due_date.isoformat()}")

    def return_clicked(self):
        try:
            loan_id = self.selected_id(self.table)
            text = self.return_date_edit.date().toString("yyyy-MM-dd")
            loan = self.service.return_book(loan_id, date.fromisoformat(text))
        except Exception as error:
            self.report_error(error)
            return
        self.changed.emit()
        if loan.fine > 0:
            QMessageBox.warning(self, "Overdue book",
                                f"Returned late. Fine: PHP {loan.fine:.2f}")
        else:
            QMessageBox.information(self, "Book returned",
                                    "Returned on time. No fine.")


class MainWindow(QMainWindow):
    """The window. It owns the tabs and refreshes them all when data changes."""

    def __init__(self, service):
        super().__init__()
        self.setWindowTitle("Library Transaction System")
        self.resize(1000, 640)

        self.books_tab = BooksTab(service)
        self.members_tab = MembersTab(service)
        self.loans_tab = LoansTab(service)
        self.tab_list = [self.books_tab, self.members_tab, self.loans_tab]

        self.tabs = QTabWidget()
        self.tabs.addTab(self.books_tab, "Books")
        self.tabs.addTab(self.members_tab, "Members")
        self.tabs.addTab(self.loans_tab, "Borrow / Return")
        self.setCentralWidget(self.tabs)

        for tab in self.tab_list:
            tab.changed.connect(self.refresh_all)       # custom signal -> slot
        self.statusBar().showMessage(f"Ready (PyQt{PYQT_VERSION})")
        self.refresh_all()

    def refresh_all(self):
        for tab in self.tab_list:
            tab.refresh()
