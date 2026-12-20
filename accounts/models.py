
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.db import models


class User(AbstractUser):
    email = models.EmailField(unique=True)

    def __str__(self):
        return self.username


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    phone = models.CharField(max_length=15, blank=True)
    address = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='avatars/', blank=True)

    def __str__(self):
        return f'{self.user.username} profile'


class PasswordResetOTP(models.Model):
    PURPOSE_PASSWORD_RESET = 'password_reset'
    PURPOSE_REGISTRATION = 'registration'
    PURPOSE_CHOICES = (
        (PURPOSE_PASSWORD_RESET, 'Password reset'),
        (PURPOSE_REGISTRATION, 'Registration'),
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='password_reset_otp',
    )
    purpose = models.CharField(
        max_length=20,
        choices=PURPOSE_CHOICES,
        default=PURPOSE_PASSWORD_RESET,
    )
    otp_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    resend_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
