"""test_library.py - Automated tests for models, database and service.

Run from this folder:  python -m unittest -v
Each test uses a fresh temporary database file, so tests never affect each other.
"""

import os
import tempfile
import unittest
from datetime import date, timedelta

from database import DatabaseManager
from models import (Book, FacultyMember, LibraryError, Loan, Member,
                    StudentMember, create_member)
from service import LibraryService


class TempDatabaseTestCase(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.folder.name, "test.db")
        self.db = DatabaseManager(self.path)
        self.service = LibraryService(self.db)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()


class TestModels(unittest.TestCase):
    def test_new_book_starts_fully_available(self):
        book = Book("Clean Code", "Robert Martin", 3)
        self.assertEqual((book.copies_total, book.copies_available), (3, 3))

    def test_empty_title_is_rejected(self):
        with self.assertRaises(LibraryError):
            Book("   ", "Author", 1)

    def test_available_copies_cannot_be_set_directly(self):
        book = Book("A", "B", 2)
        with self.assertRaises(AttributeError):
            book.copies_available = 99

    def test_borrow_and_return_copy(self):
        book = Book("A", "B", 1)
        book.borrow_copy()
        self.assertEqual(book.copies_available, 0)
        with self.assertRaises(LibraryError):
            book.borrow_copy()
        book.return_copy()
        with self.assertRaises(LibraryError):
            book.return_copy()

    def test_total_cannot_drop_below_borrowed(self):
        book = Book("A", "B", 3)
        book.borrow_copy()
        book.borrow_copy()
        with self.assertRaises(LibraryError):
            book.set_total_copies(1)
        book.set_total_copies(5)
        self.assertEqual(book.copies_available, 3)

    def test_polymorphism_student_vs_faculty(self):
        student, faculty = StudentMember("S"), FacultyMember("F")
        self.assertEqual((student.loan_days(), faculty.loan_days()), (7, 14))
        self.assertEqual(student.compute_fine(3), 15.0)
        self.assertEqual(faculty.compute_fine(3), 6.0)
        self.assertEqual(student.compute_fine(0), 0.0)
        self.assertEqual(student.compute_fine(-2), 0.0)

    def test_base_member_requires_subclass_rules(self):
        with self.assertRaises(NotImplementedError):
            Member("X").loan_days()

    def test_factory_and_unknown_type(self):
        self.assertIsInstance(create_member("Faculty", "F"), FacultyMember)
        with self.assertRaises(LibraryError):
            create_member("Visitor", "V")


class TestDatabase(TempDatabaseTestCase):
    def test_foreign_keys_are_enabled(self):
        row = self.db._connection.execute("PRAGMA foreign_keys").fetchone()
        self.assertEqual(row[0], 1)

    def test_add_and_read_book(self):
        book = self.service.add_book("Clean Code", "Robert Martin", 2)
        loaded = self.db.get_book(book.book_id)
        self.assertEqual((loaded.title, loaded.copies_total), ("Clean Code", 2))

    def test_duplicate_title_ignores_letter_case(self):
        self.service.add_book("Clean Code", "A", 1)
        with self.assertRaises(LibraryError) as context:
            self.service.add_book("CLEAN CODE", "B", 1)
        self.assertIn("already exists", str(context.exception))

    def test_search_is_parameterized(self):
        self.service.add_book("Clean Code", "Robert Martin", 1)
        self.assertEqual(len(self.service.list_books("clean")), 1)
        self.assertEqual(len(self.service.list_books("martin")), 1)
        self.assertEqual(self.service.list_books("'; DROP TABLE books;--"), [])
        self.assertEqual(len(self.service.list_books()), 1)   # table still exists

    def test_update_and_delete_book(self):
        book = self.service.add_book("Old", "A", 1)
        self.service.update_book(book.book_id, "New", "B", 4)
        loaded = self.db.get_book(book.book_id)
        self.assertEqual((loaded.title, loaded.author, loaded.copies_total),
                         ("New", "B", 4))
        self.service.delete_book(book.book_id)
        self.assertIsNone(self.db.get_book(book.book_id))

    def test_rollback_when_second_statement_fails(self):
        book = self.service.add_book("A", "B", 1)
        member = self.service.add_member("Sam", "Student")
        broken = self.db.get_book(book.book_id)
        broken._copies_available = 99            # test-only hack: violates CHECK
        loan = Loan(book.book_id, member.member_id,
                    date.today(), date.today() + timedelta(days=7))
        with self.assertRaises(LibraryError):
            self.db.record_borrow(loan, broken)
        self.assertEqual(self.db.get_loan_rows(), [])          # loan insert undone

    def test_data_persists_after_reopening(self):
        self.service.add_book("Persistent", "A", 2)
        self.db.close()
        self.db = DatabaseManager(self.path)
        self.assertEqual(self.db.get_all_books()[0].title, "Persistent")


class TestService(TempDatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.book = self.service.add_book("Clean Code", "Robert Martin", 2)
        self.student = self.service.add_member("Sam Student", "Student")
        self.faculty = self.service.add_member("Fay Faculty", "Faculty")

    def test_borrow_lowers_copies_and_sets_due_date(self):
        start = date(2026, 11, 1)
        loan = self.service.borrow_book(self.book.book_id, self.student.member_id, start)
        self.assertEqual(loan.due_date, date(2026, 11, 8))
        self.assertEqual(self.db.get_book(self.book.book_id).copies_available, 1)

    def test_faculty_gets_longer_loan(self):
        start = date(2026, 11, 1)
        loan = self.service.borrow_book(self.book.book_id, self.faculty.member_id, start)
        self.assertEqual(loan.due_date, date(2026, 11, 15))

    def test_borrow_fails_when_no_copies(self):
        empty = self.service.add_book("Digital Logic", "A", 0)
        with self.assertRaises(LibraryError) as context:
            self.service.borrow_book(empty.book_id, self.student.member_id)
        self.assertIn("No copies", str(context.exception))

    def test_student_loan_limit_is_three(self):
        many = self.service.add_book("Many", "A", 10)
        for _ in range(3):
            self.service.borrow_book(many.book_id, self.student.member_id)
        with self.assertRaises(LibraryError) as context:
            self.service.borrow_book(many.book_id, self.student.member_id)
        self.assertIn("3 active loans", str(context.exception))

    def test_return_on_due_date_has_no_fine(self):
        start = date(2026, 11, 1)
        loan = self.service.borrow_book(self.book.book_id, self.student.member_id, start)
        done = self.service.return_book(loan.loan_id, date(2026, 11, 8))
        self.assertEqual(done.fine, 0.0)
        self.assertEqual(self.db.get_book(self.book.book_id).copies_available, 2)

    def test_one_day_late_fine_student_and_faculty(self):
        start = date(2026, 11, 1)
        s_loan = self.service.borrow_book(self.book.book_id, self.student.member_id, start)
        f_loan = self.service.borrow_book(self.book.book_id, self.faculty.member_id, start)
        self.assertEqual(self.service.return_book(s_loan.loan_id, date(2026, 11, 9)).fine, 5.0)
        self.assertEqual(self.service.return_book(f_loan.loan_id, date(2026, 11, 16)).fine, 2.0)

    def test_return_errors(self):
        start = date(2026, 11, 10)
        loan = self.service.borrow_book(self.book.book_id, self.student.member_id, start)
        with self.assertRaises(LibraryError):
            self.service.return_book(loan.loan_id, date(2026, 11, 9))   # before borrow
        self.service.return_book(loan.loan_id, date(2026, 11, 11))
        with self.assertRaises(LibraryError):
            self.service.return_book(loan.loan_id, date(2026, 11, 12))  # twice
        with self.assertRaises(LibraryError):
            self.service.return_book(9999)                              # unknown id

    def test_cannot_delete_book_or_member_with_loans(self):
        self.service.borrow_book(self.book.book_id, self.student.member_id)
        with self.assertRaises(LibraryError) as book_error:
            self.service.delete_book(self.book.book_id)
        self.assertIn("linked to loan records", str(book_error.exception))
        with self.assertRaises(LibraryError):
            self.service.delete_member(self.student.member_id)

    def test_total_copies_cannot_drop_below_borrowed(self):
        self.service.borrow_book(self.book.book_id, self.student.member_id)
        self.service.borrow_book(self.book.book_id, self.faculty.member_id)
        with self.assertRaises(LibraryError):
            self.service.update_book(self.book.book_id, "Clean Code", "Robert Martin", 1)

    def test_active_only_filter(self):
        loan = self.service.borrow_book(self.book.book_id, self.student.member_id)
        self.service.borrow_book(self.book.book_id, self.faculty.member_id)
        self.service.return_book(loan.loan_id)
        self.assertEqual(len(self.service.list_loans()), 2)
        self.assertEqual(len(self.service.list_loans(active_only=True)), 1)


class TestSeed(TempDatabaseTestCase):
    def test_seed_only_fills_an_empty_database(self):
        self.assertTrue(self.service.seed_sample_data())
        self.assertEqual(len(self.service.list_books()), 5)
        self.assertEqual(len(self.service.list_members()), 2)
        self.assertFalse(self.service.seed_sample_data())
        self.assertEqual(len(self.service.list_books()), 5)


if __name__ == "__main__":
    unittest.main()
