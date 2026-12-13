from decimal import Decimal
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import Group, Permission
from django.core.validators import MinLengthValidator, RegexValidator
from django.utils import timezone
from .models import (
    GROUP_DESCRIPTIONS,
    GROUP_NAMES,
    Category,
    Item,
    Order,
    Profile,
    Review,
    Inspection,
)

User = get_user_model()
COUNTRY_CHOICES = [("", "Choose a Country")] + [
    (country, country)
    for country in (Path(__file__).parent / "data" / "countries.txt")
    .read_text(encoding="utf-8")
    .splitlines()
]


class BootstrapForm:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.label = (field.label or name.replace("_", " ")).title()
            if isinstance(field, forms.IntegerField):
                field.widget.attrs["inputmode"] = (
                    "decimal" if isinstance(field, forms.DecimalField) else "numeric"
                )
                if not isinstance(field, forms.DecimalField):
                    field.widget.attrs["step"] = 1
            field.widget.attrs["class"] = (
                "form-check-input"
                if isinstance(
                    field.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)
                )
                else (
                    "form-select"
                    if isinstance(field.widget, forms.Select)
                    else "form-control"
                )
            )

    def clean(self):
        data = super().clean()
        for name, field in self.fields.items():
            value = str(self.data.get(self.add_prefix(name), ""))
            if isinstance(field, forms.IntegerField) and value and name in data:
                if isinstance(field, forms.DecimalField):
                    value = value.replace(".", "", 1)
                if not value.isascii() or not value.isdecimal():
                    self.add_error(name, "Please enter a valid number.")
        return data


class LoginForm(BootstrapForm, AuthenticationForm):
    pass


class RegistrationForm(BootstrapForm, UserCreationForm):
    email = forms.EmailField(required=True)
    display_name = forms.CharField(max_length=80)
    bio = forms.CharField(
        max_length=500, required=False, widget=forms.Textarea(attrs={"rows": 3})
    )

    class Meta(UserCreationForm.Meta):
        fields = ["username", "email", "display_name", "bio"]

    def save(self, commit=True):
        user = super().save(commit)
        Profile.objects.create(
            user=user,
            display_name=self.cleaned_data["display_name"],
            bio=self.cleaned_data["bio"],
        )
        user.groups.add(Group.objects.get(name="Customers"))
        return user


class ProfileForm(BootstrapForm, forms.ModelForm):
    username = forms.CharField(
        max_length=150, validators=User._meta.get_field("username").validators
    )
    email = forms.EmailField(required=True)
    country = forms.ChoiceField(choices=COUNTRY_CHOICES, required=False)

    class Meta:
        model = Profile
        fields = ["username", "display_name", "bio", "email", "city", "country"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if Item.objects.filter(seller=self.instance.user).exists():
            self.fields["city"].required = True
            self.fields["country"].required = True

    def clean_username(self):
        name = self.cleaned_data["username"]
        if (
            User.objects.filter(username=name)
            .exclude(pk=self.instance.user_id)
            .exists()
        ):
            raise forms.ValidationError("This username is already taken.")
        return name


def validate_address_text(value):
    if sum(character.isalpha() for character in value) < 2:
        raise forms.ValidationError("Enter at least two letters.")
    RegexValidator(
        r"(?i)[<>]|([^\W\d_])\1{3,}",
        inverse_match=True,
        message="Please enter valid details.",
    )(value)


class AddressForm(BootstrapForm, forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name.endswith("postal_code"):
                field.validators.append(
                    RegexValidator(
                        r"\A(?=.{3,12}\Z)(?=.*[0-9])[A-Za-z0-9 -]+\Z",
                        message="Enter a 3–12 character postal code containing a number, using letters, numbers, spaces or hyphens.",
                    )
                )
            elif name != "email":
                field.validators.append(validate_address_text)
                if name.endswith("address"):
                    field.validators.append(MinLengthValidator(5))

    def clean(self):
        data = super().clean()
        prefix = "billing_" if "billing_country" in self.fields else ""
        country = " ".join(data.get(f"{prefix}country", "").split()).casefold()
        postal_field = f"{prefix}postal_code"
        patterns = [
            (("greece", "gr"), r"\A[0-9]{3} ?[0-9]{2}\Z"),
            (("singapore", "sg"), r"\A[0-9]{6}\Z"),
            (
                ("united states", "us", "usa", "united states of america"),
                r"\A[0-9]{5}(?:-[0-9]{4})?\Z",
            ),
        ]
        for countries, pattern in patterns:
            if country in countries and postal_field in data:
                try:
                    RegexValidator(
                        pattern, "Enter a valid postal code for this country."
                    )(data[postal_field])
                except forms.ValidationError as error:
                    self.add_error(postal_field, error)
        return data


class CheckoutForm(AddressForm):
    country = forms.ChoiceField(choices=COUNTRY_CHOICES)

    class Meta:
        model = Order
        fields = [
            "full_name",
            "email",
            "shipping_address",
            "city",
            "postal_code",
            "country",
        ]
        widgets = {"shipping_address": forms.Textarea(attrs={"rows": 2})}


class BillingForm(AddressForm):
    billing_country = forms.ChoiceField(choices=COUNTRY_CHOICES)
    use_required_attribute = False

    class Meta:
        model = Order
        fields = [
            "billing_full_name",
            "billing_address",
            "billing_city",
            "billing_postal_code",
            "billing_country",
        ]
        widgets = {"billing_address": forms.Textarea(attrs={"rows": 2})}


class PaymentForm(BootstrapForm, forms.Form):
    cardholder_name = forms.CharField(
        max_length=100, validators=[validate_address_text]
    )
    card_number = forms.RegexField(
        r"\A(?:[0-9]{4} ?){3}[0-9]{4}\Z",
        max_length=19,
        widget=forms.PasswordInput(
            attrs={"inputmode": "numeric", "pattern": "(?:[0-9]{4} ?){3}[0-9]{4}"}
        ),
        error_messages={"invalid": "Please enter a valid card number."},
    )
    expiry = forms.RegexField(
        r"\A(0[1-9]|1[0-2])/[0-9]{2}\Z",
        max_length=5,
        label="Expiry",
        widget=forms.TextInput(
            attrs={"placeholder": "MM/YY", "pattern": "(0[1-9]|1[0-2])/[0-9]{2}"}
        ),
        error_messages={"invalid": "Enter the expiry as MM/YY."},
    )
    security_code = forms.RegexField(
        r"\A[0-9]{3}\Z",
        max_length=3,
        widget=forms.PasswordInput(
            attrs={"inputmode": "numeric", "pattern": "[0-9]{3}"}
        ),
        error_messages={"invalid": "Enter a three-digit test security code."},
    )

    def clean_expiry(self):
        value = self.cleaned_data["expiry"]
        month, year = map(int, value.split("/"))
        today = timezone.localdate()
        if (2000 + year, month) < (today.year, today.month):
            raise forms.ValidationError("The expiry date has passed.")
        return value


class ItemForm(BootstrapForm, forms.ModelForm):
    price = forms.DecimalField(
        min_value=Decimal("0.01"), max_digits=9, decimal_places=2
    )

    class Meta:
        model = Item
        exclude = ["seller"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class CategoryForm(BootstrapForm, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "parent"]


class AdminUserForm(BootstrapForm, forms.ModelForm):
    group = forms.ModelChoiceField(
        queryset=Group.objects.filter(name__in=GROUP_NAMES),
        empty_label="Choose a Group",
        help_text="Customers include buyers and sellers. Elevated Users are employees. Full Admin has unrestricted access.",
    )
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput,
        help_text="Required for new users. Leave blank to keep an existing password.",
    )

    class Meta:
        model = User
        fields = ["username", "email", "is_active", "group", "password"]

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.instance.pk and not password:
            raise forms.ValidationError("A password is required.")
        return password

    def _post_clean(self):
        from django.contrib.auth.password_validation import validate_password

        super()._post_clean()
        password = self.cleaned_data.get("password")
        if password:
            try:
                validate_password(password, self.instance)
            except forms.ValidationError as error:
                self.add_error("password", error)

    def save(self, commit=True):
        # ModelForm has assigned its optional password field; restore it when blank.
        old_password = (
            User.objects.get(pk=self.instance.pk).password if self.instance.pk else ""
        )
        user = super().save(False)
        user.password = old_password
        if self.cleaned_data["password"]:
            user.set_password(self.cleaned_data["password"])
        group = self.cleaned_data["group"]
        user.is_staff = user.is_superuser = group.name == "Full Admin"
        user.save()
        user.groups.set([group])
        Profile.objects.get_or_create(user=user)
        return user


class GroupForm(BootstrapForm, forms.ModelForm):
    class Meta:
        model = Group
        fields = ["permissions"]
        widgets = {"permissions": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.group_description = GROUP_DESCRIPTIONS.get(self.instance.name, "")
        field = self.fields["permissions"]
        field.label = "Admin Panel Permissions"
        field.label_from_instance = lambda permission: (
            permission.name.replace("Can ", "")
            .replace("change", "edit")
            .replace("item", "listing")
            .title()
            + " in Admin Panel"
        )
        field.queryset = Permission.objects.filter(
            content_type__app_label="market",
            content_type__model__in=["item", "review"],
        ).exclude(codename="add_review")
        field.help_text = (
            "These permissions apply only to the admin panel, not normal browsing. "
            "Buying, selling and editing your own listings do not need them. "
            "Select View together with any other action for the same type."
        )


class ReviewForm(BootstrapForm, forms.ModelForm):
    rating = forms.IntegerField(min_value=1, max_value=5)

    class Meta:
        model = Review
        fields = ["rating", "comment"]


class InspectionRequestForm(BootstrapForm, forms.ModelForm):
    class Meta:
        model = Inspection
        fields = ["submitted_details"]


class InspectionForm(BootstrapForm, forms.ModelForm):
    class Meta:
        model = Inspection
        fields = ["status", "submitted_details", "findings", "inspected_on"]
        widgets = {"inspected_on": forms.DateInput(attrs={"type": "date"})}

    def clean(self):
        data = super().clean()
        if data.get("status") != "pending" and (
            not data.get("findings") or not data.get("inspected_on")
        ):
            raise forms.ValidationError(
                "A published inspection needs findings and an inspection date."
            )
        return data


class SearchForm(BootstrapForm, forms.Form):
    q = forms.CharField(label="Name or model", max_length=120, required=False)
    category = forms.ModelChoiceField(
        queryset=Category.objects.select_related("parent"), required=False
    )
    brand = forms.CharField(max_length=80, required=False)
    nib_size = forms.ChoiceField(
        choices=[("", "Any Nib")] + Item._meta.get_field("nib_size").choices,
        required=False,
    )
    condition = forms.ChoiceField(
        choices=[("", "Any Condition")] + Item._meta.get_field("condition").choices,
        required=False,
    )
    seller = forms.ModelChoiceField(
        queryset=User.objects.filter(item__is_active=True)
        .distinct()
        .order_by("username"),
        required=False,
        empty_label="Any Seller",
    )
    min_price = forms.DecimalField(
        min_value=0, max_digits=9, decimal_places=2, required=False
    )
    max_price = forms.DecimalField(
        min_value=0, max_digits=9, decimal_places=2, required=False
    )
    sort = forms.ChoiceField(
        label="Sort By",
        required=False,
        choices=[
            ("title", "Name: A to Z"),
            ("-title", "Name: Z to A"),
            ("price", "Price: Low to High"),
            ("-price", "Price: High to Low"),
            ("-pk", "Newest Listings"),
        ],
    )

    def clean(self):
        data = super().clean()
        if (
            data.get("min_price") is not None
            and data.get("max_price") is not None
            and data["min_price"] > data["max_price"]
        ):
            raise forms.ValidationError("Minimum price cannot exceed maximum price.")
        return data


class AnalyticsFilterForm(BootstrapForm, forms.Form):
    start = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    category = forms.ModelChoiceField(
        queryset=Category.objects.select_related("parent"), required=False
    )

    def clean(self):
        data = super().clean()
        if (
            data.get("start")
            and data.get("end")
            and not 0 <= (data["end"] - data["start"]).days <= 365
        ):
            raise forms.ValidationError(
                "Choose an ordered date range of at most 366 days."
            )
        return data
