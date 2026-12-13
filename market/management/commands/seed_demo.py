"""Create collection-based demo listings; preserve existing records on reruns."""

import json
import os
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction

from market.models import (
    Category,
    Favorite,
    Inspection,
    Item,
    ItemView,
    Order,
    OrderItem,
    Profile,
    Review,
    Search,
)


class Command(BaseCommand):
    help = "Seed collection listings and demo accounts. Uses DEMO_PASSWORD for new accounts only."

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "PenDemo!4214")
        users = {}
        for username, group_name in [
            ("admin", "Full Admin"),
            ("seller", "Customers"),
            ("seller2", "Customers"),
            ("seller3", "Customers"),
            ("member", "Customers"),
            ("employee", "Elevated Users"),
        ]:
            user, created = get_user_model().objects.get_or_create(
                username=username,
                defaults={
                    "email": f"{username}@penexchange.example",
                    "is_staff": username == "admin",
                    "is_superuser": username == "admin",
                },
            )
            if created:
                user.set_password(password)
                user.save(update_fields=["password"])
                user.groups.add(Group.objects.get(name=group_name))
            Profile.objects.get_or_create(
                user=user,
                defaults={
                    "display_name": username.title(),
                    "bio": "",
                },
            )
            users[username] = user

        for username, city, country in [
            ("seller", "Newark", "United States"),
            ("seller2", "Athens", "Greece"),
            ("seller3", "Singapore", "Singapore"),
        ]:
            Profile.objects.filter(user=users[username], city="", country="").update(
                city=city, country=country
            )

        data_dir = settings.BASE_DIR / "market" / "data"
        records = json.loads((data_dir / "collection.json").read_text(encoding="utf-8"))
        sellers = [users[name] for name in ["seller", "seller2", "seller3"]]
        items = []
        for index, record in enumerate(records):
            parent, _ = Category.objects.get_or_create(name=record.pop("parent"))
            category, _ = Category.objects.get_or_create(
                name=record.pop("category"), defaults={"parent": parent}
            )
            image_name = record.pop("image")
            title = record.pop("title")
            record["price"] = Decimal(record["price"])
            seller = sellers[index % len(sellers)]
            # Different copies of a pen may share a title; reuse the first seed listing.
            item = Item.objects.filter(title=title, seller=seller).order_by("pk").first()
            if item is None:
                item = Item.objects.create(
                    title=title, seller=seller, category=category, **record
                )
                if image_name:
                    with (data_dir / "photos" / image_name).open("rb") as photo:
                        item.image.save(image_name, File(photo))
            items.append(item)

        # A stable anchor keeps reruns from duplicating the same activity records.
        anchor = users["seller"].date_joined.replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        for index, item in enumerate(items[:18]):
            recorded_at = anchor - timedelta(days=index % 15)
            view, created = ItemView.objects.get_or_create(
                user=users["member"],
                item=item,
                created_at=recorded_at,
            )
            if created:
                ItemView.objects.filter(pk=view.pk).update(created_at=recorded_at)
            if index < 8:
                review, created = Review.objects.get_or_create(
                    user=users["member"],
                    item=item,
                    defaults={
                        "rating": 3 + index % 3,
                        "comment": "",
                    },
                )
                if created:
                    Review.objects.filter(pk=review.pk).update(created_at=recorded_at)

        for index, item in enumerate(items[::6][:3]):
            recorded_at = anchor - timedelta(days=index + 1)
            search, created = Search.objects.get_or_create(
                user=users["member"],
                term=item.brand,
                category=item.category,
                created_at=recorded_at,
            )
            if created:
                Search.objects.filter(pk=search.pk).update(created_at=recorded_at)
            Favorite.objects.get_or_create(user=users["member"], item=item)

        for index, days_ago in enumerate([1, 3, 7, 12]):
            item = items[index * 4]
            key = uuid.uuid5(
                uuid.NAMESPACE_URL, f"penexchange.example/collection/order/{index}"
            )
            order, created = Order.objects.get_or_create(
                checkout_key=key,
                defaults={
                    "user": users["member"],
                    "total": item.price,
                },
            )
            if created:
                Order.objects.filter(pk=order.pk).update(
                    created_at=anchor - timedelta(days=days_ago)
                )
                OrderItem.objects.create(
                    order=order,
                    item=item,
                    title=item.title,
                    unit_price=item.price,
                    quantity=1,
                )

        for index, status in enumerate(["pending", "passed", "concerns"]):
            Inspection.objects.get_or_create(
                item=items[index],
                defaults={
                    "status": status,
                    "submitted_details": "Check the nib, filling system and overall condition.",
                    "findings": (
                        ""
                        if status == "pending"
                        else (
                            "No concerns recorded."
                            if status == "passed"
                            else "Replacement parts would need disclosure."
                        )
                    ),
                    "inspected_on": (
                        None
                        if status == "pending"
                        else (anchor - timedelta(days=2)).date()
                    ),
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data ready: {len(items)} collection-based listings across three sellers. "
                "Accounts: admin, seller, seller2, seller3, member, employee. "
                "New accounts use DEMO_PASSWORD or the documented local demo default. "
                "Existing passwords and records are preserved."
            )
        )
