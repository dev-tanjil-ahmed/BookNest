from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import Profile, User


def delete_profile_picture_if_unreferenced(sender, using, storage, name):
    if not sender._base_manager.using(using).filter(avatar=name).exists():
        storage.delete(name)


@receiver(
    post_save,
    sender=User,
    dispatch_uid='accounts.create_user_profile',
)
def create_user_profile(sender, instance, created, using, **kwargs):
    if created:
        Profile.objects.using(using).get_or_create(user=instance)


@receiver(
    pre_save,
    sender=Profile,
    dispatch_uid='accounts.capture_old_profile_avatar',
)
def capture_old_profile_avatar(sender, instance, using, **kwargs):
    instance._old_avatar_name = ''
    if instance.pk is None:
        return

    instance._old_avatar_name = (
        sender._base_manager.using(using)
        .filter(pk=instance.pk)
        .values_list('avatar', flat=True)
        .first()
        or ''
    )


@receiver(
    post_save,
    sender=Profile,
    dispatch_uid='accounts.delete_replaced_profile_avatar',
)
def delete_replaced_profile_avatar(
    sender,
    instance,
    using,
    update_fields=None,
    **kwargs,
):
    if update_fields is not None and 'avatar' not in update_fields:
        return

    old_name = getattr(instance, '_old_avatar_name', '')
    new_name = getattr(instance.avatar, 'name', '') or ''
    if old_name and old_name != new_name:
        storage = sender._meta.get_field('avatar').storage
        transaction.on_commit(
            lambda: delete_profile_picture_if_unreferenced(
                sender,
                using,
                storage,
                old_name,
            ),
            using=using,
        )


@receiver(
    post_delete,
    sender=Profile,
    dispatch_uid='accounts.delete_profile_avatar',
)
def delete_profile_avatar(sender, instance, using, **kwargs):
    avatar = instance.avatar
    name = getattr(avatar, 'name', '') or ''
    if name:
        storage = sender._meta.get_field('avatar').storage
        transaction.on_commit(
            lambda: delete_profile_picture_if_unreferenced(
                sender,
                using,
                storage,
                name,
            ),
            using=using,
        )
