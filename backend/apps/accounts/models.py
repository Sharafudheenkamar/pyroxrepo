"""
Custom user model: email login + role-based access control.

Roles (MASTER_PROMPT section 4):
  - citizen        : report waste, view own results/history/credits
  - collector      : assigned pickups, status updates, own route
  - plant_manager  : plant profile and received-batch records
  - administrator  : manage users, categories, rules, models, audit

Self-registration always creates a citizen. Assigning any other role
is an administrator action (enforced server-side, not by hiding UI).
"""
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    """Manager for an email-based user model (no username field)."""

    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", User.Role.CITIZEN)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.ADMINISTRATOR)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        CITIZEN = "citizen", "Citizen"
        COLLECTOR = "collector", "Collector"
        PLANT_MANAGER = "plant_manager", "Plant Manager"
        ADMINISTRATOR = "administrator", "Administrator"

    username = None
    email = models.EmailField("email address", unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CITIZEN,
        db_index=True,
    )
    phone = models.CharField(max_length=30, blank=True)
    # Privacy consent: location/images may only be processed after the
    # user explicitly consents (MASTER_PROMPT section 10).
    privacy_consent = models.BooleanField(default=False)
    privacy_consent_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    class Meta:
        ordering = ["-date_joined"]

    def __str__(self) -> str:
        return self.email

    @property
    def is_administrator(self) -> bool:
        return self.role == self.Role.ADMINISTRATOR

    @property
    def is_collector(self) -> bool:
        return self.role == self.Role.COLLECTOR

    @property
    def is_plant_manager(self) -> bool:
        return self.role == self.Role.PLANT_MANAGER
