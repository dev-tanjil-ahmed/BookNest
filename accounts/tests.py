import tempfile
import re
import smtplib
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from django.contrib import admin
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from .forms import OTPVerificationForm
from .models import PasswordResetOTP, Profile


User = get_user_model()


class TemporaryMediaTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.media_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.media_dir.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    @staticmethod
    def make_image(extra_bytes=0):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='green').save(image_buffer, format='PNG')
        image_data = image_buffer.getvalue()
        if extra_bytes:
            image_data += b'0' * extra_bytes
        return image_data

    def create_user_with_avatar(self, username):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password='test-password',
        )
        profile = Profile.objects.get(user=user)
        profile.avatar.save(
            'avatar.png',
            ContentFile(self.make_image()),
            save=True,
        )
        return user, profile


class ProfilePictureCleanupTests(TemporaryMediaTestCase):
    def test_new_user_receives_profile(self):
        user = User.objects.create_user(
            username='new-user',
            email='new-user@example.com',
            password='test-password',
        )

        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_deleting_user_removes_profile_picture(self):
        user, profile = self.create_user_with_avatar('delete-user')
        storage = profile.avatar.storage
        picture_name = profile.avatar.name

        with self.captureOnCommitCallbacks(execute=True):
            user.delete()

        self.assertFalse(storage.exists(picture_name))

    def test_queryset_delete_removes_only_deleted_users_pictures(self):
        first_user, first_profile = self.create_user_with_avatar('bulk-delete-one')
        second_user, second_profile = self.create_user_with_avatar('bulk-delete-two')
        _, retained_profile = self.create_user_with_avatar('retain-picture')
        storage = retained_profile.avatar.storage
        deleted_picture_names = [
            first_profile.avatar.name,
            second_profile.avatar.name,
        ]
        retained_picture_name = retained_profile.avatar.name

        with self.captureOnCommitCallbacks(execute=True):
            User.objects.filter(pk__in=[first_user.pk, second_user.pk]).delete()

        for picture_name in deleted_picture_names:
            self.assertFalse(storage.exists(picture_name))
        self.assertTrue(storage.exists(retained_picture_name))

    def test_deleting_one_user_does_not_remove_picture_still_referenced(self):
        first_user, first_profile = self.create_user_with_avatar('shared-avatar-owner')
        second_user = User.objects.create_user(
            username='shared-avatar-reference',
            email='shared-avatar-reference@example.com',
            password='test-password',
        )
        second_profile = Profile.objects.get(user=second_user)
        second_profile.avatar = first_profile.avatar.name
        second_profile.save(update_fields=['avatar'])
        storage = first_profile.avatar.storage
        picture_name = first_profile.avatar.name

        with self.captureOnCommitCallbacks(execute=True):
            first_user.delete()

        self.assertTrue(storage.exists(picture_name))

        with self.captureOnCommitCallbacks(execute=True):
            second_user.delete()

        self.assertFalse(storage.exists(picture_name))

    def test_admin_delete_removes_profile_picture(self):
        user, profile = self.create_user_with_avatar('admin-delete')
        storage = profile.avatar.storage
        picture_name = profile.avatar.name
        model_admin = admin.site._registry[User]
        request = RequestFactory().post('/admin/accounts/user/')

        with self.captureOnCommitCallbacks(execute=True):
            model_admin.delete_queryset(
                request,
                User.objects.filter(pk=user.pk),
            )

        self.assertFalse(storage.exists(picture_name))

    def test_replacing_picture_removes_old_file(self):
        _, profile = self.create_user_with_avatar('replace-avatar')
        storage = profile.avatar.storage
        old_picture_name = profile.avatar.name

        with self.captureOnCommitCallbacks(execute=True):
            profile.avatar.save(
                'replacement.png',
                ContentFile(self.make_image()),
                save=True,
            )

        profile.refresh_from_db()
        self.assertNotEqual(profile.avatar.name, old_picture_name)
        self.assertFalse(storage.exists(old_picture_name))
        self.assertTrue(storage.exists(profile.avatar.name))

    def test_clearing_picture_removes_old_file(self):
        _, profile = self.create_user_with_avatar('clear-avatar')
        storage = profile.avatar.storage
        picture_name = profile.avatar.name

        profile.avatar = ''
        with self.captureOnCommitCallbacks(execute=True):
            profile.save(update_fields=['avatar'])

        self.assertFalse(storage.exists(picture_name))
        profile.refresh_from_db()
        self.assertFalse(profile.avatar)

    def test_clearing_missing_picture_file_is_safe(self):
        _, profile = self.create_user_with_avatar('missing-avatar-file')
        storage = profile.avatar.storage
        picture_name = profile.avatar.name
        storage.delete(picture_name)

        profile.avatar = ''
        with self.captureOnCommitCallbacks(execute=True):
            profile.save(update_fields=['avatar'])

        profile.refresh_from_db()
        self.assertFalse(profile.avatar)

    def test_deleting_user_without_picture_is_safe(self):
        user = User.objects.create_user(
            username='no-avatar',
            email='no-avatar@example.com',
            password='test-password',
        )

        with self.captureOnCommitCallbacks(execute=True):
            user.delete()


class ProfileViewTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            username='profile-reader',
            email='reader@example.com',
            password='correct-password',
        )
        self.profile = Profile.objects.get(user=self.user)
        self.client.force_login(self.user)

    def test_profile_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse('profile'))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_edit_profile_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse('profile_edit'))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('login'), response.url)

    def test_profile_details_are_read_only_and_link_to_edit_page(self):
        self.user.first_name = 'Ada'
        self.user.last_name = 'Lovelace'
        self.user.save()
        self.profile.phone = '5551234'
        self.profile.address = '42 Book Lane'
        self.profile.save()

        response = self.client.get(reverse('profile'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ada Lovelace')
        self.assertContains(response, 'profile-reader')
        self.assertContains(response, 'reader@example.com')
        self.assertContains(response, '5551234')
        self.assertContains(response, '42 Book Lane')
        self.assertContains(response, reverse('profile_edit'))
        self.assertContains(response, 'Default profile avatar')
        self.assertNotContains(response, 'name="first_name"')
        self.assertNotContains(response, 'name="address"')

    def test_edit_page_updates_user_and_profile_fields(self):
        response = self.client.post(reverse('profile_edit'), {
            'first_name': 'Ada',
            'last_name': 'Lovelace',
            'email': 'ada@example.com',
            'phone': '5551234',
            'address': '42 Book Lane',
        })

        self.assertRedirects(response, reverse('profile'))
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Ada')
        self.assertEqual(self.user.last_name, 'Lovelace')
        self.assertEqual(self.user.email, 'ada@example.com')
        self.assertEqual(self.profile.phone, '5551234')
        self.assertEqual(self.profile.address, '42 Book Lane')

    def test_user_can_only_view_and_update_their_own_profile(self):
        self.user.first_name = 'Private'
        self.user.save()
        other_user = User.objects.create_user(
            username='another-profile-reader',
            first_name='Another',
            email='another@example.com',
            password='another-password',
        )
        self.client.force_login(other_user)

        response = self.client.get(reverse('profile_edit'))

        self.assertContains(response, 'another@example.com')
        self.assertNotContains(response, 'reader@example.com')

        response = self.client.post(reverse('profile_edit'), {
            'first_name': 'Updated',
            'last_name': 'Reader',
            'email': 'another@example.com',
            'phone': '5550000',
            'address': 'Other address',
            'user': self.user.pk,
            'profile': self.profile.pk,
        })

        self.assertRedirects(response, reverse('profile'))
        self.user.refresh_from_db()
        other_user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.first_name, 'Private')
        self.assertEqual(other_user.first_name, 'Updated')
        self.assertEqual(self.profile.phone, '')

    def test_profile_uploads_and_removes_avatar(self):
        response = self.client.post(
            reverse('profile_edit'),
            {
                'first_name': '',
                'last_name': '',
                'email': 'reader@example.com',
                'phone': '',
                'address': '',
                'avatar': SimpleUploadedFile(
                    'reader.png',
                    self.make_image(),
                    content_type='image/png',
                ),
            },
        )

        self.assertRedirects(response, reverse('profile'))
        self.profile.refresh_from_db()
        storage = self.profile.avatar.storage
        picture_name = self.profile.avatar.name
        self.assertTrue(storage.exists(picture_name))

        response = self.client.get(reverse('profile'))
        self.assertContains(response, self.profile.avatar.url)
        self.assertContains(response, 'Edit profile')

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse('profile_edit'),
                {
                    'first_name': '',
                    'last_name': '',
                    'email': 'reader@example.com',
                    'phone': '',
                    'address': '',
                    'avatar': SimpleUploadedFile(
                        'replacement.png',
                        self.make_image(),
                        content_type='image/png',
                    ),
                },
            )

        self.assertRedirects(response, reverse('profile'))
        self.profile.refresh_from_db()
        replacement_name = self.profile.avatar.name
        self.assertNotEqual(replacement_name, picture_name)
        self.assertFalse(storage.exists(picture_name))
        self.assertTrue(storage.exists(replacement_name))

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse('profile_edit'),
                {
                    'first_name': '',
                    'last_name': '',
                    'email': 'reader@example.com',
                    'phone': '',
                    'address': '',
                    'remove_avatar': 'on',
                },
            )

        self.assertRedirects(response, reverse('profile'))
        self.profile.refresh_from_db()
        self.assertFalse(storage.exists(replacement_name))
        self.assertFalse(self.profile.avatar)
        self.assertContains(self.client.get(reverse('profile')), 'Default profile avatar')

    def test_profile_rejects_avatar_larger_than_five_megabytes(self):
        oversized_image = self.make_image(extra_bytes=5 * 1024 * 1024)
        response = self.client.post(
            reverse('profile_edit'),
            {
                'first_name': '',
                'last_name': '',
                'email': 'reader@example.com',
                'phone': '',
                'address': '',
                'avatar': SimpleUploadedFile(
                    'large.png',
                    oversized_image,
                    content_type='image/png',
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The profile photo must be 5 MB or smaller.')
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.avatar)

    def test_profile_rejects_unsupported_or_mislabeled_images(self):
        response = self.client.post(
            reverse('profile_edit'),
            {
                'first_name': '',
                'last_name': '',
                'email': 'reader@example.com',
                'phone': '',
                'address': '',
                'avatar': SimpleUploadedFile(
                    'reader.gif',
                    self.make_image(),
                    content_type='image/gif',
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Choose a JPG, JPEG, PNG, or WEBP image.')
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.avatar)

    def test_profile_rejects_email_used_by_another_user(self):
        User.objects.create_user(
            username='another-reader',
            email='other@example.com',
            password='another-password',
        )

        response = self.client.post(reverse('profile_edit'), {
            'first_name': '',
            'last_name': '',
            'email': 'other@example.com',
            'phone': '',
            'address': '',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'A user with this email address already exists.',
        )


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='booknest-test@gmail.com',
    EMAIL_HOST_PASSWORD='test-app-password',
    DEFAULT_FROM_EMAIL='booknest-test@gmail.com',
)
class AccountAuthFlowTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_user(
            username='auth-reader',
            email='auth-reader@example.com',
            password='correct-password',
        )

    def test_registration_creates_profile_with_phone(self):
        with patch('accounts.views.secrets.randbelow', return_value=12345):
            response = self.client.post(reverse('register'), {
                'username': 'new-reader',
                'first_name': 'New',
                'last_name': 'Reader',
                'email': 'new-reader@example.com',
                'phone': '5559876',
                'password1': 'Register-Strong-Pass-913!',
                'password2': 'Register-Strong-Pass-913!',
            })

        self.assertRedirects(response, reverse('verify_registration_otp'))
        new_user = User.objects.get(username='new-reader')
        self.assertFalse(new_user.is_active)
        self.assertEqual(new_user.profile.phone, '5559876')
        challenge = PasswordResetOTP.objects.get(user=new_user)
        self.assertEqual(challenge.purpose, PasswordResetOTP.PURPOSE_REGISTRATION)
        match = re.search(r'\b([0-9]{6})\b', mail.outbox[0].body)
        self.assertIsNotNone(match)
        code = match.group(1)
        self.assertTrue(check_password(code, challenge.otp_hash))

        response = self.client.get(reverse('verify_registration_otp'))
        self.assertNotContains(response, code)
        response = self.client.post(
            reverse('verify_registration_otp'),
            {f'otp_{index}': digit for index, digit in enumerate(code)},
        )

        self.assertRedirects(response, reverse('profile'))
        new_user.refresh_from_db()
        self.assertTrue(new_user.is_active)
        self.assertFalse(PasswordResetOTP.objects.filter(user=new_user).exists())

    def test_registration_resend_replaces_the_previous_code(self):
        registration_data = {
            'username': 'resend-reader',
            'email': 'resend-reader@example.com',
            'password1': 'Register-Strong-Pass-913!',
            'password2': 'Register-Strong-Pass-913!',
        }
        with patch(
            'accounts.views.secrets.randbelow',
            side_effect=[11111, 122222],
        ):
            self.client.post(reverse('register'), registration_data)
            first_code = re.search(r'\b([0-9]{6})\b', mail.outbox[0].body).group(1)

            challenge = PasswordResetOTP.objects.get(
                user__username='resend-reader',
            )
            challenge.resend_at = timezone.now()
            challenge.save(update_fields=['resend_at'])
            response = self.client.post(
                reverse('resend_registration_otp'),
            )

        self.assertRedirects(response, reverse('verify_registration_otp'))
        second_code = re.search(r'\b([0-9]{6})\b', mail.outbox[1].body).group(1)
        self.assertNotEqual(first_code, second_code)
        response = self.client.post(
            reverse('verify_registration_otp'),
            {f'otp_{index}': digit for index, digit in enumerate(first_code)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, first_code)

        response = self.client.post(
            reverse('verify_registration_otp'),
            {f'otp_{index}': digit for index, digit in enumerate(second_code)},
        )
        self.assertRedirects(response, reverse('profile'))

    def test_registration_delivery_failure_does_not_create_an_account(self):
        code = '112345'
        with (
            patch('accounts.views.secrets.randbelow', return_value=12345),
            patch(
                'accounts.views.send_mail',
                side_effect=smtplib.SMTPException('mail transport failed'),
            ),
        ):
            response = self.client.post(reverse('register'), {
                'username': 'undelivered-reader',
                'email': 'undelivered-reader@example.com',
                'password1': 'Register-Strong-Pass-913!',
                'password2': 'Register-Strong-Pass-913!',
            })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Unable to send a verification email')
        self.assertNotContains(response, code)
        self.assertFalse(User.objects.filter(
            username='undelivered-reader',
        ).exists())
        self.assertFalse(PasswordResetOTP.objects.filter(
            user__username='undelivered-reader',
        ).exists())

    def test_login_uses_email_and_password(self):
        response = self.client.post(reverse('login'), {
            'username': self.user.email.upper(),
            'password': 'correct-password',
        })

        self.assertRedirects(response, reverse('profile'))
        response = self.client.post(reverse('logout'))
        self.assertRedirects(response, reverse('login'))

        response = self.client.post(reverse('login'), {
            'username': self.user.username,
            'password': 'correct-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)

    def test_password_change_still_works(self):
        self.client.force_login(self.user)
        new_password = 'Changed-Strong-Password-913!'

        response = self.client.post(reverse('password_change'), {
            'old_password': 'correct-password',
            'new_password1': new_password,
            'new_password2': new_password,
        })

        self.assertRedirects(response, reverse('password_change_done'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_USER='booknest-test@gmail.com',
    EMAIL_HOST_PASSWORD='test-app-password',
    DEFAULT_FROM_EMAIL='booknest-test@gmail.com',
)
class PasswordResetOTPTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='otp-reader',
            email='otp-reader@example.com',
            password='Original-Strong-Password-913!',
        )

    def request_code(self, email=None):
        response = self.client.post(reverse('password_reset'), {
            'email': email or self.user.email,
        })
        self.assertRedirects(response, reverse('verify_otp'))
        return response

    @staticmethod
    def code_from_email(email):
        match = re.search(r'\b([0-9]{6})\b', email.body)
        if match is None:
            raise AssertionError('The reset email did not contain a six-digit code.')
        return match.group(1)

    @staticmethod
    def otp_form_data(code):
        return {
            f'otp_{index}': digit
            for index, digit in enumerate(code)
        }

    def verify_code(self, code):
        return self.client.post(
            reverse('verify_otp'),
            self.otp_form_data(code),
        )

    def test_otp_generator_returns_six_digits_within_required_bounds(self):
        from .views import _generate_otp

        with patch('accounts.views.secrets.randbelow', return_value=0):
            self.assertEqual(_generate_otp(), '100000')

        with patch('accounts.views.secrets.randbelow', return_value=899999):
            self.assertEqual(_generate_otp(), '999999')

    def test_verification_form_rejects_non_six_digit_values(self):
        short_form = OTPVerificationForm(self.otp_form_data('12345'))
        long_form = OTPVerificationForm({
            **self.otp_form_data('123456'),
            'otp_6': '7',
        })

        self.assertFalse(short_form.is_valid())
        self.assertFalse(long_form.is_valid())

    def test_gmail_smtp_configuration_and_otp_email_delivery(self):
        self.assertEqual(settings.EMAIL_HOST, 'smtp.gmail.com')
        self.assertEqual(settings.EMAIL_PORT, 587)
        self.assertTrue(settings.EMAIL_USE_TLS)

        self.request_code()

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertEqual(mail.outbox[0].from_email, settings.DEFAULT_FROM_EMAIL)
        code = self.code_from_email(mail.outbox[0])
        state = self.client.session['password_reset_otp']
        self.assertEqual(len(code), 6)
        challenge = PasswordResetOTP.objects.get(user=self.user)
        self.assertEqual(state, {'challenge_id': challenge.pk})
        self.assertTrue(check_password(code, challenge.otp_hash))
        self.assertNotIn(code, str(state))
        response = self.client.get(reverse('verify_otp'))
        self.assertContains(response, "We've sent a 6-digit verification code to your email.")
        self.assertNotContains(response, code)

    def test_password_reset_email_requires_smtp_credentials(self):
        from .views import _password_reset_email_sender

        for setting_name in ('EMAIL_HOST_USER', 'EMAIL_HOST_PASSWORD'):
            with self.subTest(setting=setting_name):
                with self.settings(**{setting_name: ''}):
                    with self.assertRaises(ImproperlyConfigured) as error:
                        _password_reset_email_sender()
                    self.assertIn(setting_name, str(error.exception))

    def test_password_reset_email_requires_a_sender_address(self):
        from .views import _password_reset_email_sender

        with self.settings(DEFAULT_FROM_EMAIL=None):
            with self.assertRaisesMessage(
                ImproperlyConfigured,
                'DEFAULT_FROM_EMAIL',
            ):
                _password_reset_email_sender()

    def test_password_reset_email_rejects_an_invalid_sender_address(self):
        from .views import _password_reset_email_sender

        with self.settings(DEFAULT_FROM_EMAIL='not-an-email'):
            with self.assertRaisesMessage(
                ImproperlyConfigured,
                'valid email address',
            ):
                _password_reset_email_sender()

    def test_correct_otp_grants_session_bound_password_access(self):
        self.request_code()
        code = self.code_from_email(mail.outbox[0])

        response = self.verify_code(code)

        self.assertRedirects(response, reverse('set_new_password'))
        self.assertNotIn('password_reset_otp', self.client.session)
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.user).exists())
        self.assertIn('password_reset_verified', self.client.session)
        self.assertEqual(
            self.client.get(reverse('set_new_password')).status_code,
            200,
        )

    def test_incorrect_otp_is_rejected_and_counted(self):
        with patch('accounts.views.secrets.randbelow', return_value=554321):
            self.request_code()
            response = self.verify_code('123456')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'That verification code is incorrect.')
        self.assertEqual(
            PasswordResetOTP.objects.get(user=self.user).attempts,
            1,
        )
        self.assertNotContains(response, '123456')

    def test_smtp_errors_do_not_expose_the_otp(self):
        code = '654321'
        with (
            patch('accounts.views.secrets.randbelow', return_value=int(code) - 100000),
            patch(
                'accounts.views.send_mail',
                side_effect=smtplib.SMTPException('mail transport failed'),
            ),
        ):
            response = self.client.post(reverse('password_reset'), {
                'email': self.user.email,
            })

        self.assertRedirects(response, reverse('password_reset'))
        self.assertNotContains(
            self.client.get(reverse('password_reset')),
            code,
        )
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.user).exists())

    def test_expired_otp_cannot_be_used(self):
        self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        challenge.expires_at = timezone.now()
        challenge.save(update_fields=['expires_at'])

        response = self.verify_code('123456')

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'This code has expired. Request a new code.',
        )
        self.assertNotIn('password_reset_otp', self.client.session)
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.user).exists())

    def test_five_incorrect_attempts_invalidate_otp(self):
        with patch('accounts.views.secrets.randbelow', return_value=899999):
            self.request_code()

            for attempt in range(5):
                response = self.verify_code(f'{attempt:06d}')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Too many incorrect attempts.')
        self.assertNotIn('password_reset_otp', self.client.session)
        self.assertNotContains(response, 'Verify OTP')

    def test_resend_cooldown_and_old_code_invalidation(self):
        with patch(
            'accounts.views.secrets.randbelow',
            side_effect=[11111, 122222],
        ):
            self.request_code()
            first_code = self.code_from_email(mail.outbox[0])

            response = self.client.post(reverse('password_reset'), {
                'email': self.user.email,
            })
            self.assertRedirects(response, reverse('verify_otp'))
            self.assertEqual(len(mail.outbox), 1)

            response = self.client.post(reverse('resend_otp'))

            self.assertRedirects(response, reverse('verify_otp'))
            self.assertEqual(len(mail.outbox), 1)

            challenge = PasswordResetOTP.objects.get(user=self.user)
            challenge.resend_at = timezone.now()
            challenge.save(update_fields=['resend_at'])
            response = self.client.post(reverse('resend_otp'))

            self.assertRedirects(response, reverse('verify_otp'))
            self.assertEqual(len(mail.outbox), 2)
            second_code = self.code_from_email(mail.outbox[1])
            self.assertEqual(first_code, '111111')
            self.assertEqual(second_code, '222222')
            response = self.verify_code(first_code)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'That verification code is incorrect.')
            self.assertRedirects(self.verify_code(second_code), reverse('set_new_password'))

    def test_password_confirmation_mismatch_does_not_change_password(self):
        self.request_code()
        code = self.code_from_email(mail.outbox[0])
        self.verify_code(code)

        response = self.client.post(reverse('set_new_password'), {
            'new_password1': 'Reset-Strong-Password-913!',
            'new_password2': 'Different-Strong-Password-913!',
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'The two password fields didn’t match.')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Original-Strong-Password-913!'))

    def test_successful_reset_and_login_with_new_password(self):
        self.request_code()
        code = self.code_from_email(mail.outbox[0])
        self.verify_code(code)
        new_password = 'Reset-Strong-Password-913!'

        response = self.client.post(reverse('set_new_password'), {
            'new_password1': new_password,
            'new_password2': new_password,
        })

        self.assertRedirects(
            response,
            reverse('password_reset_complete'),
            fetch_redirect_response=False,
        )
        self.assertContains(
            self.client.get(reverse('password_reset_complete')),
            'Password updated',
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.client.logout()
        response = self.client.post(reverse('login'), {
            'username': self.user.email,
            'password': new_password,
        })
        self.assertRedirects(response, reverse('profile'))

    def test_unknown_email_receives_generic_verification_response(self):
        self.request_code('unknown@example.com')

        self.assertEqual(len(mail.outbox), 0)
        response = self.client.get(reverse('verify_otp'))
        self.assertContains(response, 'If an account exists for that address')
        self.assertContains(response, 'Verify OTP')

    def test_password_pages_require_verified_session(self):
        response = self.client.get(reverse('set_new_password'))

        self.assertRedirects(response, reverse('password_reset'))
        response = self.client.get(reverse('password_reset_complete'))
        self.assertRedirects(response, reverse('password_reset'))
        response = self.client.get(reverse('verify_otp'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This verification session is no longer active.')
