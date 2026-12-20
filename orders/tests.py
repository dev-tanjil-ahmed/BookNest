from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from cart.models import Cart, CartItem
from catalog.models import Author, Book, Category
from .models import Order, OrderItem

User = get_user_model()


class OrderFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='buyer', email='buyer@example.com', password='Testpass123!')
        self.other_user = User.objects.create_user(username='other', email='other@example.com', password='Testpass123!')
        self.category = Category.objects.create(name='Fiction')
        self.author = Author.objects.create(name='Test Author')
        self.book = Book.objects.create(
            title='Test Book', author=self.author, category=self.category,
            isbn='9780000000001', price=Decimal('500.00'), stock=5,
        )
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, book=self.book, quantity=2)
        self.client.login(username='buyer', password='Testpass123!')

    def test_checkout_creates_order_snapshots_and_reduces_stock(self):
        response = self.client.post(reverse('orders:checkout'), {
            'full_name': 'Buyer Name', 'email': 'buyer@example.com',
            'phone': '01700000000', 'address': 'Road 1, Mirpur',
            'city': 'Dhaka', 'postal_code': '1216', 'order_note': '',
            'save_address': 'on',
        })
        order = Order.objects.get(user=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(order.subtotal, Decimal('1000.00'))
        self.assertEqual(order.delivery_fee, Decimal('60.00'))
        self.assertEqual(order.total_amount, Decimal('1060.00'))
        self.assertEqual(order.items.get().book_title, 'Test Book')
        self.book.refresh_from_db()
        self.assertEqual(self.book.stock, 3)
        self.assertFalse(self.cart.items.exists())

    def test_cancel_restores_stock(self):
        order = Order.objects.create(
            user=self.user, full_name='Buyer', email='buyer@example.com',
            phone='01700000000', address='Road 1', city='Dhaka',
            subtotal=Decimal('1000'), delivery_fee=Decimal('60'), total_amount=Decimal('1060'),
        )
        OrderItem.objects.create(order=order, book=self.book, book_title=self.book.title,
            book_author=self.author.name, unit_price=self.book.price, quantity=2, line_total=Decimal('1000'))
        self.book.stock = 3
        self.book.save(update_fields=['stock'])
        response = self.client.post(reverse('orders:cancel_order', args=[order.id]))
        order.refresh_from_db()
        self.book.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(self.book.stock, 5)
        self.assertTrue(order.stock_restored)

    def test_customer_cannot_view_another_users_order(self):
        order = Order.objects.create(
            user=self.other_user, full_name='Other', email='other@example.com',
            phone='01800000000', address='Other address', city='Dhaka',
            subtotal=Decimal('100'), delivery_fee=Decimal('60'), total_amount=Decimal('160'),
        )
        response = self.client.get(reverse('orders:order_detail', args=[order.id]))
        self.assertEqual(response.status_code, 404)
