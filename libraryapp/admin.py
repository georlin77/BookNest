from django.contrib import admin
from .models import Tb_user, Tb_feedback, Tb_book, Tb_reservation, Tb_notification

# Register your models here.

admin.site.register(Tb_user)
admin.site.register(Tb_feedback)
admin.site.register(Tb_book)
admin.site.register(Tb_reservation)
admin.site.register(Tb_notification)