from django.shortcuts import render, redirect
import random
from django.contrib import messages
from django.contrib.auth import get_user_model
from .models import Profile
from django.core.mail import send_mail
from django.conf import settings
User = get_user_model()

# Create your views here.
def log_in(request):
    return render(request, 'home/signin.html')

def sign_up(request):
    if request.method == "POST":
        name = request.POST.get('name')
        username = request.POST.get('username')
        email = request.POST.get('email')
        pass1 = request.POST.get('password')
        pass2 = request.POST.get('confirm_password')

        if not all([name, username, email, pass1, pass2]):
            messages.error(request, 'all field ar required!')
            return redirect('sign_up')
        if pass1 != pass2:
            return redirect('sign_up')

        otp = random.randint(111111,999999)
        print(otp)

        co = User.objects.create_user(
            first_name = name,
            username=username,
            email=email,
            password=pass1,
            is_active=False,
        )
        co.save()
        so = Profile.objects.create(
            username = username,
            otp = otp,
            is_verified = False,
        )
        so.save()
        send_mail(
            subject='Account Verification OTP',
            message=f'Hello {username}, Your OTP verification code is {otp}.',
            from_email=settings.EMAIL_HOST_USER,
            recipient_list=[email],
            fail_silently=False
        )
        return redirect('verify_otp')
    return render(request, 'home/signup.html')

def verify_otp(request):
    return render(request, 'home/verify_otp.html')