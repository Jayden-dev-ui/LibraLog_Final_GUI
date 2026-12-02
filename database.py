"""database.py - All SQLite code of the Library Transaction System.

DatabaseManager is the only class that writes SQL. Every statement that
receives a value uses ? placeholders (parameterized queries), never string
formatting, so typed text can never change the meaning of the SQL.
"""

import sqlite3
from contextlib import contextmanager
from datetime import date

from models import Book, Loan, LibraryError, create_member

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    book_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title            TEXT    NOT NULL COLLATE NOCASE UNIQUE,
    author           TEXT    NOT NULL,
    copies_total     INTEGER NOT NULL CHECK (copies_total >= 0),
    copies_available INTEGER NOT NULL
        CHECK (copies_available >= 0 AND copies_available <= copies_total)
);

CREATE TABLE IF NOT EXISTS members (
    member_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL COLLATE NOCASE UNIQUE,
    member_type TEXT NOT NULL CHECK (member_type IN ('Student', 'Faculty'))
);

CREATE TABLE IF NOT EXISTS loans (
    loan_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id       INTEGER NOT NULL REFERENCES books(book_id),
    member_id     INTEGER NOT NULL REFERENCES members(member_id),
    date_borrowed TEXT    NOT NULL,
    due_date      TEXT    NOT NULL,
    date_returned TEXT,
    fine          REAL    NOT NULL DEFAULT 0 CHECK (fine >= 0)
);
"""


class DatabaseManager:
    """Opens the database file and performs every create/read/update/delete."""

    def __init__(self, db_path="library.db"):
        self._db_path = db_path
        try:
            self._connection = sqlite3.connect(db_path)
            self._connection.row_factory = sqlite3.Row      # columns by name
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.executescript(SCHEMA)          # creates missing tables
        except sqlite3.Error as error:
            raise LibraryError(f"Could not open the database '{db_path}': {error}")

    def close(self):
        self._connection.close()

    # ------------------------------------------------------------------
    # Connection management: one place that commits or rolls back
    # ------------------------------------------------------------------
    @contextmanager
    def _transaction(self):
        """Commit if the block succeeds; roll back if anything goes wrong."""
        try:
            yield self._connection
            self._connection.commit()
        except sqlite3.IntegrityError as error:
            self._connection.rollback()
            raise LibraryError(self._explain_integrity_error(error)) from error
        except sqlite3.Error as error:
            self._connection.rollback()
            raise LibraryError(f"Database error: {error}") from error
        except Exception:
            self._connection.rollback()
            raise

    @staticmethod
    def _explain_integrity_error(error):
        """Turn a technical SQLite message into a sentence for the user."""
        text = str(error)
        if "books.title" in text:
            return "A book with that title already exists."
        if "members.name" in text:
            return "A member with that name already exists."
        if "FOREIGN KEY" in text:
            return ("This record is linked to loan records, "
                    "so the operation is not allowed.")
        if "CHECK" in text:
            return "A value is outside the range allowed by the database."
        return f"The data breaks a database rule: {text}"

    def _fetch_all(self, sql, params=()):
        try:
            return self._connection.execute(sql, params).fetchall()
        except sqlite3.Error as error:
            raise LibraryError(f"Database error: {error}") from error

    # ------------------------------------------------------------------
    # BOOKS: create, read, update, delete
    # ------------------------------------------------------------------
    def add_book(self, book):
        """CREATE: insert a Book and store its new id on the object."""
        with self._transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO books (title, author, copies_total, copies_available) "
                "VALUES (?, ?, ?, ?)",
                (book.title, book.author, book.copies_total, book.copies_available))
            book.book_id = cursor.lastrowid
        return book.book_id

    def get_all_books(self, search_text=""):
        """READ: all books whose title or author contains search_text."""
        pattern = f"%{search_text.strip()}%"
        rows = self._fetch_all(
            "SELECT * FROM books WHERE title LIKE ? OR author LIKE ? ORDER BY title",
            (pattern, pattern))
        return [self._row_to_book(row) for row in rows]

    def get_book(self, book_id):
        """READ: one Book, or None if the id does not exist."""
        rows = self._fetch_all("SELECT * FROM books WHERE book_id = ?", (book_id,))
        return self._row_to_book(rows[0]) if rows else None

    def update_book(self, book):
        """UPDATE: save the current values of a Book object."""
        with self._transaction() as connection:
            cursor = connection.execute(
                "UPDATE books SET title = ?, author = ?, copies_total = ?, "
                "copies_available = ? WHERE book_id = ?",
                (book.title, book.author, book.copies_total,
                 book.copies_available, book.book_id))
            if cursor.rowcount == 0:
                raise LibraryError("That book no longer exists.")

    def delete_book(self, book_id):
        """DELETE: remove a book (refused by SQLite if it has loan records)."""
        with self._transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM books WHERE book_id = ?", (book_id,))
            if cursor.rowcount == 0:
                raise LibraryError("That book no longer exists.")

    @staticmethod
    def _row_to_book(row):
        return Book(row["title"], row["author"], row["copies_total"],
                    row["copies_available"], row["book_id"])

    # ------------------------------------------------------------------
    # MEMBERS: create, read, delete
    # ------------------------------------------------------------------
    def add_member(self, member):
        with self._transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO members (name, member_type) VALUES (?, ?)",
                (member.name, member.MEMBER_TYPE))
            member.member_id = cursor.lastrowid
        return member.member_id

    def get_all_members(self):
        rows = self._fetch_all("SELECT * FROM members ORDER BY name")
        return [self._row_to_member(row) for row in rows]

    def get_member(self, member_id):
        rows = self._fetch_all(
            "SELECT * FROM members WHERE member_id = ?", (member_id,))
        return self._row_to_member(rows[0]) if rows else None

    def delete_member(self, member_id):
        with self._transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM members WHERE member_id = ?", (member_id,))
            if cursor.rowcount == 0:
                raise LibraryError("That member no longer exists.")

    @staticmethod
    def _row_to_member(row):
        return create_member(row["member_type"], row["name"], row["member_id"])

    # ------------------------------------------------------------------
    # LOANS: create (borrow), read, update (return)
    # ------------------------------------------------------------------
    def record_borrow(self, loan, book):
        """CREATE a loan and lower the book's copies in ONE transaction.

        If either statement fails, neither change is kept (rollback).
        """
        with self._transaction() as connection:
            cursor = connection.execute(
                "INSERT INTO loans (book_id, member_id, date_borrowed, due_date) "
                "VALUES (?, ?, ?, ?)",
                (loan.book_id, loan.member_id,
                 loan.date_borrowed.isoformat(), loan.due_date.isoformat()))
            connection.execute(
                "UPDATE books SET copies_available = ? WHERE book_id = ?",
                (book.copies_available, book.book_id))
            loan.loan_id = cursor.lastrowid

    def record_return(self, loan, book):
        """UPDATE the loan (date and fine) and restore the copy, atomically."""
        with self._transaction() as connection:
            connection.execute(
                "UPDATE loans SET date_returned = ?, fine = ? WHERE loan_id = ?",
                (loan.date_returned.isoformat(), loan.fine, loan.loan_id))
            connection.execute(
                "UPDATE books SET copies_available = ? WHERE book_id = ?",
                (book.copies_available, book.book_id))

    def get_loan(self, loan_id):
        rows = self._fetch_all("SELECT * FROM loans WHERE loan_id = ?", (loan_id,))
        if not rows:
            return None
        row = rows[0]
        returned = row["date_returned"]
        return Loan(row["book_id"], row["member_id"],
                    date.fromisoformat(row["date_borrowed"]),
                    date.fromisoformat(row["due_date"]),
                    date.fromisoformat(returned) if returned else None,
                    row["fine"], row["loan_id"])

    def count_active_loans(self, member_id):
        rows = self._fetch_all(
            "SELECT COUNT(*) AS total FROM loans "
            "WHERE member_id = ? AND date_returned IS NULL", (member_id,))
        return rows[0]["total"]

    def get_loan_rows(self, active_only=False):
        """READ: loans joined with book titles and member names (for the table)."""
        sql = ("SELECT l.loan_id, b.title, m.name, l.date_borrowed, l.due_date, "
               "l.date_returned, l.fine "
               "FROM loans l "
               "JOIN books b ON b.book_id = l.book_id "
               "JOIN members m ON m.member_id = l.member_id ")
        if active_only:
            sql += "WHERE l.date_returned IS NULL "
        sql += "ORDER BY l.loan_id DESC"
        return self._fetch_all(sql)
