import uuid
from datetime import timedelta
from decimal import Decimal
from functools import wraps
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Sum, Max, F, Q, DecimalField, ExpressionWrapper
from django.db.models.deletion import ProtectedError
from django.db.models.functions import TruncDate
from django.http import JsonResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from .models import (
    GROUP_DESCRIPTIONS,
    INSPECTION_PRICE,
    Category,
    Profile,
    Item,
    Inspection,
    Review,
    Favorite,
    ItemView,
    Search,
    CartItem,
    Order,
    OrderItem,
)
from .forms import (
    RegistrationForm,
    ProfileForm,
    CheckoutForm,
    BillingForm,
    PaymentForm,
    ItemForm,
    CategoryForm,
    AdminUserForm,
    GroupForm,
    ReviewForm,
    InspectionRequestForm,
    InspectionForm,
    SearchForm,
    AnalyticsFilterForm,
)
from .context import manager_allowed

User = get_user_model()


def role_required(test):
    def decorator(view):
        @login_required
        @wraps(view)
        def guarded(request, *args, **kwargs):
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return guarded

    return decorator


admin_only = role_required(lambda user: user.is_superuser)
manager_only = role_required(manager_allowed)


def category_ids(category):
    return Category.objects.filter(Q(pk=category.pk) | Q(parent=category)).values("pk")


def recommendations(user, exclude=None):
    items = (
        Item.objects.filter(is_active=True, stock__gt=0)
        .exclude(pk=exclude)
        .select_related("seller__profile")
    )
    if user.is_authenticated:
        categories = ItemView.objects.filter(user=user).values("item__category")
        if categories.exists():
            items = items.filter(category_id__in=categories)
    return items.annotate(
        average=Avg("reviews__rating"), rating_count=Count("reviews")
    ).order_by("-average", "-rating_count", "pk")[:6]


def home(request):
    return render(
        request,
        "market/home.html",
        {
            "items": recommendations(request.user),
            "personalized": request.user.is_authenticated
            and ItemView.objects.filter(user=request.user).exists(),
        },
    )


def catalogue(request):
    form = SearchForm(request.GET)
    items = Item.objects.filter(is_active=True).select_related(
        "category", "seller__profile"
    )
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            items = items.filter(
                Q(title__icontains=data["q"]) | Q(model_name__icontains=data["q"])
            )
        if data["brand"]:
            items = items.filter(brand__icontains=data["brand"])
        if data["category"]:
            items = items.filter(category_id__in=category_ids(data["category"]))
        if data["nib_size"]:
            items = items.filter(nib_size=data["nib_size"])
        if data["condition"]:
            items = items.filter(condition=data["condition"])
        if data["seller"]:
            items = items.filter(seller=data["seller"])
        for field, lookup in [("min_price", "price__gte"), ("max_price", "price__lte")]:
            if data[field] is not None:
                items = items.filter(**{lookup: data[field]})
        items = items.order_by(data["sort"] or "title", "pk")
        term = data["q"] or data["brand"]
        if term and request.GET.get("page", "1") == "1":
            Search.objects.create(
                user=request.user if request.user.is_authenticated else None,
                term=term,
                category=data["category"],
            )
    else:
        items = items.none()
    return render(
        request,
        "market/catalogue.html",
        {
            "form": form,
            "page_obj": Paginator(items, 12).get_page(request.GET.get("page")),
        },
    )


def item(request, pk):
    obj = get_object_or_404(
        Item.objects.select_related("category", "seller__profile"),
        pk=pk,
        is_active=True,
    )
    ItemView.objects.create(
        item=obj, user=request.user if request.user.is_authenticated else None
    )
    reviews = obj.reviews.select_related("user").order_by("-created_at")
    stats = reviews.aggregate(average=Avg("rating"), rating_count=Count("pk"))
    return render(
        request,
        "market/item.html",
        {
            "item": obj,
            "reviews": reviews,
            "review": (
                reviews.filter(user=request.user).first()
                if request.user.is_authenticated
                else None
            ),
            "inspection": Inspection.objects.filter(item=obj).first(),
            "recommendations": recommendations(request.user, pk),
            **stats,
        },
    )


def signup(request):
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
        login(request, user)
        return redirect("dashboard")
    return render(
        request,
        "market/form.html",
        {"form": form, "title": "Register", "submit_label": "Register"},
    )


@login_required
def profile(request):
    obj, _ = Profile.objects.get_or_create(
        user=request.user, defaults={"display_name": request.user.username}
    )
    form = ProfileForm(
        request.POST or None,
        instance=obj,
        initial={"email": request.user.email, "username": request.user.username},
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        request.user.email = form.cleaned_data["email"]
        request.user.username = form.cleaned_data["username"]
        request.user.save(update_fields=["email", "username"])
        messages.success(request, "Profile updated.")
        return redirect("dashboard")
    return render(request, "market/form.html", {"form": form, "title": "Your Profile"})


@login_required
def dashboard(request):
    return render(
        request,
        "market/dashboard.html",
        {
            "recent_items": Item.objects.filter(itemview__user=request.user)
            .annotate(last_viewed=Max("itemview__created_at"))
            .order_by("-last_viewed", "pk")[:5],
            "reviews": Review.objects.filter(user=request.user)
            .select_related("item")
            .order_by("-created_at")[:5],
            "favorites": Favorite.objects.filter(
                user=request.user, item__is_active=True
            ).select_related("item"),
            "orders": Order.objects.filter(user=request.user)[:5],
            "recommendations": recommendations(request.user),
        },
    )


@login_required
@require_POST
def favorite(request, pk):
    obj = get_object_or_404(Item, pk=pk, is_active=True)
    saved, created = Favorite.objects.get_or_create(user=request.user, item=obj)
    if not created:
        saved.delete()
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"saved": created})
    return redirect("item", pk=pk)


@login_required
@require_POST
def review(request, pk):
    obj = get_object_or_404(Item, pk=pk, is_active=True)
    form = ReviewForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {
                "error": "Enter a rating from 1 to 5 and a comment of at most 1,000 characters."
            },
            status=400,
        )
    saved, _ = Review.objects.update_or_create(
        user=request.user, item=obj, defaults=form.cleaned_data
    )
    stats = obj.reviews.aggregate(average=Avg("rating"), count=Count("pk"))
    return JsonResponse({"rating": saved.rating, "comment": saved.comment, **stats})


def cart_lines(user):
    lines = list(
        CartItem.objects.filter(user=user).select_related("item__seller__profile")
    )
    return lines, sum((line.subtotal for line in lines), Decimal("0.00"))


def location_key(value):
    value = " ".join(value.split()).casefold()
    return {
        "us": "united states",
        "usa": "united states",
        "united states of america": "united states",
        "gr": "greece",
        "sg": "singapore",
        "uk": "united kingdom",
        "gb": "united kingdom",
    }.get(value, value)


def shipping_quotes(lines, destination):
    quotes = {}
    for line in lines:
        seller = line.item.seller
        origin = getattr(seller, "profile", None)
        if not origin or not origin.city.strip() or not origin.country.strip():
            raise ValueError(f"Seller location is missing for {line.item.title}.")
        same_country = location_key(origin.country) == location_key(
            destination.get("country", "")
        )
        same_city = location_key(origin.city) == location_key(
            destination.get("city", "")
        )
        quotes[seller.pk] = {
            "seller": seller.username,
            "city": origin.city,
            "country": origin.country,
            "fee": Decimal(
                "5.00"
                if same_country and same_city
                else "10.00" if same_country else "20.00"
            ),
        }
    return list(quotes.values())


@login_required
def cart(request):
    lines, total = cart_lines(request.user)
    return render(request, "market/cart.html", {"lines": lines, "total": total})


def quantity(request, minimum=1):
    try:
        raw = request.POST.get("quantity", "1")
        if not raw.isascii() or not raw.isdecimal():
            raise ValueError
        value = int(raw)
        if minimum <= value <= 99:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError(f"Quantity must be between {minimum} and 99.")


@login_required
@require_POST
def cart_add(request, pk):
    obj = get_object_or_404(Item, pk=pk, is_active=True)
    try:
        amount = quantity(request)
        line = CartItem.objects.filter(user=request.user, item=obj).first()
        amount += line.quantity if line else 0
        if amount > min(obj.stock, 99):
            raise ValueError("That quantity is unavailable.")
        CartItem.objects.update_or_create(
            user=request.user, item=obj, defaults={"quantity": amount}
        )
        messages.success(request, "Added to your cart.")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("cart")


@login_required
@require_POST
def cart_update(request, pk):
    line = get_object_or_404(
        CartItem.objects.select_related("item"), pk=pk, user=request.user
    )
    try:
        amount = quantity(request, 0)
        if amount > line.item.stock:
            raise ValueError("That quantity is unavailable.")
        if amount:
            line.quantity = amount
            line.save(update_fields=["quantity"])
        else:
            line.delete()
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("cart")


def cart_signature(lines):
    return sorted(
        [
            line.pk,
            line.item_id,
            line.quantity,
            str(line.item.price),
            line.item.seller_id,
        ]
        for line in lines
    )


@never_cache
@sensitive_post_parameters()
@login_required
def checkout(request, payment=False):
    draft = request.session.get("checkout_draft", {})
    if request.method == "POST":
        try:
            key = uuid.UUID(request.POST.get("checkout_key", ""))
        except (ValueError, TypeError, AttributeError):
            return JsonResponse({"error": "Invalid checkout token."}, status=400)
        previous = Order.objects.filter(user=request.user, checkout_key=key).first()
        if previous:
            return redirect("order", pk=previous.pk)
        if str(key) != request.session.get("checkout_key"):
            return JsonResponse(
                {"error": "Open checkout again before confirming."}, status=400
            )
    if payment and not draft:
        return redirect("checkout")
    lines, total = cart_lines(request.user)
    if not lines:
        return redirect("cart")
    selected = set(
        request.POST.getlist("inspection")
        if request.method == "POST" and not payment
        else draft.get("inspection", [])
    )
    shipping = CheckoutForm(draft.get("shipping"))
    if payment and not shipping.is_valid():
        messages.error(request, "Please correct your shipping details before payment.")
        return redirect("checkout")
    same_as_shipping = (
        request.method != "POST" or request.POST.get("same_as_shipping") == "on"
    )
    shipping_data = draft.get("shipping", {})
    try:
        quotes = (
            shipping_quotes(lines, shipping_data if payment else request.POST)
            if payment or request.method == "POST"
            else []
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("cart")
    shipping_fee = sum((quote["fee"] for quote in quotes), Decimal("0.00"))
    billing_data = {
        "billing_full_name": shipping_data.get("full_name", ""),
        "billing_address": shipping_data.get("shipping_address", ""),
        "billing_city": shipping_data.get("city", ""),
        "billing_postal_code": shipping_data.get("postal_code", ""),
        "billing_country": shipping_data.get("country", ""),
    }
    billing_form = BillingForm(
        (
            (billing_data if same_as_shipping else request.POST)
            if request.method == "POST"
            else None
        ),
        initial=billing_data,
    )
    form = (PaymentForm if payment else CheckoutForm)(
        request.POST if request.method == "POST" else None,
        initial=draft.get(
            "shipping",
            {
                "full_name": request.user.get_full_name(),
                "email": request.user.email,
            },
        ),
    )
    if request.method == "GET" and not payment and draft and not shipping.is_valid():
        form = shipping
    if request.method == "POST":
        if form.is_valid() and (not payment or billing_form.is_valid()):
            if not payment:
                request.session["checkout_draft"] = {
                    "shipping": form.cleaned_data,
                    "inspection": list(selected),
                    "cart": cart_signature(lines),
                    "shipping_fee": str(shipping_fee),
                }
                request.session["checkout_key"] = str(uuid.uuid4())
                return redirect("payment")
            try:
                with transaction.atomic():
                    # Conditional stock updates also protect against two buyers buying the last pen.
                    lines = list(
                        CartItem.objects.select_for_update()
                        .filter(user=request.user)
                        .select_related("item__seller__profile")
                    )
                    if not lines:
                        raise ValueError("Your cart is empty.")
                    if cart_signature(lines) != draft["cart"]:
                        raise ValueError(
                            "Your cart has changed. Please review checkout again."
                        )
                    if any(not 1 <= line.quantity <= 99 for line in lines):
                        raise ValueError("Quantity must be between 1 and 99.")
                    shipping_fee = sum(
                        (
                            quote["fee"]
                            for quote in shipping_quotes(lines, shipping.cleaned_data)
                        ),
                        Decimal("0.00"),
                    )
                    if str(shipping_fee) != draft.get("shipping_fee"):
                        raise ValueError(
                            "Shipping has changed. Please review checkout again."
                        )
                    total = sum((line.subtotal for line in lines), Decimal("0.00"))
                    inspection_fees = {
                        line.item_id: (
                            INSPECTION_PRICE * line.quantity
                            if str(line.item_id) in selected
                            else Decimal("0.00")
                        )
                        for line in lines
                    }
                    inspection_fee = sum(inspection_fees.values(), Decimal("0.00"))
                    saved = Order.objects.create(
                        **shipping.cleaned_data,
                        **billing_form.cleaned_data,
                        user=request.user,
                        total=total + inspection_fee + shipping_fee,
                        shipping_fee=shipping_fee,
                        checkout_key=key,
                        inspection_requested=bool(inspection_fee),
                        inspection_fee=inspection_fee,
                    )
                    for line in lines:
                        updated = Item.objects.filter(
                            pk=line.item_id, is_active=True, stock__gte=line.quantity
                        ).update(stock=F("stock") - line.quantity)
                        if not updated:
                            raise ValueError(
                                f"{line.item.title} is no longer available in that quantity."
                            )
                        OrderItem.objects.create(
                            order=saved,
                            item=line.item,
                            title=line.item.title,
                            unit_price=line.item.price,
                            quantity=line.quantity,
                            inspection_fee=inspection_fees[line.item_id],
                        )
                        if inspection_fees[line.item_id]:
                            Inspection.objects.update_or_create(
                                item=line.item,
                                defaults={
                                    "status": "pending",
                                    "submitted_details": (
                                        f"Inspect before dispatch for order #{saved.pk}. "
                                        f"Fee: €{INSPECTION_PRICE} per pen. "
                                        f"Quantity: {line.quantity}."
                                    ),
                                    "findings": "",
                                    "inspected_on": None,
                                },
                            )
                    CartItem.objects.filter(pk__in=[line.pk for line in lines]).delete()
                request.session.pop("checkout_key", None)
                request.session.pop("checkout_draft", None)
                return redirect("order", pk=saved.pk)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("cart")
    inspection_fee = sum(
        (
            INSPECTION_PRICE * line.quantity
            for line in lines
            if str(line.item_id) in selected
        ),
        Decimal("0.00"),
    )
    key = request.session.setdefault("checkout_key", str(uuid.uuid4()))
    return render(
        request,
        "market/payment.html" if payment else "market/checkout.html",
        {
            "form": form,
            "lines": lines,
            "total": total,
            "checkout_key": key,
            "selected": selected,
            "billing": draft.get("shipping"),
            "billing_form": billing_form,
            "same_as_shipping": same_as_shipping,
            "inspection_fee": inspection_fee,
            "shipping_quotes": quotes,
            "shipping_fee": shipping_fee,
            "grand_total": total + inspection_fee + shipping_fee,
        },
    )


@login_required
def orders(request):
    return render(
        request,
        "market/orders.html",
        {"orders": Order.objects.filter(user=request.user)},
    )


@login_required
def order(request, pk):
    return render(
        request,
        "market/order.html",
        {
            "order": get_object_or_404(
                Order.objects.prefetch_related("lines"), pk=pk, user=request.user
            )
        },
    )


@login_required
def seller(request):
    return render(
        request,
        "market/seller.html",
        {"items": Item.objects.filter(seller=request.user)},
    )


def listing_location_redirect(request):
    profile = getattr(request.user, "profile", None)
    if not profile or not profile.city.strip() or not profile.country.strip():
        messages.error(
            request, "Add your city and country to your profile before listing a pen."
        )
        return redirect("profile")


@login_required
def seller_edit(request, pk=None):
    location_redirect = listing_location_redirect(request)
    if location_redirect:
        return location_redirect
    obj = get_object_or_404(Item, pk=pk, seller=request.user) if pk else None
    form = ItemForm(request.POST or None, request.FILES or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        saved = form.save(False)
        saved.seller = request.user
        saved.save()
        # A changed listing must be inspected again.
        if form.has_changed():
            Inspection.objects.filter(item=saved).update(
                status="pending", findings="", inspected_on=None
            )
        return redirect("seller")
    return render(
        request,
        "market/form.html",
        {"form": form, "title": "Edit Listing" if pk else "New Listing"},
    )


@login_required
def inspection_request(request, pk):
    obj = get_object_or_404(Item, pk=pk, seller=request.user)
    form = InspectionRequestForm(
        request.POST or None, instance=Inspection.objects.filter(item=obj).first()
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save(False)
        saved.item, saved.status, saved.findings, saved.inspected_on = (
            obj,
            "pending",
            "",
            None,
        )
        saved.save()
        return redirect("seller")
    return render(
        request,
        "market/form.html",
        {
            "form": form,
            "title": f"Inspection Request — €{INSPECTION_PRICE:.0f} per Pen at Checkout",
        },
    )


MANAGED = {
    "items": (Item, ItemForm),
    "categories": (Category, CategoryForm),
    "users": (User, AdminUserForm),
    "inspections": (Inspection, InspectionForm),
    "reviews": (Review, ReviewForm),
    "groups": (Group, GroupForm),
}


def management_name(kind, plural=False):
    if kind == "items":
        return "Listings" if plural else "Listing"
    model = MANAGED[kind][0]
    return kind.title() if plural else model._meta.verbose_name.title()


def can_manage(user, kind, action="view"):
    model = MANAGED[kind][0]
    return (kind in {"items", "reviews"} or user.is_superuser) and user.has_perm(
        f"{model._meta.app_label}.{action}_{model._meta.model_name}"
    )


def managed(kind, user, action="view"):
    if kind not in MANAGED:
        raise Http404
    if not can_manage(user, kind, action):
        raise PermissionDenied
    return MANAGED[kind]


@manager_only
def manage(request):
    return render(
        request,
        "market/manage.html",
        {
            "sections": [
                {
                    "kind": key,
                    "title": management_name(key, True),
                    "count": model.objects.count(),
                }
                for key, (model, _) in MANAGED.items()
                if can_manage(request.user, key)
            ]
        },
    )


@manager_only
def manage_list(request, kind):
    model, _ = managed(kind, request.user)
    rows = []
    for obj in model.objects.all().order_by("pk"):
        row = {
            "pk": obj.pk,
            "label": str(obj),
            "detail": "",
            "editable": kind != "groups" or obj.name != "Full Admin",
        }
        if kind == "reviews":
            row["label"] = f"{obj.item} — {obj.user}"
            row["detail"] = f"{obj.rating}/5: {obj.comment}"
        elif kind == "users":
            row["detail"] = ", ".join(obj.groups.values_list("name", flat=True))
        elif kind == "groups":
            row["detail"] = GROUP_DESCRIPTIONS.get(obj.name, "")
            row["permission_count"] = obj.permissions.count()
        rows.append(row)
    return render(
        request,
        "market/manage_list.html",
        {
            "kind": kind,
            "title": management_name(kind, True),
            "singular_title": management_name(kind),
            "rows": rows,
            "allow_add": kind not in {"inspections", "reviews", "groups"}
            and can_manage(request.user, kind, "add"),
            "allow_edit": can_manage(request.user, kind, "change"),
            "allow_delete": kind != "groups"
            and can_manage(request.user, kind, "delete"),
        },
    )


@manager_only
def manage_edit(request, kind, pk=None):
    model, form_class = managed(kind, request.user, "change" if pk else "add")
    if kind == "items" and not pk:
        location_redirect = listing_location_redirect(request)
        if location_redirect:
            return location_redirect
    if kind in {"inspections", "reviews", "groups"} and not pk:
        raise Http404
    obj = get_object_or_404(model, pk=pk) if pk else None
    if kind == "groups" and obj.name == "Full Admin":
        raise PermissionDenied
    if kind == "users" and obj and obj.is_superuser and not request.user.is_superuser:
        raise PermissionDenied
    initial = {}
    if kind == "users" and obj:
        initial["group"] = obj.groups.first()
    form = form_class(
        request.POST or None, request.FILES or None, instance=obj, initial=initial
    )
    if request.method == "POST" and form.is_valid():
        if (
            kind == "users"
            and obj
            and obj.pk == request.user.pk
            and (
                form.cleaned_data["group"].name != "Full Admin"
                or not form.cleaned_data["is_active"]
            )
        ):
            form.add_error(None, "You cannot remove your own administrator access.")
        else:
            if kind == "items" and not pk:
                form.instance.seller = request.user
            saved = form.save()
            if kind == "items" and form.has_changed():
                Inspection.objects.filter(item=saved).update(
                    status="pending", findings="", inspected_on=None
                )
            if kind == "users" and saved.pk == request.user.pk:
                update_session_auth_hash(request, saved)
            return redirect("manage_list", kind=kind)
    return render(
        request,
        "market/form.html",
        {
            "form": form,
            "title": (
                f"Edit {obj.name} Permissions"
                if kind == "groups"
                else f'{"Edit" if pk else "Add"} {management_name(kind)}'
            ),
            "back_url": reverse("manage_list", args=[kind]),
        },
    )


@manager_only
def manage_delete(request, kind, pk):
    model, _ = managed(kind, request.user, "delete")
    if kind == "groups":
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    if kind == "users" and (
        obj.pk == request.user.pk
        or (obj.is_superuser and not request.user.is_superuser)
    ):
        raise PermissionDenied
    if request.method == "POST":
        try:
            obj.delete()
            messages.success(request, "Deleted.")
        except ProtectedError:
            messages.error(
                request,
                "Move the listings or subcategories first; this category is still in use.",
            )
        return redirect("manage_list", kind=kind)
    return render(
        request,
        "market/confirm_delete.html",
        {
            "title": f"Delete {management_name(kind)}",
            "obj": obj,
            "back_url": reverse("manage_list", args=[kind]),
        },
    )


def analytics_form(request):
    today = timezone.localdate()
    return AnalyticsFilterForm(
        request.GET or {"start": today - timedelta(days=29), "end": today}
    )


@admin_only
def analytics(request):
    return render(request, "market/analytics.html", {"form": analytics_form(request)})


@admin_only
def analytics_data(request):
    form = analytics_form(request)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Provide a valid date range (at most 366 days) and category."},
            status=400,
        )
    data = form.cleaned_data
    dates = (data["start"], data["end"])
    lines = OrderItem.objects.filter(order__created_at__date__range=dates)
    reviews = Review.objects.filter(created_at__date__range=dates)
    views = ItemView.objects.filter(created_at__date__range=dates)
    searches = Search.objects.filter(created_at__date__range=dates)
    if data["category"]:
        ids = category_ids(data["category"])
        lines, reviews, views = [
            query.filter(item__category_id__in=ids) for query in (lines, reviews, views)
        ]
        searches = searches.filter(category_id__in=ids)
    value = ExpressionWrapper(
        F("quantity") * F("unit_price"),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    summary = lines.aggregate(
        orders=Count("order", distinct=True), revenue=Sum(value, default=0)
    )
    daily = (
        lines.annotate(day=TruncDate("order__created_at"))
        .values("day")
        .annotate(revenue=Sum(value), orders=Count("order", distinct=True))
        .order_by("day")
    )
    if not data["category"]:
        # Count each order's fee once; category revenue covers only its pen lines.
        orders = Order.objects.filter(created_at__date__range=dates)
        summary = orders.aggregate(orders=Count("pk"), revenue=Sum("total", default=0))
        daily = (
            orders.annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(revenue=Sum("total"), orders=Count("pk"))
            .order_by("day")
        )
    best = (
        lines.filter(item__isnull=False)
        .values("item_id")
        .annotate(title=Max("item__title"), quantity=Sum("quantity"))
        .order_by("-quantity", "title")[:5]
    )
    rated = (
        reviews.values("item_id", title=F("item__title"))
        .annotate(average=Avg("rating"), count=Count("pk"))
        .order_by("-average", "-count", "title")[:5]
    )
    viewed = (
        views.values(category=F("item__category__name"))
        .annotate(views=Count("pk"))
        .order_by("-views", "category")[:5]
    )
    terms = (
        searches.values("term")
        .annotate(count=Count("pk"))
        .order_by("-count", "term")[:5]
    )
    return JsonResponse(
        {
            "summary": summary,
            "daily": list(daily),
            "best_sellers": list(best),
            "highest_rated": list(rated),
            "category_views": list(viewed),
            "searches": list(terms),
        }
    )
