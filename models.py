"""models.py - The classes (objects) of the Library Transaction System.

This file has no SQL and no PyQt code. Each class holds the data and the
rules of one kind of object:

    Book                     a title with total and available copies
    Member                   base class for a library member
      StudentMember          loan 7 days,  fine PHP 5.00/day, max 3 loans
      FacultyMember          loan 14 days, fine PHP 2.00/day, max 5 loans
    Loan                     one borrowing record
"""


class LibraryError(Exception):
    """A problem the user can understand and fix (bad input, broken rule).

    The GUI catches this class and shows the message in a dialog box.
    """


class Book:
    """A book title. Copy counts are private and only change through methods."""

    def __init__(self, title, author, copies_total,
                 copies_available=None, book_id=None):
        self.book_id = book_id
        self.title = title                    # goes through the property setter
        self.author = author
        self._copies_total = self._check_copies(copies_total)
        if copies_available is None:          # a new book starts fully available
            copies_available = self._copies_total
        if copies_available < 0 or copies_available > self._copies_total:
            raise LibraryError("Available copies must be between 0 and the total.")
        self._copies_available = copies_available

    @staticmethod
    def _check_copies(value):
        """Return value as a whole number >= 0, or raise LibraryError."""
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise LibraryError("Copies must be a whole number.")
        if number < 0:
            raise LibraryError("Copies cannot be negative.")
        return number

    # ----- encapsulated attributes -----
    @property
    def title(self):
        return self._title

    @title.setter
    def title(self, value):
        value = str(value).strip()
        if value == "":
            raise LibraryError("Book title cannot be empty.")
        self._title = value

    @property
    def author(self):
        return self._author

    @author.setter
    def author(self, value):
        value = str(value).strip()
        if value == "":
            raise LibraryError("Author cannot be empty.")
        self._author = value

    @property
    def copies_total(self):                   # read-only: no setter
        return self._copies_total

    @property
    def copies_available(self):               # read-only: no setter
        return self._copies_available

    # ----- behaviour -----
    def is_available(self):
        return self._copies_available > 0

    def copies_borrowed(self):
        return self._copies_total - self._copies_available

    def borrow_copy(self):
        """Take one copy off the shelf."""
        if self._copies_available == 0:
            raise LibraryError(f"No copies of '{self._title}' are available.")
        self._copies_available -= 1

    def return_copy(self):
        """Put one copy back on the shelf."""
        if self._copies_available >= self._copies_total:
            raise LibraryError(f"All copies of '{self._title}' are already in the library.")
        self._copies_available += 1

    def set_total_copies(self, new_total):
        """Change the total while keeping the number of borrowed copies."""
        new_total = self._check_copies(new_total)
        borrowed = self.copies_borrowed()
        if new_total < borrowed:
            raise LibraryError(
                f"Total copies cannot be {new_total}: {borrowed} copy/copies "
                f"are currently borrowed.")
        self._copies_total = new_total
        self._copies_available = new_total - borrowed

    def __str__(self):
        return f"{self._title} by {self._author}"


class Member:
    """Base class for library members. Subclasses supply the borrowing rules."""

    MEMBER_TYPE = "Member"

    def __init__(self, name, member_id=None):
        self.member_id = member_id
        self.name = name

    @property
    def name(self):
        return self._name

    @name.setter
    def name(self, value):
        value = str(value).strip()
        if value == "":
            raise LibraryError("Member name cannot be empty.")
        self._name = value

    # Each subclass overrides these three methods (polymorphism).
    def loan_days(self):
        raise NotImplementedError("Subclasses must define loan_days().")

    def fine_per_day(self):
        raise NotImplementedError("Subclasses must define fine_per_day().")

    def max_active_loans(self):
        raise NotImplementedError("Subclasses must define max_active_loans().")

    def compute_fine(self, days_late):
        """Fine for a book returned days_late days after the due date."""
        if days_late <= 0:
            return 0.0
        return days_late * self.fine_per_day()    # uses the subclass's rate

    def __str__(self):
        return f"{self._name} ({self.MEMBER_TYPE})"


class StudentMember(Member):
    MEMBER_TYPE = "Student"

    def loan_days(self):
        return 7

    def fine_per_day(self):
        return 5.0

    def max_active_loans(self):
        return 3


class FacultyMember(Member):
    MEMBER_TYPE = "Faculty"

    def loan_days(self):
        return 14

    def fine_per_day(self):
        return 2.0

    def max_active_loans(self):
        return 5


# Dictionary that maps the type text stored in the database to its class.
MEMBER_CLASSES = {"Student": StudentMember, "Faculty": FacultyMember}


def create_member(member_type, name, member_id=None):
    """Create the right kind of Member object from a type name."""
    if member_type not in MEMBER_CLASSES:
        raise LibraryError(f"Unknown member type: '{member_type}'.")
    return MEMBER_CLASSES[member_type](name, member_id)


class Loan:
    """One borrowing record (a book taken by a member)."""

    def __init__(self, book_id, member_id, date_borrowed, due_date,
                 date_returned=None, fine=0.0, loan_id=None):
        self.loan_id = loan_id
        self.book_id = book_id
        self.member_id = member_id
        self.date_borrowed = date_borrowed    # datetime.date objects
        self.due_date = due_date
        self.date_returned = date_returned
        self.fine = fine

    @property
    def is_returned(self):
        return self.date_returned is not None

    def mark_returned(self, return_date, fine):
        if self.is_returned:
            raise LibraryError("This book has already been returned.")
        self.date_returned = return_date
        self.fine = fine
