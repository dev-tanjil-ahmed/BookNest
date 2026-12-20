from django.db import models
from django.utils import timezone


class Payment(models.Model):

    class Method(models.TextChoices):
        COD = "cod", "Cash on Delivery"
        SHURJOPAY = "shurjopay", "ShurjoPay"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="payment"
    )

    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.COD
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2
    )

    transaction_id = models.CharField(
        max_length=100,
        unique=True
    )

    sp_order_id = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True
    )

    bank_transaction_id = models.CharField(
        max_length=100,
        null=True,
        blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)

    paid_at = models.DateTimeField(
        null=True,
        blank=True
    )

    def mark_as_paid(self, bank_transaction_id=None):
        self.status = self.Status.PAID
        self.paid_at = timezone.now()

        if bank_transaction_id:
            self.bank_transaction_id = bank_transaction_id

        self.save(
            update_fields=[
                "status",
                "paid_at",
                "bank_transaction_id"
            ]
        )

    def __str__(self):
        return f"Payment #{self.pk} - {self.status}"