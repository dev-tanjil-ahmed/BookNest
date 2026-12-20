from django.db import models


class Payment(models.Model):

    METHOD_CHOICES = [
        ("cod", "Cash on Delivery"),
        ("shurjopay", "ShurjoPay (Online)"),
    ]

    STATUS_CHOICES = [
        ("pending", "Pending"),      
        ("paid", "Paid"),           
        ("failed", "Failed"),       
        ("cancelled", "Cancelled"), 
    ]
    order = models.OneToOneField(
        "orders.Order", on_delete=models.CASCADE, related_name="payment"
    )
    method = models.CharField(max_length=20, choices=METHOD_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    transaction_id = models.CharField(max_length=60, blank=True, db_index=True)
    sp_order_id = models.CharField(max_length=80, blank=True, db_index=True)
    bank_transaction_id = models.CharField(max_length=80, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Order #{self.order_id} - {self.method} - {self.status}"
