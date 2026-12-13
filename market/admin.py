from django.contrib import admin
from .models import Category, Item, Inspection

admin.site.register([Category, Item, Inspection])
