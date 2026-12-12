from django.db import models

# Create your models here.
class Profile(models.Model):
    username = models.CharField(max_length=30)
    otp = models.CharField(max_length=6, blank=True, null=True)
    is_verified = models.BooleanField(default=False)

    def __str__(self):
        return self.username