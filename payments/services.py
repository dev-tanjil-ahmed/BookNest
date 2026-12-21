import requests
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from orders.models import Order
from .models import Payment


class ShurjoPayError(Exception):
    pass


def get_order_info(order):
    return {
        "amount": Decimal(str(order.total_amount)).quantize(
            Decimal("0.01")
        ),
        "name": order.full_name,
        "email": order.email,
        "phone": order.phone,
        "address": order.address,
        "city": order.city,
    }


def get_auth_token():
    url = f"{settings.SHURJOPAY_BASE_URL}/get_token"

    payload = {
        "username": settings.SHURJOPAY_USERNAME,
        "password": settings.SHURJOPAY_PASSWORD,
    }

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=30
        )
        response.raise_for_status()
        data = response.json()

    except (requests.RequestException, ValueError) as exc:
        raise ShurjoPayError(
            "ShurjoPay authentication failed."
        ) from exc

    token = data.get("token")
    store_id = data.get("store_id")
    token_type = data.get("token_type", "Bearer")

    if not token or not store_id:
        raise ShurjoPayError(
            "ShurjoPay did not return a valid token or store ID."
        )

    return {
        "token": token,
        "store_id": store_id,
        "token_type": token_type,
    }


def start_payment_session(order, payment, client_ip="127.0.0.1"):
    auth_data = get_auth_token()
    customer = get_order_info(order)

    url = f"{settings.SHURJOPAY_BASE_URL}/secret-pay"

    payload = {
        "prefix": settings.SHURJOPAY_PREFIX,
        "token": auth_data["token"],
        "return_url": settings.SHURJOPAY_RETURN_URL,
        "cancel_url": settings.SHURJOPAY_CANCEL_URL,
        "store_id": auth_data["store_id"],
        "amount": str(customer["amount"]),
        "order_id": payment.transaction_id,
        "currency": "BDT",
        "customer_name": customer["name"],
        "customer_address": customer["address"],
        "customer_email": customer["email"],
        "customer_phone": customer["phone"],
        "customer_city": customer["city"],
        "customer_post_code": order.postal_code or settings.SHURJOPAY_CUSTOMER_POST_CODE,
        "customer_country": "BD",
        "client_ip": client_ip,
    }

    headers = {
        "Authorization": (
            f'{auth_data["token_type"]} {auth_data["token"]}'
        ),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=30
        )
        response.raise_for_status()
        data = response.json()

    except (requests.RequestException, ValueError) as exc:
        raise ShurjoPayError(
            "Unable to initiate ShurjoPay checkout."
        ) from exc

    checkout_url = data.get("checkout_url")
    sp_order_id = data.get("sp_order_id")

    if not checkout_url or not sp_order_id:
        raise ShurjoPayError(
            "Invalid checkout response from ShurjoPay."
        )

    payment.sp_order_id = str(sp_order_id)
    payment.save(update_fields=["sp_order_id"])

    return checkout_url


def verify_payment(sp_order_id):
    auth_data = get_auth_token()

    url = f"{settings.SHURJOPAY_BASE_URL}/verification"

    headers = {
        "Authorization": (
            f'{auth_data["token_type"]} {auth_data["token"]}'
        ),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    payload = {
        "order_id": str(sp_order_id)
    }

    try:
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=30
        )
        response.raise_for_status()
        data = response.json()

    except (requests.RequestException, ValueError) as exc:
        raise ShurjoPayError(
            "ShurjoPay verification failed."
        ) from exc

    if not isinstance(data, list) or not data:
        raise ShurjoPayError(
            "Invalid verification response from ShurjoPay."
        )

    return data[0]


@transaction.atomic
def complete_payment(payment, verification_data):
    payment = Payment.objects.select_for_update().select_related(
        "order"
    ).get(pk=payment.pk)

    # Already paid হলে আবার update হবে না।
    if payment.status == Payment.Status.PAID:
        return payment

    returned_sp_order_id = str(
        verification_data.get("order_id", "")
    )

    returned_merchant_order_id = str(
        verification_data.get("customer_order_id", "")
    )

    if returned_sp_order_id != str(payment.sp_order_id):
        raise ShurjoPayError("ShurjoPay order ID does not match.")

    if returned_merchant_order_id != payment.transaction_id:
        raise ShurjoPayError("Merchant order ID does not match.")

    try:
        verified_amount = Decimal(
            str(verification_data.get("amount"))
        ).quantize(Decimal("0.01"))

        expected_amount = Decimal(
            str(payment.amount)
        ).quantize(Decimal("0.01"))

    except (InvalidOperation, TypeError):
        raise ShurjoPayError("Invalid payment amount.")

    if verified_amount != expected_amount:
        raise ShurjoPayError("Payment amount does not match.")

    if verification_data.get("currency") != "BDT":
        raise ShurjoPayError("Payment currency does not match.")

    sp_code = str(verification_data.get("sp_code", ""))

    if sp_code == "1000":
        bank_transaction_id = verification_data.get(
            "bank_trx_id"
        )

        payment.mark_as_paid(
            bank_transaction_id=bank_transaction_id
        )

        order = payment.order
        # Only confirm orders that are still waiting. A late payment for an
        # order the customer already cancelled must not bring it back to life
        # (stock was already restored) - admin has to refund it manually.
        if order.status == Order.Status.PROCESSING:
            order.status = Order.Status.CONFIRMED
            order.save(update_fields=["status", "updated_at"])

    elif sp_code == "1001":
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status"])

    elif sp_code == "1002":
        payment.status = Payment.Status.CANCELLED
        payment.save(update_fields=["status"])

    # অন্য কোনো code হলে Pending-ই থাকবে।
    return payment