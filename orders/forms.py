from django import forms
from .models import Order


class CheckoutForm(forms.ModelForm):
    save_address = forms.BooleanField(required=False, initial=True, label='Save this address for next time')

    class Meta:
        model = Order
        fields = ['full_name', 'email', 'phone', 'address', 'city', 'postal_code', 'order_note']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Full name'}),
            'email': forms.EmailInput(attrs={'class': 'input', 'placeholder': 'Email address'}),
            'phone': forms.TextInput(attrs={'class': 'input', 'placeholder': '01XXXXXXXXX'}),
            'address': forms.Textarea(attrs={'class': 'input', 'rows': 3, 'placeholder': 'House, road, area'}),
            'city': forms.TextInput(attrs={'class': 'input', 'placeholder': 'City / District'}),
            'postal_code': forms.TextInput(attrs={'class': 'input', 'placeholder': 'Postal code'}),
            'order_note': forms.Textarea(attrs={'class': 'input', 'rows': 2, 'placeholder': 'Optional note'}),
        }
