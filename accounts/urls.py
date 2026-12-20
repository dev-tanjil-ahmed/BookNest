from django.urls import path
from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy
from .forms import EmailAuthenticationForm
from . import views


urlpatterns = [
    path('register/', views.register, name='register'),
    path(
        'register/verify/',
        views.verify_otp,
        {'purpose': 'registration'},
        name='verify_registration_otp',
    ),
    path(
        'register/resend/',
        views.resend_otp,
        {'purpose': 'registration'},
        name='resend_registration_otp',
    ),

    path(
        'login/',
        auth_views.LoginView.as_view(
            template_name='accounts/login.html',
            authentication_form=EmailAuthenticationForm,
        ),
        name='login'
    ),

    path(
        'logout/',
        auth_views.LogoutView.as_view(),
        name='logout'
    ),

    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),

    path(
        'password-change/',
        auth_views.PasswordChangeView.as_view(
            template_name='accounts/password_flow.html',
            success_url=reverse_lazy('password_change_done'),
            extra_context={
                'page_title': 'Change password',
                'page_message': 'Choose a new password for your account.',
            },
        ),
        name='password_change',
    ),
    path(
        'password-change/done/',
        auth_views.PasswordChangeDoneView.as_view(
            template_name='accounts/password_flow.html',
            extra_context={
                'page_title': 'Password changed',
                'page_message': 'Your password has been changed.',
            },
        ),
        name='password_change_done',
    ),
    path(
        'password-reset/',
        views.password_reset_request,
        name='password_reset',
    ),
    path(
        'password-reset/verify/',
        views.verify_otp,
        {'purpose': 'password_reset'},
        name='verify_otp',
    ),
    path(
        'password-reset/resend/',
        views.resend_otp,
        {'purpose': 'password_reset'},
        name='resend_otp',
    ),
    path(
        'password-reset/new-password/',
        views.set_new_password,
        name='set_new_password',
    ),
    path(
        'password-reset/complete/',
        views.password_reset_complete,
        name='password_reset_complete',
    ),
]
