from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from orders.models import Order

from .models import Payment
from .services import ShurjoPayError, complete_payment

User = get_user_model()


class PaymentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="pay", email="pay@example.com", password="Testpass123!")
        self.client.login(username="pay", password="Testpass123!")
        self.order = Order.objects.create(
            user=self.user, full_name="Pay User", email="pay@example.com", phone="01700000000",
            address="Road 1", city="Dhaka", subtotal=Decimal("500"), delivery_fee=Decimal("60"),
            total_amount=Decimal("560"),
        )

    def test_cod_selection(self):
        response = self.client.post(reverse("payments:payment_choose", args=[self.order.id]), {"method": "cod"})
        payment = Payment.objects.get(order=self.order)
        self.assertRedirects(response, reverse("payments:payment_result", args=[payment.id]))
        self.assertEqual(payment.method, "cod")

    def test_cancelled_order_cannot_be_paid(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save()
        response = self.client.post(reverse("payments:payment_choose", args=[self.order.id]), {"method": "cod"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Payment.objects.filter(order=self.order).exists())

    def test_failed_payment_can_be_retried(self):
        payment = Payment.objects.create(
            order=self.order, method="shurjopay", status="failed", amount=Decimal("560"),
            transaction_id="old-txn", sp_order_id="sp-old",
        )
        self.client.post(reverse("payments:payment_choose", args=[self.order.id]), {"method": "cod"})
        payment.refresh_from_db()
        self.assertEqual(payment.status, "pending")
        self.assertIsNone(payment.sp_order_id)
        self.assertNotEqual(payment.transaction_id, "old-txn")

    def test_late_payment_does_not_revive_cancelled_order(self):
        self.order.status = Order.Status.CANCELLED
        self.order.save()
        payment = Payment.objects.create(
            order=self.order, method="shurjopay", amount=Decimal("560"),
            transaction_id="txn1", sp_order_id="sp1",
        )
        complete_payment(payment, {
            "order_id": "sp1", "customer_order_id": "txn1", "amount": "560.00",
            "currency": "BDT", "sp_code": "1000", "bank_trx_id": "bank1",
        })
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.CANCELLED)

    def test_amount_mismatch_is_rejected(self):
        payment = Payment.objects.create(
            order=self.order, method="shurjopay", amount=Decimal("560"),
            transaction_id="txn2", sp_order_id="sp2",
        )
        with self.assertRaises(ShurjoPayError):
            complete_payment(payment, {
                "order_id": "sp2", "customer_order_id": "txn2", "amount": "1.00",
                "currency": "BDT", "sp_code": "1000",
            })
