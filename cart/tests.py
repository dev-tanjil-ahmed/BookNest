from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from catalog.models import Author, Book, Category
from .models import Cart, CartItem

User = get_user_model()


class CartTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='saharia',
            email='saharia@example.com',
            password='password123'
        )
        author = Author.objects.create(name='Test Author')
        category = Category.objects.create(name='Programming')
        self.book1 = Book.objects.create(
            title='Clean Code',
            author=author,
            category=category,
            isbn='9780000000011',
            price=Decimal('500.00'),
            stock=5
        )
        self.book2 = Book.objects.create(
            title='Django for Beginners',
            author=author,
            category=category,
            isbn='9780000000012',
            price=Decimal('350.00'),
            stock=2
        )
        self.client.login(username='saharia', password='password123')

    def test_add_to_cart_creates_cart_and_item(self):
        response = self.client.post(
            reverse('cart:add_to_cart', args=[self.book1.id]),
            {'quantity': 2}
        )
        self.assertEqual(response.status_code, 302)
        cart = Cart.objects.get(user=self.user)
        item = CartItem.objects.get(cart=cart, book=self.book1)
        self.assertEqual(item.quantity, 2)
        self.assertEqual(item.subtotal, Decimal('1000.00'))

    def test_add_duplicate_book_increments_quantity(self):
        self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 1})
        self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 2})

        cart = Cart.objects.get(user=self.user)
        self.assertEqual(cart.items.count(), 1)
        item = cart.items.first()
        self.assertEqual(item.quantity, 3)

    def test_stock_validation_prevents_exceeding_stock(self):
        self.client.post(reverse('cart:add_to_cart', args=[self.book2.id]), {'quantity': 3})
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(cart.items.count(), 0)

    def test_update_cart_item_quantity_and_total(self):
        self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 1})
        self.client.post(reverse('cart:add_to_cart', args=[self.book2.id]), {'quantity': 1})

        cart = Cart.objects.get(user=self.user)
        item1 = CartItem.objects.get(cart=cart, book=self.book1)

        self.client.post(
            reverse('cart:update_cart_item', args=[item1.id]),
            {'action': 'increase'}
        )
        item1.refresh_from_db()
        self.assertEqual(item1.quantity, 2)
        self.assertEqual(cart.total_price, Decimal('1350.00'))

    def test_remove_item_from_cart(self):
        self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 1})
        cart = Cart.objects.get(user=self.user)
        item = cart.items.first()

        self.client.post(reverse('cart:remove_from_cart', args=[item.id]))
        self.assertEqual(cart.items.count(), 0)
        self.assertEqual(cart.total_price, Decimal('0.00'))

    def test_cart_uses_discounted_price(self):
        self.book1.discount = Decimal('10.00')
        self.book1.save()
        self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 2})
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(cart.total_price, Decimal('900.00'))

    def test_inactive_cart_does_not_crash_add_to_cart(self):
        Cart.objects.create(user=self.user, is_active=False)
        response = self.client.post(reverse('cart:add_to_cart', args=[self.book1.id]), {'quantity': 1})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Cart.objects.get(user=self.user).items.count(), 1)
