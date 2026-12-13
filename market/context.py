from django.db.models import Sum
from .models import INSPECTION_PRICE, CartItem, Favorite


def manager_allowed(user):
    return user.is_authenticated and user.has_module_perms("market")


def site_context(request):
    user = request.user
    return {
        "inspection_price": INSPECTION_PRICE,
        "is_admin": user.is_authenticated and user.is_superuser,
        "is_manager": manager_allowed(user),
        "favorite_ids": (
            Favorite.objects.filter(user=user).values_list("item_id", flat=True)
            if user.is_authenticated
            else []
        ),
        "cart_count": (
            CartItem.objects.filter(user=user).aggregate(n=Sum("quantity"))["n"] or 0
            if user.is_authenticated
            else 0
        ),
    }
