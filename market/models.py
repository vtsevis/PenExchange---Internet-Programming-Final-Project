import uuid
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.templatetags.static import static

INSPECTION_PRICE = Decimal("50.00")
GROUP_DESCRIPTIONS = {
    "Customers": "Normal users who can buy, sell and manage their own listings.",
    "Elevated Users": "PenExchange employees who manage listings and moderate reviews.",
    "Full Admin": "Developer / root with unrestricted access.",
}
GROUP_NAMES = tuple(GROUP_DESCRIPTIONS)


def image_path(instance, filename):
    return f'items/{uuid.uuid4().hex}.{filename.rsplit(".", 1)[-1].lower()}'


def validate_image(upload):
    # Accept only small JPEG/PNG files, never HTML or SVG uploads.
    header = upload.read(8)
    upload.seek(0)
    suffix = upload.name.rsplit(".", 1)[-1].lower()
    valid = (suffix in ("jpg", "jpeg") and header.startswith(b"\xff\xd8\xff")) or (
        suffix == "png" and header == b"\x89PNG\r\n\x1a\n"
    )
    if not valid or upload.size > 2 * 1024 * 1024:
        raise ValidationError("Upload a JPEG or PNG image of at most 2 MB.")


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.parent.name} / {self.name}" if self.parent else self.name

    def clean(self):
        if self.parent_id and (
            self.parent_id == self.pk
            or self.parent.parent_id
            or (self.pk and self.children.exists())
        ):
            raise ValidationError(
                "Use one category level and one subcategory level; cycles are not allowed."
            )


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    display_name = models.CharField(max_length=80)
    bio = models.TextField(max_length=500, blank=True)
    city = models.CharField(max_length=100, blank=True, default="")
    country = models.CharField(max_length=80, blank=True, default="")


class Item(models.Model):
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="items"
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    title = models.CharField(max_length=120)
    brand = models.CharField(max_length=80)
    model_name = models.CharField(max_length=80)
    nib_size = models.CharField(
        max_length=12,
        choices=[
            ("EF", "Extra Fine"),
            ("F", "Fine"),
            ("M", "Medium"),
            ("B", "Broad"),
            ("BB", "Double Broad"),
            ("Signature", "Signature"),
            ("Flex", "Flex"),
            ("One Size", "One Size"),
            ("Unknown", "Not Specified"),
        ],
    )
    condition = models.CharField(
        max_length=12,
        choices=[("new", "New"), ("used", "Used"), ("restored", "Restored")],
    )
    filling_system = models.CharField(max_length=80)
    limited_edition = models.BooleanField(default=False)
    limited_edition_serial = models.CharField(max_length=40, blank=True)
    description = models.TextField(max_length=2000)
    price = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    stock = models.PositiveIntegerField(default=1)
    image = models.FileField(
        upload_to=image_path, validators=[validate_image], blank=True
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["title", "pk"]

    def __str__(self):
        return self.title

    def clean(self):
        if self.limited_edition_serial and not self.limited_edition:
            raise ValidationError(
                {
                    "limited_edition_serial": "Select Limited Edition before entering a serial number."
                }
            )

    @property
    def image_url(self):
        return self.image.url if self.image else static("market/pen.jpeg")


class Inspection(models.Model):
    item = models.OneToOneField(
        Item, on_delete=models.CASCADE, related_name="inspection"
    )
    status = models.CharField(
        max_length=10,
        choices=[
            ("pending", "Pending"),
            ("passed", "Passed"),
            ("concerns", "Concerns Noted"),
        ],
        default="pending",
    )
    submitted_details = models.TextField(max_length=2000)
    findings = models.TextField(max_length=2000, blank=True)
    inspected_on = models.DateField(null=True, blank=True)

    def __str__(self):
        return str(self.item)


class Review(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE, related_name="reviews")
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "item"], name="one_review"),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5), name="rating_range"
            ),
        ]


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "item"], name="one_favorite")
        ]


class ItemView(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)


class Search(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    term = models.CharField(max_length=120)
    category = models.ForeignKey(Category, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)


class CartItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    item = models.ForeignKey(Item, on_delete=models.CASCADE)
    quantity = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(99)]
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "item"], name="one_cart_line")
        ]

    @property
    def subtotal(self):
        return self.item.price * self.quantity


class Order(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    full_name = models.CharField(max_length=100, default="")
    email = models.EmailField(default="")
    shipping_address = models.CharField(max_length=250, default="")
    city = models.CharField(max_length=100, default="")
    postal_code = models.CharField(max_length=20, default="")
    country = models.CharField(max_length=80, default="")
    billing_full_name = models.CharField(max_length=100, default="")
    billing_address = models.CharField(max_length=250, default="")
    billing_city = models.CharField(max_length=100, default="")
    billing_postal_code = models.CharField(max_length=20, default="")
    billing_country = models.CharField(max_length=80, default="")
    total = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    checkout_key = models.UUIDField(unique=True, default=uuid.uuid4)
    inspection_requested = models.BooleanField(default=False)
    inspection_fee = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    shipping_fee = models.DecimalField(max_digits=9, decimal_places=2, default=0)

    class Meta:
        ordering = ["-created_at"]


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(Item, null=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=120)
    unit_price = models.DecimalField(max_digits=9, decimal_places=2)
    quantity = models.PositiveSmallIntegerField()
    inspection_fee = models.DecimalField(max_digits=7, decimal_places=2, default=0)

    @property
    def subtotal(self):
        return self.unit_price * self.quantity
