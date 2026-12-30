from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Merchant/operator account. Email is unique and used as the contact identity."""

    email = models.EmailField(unique=True)

    def __str__(self):
        return self.username
