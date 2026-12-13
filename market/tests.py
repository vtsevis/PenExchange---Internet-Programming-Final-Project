"""Integration tests for business rules and access permissions."""

from datetime import timedelta
from decimal import Decimal
import uuid

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Category,
    Profile,
    Item,
    Review,
    Favorite,
    ItemView,
    Search,
    CartItem,
    Order,
    OrderItem,
    Inspection,
)

User = get_user_model()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MarketplaceTests(TestCase):
    CARD_FIELDS = ("cardholder_name", "card_number", "expiry", "security_code")

    @classmethod
    def setUpTestData(cls):
        cls.member = cls.user("member")
        cls.other = cls.user("other")
        cls.seller = cls.user("seller")
        cls.employee = cls.user("employee", role="employee")
        cls.admin = cls.user("administrator", is_staff=True)
        cls.category = Category.objects.create(name="Modern pens")
        cls.child = Category.objects.create(name="Cartridge pens", parent=cls.category)
        cls.other_category = Category.objects.create(name="Vintage pens")
        cls.pen = Item.objects.create(
            category=cls.child,
            seller=cls.seller,
            **cls.item_data(title="Demo Blue", price="10.00"),
        )
        cls.second = Item.objects.create(
            category=cls.other_category,
            seller=cls.other,
            **cls.item_data(title="Demo Black", brand="Other", price="25.00"),
        )
        cls.pen.refresh_from_db()
        cls.second.refresh_from_db()

    @classmethod
    def user(cls, name, role="member", city="Athens", country="Greece", **kwargs):
        root = bool(kwargs.get("is_staff") or kwargs.get("is_superuser"))
        kwargs.update(is_staff=root, is_superuser=root)
        user = User.objects.create_user(
            name, email=f"{name}@example.test", password="Demo-only-9427!", **kwargs
        )
        group = (
            "Full Admin"
            if root
            else ("Elevated Users" if role == "employee" else "Customers")
        )
        user.groups.add(Group.objects.get(name=group))
        Profile.objects.create(user=user, display_name=name, city=city, country=country)
        return user

    @staticmethod
    def item_data(**changes):
        data = dict(
            title="Demo Pen",
            brand="Sample",
            model_name="One",
            nib_size="F",
            condition="used",
            filling_system="Cartridge",
            description="Fictional test listing.",
            price="12.00",
            stock=5,
            is_active=True,
        )
        data.update(changes)
        return data

    @staticmethod
    def checkout_data(**changes):
        data = dict(
            full_name="Alex Reader",
            email="alex@example.test",
            shipping_address="12 Sample Street\nApartment 3",
            city="Athens",
            postal_code="105 57",
            country="Greece",
        )
        data.update(changes)
        return data

    @staticmethod
    def payment_data(**changes):
        data = dict(
            cardholder_name="Alex Reader",
            card_number="4242 4242 4242 4242",
            expiry=(timezone.localdate() + timedelta(days=365)).strftime("%m/%y"),
            security_code="123",
            same_as_shipping="on",
        )
        data.update(changes)
        return data

    @staticmethod
    def billing_data(**changes):
        data = dict(
            billing_full_name="Taylor Writer",
            billing_address="18 Billing Street",
            billing_city="Patras",
            billing_postal_code="262 21",
            billing_country="Greece",
        )
        data.update(changes)
        return data

    def start_payment(self, **shipping):
        key = self.client.get(self.url("checkout")).context["checkout_key"]
        response = self.client.post(
            self.url("checkout"), self.checkout_data(checkout_key=key, **shipping)
        )
        self.assertRedirects(
            response, self.url("payment"), fetch_redirect_response=False
        )
        return self.client.session["checkout_key"]

    def url(self, name, **kwargs):
        return reverse(name, kwargs=kwargs or None)

    def login(self, user=None):
        self.client.force_login(user or self.member)

    def order_record(self, user=None, lines=None):
        lines = lines or [(self.pen, 2)]
        order = Order.objects.create(
            user=user or self.member,
            total=sum((item.price * qty for item, qty in lines), Decimal("0")),
        )
        for item, qty in lines:
            OrderItem.objects.create(
                order=order,
                item=item,
                title=item.title,
                unit_price=item.price,
                quantity=qty,
            )
        return order

    def test_role_matrix_covers_html_and_json(self):
        for name in [
            "dashboard",
            "profile",
            "cart",
            "checkout",
            "payment",
            "orders",
            "manage",
            "analytics",
            "analytics_data",
            "seller",
        ]:
            with self.subTest(visitor=name):
                self.assertIn(
                    self.client.get(self.url(name)).status_code, [302, 401, 403]
                )
        for user in [self.member, self.seller, self.employee]:
            self.login(user)
            for name in ["analytics", "analytics_data"]:
                with self.subTest(user=user.username, page=name):
                    self.assertIn(
                        self.client.get(self.url(name)).status_code, [403, 404]
                    )
            self.assertEqual(self.client.get(self.url("dashboard")).status_code, 200)
            self.assertEqual(self.client.get(self.url("seller")).status_code, 200)
            self.assertEqual(
                self.client.get(self.url("manage")).status_code,
                200 if user == self.employee else 403,
            )
        self.login(self.admin)
        for name in ["manage", "analytics", "analytics_data"]:
            self.assertEqual(self.client.get(self.url(name)).status_code, 200)

    def test_signup_validation_and_no_role_escalation(self):
        data = dict(
            username="newreader",
            email="bad",
            display_name="New Reader",
            password1="Demo-only-9427!",
            password2="different",
        )
        self.client.post(self.url("signup"), data)
        self.assertFalse(User.objects.filter(username="newreader").exists())
        data.update(
            email="new@example.test",
            password2=data["password1"],
            role="admin",
            group=Group.objects.get(name="Full Admin").pk,
            is_staff="on",
            is_superuser="on",
        )
        self.client.post(self.url("signup"), data)
        user = User.objects.get(username="newreader")
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(
            list(user.groups.values_list("name", flat=True)), ["Customers"]
        )
        self.assertTrue(user.check_password(data["password1"]))

    def test_profile_changes_only_current_user_and_never_role(self):
        self.login()
        self.client.post(
            self.url("profile"),
            {
                "username": "renamed",
                "display_name": "Reader",
                "bio": "Pens",
                "email": "updated@example.test",
                "city": "",
                "country": "",
                "role": "seller",
                "group": Group.objects.get(name="Full Admin").pk,
                "is_staff": "on",
                "is_superuser": "on",
                "user": self.other.pk,
            },
        )
        self.member.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.member.email, "updated@example.test")
        self.assertEqual(self.member.username, "renamed")
        self.assertEqual(self.member.profile.display_name, "Reader")
        self.assertEqual(
            (self.member.profile.city, self.member.profile.country), ("", "")
        )
        self.assertEqual(
            list(self.member.groups.values_list("name", flat=True)), ["Customers"]
        )
        self.assertFalse(self.member.is_staff or self.member.is_superuser)
        self.assertEqual(self.other.email, "other@example.test")

    def test_review_ajax_updates_own_record_and_validates_stars(self):
        url = self.url("review", pk=self.pen.pk)
        self.assertIn(self.client.post(url, {"rating": 5}).status_code, [302, 401, 403])
        self.login()
        response = self.client.post(url, {"rating": 4, "comment": "Smooth"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rating"], 4)
        self.client.post(url, {"rating": 5, "comment": "Updated"})
        self.assertEqual(
            Review.objects.filter(user=self.member, item=self.pen).count(), 1
        )
        self.assertEqual(Review.objects.get(user=self.member, item=self.pen).rating, 5)
        for rating in (0, 6, "two", "2.5", "2x", "0_5", "２", "2.0", "1e0"):
            with self.subTest(rating=rating):
                self.assertEqual(
                    self.client.post(url, {"rating": rating}).status_code, 400
                )
                self.assertEqual(
                    Review.objects.get(user=self.member, item=self.pen).rating, 5
                )
        self.login(self.other)
        self.client.post(url, {"rating": 2, "user": self.member.pk})
        self.assertEqual(Review.objects.get(user=self.member, item=self.pen).rating, 5)
        self.assertEqual(Review.objects.get(user=self.other, item=self.pen).rating, 2)

    def test_review_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        url = self.url("review", pk=self.pen.pk)
        self.assertEqual(client.post(url, {"rating": 4}).status_code, 403)
        client.get(self.url("item", pk=self.pen.pk))
        token = client.cookies["csrftoken"].value
        self.assertEqual(
            client.post(url, {"rating": 4}, HTTP_X_CSRFTOKEN=token).status_code, 200
        )

    def test_user_review_text_is_escaped(self):
        payload = '<script>alert("test")</script>'
        Review.objects.create(
            user=self.member, item=self.pen, rating=4, comment=payload
        )
        response = self.client.get(self.url("item", pk=self.pen.pk))
        self.assertNotContains(response, payload)
        self.assertContains(response, "&lt;script&gt;")

    def test_cart_lines_are_owned_and_quantity_is_validated(self):
        line = CartItem.objects.create(user=self.other, item=self.pen, quantity=2)
        self.login()
        self.assertIn(
            self.client.post(
                self.url("cart_update", pk=line.pk), {"quantity": 0}
            ).status_code,
            [403, 404],
        )
        line.refresh_from_db()
        self.assertEqual(line.quantity, 2)
        self.client.post(self.url("cart_add", pk=self.pen.pk), {"quantity": 2})
        mine = CartItem.objects.get(user=self.member, item=self.pen)
        self.assertEqual(mine.quantity, 2)
        for value in ("", "-1", "100", "two", "1.5", "0_1", "１"):
            for name, pk in (("cart_add", self.pen.pk), ("cart_update", mine.pk)):
                with self.subTest(action=name, quantity=value):
                    self.client.post(self.url(name, pk=pk), {"quantity": value})
                    mine.refresh_from_db()
                    self.assertEqual(mine.quantity, 2)
        self.client.post(self.url("cart_update", pk=mine.pk), {"quantity": 0})
        self.assertFalse(CartItem.objects.filter(pk=mine.pk).exists())

    def test_checkout_saves_snapshots_stock_and_is_idempotent(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen, quantity=2)
        key = self.start_payment(total="0.01", shipping_fee="0.01", user=self.other.pk)
        self.assertFalse(Order.objects.exists())
        self.pen.refresh_from_db()
        self.assertEqual(self.pen.stock, 5)
        data = self.payment_data(
            checkout_key=key,
            total="0.01",
            shipping_fee="0.01",
            unit_price="0.01",
            user=self.other.pk,
            shipping_address="Forged payment address",
            inspection=[self.pen.pk],
        )
        self.assertEqual(self.client.post(self.url("payment"), data).status_code, 302)
        order = Order.objects.get(user=self.member)
        for field, value in self.checkout_data().items():
            self.assertEqual(getattr(order, field), value)
        self.assertFalse(order.inspection_requested)
        self.assertEqual(order.inspection_fee, Decimal("0.00"))
        self.assertEqual(order.lines.get().inspection_fee, Decimal("0.00"))
        self.assertEqual(order.shipping_fee, Decimal("5.00"))
        self.assertEqual(order.total, Decimal("25.00"))
        self.assertEqual(order.lines.get().unit_price, Decimal("10.00"))
        self.assertEqual(order.lines.get().quantity, 2)
        self.pen.refresh_from_db()
        self.assertEqual(self.pen.stock, 3)
        self.assertFalse(CartItem.objects.filter(user=self.member).exists())
        self.assertNotIn("checkout_key", self.client.session)
        self.assertNotIn("checkout_draft", self.client.session)
        data["shipping_address"] = "Changed after checkout"
        self.assertRedirects(
            self.client.post(self.url("payment"), data),
            self.url("order", pk=order.pk),
        )
        self.assertEqual(Order.objects.filter(user=self.member).count(), 1)
        self.pen.price = Decimal("99.00")
        self.pen.save()
        self.assertEqual(order.lines.get().unit_price, Decimal("10.00"))
        self.member.email = "changed@example.test"
        self.member.save()
        Profile.objects.filter(user=self.seller).update(
            city="Singapore", country="Singapore"
        )
        order.refresh_from_db()
        self.assertEqual(order.shipping_fee, Decimal("5.00"))
        self.assertEqual(order.total, Decimal("25.00"))
        self.assertEqual(order.email, "alex@example.test")
        self.assertEqual(
            order.shipping_address, self.checkout_data()["shipping_address"]
        )

    def test_checkout_optional_inspection_is_saved_and_queued_once(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen, quantity=2)
        CartItem.objects.create(user=self.member, item=self.second, quantity=1)
        key = self.start_payment(
            inspection=[self.pen.pk, self.pen.pk, 999999],
            inspection_fee="0.01",
        )
        data = self.payment_data(
            checkout_key=key, inspection=[self.second.pk], inspection_fee="0.01"
        )
        response = self.client.get(self.url("payment"))
        self.assertEqual(response.context["shipping_fee"], Decimal("10.00"))
        self.assertEqual(len(response.context["shipping_quotes"]), 2)
        self.assertEqual(response.context["grand_total"], Decimal("155.00"))
        self.client.post(self.url("payment"), data)
        order = Order.objects.get(user=self.member)
        self.assertTrue(order.inspection_requested)
        self.assertEqual(order.inspection_fee, Decimal("100.00"))
        self.assertEqual(order.total, Decimal("155.00"))
        self.assertEqual(
            order.lines.get(item=self.pen).inspection_fee, Decimal("100.00")
        )
        self.assertEqual(
            order.lines.get(item=self.second).inspection_fee, Decimal("0.00")
        )
        self.assertEqual(Inspection.objects.filter(status="pending").count(), 1)
        self.assertFalse(Inspection.objects.filter(item=self.second).exists())
        inspection = Inspection.objects.get(item=self.pen)
        self.assertEqual(inspection.status, "pending")
        self.assertIn(f"order #{order.pk}", inspection.submitted_details)
        self.assertContains(self.client.get(self.url("order", pk=order.pk)), "Pending")
        self.assertContains(self.client.get(self.url("order", pk=order.pk)), "€100.00")
        self.assertContains(
            self.client.get(self.url("order", pk=order.pk)), "Not Requested"
        )
        inspection.status = "passed"
        inspection.save()
        self.client.post(self.url("payment"), data)
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, "passed")
        self.assertEqual(Order.objects.filter(user=self.member).count(), 1)
        order.refresh_from_db()
        self.assertEqual(order.total, Decimal("155.00"))
        self.assertContains(self.client.get(self.url("order", pk=order.pk)), "Passed")

    def test_invalid_checkout_is_atomic_and_empty_cart_creates_no_order(self):
        self.login()
        self.client.post(self.url("checkout"), {"checkout_key": uuid.uuid4()})
        self.assertFalse(Order.objects.exists())
        CartItem.objects.create(user=self.member, item=self.pen, quantity=1)
        CartItem.objects.create(user=self.member, item=self.second, quantity=6)
        key = self.start_payment(inspection=[self.pen.pk, self.second.pk])
        self.client.post(self.url("payment"), self.payment_data(checkout_key=key))
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.assertFalse(Inspection.objects.filter(item=self.pen).exists())
        self.pen.refresh_from_db()
        self.assertEqual(self.pen.stock, 5)
        self.assertEqual(CartItem.objects.filter(user=self.member).count(), 2)

    def test_checkout_rejects_invalid_details_without_side_effects(self):
        self.login()
        line = CartItem.objects.create(user=self.member, item=self.pen, quantity=2)
        key = self.client.get(self.url("checkout")).context["checkout_key"]
        limits = dict(
            full_name=100,
            email=254,
            shipping_address=250,
            city=100,
            postal_code=20,
            country=80,
        )
        invalid = [
            (field, value)
            for field, limit in limits.items()
            for value in ("", "   ", "x" * (limit + 1))
        ] + [
            ("email", "not-an-email"),
            ("full_name", "g"),
            ("full_name", "12345"),
            ("shipping_address", "gggggg"),
            ("shipping_address", "1 AB"),
            ("shipping_address", '<script>alert("test")</script>'),
            ("city", "g"),
            ("city", "GgGg"),
            ("country", "g"),
            ("country", "Atlantis"),
            ("country", "123"),
            ("postal_code", "gggggg"),
            ("postal_code", "105@57"),
            ("postal_code", "１２３４５"),
        ]
        for field, value in invalid:
            with self.subTest(field=field, value=value):
                data = self.checkout_data(
                    checkout_key=key, inspection=[self.pen.pk], **{field: value}
                )
                response = self.client.post(self.url("checkout"), data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                self.assertEqual(response.context["form"][field].value(), value)
                self.assertEqual(response.context["selected"], {str(self.pen.pk)})
                self.assertFalse(Order.objects.exists())
                self.assertFalse(OrderItem.objects.exists())
                self.assertFalse(Inspection.objects.exists())
                self.pen.refresh_from_db()
                line.refresh_from_db()
                self.assertEqual(self.pen.stock, 5)
                self.assertEqual(line.quantity, 2)

    def test_checkout_rejects_invalid_stored_quantities(self):
        self.login()
        self.pen.stock = 200
        self.pen.save()
        line = CartItem.objects.create(user=self.member, item=self.pen)
        for quantity in (0, 100):
            with self.subTest(quantity=quantity):
                line.quantity = quantity
                line.save()
                key = self.start_payment()
                self.client.post(
                    self.url("payment"), self.payment_data(checkout_key=key)
                )
                self.assertFalse(Order.objects.exists())
                self.pen.refresh_from_db()
                self.assertEqual(self.pen.stock, 200)
                self.assertTrue(CartItem.objects.filter(pk=line.pk).exists())

    def test_checkout_requires_csrf_and_matching_checkout_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.member)
        CartItem.objects.create(user=self.member, item=self.pen)
        client.get(self.url("checkout"))
        csrf = client.cookies["csrftoken"].value
        for stage, fields in (
            ("checkout", self.checkout_data()),
            ("payment", self.payment_data()),
        ):
            data = dict(fields, checkout_key=client.session["checkout_key"])
            self.assertEqual(client.post(self.url(stage), data).status_code, 403)
            for token in (None, "not-a-uuid", str(uuid.uuid4())):
                with self.subTest(stage=stage, token=token):
                    invalid = dict(fields)
                    if token is not None:
                        invalid["checkout_key"] = token
                    response = client.post(
                        self.url(stage), invalid, HTTP_X_CSRFTOKEN=csrf
                    )
                    self.assertEqual(response.status_code, 400)
                    self.assertFalse(Order.objects.exists())
            self.assertEqual(
                client.post(self.url(stage), data, HTTP_X_CSRFTOKEN=csrf).status_code,
                302,
            )
            self.assertEqual(Order.objects.count(), 0 if stage == "checkout" else 1)

    def test_checkout_treats_customer_text_as_data_and_escapes_html(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen)
        sql_text = "Robert'); DROP TABLE market_order; --"
        script = '<script>alert("test")</script>'
        key = self.start_payment(full_name=sql_text)
        self.client.post(self.url("payment"), self.payment_data(checkout_key=key))
        order = Order.objects.get(user=self.member)
        self.assertEqual(order.full_name, sql_text)
        self.assertEqual(Item.objects.count(), 2)
        Order.objects.filter(pk=order.pk).update(shipping_address=script)
        response = self.client.get(self.url("order", pk=order.pk))
        self.assertNotContains(response, script)
        self.assertContains(response, "&lt;script&gt;")
        self.login(self.other)
        self.assertEqual(
            self.client.get(self.url("order", pk=order.pk)).status_code, 404
        )

    def test_payment_requires_shipping_and_valid_test_details(self):
        from .forms import PaymentForm

        self.login()
        line = CartItem.objects.create(user=self.member, item=self.pen)
        self.assertRedirects(self.client.get(self.url("payment")), self.url("checkout"))
        key = self.client.session["checkout_key"]
        self.assertRedirects(
            self.client.post(self.url("payment"), self.payment_data(checkout_key=key)),
            self.url("checkout"),
        )
        self.assertFalse(Order.objects.exists())
        key = self.start_payment(inspection=[self.pen.pk])
        response = self.client.get(self.url("payment"))
        self.assertIn("no-store", response.headers["Cache-Control"])
        previous_month = timezone.localdate().replace(day=1) - timedelta(days=1)
        invalid = [
            (field, value) for field in self.CARD_FIELDS for value in ("", "   ")
        ] + [
            ("cardholder_name", "x" * 101),
            ("cardholder_name", "g"),
            ("cardholder_name", "GgGg"),
            ("card_number", "x4242424242424242"),
            ("card_number", "424242424242abcd"),
            ("card_number", "111111111111111"),
            ("card_number", "4242_4242_4242_4242"),
            ("expiry", "00/30"),
            ("expiry", "13/30"),
            ("expiry", "ab/cd"),
            ("expiry", previous_month.strftime("%m/%y")),
            ("security_code", "12"),
            ("security_code", "1234"),
            ("security_code", "12a"),
            ("security_code", "１２３"),
        ]
        for field, value in invalid:
            with self.subTest(field=field, value=value):
                data = self.payment_data(checkout_key=key, **{field: value})
                response = self.client.post(self.url("payment"), data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                self.assertNotContains(response, 'value="4242 4242 4242 4242"')
                self.assertNotContains(response, 'value="123"')
                self.assertFalse(Order.objects.exists())
                self.assertFalse(Inspection.objects.exists())
                self.pen.refresh_from_db()
                line.refresh_from_db()
                self.assertEqual((self.pen.stock, line.quantity), (5, 1))
        for field in self.CARD_FIELDS:
            self.assertNotIn(field, str(dict(self.client.session)))
        self.assertTrue(
            PaymentForm(self.payment_data(card_number="4111 1111 1111 1111")).is_valid()
        )
        self.client.post(
            self.url("payment"),
            self.payment_data(
                checkout_key=key,
                card_number="1111111111111111",
                expiry=timezone.localdate().strftime("%m/%y"),
                security_code="000",
            ),
        )
        order = Order.objects.get(user=self.member)
        self.assertTrue(set(self.CARD_FIELDS).isdisjoint(vars(order)))
        self.assertNotIn("checkout_draft", self.client.session)

    def test_payment_rejects_cart_changes(self):
        self.login()
        for change in ("quantity", "price", "seller", "add", "remove"):
            with self.subTest(change=change):
                CartItem.objects.filter(user=self.member).delete()
                Item.objects.filter(pk=self.pen.pk).update(
                    price="10.00", seller=self.seller
                )
                line = CartItem.objects.create(user=self.member, item=self.pen)
                key = self.start_payment(inspection=[self.pen.pk])
                if change == "quantity":
                    CartItem.objects.filter(pk=line.pk).update(quantity=2)
                elif change == "price":
                    Item.objects.filter(pk=self.pen.pk).update(price="12.00")
                elif change == "seller":
                    Item.objects.filter(pk=self.pen.pk).update(seller=self.other)
                elif change == "add":
                    CartItem.objects.create(user=self.member, item=self.second)
                else:
                    line.delete()
                response = self.client.post(
                    self.url("payment"), self.payment_data(checkout_key=key)
                )
                self.assertRedirects(response, self.url("cart"))
                self.assertFalse(Order.objects.exists())
                self.assertFalse(Inspection.objects.exists())
                self.pen.refresh_from_db()
                self.assertEqual(self.pen.stock, 5)

    def test_payment_rejects_replaced_shipping_draft(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen)
        old_key = self.start_payment(inspection=[self.pen.pk])
        key = self.start_payment(shipping_address="34 Changed Street", inspection=[])
        self.assertNotEqual(key, old_key)
        response = self.client.post(
            self.url("payment"), self.payment_data(checkout_key=old_key)
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.client.post(self.url("payment"), self.payment_data(checkout_key=key))
        order = Order.objects.get(user=self.member)
        self.assertEqual(order.shipping_address, "34 Changed Street")
        self.assertFalse(order.inspection_requested)

    def test_payment_returns_invalid_saved_shipping_to_checkout(self):
        self.login()
        line = CartItem.objects.create(user=self.member, item=self.pen, quantity=2)
        invalid = dict(
            full_name="g",
            shipping_address="gggggg",
            city="g",
            postal_code="gggggg",
            country="g",
        )
        for method in ("get", "post"):
            with self.subTest(method=method):
                key = self.start_payment(inspection=[self.pen.pk])
                session = self.client.session
                session["checkout_draft"]["shipping"].update(invalid)
                session.save()
                data = self.payment_data(checkout_key=key) if method == "post" else {}
                response = getattr(self.client, method)(
                    self.url("payment"), data, follow=True
                )
                self.assertRedirects(response, self.url("checkout"))
                for field, value in invalid.items():
                    self.assertIn(field, response.context["form"].errors)
                    self.assertEqual(response.context["form"][field].value(), value)
                self.assertEqual(response.context["selected"], {str(self.pen.pk)})
                self.assertFalse(Order.objects.exists())
                self.assertFalse(OrderItem.objects.exists())
                self.assertFalse(Inspection.objects.exists())
                self.pen.refresh_from_db()
                line.refresh_from_db()
                self.assertEqual((self.pen.stock, line.quantity), (5, 2))

    def test_billing_defaults_to_trusted_shipping_details(self):
        from django.forms import Select

        self.login()
        CartItem.objects.create(user=self.member, item=self.pen)
        key = self.start_payment()
        shipping_country = self.client.get(self.url("checkout")).context["form"][
            "country"
        ]
        response = self.client.get(self.url("payment"))
        self.assertTrue(response.context["same_as_shipping"])
        billing_country = response.context["billing_form"]["billing_country"]
        self.assertEqual(
            list(shipping_country.field.choices), list(billing_country.field.choices)
        )
        for field in (shipping_country, billing_country):
            self.assertIsInstance(field.field.widget, Select)
            self.assertEqual(field.field.widget.attrs["class"], "form-select")
            self.assertIn('<option value="Greece" selected>', str(field))
        data = self.payment_data(
            checkout_key=key,
            **self.billing_data(
                billing_full_name="x" * 101, billing_country="Atlantis"
            ),
        )
        self.client.post(self.url("payment"), data)
        order = Order.objects.get(user=self.member)
        for field, value in self.checkout_data().items():
            if field != "email":
                billing_field = (
                    "billing_address"
                    if field == "shipping_address"
                    else f"billing_{field}"
                )
                self.assertEqual(getattr(order, billing_field), value)

    def test_separate_billing_is_saved_escaped_and_private(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen)
        key = self.start_payment(
            full_name="Élodie Παπαδοπούλου", shipping_address="12 Οδός Ακαδημίας"
        )
        script = '<script>alert("billing")</script>'
        billing = self.billing_data(
            billing_full_name="李 明",
            billing_address="12 Jalan Émeraude",
            billing_city="Singapore",
            billing_postal_code="238801",
            billing_country="Singapore",
        )
        data = self.payment_data(checkout_key=key, **billing)
        data.pop("same_as_shipping")
        self.client.post(self.url("payment"), data)
        order = Order.objects.get(user=self.member)
        self.assertEqual(order.shipping_fee, Decimal("5.00"))
        self.assertEqual(order.total, Decimal("15.00"))
        for field, value in billing.items():
            self.assertEqual(getattr(order, field), value)
        self.assertEqual(order.full_name, "Élodie Παπαδοπούλου")
        self.assertEqual(order.shipping_address, "12 Οδός Ακαδημίας")
        Order.objects.filter(pk=order.pk).update(billing_address=script)
        response = self.client.get(self.url("order", pk=order.pk))
        self.assertNotContains(response, script)
        self.assertContains(response, "&lt;script&gt;")
        self.assertContains(response, billing["billing_full_name"])
        self.login(self.other)
        self.assertEqual(
            self.client.get(self.url("order", pk=order.pk)).status_code, 404
        )

    def test_separate_billing_validation_has_no_checkout_side_effects(self):
        self.login()
        line = CartItem.objects.create(user=self.member, item=self.pen, quantity=2)
        key = self.start_payment(inspection=[self.pen.pk])
        limits = dict(
            billing_full_name=100,
            billing_address=250,
            billing_city=100,
            billing_postal_code=20,
            billing_country=80,
        )
        invalid = [
            (field, value)
            for field, limit in limits.items()
            for value in ("", "   ", "x" * (limit + 1))
        ] + [
            ("billing_full_name", "g"),
            ("billing_address", "GgGgGg"),
            ("billing_address", '<script>alert("billing")</script>'),
            ("billing_city", "g"),
            ("billing_country", "g"),
            ("billing_country", "Atlantis"),
            ("billing_country", "123"),
            ("billing_postal_code", "gggggg"),
        ]
        for field, value in invalid:
            with self.subTest(field=field, value=value):
                data = self.payment_data(
                    checkout_key=key,
                    same_as_shipping="",
                    **self.billing_data(**{field: value}),
                )
                response = self.client.post(self.url("payment"), data)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.context["same_as_shipping"])
                form = response.context["billing_form"]
                self.assertIn(field, form.errors)
                self.assertEqual(form[field].value(), value)
                self.assertFalse(Order.objects.exists())
                self.assertFalse(OrderItem.objects.exists())
                self.assertFalse(Inspection.objects.exists())
                self.pen.refresh_from_db()
                line.refresh_from_db()
                self.assertEqual((self.pen.stock, line.quantity), (5, 2))

    def test_shipping_and_billing_postal_formats(self):
        from .forms import BillingForm, CheckoutForm

        cases = (
            ("Greece", "105 57", "123456"),
            ("Greece", "10557", "AB123"),
            ("Singapore", "238801", "12345"),
            ("Singapore", "238801", "238 801"),
            ("United States", "07102", "123456"),
            ("United States", "07102-1234", "07102-123"),
            ("United States", "07102", "AB123"),
            ("United States", "07102-1234", "07102 1234"),
            ("United Kingdom", "SW1A 1AA", "ABCDEFGHIJKLM1"),
        )
        for form_class, prefix, data in (
            (CheckoutForm, "", self.checkout_data()),
            (BillingForm, "billing_", self.billing_data()),
        ):
            for country, valid, invalid in cases:
                with self.subTest(form=form_class.__name__, country=country):
                    data[f"{prefix}country"] = country
                    data[f"{prefix}postal_code"] = valid
                    form = form_class(data=data)
                    self.assertTrue(form.is_valid(), form.errors)
                    data[f"{prefix}postal_code"] = invalid
                    self.assertIn(f"{prefix}postal_code", form_class(data=data).errors)

    def test_shipping_rates_apply_once_per_seller_and_normalize_locations(self):
        from .views import shipping_quotes

        Profile.objects.filter(user=self.seller).update(
            city="Newark", country="United  States"
        )
        singapore = self.user("singapore_seller", city="Singapore", country="Singapore")
        extra = Item.objects.create(
            category=self.category,
            seller=self.seller,
            **self.item_data(title="Extra Pen"),
        )
        overseas = Item.objects.create(
            category=self.category,
            seller=singapore,
            **self.item_data(title="Overseas Pen"),
        )
        for item, quantity in (
            (self.pen, 2),
            (extra, 3),
            (self.second, 1),
            (overseas, 1),
        ):
            CartItem.objects.create(user=self.member, item=item, quantity=quantity)
        lines = list(CartItem.objects.filter(user=self.member).select_related("item"))
        names = (self.seller.username, self.other.username, singapore.username)
        for city, country, expected in (
            (" newark ", " us ", (5, 20, 20)),
            ("Trenton", "USA", (10, 20, 20)),
            ("Newark", "United States of America", (5, 20, 20)),
            (" ATHENS ", "GR", (20, 5, 20)),
            ("Patras", "Greece", (20, 10, 20)),
            ("Singapore", "sg", (20, 20, 5)),
        ):
            with self.subTest(city=city, country=country):
                quotes = shipping_quotes(lines, {"city": city, "country": country})
                fees = {quote["seller"]: quote["fee"] for quote in quotes}
                self.assertEqual(len(quotes), 3)
                self.assertEqual(
                    [fees[name] for name in names], [Decimal(fee) for fee in expected]
                )
        for alias in ("UK", "GB"):
            Profile.objects.filter(user=self.seller).update(
                city="London", country=alias
            )
            line = CartItem.objects.select_related("item__seller__profile").get(
                user=self.member, item=self.pen
            )
            quote = shipping_quotes(
                [line], {"city": "London", "country": "United Kingdom"}
            )
            self.assertEqual(quote[0]["fee"], Decimal("5.00"))

    def test_checkout_rejects_changed_or_missing_seller_locations(self):
        self.login()
        line = CartItem.objects.create(user=self.member, item=self.pen)
        for city, country in (("Patras", "Greece"), (" ", "Greece"), ("Athens", "")):
            with self.subTest(city=city, country=country):
                Profile.objects.filter(user=self.seller).update(
                    city="Athens", country="Greece"
                )
                key = self.start_payment()
                Profile.objects.filter(user=self.seller).update(
                    city=city, country=country
                )
                response = self.client.post(
                    self.url("payment"), self.payment_data(checkout_key=key)
                )
                self.assertRedirects(response, self.url("cart"))
                if not city.strip() or not country.strip():
                    response = self.client.post(
                        self.url("checkout"), self.checkout_data(checkout_key=key)
                    )
                    self.assertRedirects(response, self.url("cart"))
                self.assertFalse(Order.objects.exists())
                self.pen.refresh_from_db()
                line.refresh_from_db()
                self.assertEqual((self.pen.stock, line.quantity), (5, 1))

    def test_seller_location_is_required_editable_and_visible_on_listings(self):
        for user in (self.seller, self.other):
            with self.subTest(user=user.username):
                Profile.objects.filter(user=user).update(city="", country="")
                self.login(user)
                self.assertRedirects(
                    self.client.get(self.url("seller_new")), self.url("profile")
                )
                data = dict(
                    username=user.username,
                    email=user.email,
                    display_name=user.username,
                    city="Newark",
                    country="United States",
                )
                for field, value in (
                    ("city", " "),
                    ("country", " "),
                    ("country", "Atlantis"),
                ):
                    response = self.client.post(
                        self.url("profile"), dict(data, **{field: value})
                    )
                    self.assertIn(field, response.context["form"].errors)
                self.assertEqual(
                    self.client.post(self.url("profile"), data).status_code, 302
                )
                profile = Profile.objects.get(user=user)
                self.assertEqual(
                    (profile.city, profile.country), ("Newark", "United States")
                )
                self.assertEqual(
                    self.client.get(self.url("seller_new")).status_code, 200
                )
        for url in (self.url("catalogue"), self.url("item", pk=self.pen.pk)):
            response = self.client.get(url)
            self.assertContains(response, "Newark")
            self.assertContains(response, "United States")
        for user in (self.employee, self.admin):
            Profile.objects.filter(user=user).update(city="", country="")
            self.login(user)
            url = self.url("manage_new", kind="items")
            self.assertRedirects(self.client.get(url), self.url("profile"))
            self.assertRedirects(
                self.client.post(url, self.item_data(category=self.child.pk)),
                self.url("profile"),
            )
            self.assertFalse(Item.objects.filter(seller=user).exists())
        self.login()
        Profile.objects.filter(user=self.member).update(city="", country="")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_order_detail_is_private(self):
        order = self.order_record()
        self.login(self.other)
        self.assertIn(
            self.client.get(self.url("order", pk=order.pk)).status_code, [403, 404]
        )
        self.login()
        self.assertEqual(
            self.client.get(self.url("order", pk=order.pk)).status_code, 200
        )

    def test_catalogue_search_filters_include_subcategories(self):
        response = self.client.get(
            self.url("catalogue"),
            {
                "q": "Blue",
                "brand": "Sample",
                "category": self.category.pk,
                "nib_size": "F",
                "min_price": "9.50",
                "max_price": "10.50",
            },
        )
        self.assertEqual(list(response.context["page_obj"]), [self.pen])
        response = self.client.get(self.url("catalogue"), {"q": "' OR 1=1 --"})
        self.assertEqual(len(response.context["page_obj"]), 0)
        response = self.client.get(
            self.url("catalogue"), {"min_price": 50, "max_price": 10}
        )
        self.assertTrue(response.context["form"].errors)
        for field in ("min_price", "max_price"):
            for value in ("ten", "1_0", "１２", "1e1"):
                with self.subTest(field=field, value=value):
                    response = self.client.get(self.url("catalogue"), {field: value})
                    self.assertIn(field, response.context["form"].errors)
                    self.assertEqual(response.context["page_obj"].paginator.count, 0)
                    self.assertContains(response, f'id="id_{field}_error"')
                    self.assertContains(
                        response, f'aria-describedby="id_{field}_error"'
                    )

    def test_catalogue_condition_filter_accepts_only_known_conditions(self):
        self.second.condition = "new"
        self.second.save()
        restored = Item.objects.create(
            category=self.child, **self.item_data(condition="restored")
        )
        for condition, item in [
            ("used", self.pen),
            ("new", self.second),
            ("restored", restored),
        ]:
            with self.subTest(condition=condition):
                response = self.client.get(
                    self.url("catalogue"), {"condition": condition}
                )
                self.assertEqual(list(response.context["page_obj"]), [item])
        response = self.client.get(self.url("catalogue"), {"condition": "unknown"})
        self.assertIn("condition", response.context["form"].errors)
        self.assertEqual(response.context["page_obj"].paginator.count, 0)

    def test_catalogue_seller_filter_combines_with_condition_and_pagination(self):
        extras = [
            Item.objects.create(
                category=self.child,
                seller=self.seller,
                **self.item_data(title=f"Seller Pen {number}"),
            )
            for number in range(12)
        ]
        for changes in ({"condition": "new"}, {"is_active": False}):
            Item.objects.create(
                category=self.child, seller=self.seller, **self.item_data(**changes)
            )
        query = {"seller": self.seller.pk}
        response = self.client.get(self.url("catalogue"), query)
        self.assertEqual(response.context["page_obj"].paginator.count, 14)
        query.update(condition="used", sort="price")
        response = self.client.get(self.url("catalogue"), query)
        self.assertEqual(response.context["page_obj"].paginator.count, 13)
        self.assertEqual(list(response.context["page_obj"]), [self.pen] + extras[:-1])
        self.assertContains(
            response,
            f"seller={self.seller.pk}&amp;condition=used&amp;sort=price&amp;page=2",
        )
        response = self.client.get(self.url("catalogue"), {**query, "page": 2})
        self.assertEqual(list(response.context["page_obj"]), extras[-1:])
        for seller in (self.member.pk, "invalid", 999999):
            with self.subTest(seller=seller):
                response = self.client.get(self.url("catalogue"), {"seller": seller})
                self.assertIn("seller", response.context["form"].errors)
                self.assertEqual(response.context["page_obj"].paginator.count, 0)

    def test_catalogue_sorting_is_validated_and_preserved_with_filters(self):
        expected = {
            "": [self.second, self.pen],
            "title": [self.second, self.pen],
            "-title": [self.pen, self.second],
            "price": [self.pen, self.second],
            "-price": [self.second, self.pen],
            "-pk": [self.second, self.pen],
        }
        for sort, items in expected.items():
            with self.subTest(sort=sort):
                response = self.client.get(self.url("catalogue"), {"sort": sort})
                self.assertEqual(list(response.context["page_obj"]), items)
        extras = [
            Item.objects.create(
                category=self.child,
                **self.item_data(title=f"Sort {number}", price="10.00"),
            )
            for number in range(12)
        ]
        query = {"brand": "Sample", "sort": "price"}
        response = self.client.get(self.url("catalogue"), query)
        self.assertEqual(response.context["page_obj"].paginator.count, 13)
        self.assertEqual(list(response.context["page_obj"]), [self.pen] + extras[:-1])
        self.assertContains(response, 'href="?brand=Sample&amp;sort=price&amp;page=2"')
        response = self.client.get(self.url("catalogue"), {**query, "page": 2})
        self.assertEqual(list(response.context["page_obj"]), extras[-1:])
        response = self.client.get(self.url("catalogue"), {"sort": "seller__password"})
        self.assertIn("sort", response.context["form"].errors)
        self.assertEqual(response.context["page_obj"].paginator.count, 0)

    def test_admin_in_site_crud_for_categories_items_and_users(self):
        self.login(self.admin)
        self.client.post(
            self.url("manage_new", kind="categories"), {"name": "Test category"}
        )
        category = Category.objects.get(name="Test category")
        data = self.item_data(category=category.pk, title="Admin item")
        self.client.post(self.url("manage_new", kind="items"), data)
        item = Item.objects.get(title="Admin item")
        data["title"] = "Edited item"
        self.client.post(self.url("manage_edit", kind="items", pk=item.pk), data)
        item.refresh_from_db()
        self.assertEqual(item.title, "Edited item")
        user_data = {
            "username": "managed",
            "email": "managed@example.test",
            "is_active": "on",
            "group": Group.objects.get(name="Elevated Users").pk,
            "password": "Demo-managed-8429!",
        }
        self.client.post(self.url("manage_new", kind="users"), user_data)
        user = User.objects.get(username="managed")
        for url in (
            self.url("manage_new", kind="users"),
            self.url("manage_edit", kind="users", pk=user.pk),
        ):
            invalid = dict(
                user_data, username="UncommonKoala7429", password="UncommonKoala7429"
            )
            response = self.client.post(url, invalid)
            self.assertIn("password", response.context["form"].errors)
            self.assertFalse(User.objects.filter(username=invalid["username"]).exists())
        self.assertEqual(
            list(user.groups.values_list("name", flat=True)), ["Elevated Users"]
        )
        self.assertFalse(user.is_staff or user.is_superuser)
        user_data.update(group=Group.objects.get(name="Full Admin").pk, password="")
        self.client.post(self.url("manage_edit", kind="users", pk=user.pk), user_data)
        user.refresh_from_db()
        self.assertTrue(user.is_staff and user.is_superuser)
        self.assertEqual(
            list(user.groups.values_list("name", flat=True)), ["Full Admin"]
        )
        user_data["group"] = Group.objects.get(name="Customers").pk
        self.client.post(self.url("manage_edit", kind="users", pk=user.pk), user_data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Demo-managed-8429!"))
        self.assertEqual(
            list(user.groups.values_list("name", flat=True)), ["Customers"]
        )
        self.assertFalse(user.is_staff or user.is_superuser)
        for kind, obj in [("items", item), ("categories", category), ("users", user)]:
            self.client.post(self.url("manage_delete", kind=kind, pk=obj.pk))
            self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_elevated_moderation_checks_each_permission(self):
        review = Review.objects.create(user=self.member, item=self.pen, rating=5)
        own_item = Item.objects.create(
            seller=self.employee, category=self.child, **self.item_data()
        )
        self.login(self.employee)
        self.client.post(
            self.url("manage_edit", kind="items", pk=self.second.pk),
            self.item_data(category=self.child.pk, title="Moderated Pen"),
        )
        self.second.refresh_from_db()
        self.assertEqual(self.second.title, "Moderated Pen")
        self.assertEqual(self.second.seller, self.other)
        self.client.post(
            self.url("manage_edit", kind="reviews", pk=review.pk),
            {"rating": 3, "comment": "Moderated", "user": self.employee.pk},
        )
        review.refresh_from_db()
        self.assertEqual(
            (review.rating, review.comment, review.user), (3, "Moderated", self.member)
        )
        self.assertIn(
            self.client.post(self.url("manage_new", kind="reviews"), {}).status_code,
            [403, 404],
        )
        group = Group.objects.get(name="Elevated Users")
        routes = dict(
            view="manage_list",
            add="manage_new",
            change="manage_edit",
            delete="manage_delete",
        )
        for model, pk, actions in (
            ("item", self.second.pk, ("view", "add", "change", "delete")),
            ("review", review.pk, ("view", "change", "delete")),
        ):
            for action in actions:
                with self.subTest(model=model, action=action):
                    kwargs = {"kind": f"{model}s"}
                    if action in ("change", "delete"):
                        kwargs["pk"] = pk
                    url = self.url(routes[action], **kwargs)
                    self.assertEqual(self.client.get(url).status_code, 200)
                    permission = Permission.objects.get(
                        content_type__app_label="market", codename=f"{action}_{model}"
                    )
                    group.permissions.remove(permission)
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url, {}).status_code, 403)
                    if model == "item" and action in ("add", "change"):
                        own_url = (
                            self.url("seller_new")
                            if action == "add"
                            else self.url("seller_edit", pk=own_item.pk)
                        )
                        self.assertEqual(
                            self.client.post(
                                own_url, self.item_data(category=self.child.pk)
                            ).status_code,
                            302,
                        )
                    group.permissions.add(permission)
        for kind, obj in (("reviews", review), ("items", self.second)):
            self.client.post(self.url("manage_delete", kind=kind, pk=obj.pk))
            self.assertFalse(type(obj).objects.filter(pk=obj.pk).exists())

    def test_root_edits_fixed_group_permissions_without_granting_root_access(self):
        customers = Group.objects.get(name="Customers")
        root_group = Group.objects.get(name="Full Admin")
        allowed = Permission.objects.filter(
            content_type__app_label="market", codename__in=["view_item", "change_item"]
        )
        self.login(self.admin)
        url = self.url("manage_edit", kind="groups", pk=customers.pk)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.post(
                url,
                {
                    "permissions": list(allowed.values_list("pk", flat=True)),
                    "name": "Renamed",
                },
            ).status_code,
            302,
        )
        customers.refresh_from_db()
        self.assertEqual(customers.name, "Customers")
        self.assertEqual(set(customers.permissions.all()), set(allowed))
        forbidden = Permission.objects.get(
            content_type__app_label="auth", codename="change_user"
        )
        response = self.client.post(url, {"permissions": [forbidden.pk]})
        self.assertIn("permissions", response.context["form"].errors)
        self.assertEqual(set(customers.permissions.all()), set(allowed))
        for protected_url in (
            self.url("manage_new", kind="groups"),
            self.url("manage_delete", kind="groups", pk=customers.pk),
            self.url("manage_edit", kind="groups", pk=root_group.pk),
        ):
            for method in ("get", "post"):
                self.assertIn(
                    getattr(self.client, method)(protected_url).status_code, [403, 404]
                )
        self.login(self.member)
        self.assertEqual(
            self.client.get(
                self.url("manage_edit", kind="items", pk=self.pen.pk)
            ).status_code,
            200,
        )
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_staff or self.member.is_superuser)
        self.member.user_permissions.add(
            *Permission.objects.filter(
                codename__in=[
                    "view_user",
                    "view_category",
                    "view_inspection",
                    "view_group",
                ]
            )
        )
        for kind in ("users", "categories", "inspections", "groups"):
            self.assertEqual(
                self.client.get(self.url("manage_list", kind=kind)).status_code, 403
            )
        self.assertEqual(self.client.post(url, {"permissions": []}).status_code, 403)

    def test_root_cannot_demote_deactivate_or_delete_themselves(self):
        self.login(self.admin)
        data = dict(
            username=self.admin.username,
            email=self.admin.email,
            password="",
            is_active="on",
            group=Group.objects.get(name="Full Admin").pk,
        )
        for changes in (
            {"group": Group.objects.get(name="Customers").pk},
            {"is_active": ""},
        ):
            response = self.client.post(
                self.url("manage_edit", kind="users", pk=self.admin.pk),
                {**data, **changes},
            )
            self.assertTrue(response.context["form"].errors)
            self.admin.refresh_from_db()
            self.assertTrue(
                self.admin.is_active and self.admin.is_staff and self.admin.is_superuser
            )
            self.assertEqual(
                list(self.admin.groups.values_list("name", flat=True)), ["Full Admin"]
            )
        self.assertEqual(
            self.client.post(
                self.url("manage_delete", kind="users", pk=self.admin.pk)
            ).status_code,
            403,
        )

    def test_seller_can_edit_only_their_own_listings(self):
        self.login(self.seller)
        data = self.item_data(
            category=self.child.pk, title="Seller new pen", seller=self.other.pk
        )
        self.client.post(self.url("seller_new"), data)
        created = Item.objects.get(title="Seller new pen")
        self.assertEqual(created.seller, self.seller)
        data["title"] = "Updated Own Pen"
        self.client.post(self.url("seller_edit", pk=created.pk), data)
        created.refresh_from_db()
        self.assertEqual(
            (created.title, created.seller), ("Updated Own Pen", self.seller)
        )
        self.assertEqual(
            set(self.client.get(self.url("seller")).context["items"]),
            {self.pen, created},
        )
        data["title"] = "Changed by intruder"
        response = self.client.post(self.url("seller_edit", pk=self.second.pk), data)
        self.assertIn(response.status_code, [403, 404])
        self.second.refresh_from_db()
        self.assertEqual(self.second.title, "Demo Black")
        for kind in ("items", "reviews"):
            self.assertEqual(
                self.client.get(self.url("manage_list", kind=kind)).status_code, 403
            )
        self.assertEqual(
            self.client.post(
                self.url("manage_edit", kind="items", pk=created.pk), data
            ).status_code,
            403,
        )
        self.login()
        self.assertEqual(self.client.get(self.url("seller")).status_code, 200)

    def test_listing_price_and_stock_validate_without_partial_updates(self):
        self.login(self.seller)
        url = self.url("seller_edit", pk=self.pen.pk)
        invalid = {
            "price": (
                "twelve",
                "0",
                "-1",
                "12.345",
                "NaN",
                "Infinity",
                "10000000",
                "1_0",
                "１２",
                "1e2",
            ),
            "stock": ("five", "-1", "1.5", "1_0", "２", "2.0", "1e0"),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    data = self.item_data(
                        category=self.child.pk, title="Changed Pen", **{field: value}
                    )
                    response = self.client.post(url, data)
                    self.assertIn(field, response.context["form"].errors)
                    self.pen.refresh_from_db()
                    self.assertEqual(
                        (self.pen.title, self.pen.price, self.pen.stock),
                        ("Demo Blue", Decimal("10.00"), 5),
                    )
        response = self.client.post(
            url, self.item_data(category=self.child.pk, price="0.01", stock="0")
        )
        self.assertEqual(response.status_code, 302)
        self.pen.refresh_from_db()
        self.assertEqual((self.pen.price, self.pen.stock), (Decimal("0.01"), 0))

    def test_limited_edition_fields_validate_and_display_on_listings(self):
        self.login(self.seller)
        data = self.item_data(
            category=self.child.pk,
            title=self.pen.title,
            limited_edition_serial="#14/993",
        )
        url = self.url("seller_edit", pk=self.pen.pk)
        response = self.client.post(url, data)
        self.assertIn("limited_edition_serial", response.context["form"].errors)
        self.pen.refresh_from_db()
        self.assertFalse(self.pen.limited_edition)
        self.assertEqual(self.pen.limited_edition_serial, "")
        data["limited_edition"] = "on"
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.pen.refresh_from_db()
        self.assertTrue(self.pen.limited_edition)
        self.assertEqual(self.pen.limited_edition_serial, "#14/993")
        response = self.client.get(self.url("item", pk=self.pen.pk))
        self.assertContains(response, "Limited Edition Serial")
        self.assertContains(response, "#14/993")
        data["limited_edition_serial"] = ""
        self.client.post(url, data)
        self.assertContains(
            self.client.get(self.url("item", pk=self.pen.pk)), "Not Specified"
        )
        data["limited_edition"] = ""
        self.client.post(url, data)
        response = self.client.get(self.url("item", pk=self.pen.pk))
        self.assertContains(response, "Limited Edition")
        self.assertNotContains(response, "Limited Edition Serial")

    def test_inspection_request_cannot_publish_its_own_result(self):
        self.login(self.seller)
        self.client.post(
            self.url("inspection_request", pk=self.pen.pk),
            {"submitted_details": "Nib and filling details", "status": "passed"},
        )
        inspection = Inspection.objects.get(item=self.pen)
        self.assertEqual(inspection.status, "pending")
        self.assertIn(
            self.client.post(
                self.url("manage_edit", kind="inspections", pk=inspection.pk),
                {"status": "passed"},
            ).status_code,
            [403, 404],
        )
        self.login(self.admin)
        self.client.post(
            self.url("manage_edit", kind="inspections", pk=inspection.pk),
            {
                "status": "passed",
                "submitted_details": "Nib and filling details",
                "findings": "Simulated test checks completed.",
                "inspected_on": timezone.localdate(),
            },
        )
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, "passed")
        self.assertIsNotNone(inspection.inspected_on)
        self.login(self.seller)
        data = self.item_data(
            category=self.child.pk, title=self.pen.title, price=str(self.pen.price)
        )
        url = self.url("seller_edit", pk=self.pen.pk)
        self.client.post(url, data)
        inspection.refresh_from_db()
        self.assertEqual(inspection.status, "passed")
        self.assertEqual(inspection.findings, "Simulated test checks completed.")
        self.assertIsNotNone(inspection.inspected_on)
        self.client.post(url, dict(data, title="Updated Pen"))
        inspection.refresh_from_db()
        self.assertEqual(
            (inspection.status, inspection.findings, inspection.inspected_on),
            ("pending", "", None),
        )

    def test_only_root_can_delete_inspections_without_changing_paid_orders(self):
        self.login()
        CartItem.objects.create(user=self.member, item=self.pen)
        key = self.start_payment(inspection=[self.pen.pk])
        self.client.post(self.url("payment"), self.payment_data(checkout_key=key))
        order = Order.objects.get(user=self.member)
        inspection = Inspection.objects.get(item=self.pen)
        url = self.url("manage_delete", kind="inspections", pk=inspection.pk)
        for user in (self.member, self.seller, self.employee):
            with self.subTest(user=user.username):
                self.login(user)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url).status_code, 403)
                self.assertTrue(Inspection.objects.filter(pk=inspection.pk).exists())
        self.login(self.admin)
        self.assertContains(self.client.get(url), self.pen.title)
        self.assertTrue(Inspection.objects.filter(pk=inspection.pk).exists())
        self.assertRedirects(
            self.client.post(url), self.url("manage_list", kind="inspections")
        )
        self.assertFalse(Inspection.objects.filter(pk=inspection.pk).exists())
        order.refresh_from_db()
        self.assertTrue(order.inspection_requested)
        self.assertEqual(
            (order.total, order.inspection_fee), (Decimal("65.00"), Decimal("50.00"))
        )
        self.assertEqual(order.lines.get().inspection_fee, Decimal("50.00"))
        self.pen.refresh_from_db()
        self.assertEqual(self.pen.stock, 4)

    def test_favorite_toggle_and_dashboard_are_personal(self):
        Favorite.objects.create(user=self.other, item=self.second)
        self.login()
        self.assertRedirects(
            self.client.post(self.url("favorite", pk=self.pen.pk)),
            self.url("item", pk=self.pen.pk),
            fetch_redirect_response=False,
        )
        self.assertTrue(
            Favorite.objects.filter(user=self.member, item=self.pen).exists()
        )
        response = self.client.get(self.url("dashboard"))
        self.assertEqual(
            [f.user_id for f in response.context["favorites"]], [self.member.pk]
        )
        self.assertEqual(list(response.context["favorite_ids"]), [self.pen.pk])
        self.client.post(self.url("favorite", pk=self.pen.pk))
        self.assertFalse(
            Favorite.objects.filter(user=self.member, item=self.pen).exists()
        )
        for saved in (True, False):
            response = self.client.post(
                self.url("favorite", pk=self.pen.pk), HTTP_ACCEPT="application/json"
            )
            self.assertEqual(response.json(), {"saved": saved})
            self.assertEqual(
                Favorite.objects.filter(user=self.member, item=self.pen).exists(), saved
            )
        self.assertTrue(
            Favorite.objects.filter(user=self.other, item=self.second).exists()
        )

    def test_recently_viewed_lists_five_distinct_pens_by_own_latest_view(self):
        self.login()
        items = [self.pen, self.second] + [
            Item.objects.create(
                category=self.category,
                seller=self.seller,
                **self.item_data(title=f"Recent Pen {number}"),
            )
            for number in range(4)
        ]
        start = timezone.now() - timedelta(minutes=10)
        for number, item in enumerate(items):
            view = ItemView.objects.create(user=self.member, item=item)
            ItemView.objects.filter(pk=view.pk).update(
                created_at=start + timedelta(seconds=number)
            )
        response = self.client.get(self.url("dashboard"))
        self.assertEqual(
            list(response.context["recent_items"]), list(reversed(items[1:]))
        )
        self.client.get(self.url("item", pk=self.pen.pk))
        other_view = ItemView.objects.create(user=self.other, item=self.second)
        ItemView.objects.filter(pk=other_view.pk).update(
            created_at=timezone.now() + timedelta(minutes=1)
        )
        response = self.client.get(self.url("dashboard"))
        self.assertEqual(
            list(response.context["recent_items"]),
            [self.pen] + list(reversed(items[2:])),
        )
        self.assertEqual(ItemView.objects.count(), 8)
        self.assertEqual(
            ItemView.objects.filter(user=self.member, item=self.pen).count(), 2
        )

    def test_recommendations_use_viewed_categories_and_available_stock(self):
        from .views import recommendations

        self.assertEqual(set(recommendations(self.member)), {self.pen, self.second})
        ItemView.objects.create(user=self.member, item=self.pen)
        self.assertEqual(list(recommendations(self.member)), [self.pen])
        self.pen.stock = 0
        self.pen.save()
        self.assertEqual(list(recommendations(self.member)), [])

    def test_analytics_aggregates_date_and_category_filters(self):
        inspected = self.order_record(lines=[(self.pen, 2), (self.second, 1)])
        inspected.inspection_requested = True
        inspected.inspection_fee = Decimal("100.00")
        inspected.total += inspected.inspection_fee
        inspected.save()
        self.order_record(user=self.other, lines=[(self.pen, 1)])
        old = self.order_record(lines=[(self.pen, 4)])
        Order.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=40)
        )
        for user, rating in [(self.member, 4), (self.other, 2)]:
            Review.objects.create(user=user, item=self.pen, rating=rating)
            ItemView.objects.create(user=user, item=self.pen)
        Search.objects.create(user=self.member, term="Sample", category=self.child)
        self.login(self.admin)
        data = self.client.get(self.url("analytics_data")).json()
        self.assertEqual(data["summary"]["orders"], 2)
        self.assertEqual(Decimal(str(data["summary"]["revenue"])), Decimal("155.00"))
        self.assertEqual(
            sum(Decimal(str(day["revenue"])) for day in data["daily"]),
            Decimal("155.00"),
        )
        best = next(
            row for row in data["best_sellers"] if row["title"] == self.pen.title
        )
        self.assertEqual(best["quantity"], 3)
        rated = next(
            row for row in data["highest_rated"] if row["title"] == self.pen.title
        )
        self.assertEqual(float(rated["average"]), 3.0)
        self.assertEqual(rated["count"], 2)
        self.assertEqual(sum(row["views"] for row in data["category_views"]), 2)
        today = timezone.localdate()
        data = self.client.get(
            self.url("analytics_data"),
            {"start": today, "end": today, "category": self.category.pk},
        ).json()
        self.assertEqual(data["summary"]["orders"], 2)
        self.assertEqual(Decimal(str(data["summary"]["revenue"])), Decimal("30.00"))
        self.assertEqual(
            [row["title"] for row in data["best_sellers"]], [self.pen.title]
        )
        self.assertEqual(
            self.client.get(
                self.url("analytics_data"),
                {"start": today, "end": today - timedelta(days=1)},
            ).status_code,
            400,
        )
        response = self.client.get(
            self.url("analytics"), {"start": "invalid", "end": today}
        )
        self.assertContains(response, 'id="id_start_error"')
        self.assertContains(response, 'aria-describedby="id_start_error"')

    def test_seed_reruns_preserve_duplicate_titles_and_customized_records(self):
        from io import StringIO
        from unittest.mock import patch
        from django.core.management import call_command

        with patch("django.db.models.fields.files.FieldFile.save"):
            call_command("seed_demo", stdout=StringIO())
            original = (
                Item.objects.exclude(pk__in=[self.pen.pk, self.second.pk])
                .order_by("pk")
                .first()
            )
            for seller in (original.seller, self.member):
                Item.objects.create(
                    category=original.category,
                    seller=seller,
                    **self.item_data(title=original.title),
                )
            Item.objects.filter(pk=original.pk).update(stock=7)
            customers = Group.objects.get(name="Customers")
            customers.permissions.add(
                Permission.objects.get(
                    content_type__app_label="market", codename="view_item"
                )
            )
            items = list(Item.objects.order_by("pk").values())
            passwords = list(
                User.objects.order_by("pk").values_list("password", flat=True)
            )
            permissions = set(customers.permissions.values_list("pk", flat=True))
            models = (ItemView, Review, Favorite, Search, Order, OrderItem, Inspection)
            counts = [model.objects.count() for model in models]
            for _ in range(2):
                call_command("seed_demo", stdout=StringIO())
            self.assertEqual(list(Item.objects.order_by("pk").values()), items)
            self.assertEqual(
                list(User.objects.order_by("pk").values_list("password", flat=True)),
                passwords,
            )
            self.assertEqual(
                set(customers.permissions.values_list("pk", flat=True)), permissions
            )
            self.assertEqual([model.objects.count() for model in models], counts)

    def test_category_cycle_and_untrusted_upload_are_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .forms import CategoryForm, ItemForm

        form = CategoryForm(
            {"name": self.category.name, "parent": self.child.pk},
            instance=self.category,
        )
        self.assertFalse(form.is_valid())
        upload = SimpleUploadedFile(
            "fake.jpg", b"<script>bad</script>", content_type="image/jpeg"
        )
        form = ItemForm(self.item_data(category=self.child.pk), {"image": upload})
        self.assertFalse(form.is_valid())

    def test_get_requests_do_not_mutate_review_favorite_or_cart(self):
        self.login()
        for name in ["review", "favorite", "cart_add"]:
            self.assertEqual(
                self.client.get(self.url(name, pk=self.pen.pk)).status_code, 405
            )
        self.assertFalse(Review.objects.exists())
        self.assertFalse(Favorite.objects.exists())
        self.assertFalse(CartItem.objects.exists())
