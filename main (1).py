

import sys

from database import DatabaseManager
from gui import MainWindow, QApplication, QMessageBox
from models import LibraryError
from service import LibraryService


def main():
    app = QApplication(sys.argv)

    try:
        database = DatabaseManager("library.db")      # created on first run
    except LibraryError as error:
        QMessageBox.critical(None, "Database error", str(error))
        return 1

    service = LibraryService(database)
    service.seed_sample_data()                        # only fills an empty database

    window = MainWindow(service)
    window.show()
    exit_code = app.exec()
    database.close()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
