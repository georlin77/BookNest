from django.db import models
import datetime

# Create your models here.


class Tb_user(models.Model):
    name = models.CharField(max_length=100)
    email = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, default="", blank=True)
    address = models.TextField(default="", blank=True)
    pswd = models.CharField(max_length=128)
    joined = models.DateField(default=datetime.date.today)


class Tb_feedback(models.Model):
    user = models.ForeignKey(Tb_user, on_delete=models.CASCADE)
    subject = models.CharField(max_length=200)
    feedback = models.TextField()
    rating = models.IntegerField()
    date = models.DateTimeField(auto_now_add=True)

    def stars(self):
        return '★' * self.rating + '☆' * (5 - self.rating)


class Tb_book(models.Model):
    GENRES = ['Fiction', 'Science', 'Technology', 'History', 'Biography', 'Children', 'Other']

    title = models.CharField(max_length=200)
    author = models.CharField(max_length=100)
    isbn = models.CharField(max_length=20, unique=True)
    genre = models.CharField(max_length=30, default='Other')
    description = models.TextField(blank=True, default="")
    cover = models.ImageField(upload_to='covers/', blank=True)
    total_copies = models.IntegerField(default=1)
    available_copies = models.IntegerField(default=1)
    added = models.DateField(default=datetime.date.today)


class Tb_reservation(models.Model):
    # status: reserved (copy held), waiting (waitlist), issued (borrowed),
    #         returned, cancelled, expired
    user = models.ForeignKey(Tb_user, on_delete=models.CASCADE)
    book = models.ForeignKey(Tb_book, on_delete=models.CASCADE)
    status = models.CharField(max_length=20, default='waiting')
    reserved_on = models.DateTimeField(auto_now_add=True)
    expires_on = models.DateField(null=True, blank=True)    # collect-by date
    issued_on = models.DateField(null=True, blank=True)     # day it was lent
    due_on = models.DateField(null=True, blank=True)        # return-by date
    returned_on = models.DateField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)   
    updated = models.DateTimeField(auto_now=True)

class Tb_notification(models.Model):
    user = models.ForeignKey(Tb_user, on_delete=models.CASCADE)
    message = models.CharField(max_length=250)
    is_read = models.BooleanField(default=False)
    date = models.DateTimeField(auto_now_add=True)