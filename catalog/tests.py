
from decimal import Decimal

from django.test import TestCase
from django.core.exceptions import ValidationError

from .models import Category, Author, Book


class BookManagementTests(TestCase):

    def setUp(self):
        self.category = Category.objects.create(
            name="Programming"
        )

        self.author = Author.objects.create(
            name="Test Author"
        )

    def create_book(self, **kwargs):
        data = {
            "title": "Python Basics",
            "author": self.author,
            "category": self.category,
            "isbn": "9780000000001",
            "price": Decimal("500.00"),
            "discount": Decimal("10.00"),
            "stock": 5,
        }
        data.update(kwargs)

        book = Book(**data)
        return book

    def test_valid_book_creation(self):
        book = self.create_book()
        book.full_clean()
        book.save()

        self.assertEqual(book.title, "Python Basics")

    def test_negative_price_validation(self):
        book = self.create_book(price=Decimal("-100.00"))

        with self.assertRaises(ValidationError):
            book.full_clean()

    def test_discount_above_100_validation(self):
        book = self.create_book(discount=Decimal("150.00"))

        with self.assertRaises(ValidationError):
            book.full_clean()

    def test_negative_stock_validation(self):
        book = self.create_book(stock=-5)

        with self.assertRaises(ValidationError):
            book.full_clean()
