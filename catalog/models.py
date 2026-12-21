from decimal import Decimal

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Author(models.Model):
    name = models.CharField(max_length=150)
    bio = models.TextField(blank=True)
    image = models.ImageField(
        upload_to='authors/',
        max_length=500,
        blank=True,
        null=True
    )

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)

    author = models.ForeignKey(
        Author,
        on_delete=models.PROTECT,
        related_name='books'
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='books'
    )

    publisher = models.CharField(max_length=150, blank=True)
    edition = models.CharField(max_length=50, blank=True)
    isbn = models.CharField(max_length=20, unique=True)
    description = models.TextField(blank=True)

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )

    # Discount percentage: 0 থেকে 100
    discount = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(100)
        ]
    )

    stock = models.PositiveIntegerField(default=0)

    cover_image = models.ImageField(
        upload_to='books/covers/',
        max_length=500,
        blank=True,
        null=True
    )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._generate_unique_slug()
        super().save(*args, **kwargs)

    def _generate_unique_slug(self):
        """Build a URL-safe slug that is guaranteed to be unique.

        Bengali-only titles slugify to an empty string, so fall back to the
        ISBN. Duplicate titles get a numeric suffix instead of crashing with
        an IntegrityError.
        """
        base = slugify(self.title) or slugify(self.isbn) or 'book'
        base = base[:200]
        slug, counter = base, 2
        while Book.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug = f"{base}-{counter}"
            counter += 1
        return slug

    @property
    def final_price(self):
        """Price after applying the percentage discount."""
        if self.discount and self.discount > 0:
            discounted = self.price * (Decimal('100') - self.discount) / Decimal('100')
            return discounted.quantize(Decimal('0.01'))
        return self.price

    @property
    def has_discount(self):
        return bool(self.discount and self.discount > 0)

    def __str__(self):
        return self.title

    class Meta:
        ordering = ['title']


class BookImage(models.Model):
    book = models.ForeignKey(
        Book,
        on_delete=models.CASCADE,
        related_name='images'
    )

    image = models.ImageField(upload_to='books/gallery/', max_length=500)
    alt_text = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"Image for {self.book.title}"
