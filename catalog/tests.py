
from decimal import Decimal

from django.test import TestCase
from django.core.exceptions import ValidationError
from django.urls import reverse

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


class CatalogViewTests(TestCase):
    def setUp(self):
        self.category = Category.objects.create(name="Fiction")
        self.author = Author.objects.create(name="Some Author")
        self.book = Book.objects.create(
            title="Visible Book", author=self.author, category=self.category,
            isbn="9781111111111", price=Decimal("200.00"), discount=Decimal("25.00"), stock=3,
        )

    def test_home_page_lists_books(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Visible Book")

    def test_invalid_category_param_does_not_crash(self):
        response = self.client.get(reverse("book_list"), {"category": "abc"})
        self.assertEqual(response.status_code, 200)

    def test_final_price_applies_discount(self):
        self.assertEqual(self.book.final_price, Decimal("150.00"))

    def test_duplicate_titles_get_unique_slugs(self):
        other = Book.objects.create(
            title="Visible Book", author=self.author, category=self.category,
            isbn="9782222222222", price=Decimal("100.00"), stock=1,
        )
        self.assertNotEqual(other.slug, self.book.slug)

    def test_bengali_title_gets_usable_slug(self):
        book = Book.objects.create(
            title="\u09aa\u09a5\u09c7\u09b0 \u09aa\u09be\u0981\u099a\u09be\u09b2\u09c0", author=self.author, category=self.category,
            isbn="9783333333333", price=Decimal("100.00"), stock=1,
        )
        self.assertTrue(book.slug)
        self.assertEqual(self.client.get(reverse("book_detail", args=[book.slug])).status_code, 200)

    def test_book_detail_has_add_to_cart(self):
        response = self.client.get(reverse("book_detail", args=[self.book.slug]))
        self.assertContains(response, "Add to Cart")
