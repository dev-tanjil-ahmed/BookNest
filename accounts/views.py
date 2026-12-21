import logging
import secrets
import smtplib
from datetime import timedelta
from email.utils import parseaddr

from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    OTPVerificationForm,
    PasswordResetRequestForm,
    PasswordResetSetPasswordForm,
    ProfileEditForm,
    RegisterForm,
)
from .models import PasswordResetOTP, Profile


User = get_user_model()
logger = logging.getLogger(__name__)
OTP_SESSION_KEY = 'password_reset_otp'
VERIFIED_SESSION_KEY = 'password_reset_verified'
SUCCESS_SESSION_KEY = 'password_reset_success'
REGISTRATION_USER_SESSION_KEY = 'registration_pending_user_id'
REGISTRATION_RESEND_AT_SESSION_KEY = 'registration_resend_at'
OTP_PURPOSE_PASSWORD_RESET = PasswordResetOTP.PURPOSE_PASSWORD_RESET
OTP_PURPOSE_REGISTRATION = PasswordResetOTP.PURPOSE_REGISTRATION
OTP_LIFETIME = timedelta(minutes=5)
OTP_RESEND_COOLDOWN = timedelta(seconds=60)
OTP_MAX_ATTEMPTS = 5


def _generate_otp():
    return str(secrets.randbelow(900_000) + 100_000)


def _unknown_otp_state(now):
    return {
        'challenge_id': None,
        'purpose': OTP_PURPOSE_PASSWORD_RESET,
        'expires_at': (now + OTP_LIFETIME).timestamp(),
        'resend_at': (now + OTP_RESEND_COOLDOWN).timestamp(),
        'attempts': 0,
    }


def _active_otp_state(request, now, purpose):
    state = request.session.get(OTP_SESSION_KEY)
    if not state:
        return None, None

    challenge_id = state.get('challenge_id')
    if challenge_id is None:
        if (
            state.get('purpose', OTP_PURPOSE_PASSWORD_RESET) != purpose
            or state.get('expires_at', 0) <= now.timestamp()
        ):
            request.session.pop(OTP_SESSION_KEY, None)
            return None, None
        return state, None

    challenge = PasswordResetOTP.objects.select_related('user').filter(
        pk=challenge_id,
    ).first()
    if challenge is None:
        request.session.pop(OTP_SESSION_KEY, None)
        return None, None
    if challenge.purpose != purpose:
        return None, None

    account_status_invalid = (
        (
            purpose == OTP_PURPOSE_PASSWORD_RESET
            and not challenge.user.is_active
        )
        or (
            purpose == OTP_PURPOSE_REGISTRATION
            and challenge.user.is_active
        )
    )
    if challenge.expires_at <= now or account_status_invalid:
        challenge.delete()
        request.session.pop(OTP_SESSION_KEY, None)
        return None, None
    return state, challenge


def _issue_email_otp(user, code, now, purpose):
    with transaction.atomic():
        PasswordResetOTP.objects.filter(user=user).delete()
        challenge = PasswordResetOTP.objects.create(
            user=user,
            purpose=purpose,
            otp_hash=make_password(code),
            expires_at=now + OTP_LIFETIME,
            resend_at=now + OTP_RESEND_COOLDOWN,
        )

    try:
        _send_email_otp(user, code, purpose)
    except (ImproperlyConfigured, smtplib.SMTPException, OSError):
        challenge.delete()
        raise
    return challenge


def _password_reset_email_sender():
    if (
        settings.EMAIL_HOST != 'smtp.gmail.com'
        or settings.EMAIL_PORT != 587
        or not settings.EMAIL_USE_TLS
    ):
        raise ImproperlyConfigured(
            'Password-reset email must use Gmail SMTP with TLS.'
        )

    missing_settings = [
        name
        for name, value in (
            ('EMAIL_HOST_USER', settings.EMAIL_HOST_USER),
            ('EMAIL_HOST_PASSWORD', settings.EMAIL_HOST_PASSWORD),
        )
        if not value
    ]
    if missing_settings:
        raise ImproperlyConfigured(
            'Gmail password-reset email requires '
            f'{", ".join(missing_settings)} to be set in the environment.'
        )

    try:
        validate_email(settings.EMAIL_HOST_USER)
    except ValidationError as error:
        raise ImproperlyConfigured(
            'EMAIL_HOST_USER must be a valid Gmail account email address.'
        ) from error

    sender = settings.DEFAULT_FROM_EMAIL
    if not sender:
        raise ImproperlyConfigured(
            'Set DEFAULT_FROM_EMAIL or EMAIL_HOST_USER to a valid sender address.'
        )

    sender_address = parseaddr(sender)[1]
    try:
        validate_email(sender_address)
    except ValidationError as error:
        raise ImproperlyConfigured(
            'DEFAULT_FROM_EMAIL must contain a valid email address.'
        ) from error
    return sender


def _send_email_otp(user, code, purpose):
    registration = purpose == OTP_PURPOSE_REGISTRATION
    subject = (
        'Verify your BookNest email'
        if registration
        else 'Your BookNest password reset code'
    )
    instruction = (
        'Use this code to verify your BookNest email address.'
        if registration
        else 'If you did not request a password reset, you can ignore this email.'
    )
    try:
        sent = send_mail(
            subject,
            (
                f'Your BookNest verification code is {code}.\n\n'
                f'{instruction}\n'
                'This code expires in 5 minutes.'
            ),
            _password_reset_email_sender(),
            [user.email],
            fail_silently=False,
        )
    except (smtplib.SMTPException, OSError):
        # Real cause (auth error, SSL error, timeout...) shows in the terminal.
        logger.exception('Failed to send OTP email via Gmail SMTP')
        raise ImproperlyConfigured(
            'Unable to send the verification email through Gmail SMTP.'
        ) from None
    if sent != 1:
        raise ImproperlyConfigured(
            'Unable to send the verification email through Gmail SMTP.'
        )


def password_reset_request(request):
    if request.method == 'POST':
        form = PasswordResetRequestForm(request.POST)
        if form.is_valid():
            now = timezone.now()
            current_state, current_challenge = _active_otp_state(
                request,
                now,
                OTP_PURPOSE_PASSWORD_RESET,
            )
            resend_at = (
                current_challenge.resend_at.timestamp()
                if current_challenge
                else current_state.get('resend_at', 0)
                if current_state
                else 0
            )
            if current_state and resend_at > now.timestamp():
                messages.info(request, 'Please wait before requesting another code.')
                return redirect('verify_otp')

            request.session.pop(OTP_SESSION_KEY, None)
            request.session.pop(VERIFIED_SESSION_KEY, None)
            request.session.pop(SUCCESS_SESSION_KEY, None)

            email = form.cleaned_data['email']
            user = User.objects.filter(
                email__iexact=email,
                is_active=True,
            ).first()
            request.session.cycle_key()

            if user:
                code = _generate_otp()
                try:
                    challenge = _issue_email_otp(
                        user,
                        code,
                        now,
                        OTP_PURPOSE_PASSWORD_RESET,
                    )
                except ImproperlyConfigured:
                    messages.error(
                        request,
                        'Unable to send a verification email right now. '
                        'Please try again later.',
                    )
                    return redirect('password_reset')
                request.session[OTP_SESSION_KEY] = {
                    'challenge_id': challenge.pk,
                }
            else:
                request.session[OTP_SESSION_KEY] = _unknown_otp_state(now)
            request.session.modified = True
            return redirect('verify_otp')
    else:
        form = PasswordResetRequestForm()

    return render(request, 'accounts/password_reset_request.html', {
        'form': form,
    })


@never_cache
def verify_otp(request, purpose=OTP_PURPOSE_PASSWORD_RESET):
    now = timezone.now()
    state, challenge = _active_otp_state(request, now, purpose)
    form = OTPVerificationForm()
    if request.method == 'POST':
        form = OTPVerificationForm({})
        form.is_valid()
        form.errors.clear()  # drop the auto 'Enter all six digits' noise
        if not state:
            form.add_error(None, 'This code has expired. Request a new code.')
        else:
            submitted_form = OTPVerificationForm(request.POST)
            is_valid = submitted_form.is_valid()
            if challenge is None:
                state['attempts'] = state.get('attempts', 0) + 1
                if state['attempts'] >= OTP_MAX_ATTEMPTS:
                    request.session.pop(OTP_SESSION_KEY, None)
                    state = None
                    form.add_error(
                        None,
                        'Too many incorrect attempts. Request a new code.',
                    )
                else:
                    request.session[OTP_SESSION_KEY] = state
                    form.add_error(
                        None,
                        'That verification code is incorrect.'
                        if is_valid
                        else 'Enter the six-digit code from your email.',
                    )
            else:
                with transaction.atomic():
                    challenge = (
                        PasswordResetOTP.objects.select_for_update()
                        .select_related('user')
                        .filter(pk=challenge.pk)
                        .first()
                    )
                    if (
                        challenge is None
                        or challenge.expires_at <= now
                        or challenge.purpose != purpose
                        or (
                            purpose == OTP_PURPOSE_PASSWORD_RESET
                            and not challenge.user.is_active
                        )
                        or (
                            purpose == OTP_PURPOSE_REGISTRATION
                            and challenge.user.is_active
                        )
                    ):
                        if challenge is not None:
                            if (
                                challenge.expires_at <= now
                                or challenge.purpose == purpose
                            ):
                                challenge.delete()
                        if challenge is None or challenge.purpose == purpose:
                            request.session.pop(OTP_SESSION_KEY, None)
                        form.add_error(
                            None,
                            'This code has expired. Request a new code.',
                        )
                    elif challenge.attempts >= OTP_MAX_ATTEMPTS:
                        challenge.delete()
                        request.session.pop(OTP_SESSION_KEY, None)
                        form.add_error(
                            None,
                            'Too many incorrect attempts. Request a new code.',
                        )
                    elif (
                        is_valid
                        and check_password(
                            submitted_form.cleaned_data['otp'],
                            challenge.otp_hash,
                        )
                    ):
                        user = challenge.user
                        if purpose == OTP_PURPOSE_REGISTRATION:
                            user.is_active = True
                            user.save(update_fields=['is_active'])
                        challenge.delete()
                        request.session.pop(OTP_SESSION_KEY, None)
                        if purpose == OTP_PURPOSE_REGISTRATION:
                            request.session.pop(
                                REGISTRATION_USER_SESSION_KEY,
                                None,
                            )
                            request.session.pop(
                                REGISTRATION_RESEND_AT_SESSION_KEY,
                                None,
                            )
                            login(request, user)
                            return redirect('profile')
                        request.session[VERIFIED_SESSION_KEY] = {
                            'user_id': user.pk,
                            'expires_at': (
                                now + OTP_LIFETIME
                            ).timestamp(),
                        }
                        return redirect('set_new_password')
                    else:
                        challenge.attempts += 1
                        if challenge.attempts >= OTP_MAX_ATTEMPTS:
                            challenge.delete()
                            request.session.pop(OTP_SESSION_KEY, None)
                            form.add_error(
                                None,
                                'Too many incorrect attempts. Request a new code.',
                            )
                        else:
                            challenge.save(update_fields=['attempts'])
                            form.add_error(
                                None,
                                'That verification code is incorrect.'
                                if is_valid
                                else 'Enter the six-digit code from your email.',
                            )

    state, challenge = _active_otp_state(
        request,
        timezone.now(),
        purpose,
    )
    resend_at = (
        challenge.resend_at.timestamp()
        if challenge
        else state.get('resend_at', 0)
        if state
        else request.session.get(REGISTRATION_RESEND_AT_SESSION_KEY, 0)
        if purpose == OTP_PURPOSE_REGISTRATION
        else 0
    )
    resend_seconds = max(0, int(resend_at - timezone.now().timestamp()))
    return render(request, 'accounts/verify_otp.html', {
        'form': form,
        'otp_fields': [
            form[f'otp_{index}']
            for index in range(6)
        ],
        'otp_active': bool(state),
        'resend_seconds': resend_seconds,
        'registration_flow': purpose == OTP_PURPOSE_REGISTRATION,
        'registration_pending': (
            purpose == OTP_PURPOSE_REGISTRATION
            and bool(request.session.get(REGISTRATION_USER_SESSION_KEY))
        ),
    })


@require_POST
@never_cache
def resend_otp(request, purpose=OTP_PURPOSE_PASSWORD_RESET):
    now = timezone.now()
    state, challenge = _active_otp_state(request, now, purpose)
    if not state:
        if (
            purpose == OTP_PURPOSE_REGISTRATION
            and request.session.get(REGISTRATION_USER_SESSION_KEY)
        ):
            pending_user = User.objects.filter(
                pk=request.session[REGISTRATION_USER_SESSION_KEY],
                is_active=False,
            ).first()
            if pending_user is None:
                request.session.pop(REGISTRATION_USER_SESSION_KEY, None)
                request.session.pop(
                    REGISTRATION_RESEND_AT_SESSION_KEY,
                    None,
                )
                messages.error(request, 'Restart registration to verify your email.')
                return redirect('register')

            resend_at = request.session.get(
                REGISTRATION_RESEND_AT_SESSION_KEY,
                0,
            )
            if resend_at > now.timestamp():
                messages.info(request, 'Please wait before requesting another code.')
                return redirect('verify_registration_otp')

            code = _generate_otp()
            try:
                challenge = _issue_email_otp(
                    pending_user,
                    code,
                    now,
                    OTP_PURPOSE_REGISTRATION,
                )
            except ImproperlyConfigured:
                messages.error(
                    request,
                    'Unable to send a verification email right now. '
                    'Please try again later.',
                )
                return redirect('register')
            request.session[OTP_SESSION_KEY] = {
                'challenge_id': challenge.pk,
            }
            request.session[REGISTRATION_RESEND_AT_SESSION_KEY] = (
                challenge.resend_at.timestamp()
            )
            request.session.modified = True
            messages.success(request, 'A new verification code has been sent.')
            return redirect('verify_registration_otp')

        messages.error(request, 'Your verification session expired. Request a new code.')
        return redirect(
            'register'
            if purpose == OTP_PURPOSE_REGISTRATION
            else 'password_reset'
        )

    resend_at = (
        challenge.resend_at.timestamp()
        if challenge
        else state.get('resend_at', 0)
    )
    if resend_at > now.timestamp():
        messages.info(request, 'Please wait before requesting another code.')
        return redirect(
            'verify_registration_otp'
            if purpose == OTP_PURPOSE_REGISTRATION
            else 'verify_otp'
        )

    if challenge:
        code = _generate_otp()
        try:
            new_challenge = _issue_email_otp(
                challenge.user,
                code,
                now,
                purpose,
            )
        except ImproperlyConfigured:
            request.session.pop(OTP_SESSION_KEY, None)
            messages.error(
                request,
                'Unable to send a verification email right now. '
                'Please try again later.',
            )
            return redirect(
                'verify_registration_otp'
                if purpose == OTP_PURPOSE_REGISTRATION
                else 'password_reset'
            )
        request.session[OTP_SESSION_KEY] = {
            'challenge_id': new_challenge.pk,
        }
        if purpose == OTP_PURPOSE_REGISTRATION:
            request.session[REGISTRATION_RESEND_AT_SESSION_KEY] = (
                new_challenge.resend_at.timestamp()
            )
    else:
        request.session[OTP_SESSION_KEY] = _unknown_otp_state(now)
    request.session.modified = True
    if purpose == OTP_PURPOSE_REGISTRATION:
        messages.success(request, 'A new verification code has been sent.')
        return redirect('verify_registration_otp')
    messages.success(request, 'If the account exists, a new code has been sent.')
    return redirect('verify_otp')


@never_cache
def set_new_password(request):
    verified = request.session.get(VERIFIED_SESSION_KEY)
    now = timezone.now().timestamp()
    if not verified or verified.get('expires_at', 0) <= now:
        request.session.pop(VERIFIED_SESSION_KEY, None)
        messages.error(request, 'Verify your email before setting a new password.')
        return redirect('password_reset')

    user = User.objects.filter(
        pk=verified.get('user_id'),
        is_active=True,
    ).first()
    if user is None:
        request.session.pop(VERIFIED_SESSION_KEY, None)
        messages.error(request, 'This password reset session is no longer valid.')
        return redirect('password_reset')

    form = PasswordResetSetPasswordForm(
        user,
        request.POST or None,
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        request.session.pop(VERIFIED_SESSION_KEY, None)
        request.session[SUCCESS_SESSION_KEY] = True
        return redirect('password_reset_complete')

    return render(request, 'accounts/set_new_password.html', {
        'form': form,
    })


@require_GET
@never_cache
def password_reset_complete(request):
    if not request.session.pop(SUCCESS_SESSION_KEY, False):
        return redirect('password_reset')
    return render(request, 'accounts/password_reset_complete.html')


def register(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)

        if form.is_valid():
            now = timezone.now()
            try:
                with transaction.atomic():
                    user = form.save()
                    code = _generate_otp()
                    challenge = _issue_email_otp(
                        user,
                        code,
                        now,
                        OTP_PURPOSE_REGISTRATION,
                    )
            except ImproperlyConfigured:
                messages.error(
                    request,
                    'Unable to send a verification email right now. '
                    'Please try again later.',
                )
                return render(request, 'accounts/register.html', {
                    'form': form,
                })

            request.session.cycle_key()
            request.session.pop(OTP_SESSION_KEY, None)
            request.session.pop(VERIFIED_SESSION_KEY, None)
            request.session.pop(SUCCESS_SESSION_KEY, None)
            request.session.pop(REGISTRATION_USER_SESSION_KEY, None)
            request.session.pop(REGISTRATION_RESEND_AT_SESSION_KEY, None)
            request.session[OTP_SESSION_KEY] = {
                'challenge_id': challenge.pk,
            }
            request.session[REGISTRATION_USER_SESSION_KEY] = user.pk
            request.session[REGISTRATION_RESEND_AT_SESSION_KEY] = (
                challenge.resend_at.timestamp()
            )
            request.session.modified = True
            return redirect('verify_registration_otp')
    else:
        form = RegisterForm()

    return render(request, 'accounts/register.html', {
        'form': form
    })


@login_required
@require_GET
def profile(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)

    return render(request, 'accounts/profile.html', {
        'profile': profile,
    })


@login_required
def profile_edit(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        form = ProfileEditForm(
            request.POST,
            request.FILES,
            instance=request.user,
            profile=profile,
        )
        if form.is_valid():
            with transaction.atomic():
                form.save()
            messages.success(request, 'Your profile has been updated.')
            return redirect('profile')
    else:
        form = ProfileEditForm(instance=request.user, profile=profile)

    return render(request, 'accounts/profile_edit.html', {
        'form': form,
        'profile': profile,
    })
