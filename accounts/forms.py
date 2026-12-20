
from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import (
    AuthenticationForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.validators import RegexValidator
from PIL import Image, UnidentifiedImageError

from .models import Profile, User


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label='Email',
        widget=forms.EmailInput(attrs={
            'autofocus': True,
            'autocomplete': 'email',
        }),
    )

    def clean(self):
        cleaned_data = self.cleaned_data
        email = cleaned_data.get('username')
        password = cleaned_data.get('password')
        if email and password:
            user = User.objects.filter(email__iexact=email).first()
            self.user_cache = (
                authenticate(
                    self.request,
                    username=user.get_username(),
                    password=password,
                )
                if user
                else None
            )
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)
        return cleaned_data


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={
            'autocomplete': 'email',
            'class': 'w-full rounded-lg border border-slate-300 px-3.5 py-3 '
                     'text-sm focus:border-blue-600 focus:outline-none '
                     'focus:ring-2 focus:ring-blue-100',
            'placeholder': 'you@example.com',
        }),
    )


class OTPVerificationForm(forms.Form):
    digit_validator = RegexValidator(r'^[0-9]$', 'Enter a single digit.')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for index in range(6):
            name = f'otp_{index}'
            self.fields[name] = forms.CharField(
                max_length=1,
                validators=[self.digit_validator],
                widget=forms.TextInput(attrs={
                    'aria-label': f'Verification code digit {index + 1}',
                    'autocomplete': 'one-time-code' if index == 0 else 'off',
                    'class': 'otp-digit h-12 w-9 rounded-lg border '
                             'border-slate-300 bg-white text-center text-lg '
                             'font-semibold text-slate-900 focus:border-blue-600 '
                             'focus:outline-none focus:ring-2 '
                             'focus:ring-blue-100 sm:h-14 sm:w-12',
                    'inputmode': 'numeric',
                    'maxlength': '1',
                    'pattern': '[0-9]',
                    'required': 'required',
                }),
            )

    def clean(self):
        cleaned_data = super().clean()
        expected_fields = {f'otp_{index}' for index in range(6)}
        if any(
            name == 'otp'
            or (name.startswith('otp_') and name not in expected_fields)
            for name in self.data
        ):
            raise forms.ValidationError('Enter all six digits of your code.')

        digits = [cleaned_data.get(f'otp_{index}') for index in range(6)]
        otp = ''.join(digits) if all(
            digit and digit.isascii() and digit.isdigit()
            for digit in digits
        ) else ''
        if len(otp) != 6 or not otp.isascii() or not otp.isdigit():
            raise forms.ValidationError('Enter all six digits of your code.')

        cleaned_data['otp'] = otp
        return cleaned_data


class PasswordResetSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['new_password1'].label = 'New Password'
        self.fields['new_password2'].label = 'Confirm New Password'
        for name in ('new_password1', 'new_password2'):
            self.fields[name].widget.attrs.update({
                'autocomplete': 'new-password',
                'class': 'w-full rounded-lg border border-slate-300 px-3.5 '
                         'py-3 pr-12 text-sm focus:border-blue-600 '
                         'focus:outline-none focus:ring-2 focus:ring-blue-100',
            })


class RegisterForm(UserCreationForm):
    phone = forms.CharField(max_length=15, required=False)

    class Meta:
        model = User
        fields = [
            'username',
            'first_name',
            'last_name',
            'email',
            'password1',
            'password2',
        ]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_active = False
        if commit:
            user.save()
            self.save_m2m()
        if commit:
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.phone = self.cleaned_data.get('phone', '')
            profile.save(update_fields=['phone'])
        return user


class ProfileEditForm(forms.ModelForm):
    phone = forms.CharField(max_length=15, required=False)
    address = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'rows': 3}),
    )
    avatar = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={
            'accept': '.jpg,.jpeg,.png,.webp',
        }),
    )
    remove_avatar = forms.BooleanField(required=False)

    class Meta:
        model = User
        fields = ('first_name', 'last_name', 'email')

    def __init__(self, *args, profile=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.profile = profile
        if profile is not None:
            self.initial.setdefault('phone', profile.phone)
            self.initial.setdefault('address', profile.address)

        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs['class'] = (
                    'h-4 w-4 rounded border-slate-300 text-brand-700 '
                    'focus:ring-brand-600'
                )
            elif isinstance(field.widget, forms.FileInput):
                field.widget.attrs['class'] = (
                    'block w-full text-sm text-slate-700 file:mr-3 '
                    'file:rounded-lg file:border-0 file:bg-brand-50 '
                    'file:px-3 file:py-2 file:font-semibold file:text-brand-800 '
                    'hover:file:bg-brand-100'
                )
            else:
                field.widget.attrs['class'] = (
                    'w-full rounded-lg border border-slate-300 bg-white px-3.5 '
                    'py-2.5 text-sm text-slate-800 focus:border-brand-600 '
                    'focus:outline-none focus:ring-2 focus:ring-brand-200'
                )

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email__iexact=email).exclude(
            pk=self.instance.pk,
        ).exists():
            raise forms.ValidationError(
                'A user with this email address already exists.'
            )
        return email

    def clean_avatar(self):
        avatar = self.cleaned_data.get('avatar')
        if not avatar:
            return avatar

        if avatar.size > 5 * 1024 * 1024:
            raise forms.ValidationError(
                'The profile photo must be 5 MB or smaller.'
            )

        extension = avatar.name.rsplit('.', 1)[-1].lower()
        if '.' not in avatar.name or extension not in {
            'jpg', 'jpeg', 'png', 'webp',
        }:
            raise forms.ValidationError(
                'Choose a JPG, JPEG, PNG, or WEBP image.'
            )

        try:
            with Image.open(avatar) as image:
                if image.format not in {'JPEG', 'PNG', 'WEBP'}:
                    raise forms.ValidationError(
                        'Choose a JPG, JPEG, PNG, or WEBP image.'
                    )
                image.verify()
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ) as error:
            raise forms.ValidationError(
                'Upload a valid JPG, JPEG, PNG, or WEBP image.'
            ) from error
        finally:
            avatar.seek(0)

        return avatar

    def save(self, commit=True):
        user = super().save(commit=False)
        if not commit:
            return user

        user.save()
        profile = self.profile
        if profile is None:
            profile, _ = Profile.objects.get_or_create(user=user)

        profile.phone = self.cleaned_data['phone']
        profile.address = self.cleaned_data['address']
        avatar = self.cleaned_data.get('avatar')
        if avatar:
            profile.avatar = avatar
        elif self.cleaned_data.get('remove_avatar'):
            profile.avatar = ''
        profile.save()
        self.profile = profile
        return user
