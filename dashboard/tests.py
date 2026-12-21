from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Order

User = get_user_model()


class DashboardTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(username="staff", email="s@example.com", password="Testpass123!", is_staff=True)
        self.customer = User.objects.create_user(username="cust", email="c@example.com", password="Testpass123!")
        self.order = Order.objects.create(
            user=self.customer, full_name="C", email="c@example.com", phone="017", address="x", city="Dhaka",
            subtotal=Decimal("100"), delivery_fee=Decimal("60"), total_amount=Decimal("160"),
            status=Order.Status.DELIVERED,
        )

    def test_customer_cannot_open_dashboard(self):
        self.client.login(username="cust", password="Testpass123!")
        self.assertEqual(self.client.get(reverse("dashboard:index")).status_code, 302)

    def test_staff_pages_load(self):
        self.client.login(username="staff", password="Testpass123!")
        for name in ("index", "books", "users", "orders", "sales"):
            self.assertEqual(self.client.get(reverse(f"dashboard:{name}")).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("dashboard:order_detail", args=[self.order.pk])).status_code, 200)

    def test_sales_counts_delivered_orders(self):
        self.client.login(username="staff", password="Testpass123!")
        response = self.client.get(reverse("dashboard:sales"))
        self.assertEqual(response.context["total_sales"], Decimal("160.00"))

    def test_update_status(self):
        self.client.login(username="staff", password="Testpass123!")
        self.client.post(reverse("dashboard:update_order_status", args=[self.order.pk]), {"status": "shipped"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "shipped")
