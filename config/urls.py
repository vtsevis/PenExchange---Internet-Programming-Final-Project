from django.contrib import admin
from django.contrib.auth import views as auth
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path
from market import views as v
from market.forms import LoginForm

urlpatterns = [
    path("", v.home, name="home"),
    path("catalogue/", v.catalogue, name="catalogue"),
    path("items/<int:pk>/", v.item, name="item"),
    path("register/", v.signup, name="signup"),
    path(
        "login/",
        auth.LoginView.as_view(
            template_name="market/form.html",
            authentication_form=LoginForm,
            extra_context={"title": "Log In", "submit_label": "Log In"},
        ),
        name="login",
    ),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("dashboard/", v.dashboard, name="dashboard"),
    path("profile/", v.profile, name="profile"),
    path("items/<int:pk>/favorite/", v.favorite, name="favorite"),
    path("items/<int:pk>/review/", v.review, name="review"),
    path("cart/", v.cart, name="cart"),
    path("cart/add/<int:pk>/", v.cart_add, name="cart_add"),
    path("cart/update/<int:pk>/", v.cart_update, name="cart_update"),
    path("checkout/", v.checkout, name="checkout"),
    path("checkout/payment/", v.checkout, {"payment": True}, name="payment"),
    path("orders/", v.orders, name="orders"),
    path("orders/<int:pk>/", v.order, name="order"),
    path("seller/", v.seller, name="seller"),
    path("seller/new/", v.seller_edit, name="seller_new"),
    path("seller/<int:pk>/edit/", v.seller_edit, name="seller_edit"),
    path(
        "seller/<int:pk>/inspection/", v.inspection_request, name="inspection_request"
    ),
    path("secretadminurl/", v.manage, name="manage"),
    path("secretadminurl/<str:kind>/", v.manage_list, name="manage_list"),
    path("secretadminurl/<str:kind>/new/", v.manage_edit, name="manage_new"),
    path("secretadminurl/<str:kind>/<int:pk>/edit/", v.manage_edit, name="manage_edit"),
    path(
        "secretadminurl/<str:kind>/<int:pk>/delete/",
        v.manage_delete,
        name="manage_delete",
    ),
    path("analytics/", v.analytics, name="analytics"),
    path("analytics/data/", v.analytics_data, name="analytics_data"),
    path("django-admin/", admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
