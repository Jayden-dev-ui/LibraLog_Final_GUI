"""service.py - The library rules. It connects the models to the database.

The GUI talks only to LibraryService. LibraryService creates and checks the
model objects (Book, Member, Loan) and asks DatabaseManager to store them.
It contains no SQL and no PyQt code.
"""

from datetime import date, timedelta

from models import Book, Loan, LibraryError, create_member


class LibraryService:
    def __init__(self, database):
        self._db = database

    # ------------------------------------------------------------------
    # Books
    # ------------------------------------------------------------------
    def add_book(self, title, author, copies_total):
        book = Book(title, author, copies_total)      # the constructor validates
        self._db.add_book(book)
        return book

    def list_books(self, search_text=""):
        return self._db.get_all_books(search_text)

    def list_available_books(self):
        return [book for book in self._db.get_all_books() if book.is_available()]

    def update_book(self, book_id, title, author, copies_total):
        book = self._get_book(book_id)
        book.title = title                            # property setters validate
        book.author = author
        book.set_total_copies(copies_total)           # keeps borrowed copies safe
        self._db.update_book(book)
        return book

    def delete_book(self, book_id):
        self._get_book(book_id)                       # raises if it does not exist
        self._db.delete_book(book_id)

    # ------------------------------------------------------------------
    # Members
    # ------------------------------------------------------------------
    def add_member(self, name, member_type):
        member = create_member(member_type, name)
        self._db.add_member(member)
        return member

    def list_members(self):
        return self._db.get_all_members()

    def delete_member(self, member_id):
        self._get_member(member_id)
        self._db.delete_member(member_id)

    # ------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------
    def borrow_book(self, book_id, member_id, borrow_date=None):
        """Lend a book. Returns the new Loan (with its due date)."""
        borrow_date = borrow_date or date.today()
        book = self._get_book(book_id)
        member = self._get_member(member_id)

        limit = member.max_active_loans()             # differs per member type
        if self._db.count_active_loans(member_id) >= limit:
            raise LibraryError(
                f"{member.name} already has {limit} active loans, "
                f"the limit for a {member.MEMBER_TYPE.lower()}.")

        book.borrow_copy()                            # raises if none available
        due_date = borrow_date + timedelta(days=member.loan_days())
        loan = Loan(book_id, member_id, borrow_date, due_date)
        self._db.record_borrow(loan, book)            # one transaction
        return loan

    def return_book(self, loan_id, return_date=None):
        """Receive a book back. Returns the updated Loan (with its fine)."""
        return_date = return_date or date.today()
        loan = self._db.get_loan(loan_id)
        if loan is None:
            raise LibraryError("That loan does not exist.")
        if loan.is_returned:
            raise LibraryError("This book has already been returned.")
        if return_date < loan.date_borrowed:
            raise LibraryError("The return date cannot be before the borrow date.")

        book = self._get_book(loan.book_id)
        member = self._get_member(loan.member_id)

        days_late = (return_date - loan.due_date).days
        fine = member.compute_fine(days_late)         # polymorphic call
        book.return_copy()
        loan.mark_returned(return_date, fine)
        self._db.record_return(loan, book)            # one transaction
        return loan

    def list_loans(self, active_only=False):
        return self._db.get_loan_rows(active_only)

    # ------------------------------------------------------------------
    # Sample data for a first run
    # ------------------------------------------------------------------
    def seed_sample_data(self):
        """Fill an EMPTY database with a few records. Returns True if it did."""
        if self.list_books() or self.list_members():
            return False
        self.add_book("Python Crash Course", "Eric Matthes", 3)
        self.add_book("Clean Code", "Robert C. Martin", 2)
        self.add_book("Introduction to Algorithms", "Cormen et al.", 1)
        self.add_book("Data Structures", "Sample Author", 2)
        self.add_book("Digital Logic", "Sample Author", 0)
        self.add_member("Sample Student", "Student")
        self.add_member("Sample Faculty", "Faculty")
        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _get_book(self, book_id):
        book = self._db.get_book(book_id)
        if book is None:
            raise LibraryError("That book does not exist.")
        return book

    def _get_member(self, member_id):
        member = self._db.get_member(member_id)
        if member is None:
            raise LibraryError("That member does not exist.")
        return member
